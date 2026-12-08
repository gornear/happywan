"""Static model capability table and shared limits for HappyWan nodes.

The Model Studio API has no endpoint that reports which models an account has
opened, so the node schemas are driven by this table instead. Values are taken
from the official HappyWan video generation API reference.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelSpec:
    """Capabilities and limits for one HappyWan model."""

    model_id: str
    resolutions: list[str]
    default_resolution: str
    duration_min: int
    duration_max: int
    duration_default: int
    max_images: int
    max_videos: int
    max_audios: int


MODELS: dict[str, ModelSpec] = {
    "happywan": ModelSpec(
        model_id="happywan",
        resolutions=["480P", "720P", "1080P"],
        default_resolution="1080P",
        duration_min=2,
        duration_max=45,
        duration_default=5,
        max_images=50,
        max_videos=10,
        max_audios=10,
    ),
    "happywan-prime": ModelSpec(
        model_id="happywan-prime",
        resolutions=["480P", "720P", "1080P"],
        default_resolution="1080P",
        duration_min=2,
        duration_max=45,
        duration_default=5,
        max_images=50,
        max_videos=10,
        max_audios=10,
    ),
}

# Region name to host suffix. Every region uses its own name as the suffix.
REGIONS: dict[str, str] = {
    "cn-beijing": "cn-beijing",
    "ap-southeast-1": "ap-southeast-1",
    "ap-northeast-1": "ap-northeast-1",
    "eu-central-1": "eu-central-1",
    "us-east-1": "us-east-1",
    "cn-hongkong": "cn-hongkong",
}

DEFAULT_REGION = "cn-beijing"

# Output resolutions accepted by every HappyWan model.
RESOLUTIONS = ["480P", "720P", "1080P"]

# Aspect ratios accepted by every HappyWan model.
RATIOS = ["adaptive", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"]

# Task types that are explicitly sent. "auto" is omitted because the API
# already defaults to it.
REFERENCE_TASK_TYPES = ("reference", "edit", "extend")

OUTPUT_FORMATS = ["mp4", "mov"]

# API limits for a single reference image.
IMAGE_MAX_BYTES = 30 * 1024 * 1024
IMAGE_MIN_EDGE = 240
IMAGE_MAX_EDGE = 8000
IMAGE_MAX_RATIO = 8.0

# API limits for a single reference audio.
AUDIO_MAX_BYTES = 15 * 1024 * 1024
AUDIO_MIME = "audio/wav"
AUDIO_SAMPLE_WIDTH = 2  # 16-bit PCM

# Output duration limits, in seconds.
DURATION_MIN = 2
DURATION_MAX = 45
DURATION_DEFAULT = 5

# Reference counts accepted by the API.
MAX_IMAGES = 50
MAX_VIDEOS = 10
MAX_AUDIOS = 10

# Task polling defaults.
DEFAULT_TIMEOUT = 1800
MIN_TIMEOUT = 300
MAX_TIMEOUT = 86400
DEFAULT_POLL_INTERVAL = 10.0
