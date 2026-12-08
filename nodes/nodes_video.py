"""The five HappyWan generation nodes.

Each usage gets its own node because their media slots differ and because
``io.Autogrow`` maxima are fixed at node-definition time: a single node with a
usage combo could not declare the right slots.

Common behaviour:

* ``first_frame`` / ``last_frame`` accept an ``IMAGE`` tensor (converted to
  base64) or a ``STRING`` (a public URL or an ``oss://`` reference).
* ``reference_image_N`` accepts an ``IMAGE`` or a ``STRING``.
* ``reference_video_N`` accepts a ``STRING`` only: the API takes a reference
  video as a web url or an ``oss://`` reference, so a local video is refused
  with guidance.
* ``reference_audio_N`` accepts an ``AUDIO`` (encoded to WAV) or a ``STRING``.
* Outputs are the video, the last frame, the task id, and the status.
"""

import base64
import io as _io
import logging
import wave

import torch

from comfy_api.latest import io

from comfy_api.latest._input_impl.video_types import VideoFromFile
from comfy_execution.graph_utils import ExecutionBlocker

from . import client, config, image_utils
from .constants import (
    AUDIO_MAX_BYTES,
    AUDIO_MIME,
    AUDIO_SAMPLE_WIDTH,
    DEFAULT_POLL_INTERVAL,
    DEFAULT_TIMEOUT,
    DURATION_MAX,
    MAX_AUDIOS,
    MAX_IMAGES,
    MAX_VIDEOS,
    MODELS,
    OUTPUT_FORMATS,
    RATIOS,
    RESOLUTIONS,
)

LOGGER = logging.getLogger("happywan")


def _normalize_frame(value, label: str):
    """Convert an IMAGE tensor to a data URL and pass a STRING reference through."""
    if value is None or isinstance(value, str):
        return value
    return image_utils.normalize_image(value, label)


def build_media(images, videos, audios, first_frame, last_frame) -> list[dict]:
    """Build the ``input.media`` array in the order the API documents."""
    media: list[dict] = []
    if first_frame:
        media.append({"type": "first_frame", "url": first_frame})
    if last_frame:
        media.append({"type": "last_frame", "url": last_frame})
    for url in images:
        media.append({"type": "reference_image", "url": url})
    for url in videos:
        media.append({"type": "reference_video", "url": url})
    for url in audios:
        media.append({"type": "reference_audio", "url": url})
    return media


def build_body(model_id: str, prompt: str, media: list[dict], params: dict) -> dict:
    """Assemble a create-task request body."""
    body: dict = {
        "model": model_id,
        "input": {"prompt": prompt},
        "parameters": {
            "reference_task_type": params["reference_task_type"],
            "resolution": params["resolution"],
            "ratio": params["ratio"],
            "duration": int(params["duration"]),
            "audio": bool(params["audio"]),
            "return_last_frame": bool(params["return_last_frame"]),
            "output_format": params["output_format"],
            "watermark": bool(params["watermark"]),
        },
    }
    if media:
        body["input"]["media"] = media
    return body


def normalize_images(values, label: str) -> list[str]:
    """Convert IMAGE tensors to data URLs and pass STRING references through."""
    result = []
    for index, value in enumerate(values):
        if isinstance(value, str):
            result.append(value)
        else:
            result.append(image_utils.normalize_image(value, f"{label}_{index}"))
    return result


def normalize_video(value, index: int) -> str:
    """Return a reference video as a public URL or an ``oss://`` reference.

    A ``STRING`` is returned as-is. A local ``VIDEO`` is refused: the API
    accepts a reference video only as a web url or an ``oss://`` reference, so
    inlining it as base64 fails the request. Refusing here, with both ways
    forward in the message, is better than letting the API reject it.
    """
    if isinstance(value, str):
        return value
    raise ValueError(
        f"HappyWan: reference_video_{index} needs a web url or an oss:// reference, "
        f"because the API does not accept an inlined video. Host the clip at a public "
        f"URL and pass that string, or upload it to OSS and pass the oss:// reference."
    )


