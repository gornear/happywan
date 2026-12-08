import pytest
from nodes import nodes_video


def test_build_media_orders_first_then_last_then_references():
    media = nodes_video.build_media(
        images=["img"], videos=["vid"], audios=["aud"],
        first_frame="ff", last_frame="lf",
    )
    assert media == [
        {"type": "first_frame", "url": "ff"},
        {"type": "last_frame", "url": "lf"},
        {"type": "reference_image", "url": "img"},
        {"type": "reference_video", "url": "vid"},
        {"type": "reference_audio", "url": "aud"},
    ]


def test_build_media_omits_absent_frames():
    media = nodes_video.build_media([], [], [], None, "lf")
    assert media == [{"type": "last_frame", "url": "lf"}]


def test_build_body_text_to_video_has_no_media_and_no_task_type():
    body = nodes_video.build_body(
        "happywan-prime", "a cat", [],
        {"resolution": "1080P", "ratio": "adaptive", "duration": 5,
         "audio": True, "return_last_frame": False, "output_format": "mp4",
         "watermark": False, "reference_task_type": "auto"},
    )
    assert body["model"] == "happywan-prime"
    assert body["input"] == {"prompt": "a cat"}
    assert body["parameters"]["reference_task_type"] == "auto"
    assert body["parameters"]["duration"] == 5
    assert "media" not in body["input"]


def test_build_body_reference_sends_media_and_task_type():
    media = [{"type": "reference_image", "url": "img"}]
    body = nodes_video.build_body(
        "happywan-prime", "p", media,
        {"resolution": "720P", "ratio": "16:9", "duration": 5,
         "audio": True, "return_last_frame": True, "output_format": "mov",
         "watermark": True, "reference_task_type": "reference"},
    )
    assert body["input"]["media"] == media
    assert body["parameters"]["reference_task_type"] == "reference"
    assert body["parameters"]["return_last_frame"] is True
    assert body["parameters"]["output_format"] == "mov"
    assert body["parameters"]["watermark"] is True


def test_build_body_edit_fixes_duration_to_minus_one():
    body = nodes_video.build_body(
        "happywan-prime", "p", [{"type": "reference_video", "url": "v"}],
        {"resolution": "1080P", "ratio": "adaptive", "duration": -1,
         "audio": True, "return_last_frame": False, "output_format": "mp4",
         "watermark": False, "reference_task_type": "edit"},
    )
    assert body["parameters"]["duration"] == -1
    assert body["parameters"]["reference_task_type"] == "edit"


def test_normalize_video_refuses_local_video():
    class FakeVideo:
        pass
    with pytest.raises(ValueError) as exc:
        nodes_video.normalize_video(FakeVideo(), 0)
    assert "url" in str(exc.value).lower()


def test_normalize_video_passes_string_through():
    assert nodes_video.normalize_video("https://x/y.mp4", 0) == "https://x/y.mp4"
    assert nodes_video.normalize_video("oss://dashscope-instant/a.mp4", 0) == "oss://dashscope-instant/a.mp4"


def test_normalize_audio_refuses_over_long_clip():
    import torch
    waveform = torch.zeros(1, 1, 46 * 16000)  # 46 s at 16 kHz
    value = {"waveform": waveform, "sample_rate": 16000}
    with pytest.raises(ValueError) as exc:
        nodes_video.normalize_audio(value, 0)
    assert "45" in str(exc.value)


def test_normalize_audio_passes_string_through():
    assert nodes_video.normalize_audio("https://x/y.mp3", 0) == "https://x/y.mp3"
