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
    MODELS,
    OUTPUT_FORMATS,
    RATIOS,
    RESOLUTIONS,
)

LOGGER = logging.getLogger("happywan")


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
        params.get("first_frame"),
        params.get("last_frame"),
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