def normalize_audio(value, index: int) -> str:
    """Return a reference audio as a URL, an oss reference, or a base64 data URI.

    ComfyUI's AUDIO value is an in-memory waveform whose source format has
    already been decoded by whichever loader produced it, so there is no format
    mismatch to resolve: the waveform is encoded to 16-bit PCM WAV and inlined.

    The duration gate matches the API's 45 s limit. The size gate exists
    because WAV is uncompressed, which inflates an already-decoded waveform
    past the API's 15 MB limit on the original file.
    """
    if isinstance(value, str):
        return value

    waveform = value["waveform"]
    # comfy_api declares the key as `sampler_rate`, but LoadAudio and the other
    # audio helpers emit `sample_rate`. Accept either.
    sample_rate = int(value.get("sample_rate") or value.get("sampler_rate") or 0)

    if waveform.dim() == 3:
        channels = int(waveform.shape[1])
        samples = waveform
    elif waveform.dim() == 2:
        channels = int(waveform.shape[0])
        samples = waveform.unsqueeze(0)
    else:
        raise ValueError(
            f"HappyWan: reference_audio_{index} has an unexpected waveform shape "
            f"{tuple(waveform.shape)}."
        )

    frames = int(samples.shape[-1])
    duration = frames / sample_rate if sample_rate > 0 else 0.0
    if duration > DURATION_MAX:
        raise ValueError(
            f"HappyWan: reference_audio_{index} is {duration:.1f}s long, but the API "
            f"accepts reference audio up to {DURATION_MAX}s. Trim it or use a shorter clip."
        )

    # [1, channels, frames] float 0-1 -> interleaved int16 PCM.
    pcm = (
        samples[0]
        .transpose(0, 1)
        .clamp(0.0, 1.0)
        .mul(32767.0)
        .round()
        .to("cpu")
        .to(torch.int16)
        .numpy()
        .tobytes()
    )

    buffer = _io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(channels)
        handle.setsampwidth(AUDIO_SAMPLE_WIDTH)
        handle.setframerate(sample_rate)
        handle.writeframes(pcm)
    payload = buffer.getvalue()

    if len(payload) > AUDIO_MAX_BYTES:
        raise ValueError(
            f"HappyWan: reference_audio_{index} encodes to "
            f"{len(payload) / (1024 * 1024):.1f} MB of WAV, over the "
            f"{AUDIO_MAX_BYTES // (1024 * 1024)} MB limit. Use a shorter clip, a "
            f"lower sample rate, or host it at a public URL and pass that string."
        )

    encoded = base64.b64encode(payload).decode("ascii")
    LOGGER.info(
        "[HappyWan] reference_audio_%d inlined (%d KB base64, %.1fs)",
        index,
        len(encoded) // 1024,
        duration,
    )
    return f"data:{AUDIO_MIME};base64,{encoded}"


def _decode_last_frame(data: bytes):
    """Decode a last-frame image into a ComfyUI IMAGE tensor of shape [1, H, W, 3]."""
    import numpy as np
    import torch
    from PIL import Image

    image = Image.open(_io.BytesIO(data)).convert("RGB")
    array = np.asarray(image).astype("float32") / 255.0
    return torch.from_numpy(array)[None, ...]


def _blocked_last_frame(reason: str) -> ExecutionBlocker:
    """Return a blocker for the last_frame output.

    Handing None to a consumer such as SaveImage crashes with
    "'NoneType' object is not subscriptable", so the output is blocked instead:
    downstream nodes are skipped with this message.
    """
    return ExecutionBlocker(reason)


async def _last_frame_output(task: dict):
    """Return the last-frame tensor, or an ExecutionBlocker when absent."""
    url = task.get("last_frame_url")
    if not url:
        return _blocked_last_frame(
            "This task produced no last frame. Enable return_last_frame on the "
            "HappyWan node to get one, or disconnect the last_frame output."
        )
    data = await client.download_video(url)
    return _decode_last_frame(data)


async def run_generation(model_id: str, task_type: str, params: dict) -> io.NodeOutput:
    """Submit a generation task and either wait for it or return the task id."""
    images = normalize_images(params.get("images") or [], "reference_image")
    videos = [normalize_video(v, i) for i, v in enumerate(params.get("videos") or [])]
    audios = [normalize_audio(a, i) for i, a in enumerate(params.get("audios") or [])]
    media = build_media(
        images,
        videos,
        audios,
        _normalize_frame(params.get("first_frame"), "first_frame"),
        _normalize_frame(params.get("last_frame"), "last_frame"),
    )
    body = build_body(model_id, params.get("prompt") or "", media, params)

    creds = config.get_credentials(params["api_key_name"])
    LOGGER.info(
        "[HappyWan] submitting %s (resolution=%s, duration=%s, media=%d)",
        model_id,
        body["parameters"]["resolution"],
        body["parameters"]["duration"],
        len(media),
    )
    task_id = await client.create_task(
        creds["apiKey"], creds["workspaceId"], creds["region"], body
    )

    if params.get("non_blocking"):
        LOGGER.info("[HappyWan] submitted task %s (non-blocking)", task_id)
        return io.NodeOutput(
            None,
            _blocked_last_frame("Non-blocking mode returns no video or last frame."),
            task_id,
            "PENDING",
        )

    task = await client.wait_for_task(
        creds["apiKey"],
        creds["workspaceId"],
        creds["region"],
        task_id,
        timeout=float(params.get("timeout") or DEFAULT_TIMEOUT),
        poll_interval=float(params.get("poll_interval") or DEFAULT_POLL_INTERVAL),
    )
    video_url = task.get("video_url")
    if not video_url:
        raise client.HappyWanError("MissingVideo", f"Task {task_id} succeeded without a video_url")
    data = await client.download_video(video_url)
    last_frame = await _last_frame_output(task)
    LOGGER.info(
        "[HappyWan] task %s finished (%d bytes, last_frame=%s)",
        task_id,
        len(data),
        "no" if isinstance(last_frame, ExecutionBlocker) else "yes",
    )
    return io.NodeOutput(
        VideoFromFile(_io.BytesIO(data)),
        last_frame,
        task_id,
        task.get("task_status") or "SUCCEEDED",
    )


def _base_inputs() -> list:
    """Inputs every generation node has, regardless of usage."""
    return [
        io.Combo.Input(
            "api_key_name",
            options=config.list_api_key_names() or ["<none>"],
            tooltip="Which entry of api_keys.json to use.",
        ),
        io.Combo.Input(
            "model",
            options=list(MODELS),
            default="happywan",
            tooltip="happywan is cheaper; happywan-prime is faster and costs more.",
        ),
        io.String.Input(
            "prompt",
            default="",
            multiline=True,
            tooltip="Text prompt describing the video to generate.",
        ),
        io.Combo.Input("resolution", options=RESOLUTIONS, default="1080P"),
        io.Combo.Input("ratio", options=RATIOS, default="adaptive"),
        io.Int.Input("duration", default=5, min=2, max=DURATION_MAX),
        io.Boolean.Input("audio", default=True, tooltip="Generate audio. On or off costs the same."),
        io.Boolean.Input("return_last_frame", default=False),
        io.Combo.Input("output_format", options=OUTPUT_FORMATS, default="mp4"),
        io.Boolean.Input("watermark", default=False),
        io.Boolean.Input("non_blocking", default=False, tooltip="Return the task id immediately instead of waiting."),
        io.Int.Input("timeout", default=DEFAULT_TIMEOUT, min=300, max=86400),
        io.Float.Input("poll_interval", default=DEFAULT_POLL_INTERVAL, min=1.0, max=60.0, step=1.0),
    ]


def _base_outputs() -> list:
    """Outputs every generation node has."""
    return [
        io.Video.Output("video"),
        io.Image.Output("last_frame"),
        io.String.Output("task_id"),
        io.String.Output("status"),
    ]


def _image_or_string(name: str, tooltip: str):
    """A slot that accepts an IMAGE tensor or a STRING reference."""
    return io.MultiType.Input(name, types=[io.Image, io.String], optional=True, tooltip=tooltip)


def _autogrow_images() -> io.Autogrow.Input:
    return io.Autogrow.Input(
        "reference_images",
        optional=True,
        template=io.Autogrow.TemplatePrefix(
            input=io.MultiType.Input("reference_image", [io.Image, io.String]),
            prefix="reference_image_",
            min=0,
            max=MAX_IMAGES,
        ),
        tooltip="Reference images: a ComfyUI IMAGE or a URL/oss:// string.",
    )


def _autogrow_videos() -> io.Autogrow.Input:
    return io.Autogrow.Input(
        "reference_videos",
        optional=True,
        template=io.Autogrow.TemplatePrefix(
            # VIDEO is accepted so a connected LoadVideo fails with the URL
            # guidance instead of a type error; STRING covers a URL or oss://.
            input=io.MultiType.Input("reference_video", [io.Video, io.String]),
            prefix="reference_video_",
            min=0,
            max=MAX_VIDEOS,
        ),
        tooltip="Reference videos: a URL or oss:// string. A local VIDEO is rejected with guidance.",
    )


def _autogrow_audios() -> io.Autogrow.Input:
    return io.Autogrow.Input(
        "reference_audios",
        optional=True,
        template=io.Autogrow.TemplatePrefix(
            input=io.MultiType.Input("reference_audio", [io.Audio, io.String]),
            prefix="reference_audio_",
            min=0,
            max=MAX_AUDIOS,
        ),
        tooltip="Reference audio: a ComfyUI AUDIO (inlined as WAV) or a URL/oss:// string.",
    )


def _collect_autogrow(slots: dict | None) -> list:
    """Return connected autogrow slot values, ordered by the numeric key suffix."""
    if not slots:
        return []
    ordered = sorted(
        slots.items(),
        key=lambda item: int(item[0].rsplit("_", 1)[-1]) if item[0].rsplit("_", 1)[-1].isdigit() else 0,
    )
    return [value for _, value in ordered if value is not None]


def _params(kwargs: dict, task_type: str) -> dict:
    """Collect the shared parameters from the node kwargs."""
    return {
        "api_key_name": kwargs["api_key_name"],
        "model": kwargs["model"],
        "prompt": kwargs.get("prompt") or "",
        "resolution": kwargs["resolution"],
        "ratio": kwargs["ratio"],
        "duration": kwargs["duration"],
        "audio": kwargs["audio"],
        "return_last_frame": kwargs["return_last_frame"],
        "output_format": kwargs["output_format"],
        "watermark": kwargs["watermark"],
        "non_blocking": kwargs["non_blocking"],
        "timeout": kwargs["timeout"],
        "poll_interval": kwargs["poll_interval"],
        "reference_task_type": task_type,
    }


class HappyWanTextToVideo(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="HappyWan_TextToVideo",
            display_name="HappyWan Text to Video",
            category="api node/HappyWan",
            description="Generate a video from a text prompt.",
            inputs=_base_inputs(),
            outputs=_base_outputs(),
        )

    @classmethod
    async def execute(cls, **kwargs) -> io.NodeOutput:
        return await run_generation(MODELS[kwargs["model"]].model_id, "auto", _params(kwargs, "auto"))


class HappyWanImageToVideo(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="HappyWan_ImageToVideo",
            display_name="HappyWan Image to Video",
            category="api node/HappyWan",
            description="Generate a video from a first frame, a last frame, or both.",
            inputs=[
                *_base_inputs(),
                _image_or_string("first_frame", "First frame: an IMAGE or a URL/oss:// string."),
                _image_or_string("last_frame", "Last frame: an IMAGE or a URL/oss:// string."),
            ],
            outputs=_base_outputs(),
        )

    @classmethod
    async def execute(cls, **kwargs) -> io.NodeOutput:
        params = _params(kwargs, "auto")
        params["first_frame"] = kwargs.get("first_frame")
        params["last_frame"] = kwargs.get("last_frame")
        return await run_generation(MODELS[kwargs["model"]].model_id, "auto", params)


class HappyWanReferenceToVideo(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="HappyWan_ReferenceToVideo",
            display_name="HappyWan Reference to Video",
            category="api node/HappyWan",
            description="Generate a video from reference images, videos, and audio.",
            inputs=[
                *_base_inputs(),
                _autogrow_images(),
                _autogrow_videos(),
                _autogrow_audios(),
            ],
            outputs=_base_outputs(),
        )

    @classmethod
    async def execute(cls, **kwargs) -> io.NodeOutput:
        params = _params(kwargs, "reference")
        params["images"] = _collect_autogrow(kwargs.get("reference_images"))
        params["videos"] = _collect_autogrow(kwargs.get("reference_videos"))
        params["audios"] = _collect_autogrow(kwargs.get("reference_audios"))
        return await run_generation(MODELS[kwargs["model"]].model_id, "reference", params)


class HappyWanVideoEdit(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="HappyWan_VideoEdit",
            display_name="HappyWan Video Edit",
            category="api node/HappyWan",
            description="Edit a reference video with a text instruction.",
            inputs=[
                *_base_inputs(),
                io.String.Input("reference_video", default="", tooltip="Reference video: a URL or oss:// string."),
                _autogrow_images(),
                _autogrow_audios(),
            ],
            outputs=_base_outputs(),
        )

    @classmethod
    async def execute(cls, **kwargs) -> io.NodeOutput:
        params = _params(kwargs, "edit")
        params["duration"] = -1
        params["videos"] = [kwargs["reference_video"]]
        params["images"] = _collect_autogrow(kwargs.get("reference_images"))
        params["audios"] = _collect_autogrow(kwargs.get("reference_audios"))
        return await run_generation(MODELS[kwargs["model"]].model_id, "edit", params)


class HappyWanVideoExtend(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="HappyWan_VideoExtend",
            display_name="HappyWan Video Extend",
            category="api node/HappyWan",
            description="Extend a reference video with a text instruction.",
            inputs=[
                *_base_inputs(),
                io.String.Input("reference_video", default="", tooltip="Reference video: a URL or oss:// string."),
                _autogrow_images(),
                _autogrow_audios(),
            ],
            outputs=_base_outputs(),
        )

    @classmethod
    async def execute(cls, **kwargs) -> io.NodeOutput:
        params = _params(kwargs, "extend")
        params["duration"] = -1
        params["videos"] = [kwargs["reference_video"]]
        params["images"] = _collect_autogrow(kwargs.get("reference_images"))
        params["audios"] = _collect_autogrow(kwargs.get("reference_audios"))
        return await run_generation(MODELS[kwargs["model"]].model_id, "extend", params)
