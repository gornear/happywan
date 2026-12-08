# HappyWan - Alibaba Cloud Model Studio HappyWan video generation nodes for ComfyUI.

import logging

LOGGER = logging.getLogger("happywan")

WEB_DIRECTORY = "./web"

NODE_CLASS_MAPPINGS = {}
NODE_DISPLAY_NAME_MAPPINGS = {}

try:
    import httpx  # noqa: F401
except ImportError:  # pragma: no cover - only hit on a broken install
    LOGGER.error(
        "[HappyWan] the 'httpx' package is missing. Install the dependencies with "
        "'pip install -r custom_nodes/comfyui-happywan/requirements.txt' and restart ComfyUI."
    )
    raise

try:
    from .nodes.nodes_video import (
        HappyWanImageToVideo,
        HappyWanReferenceToVideo,
        HappyWanTextToVideo,
        HappyWanVideoEdit,
        HappyWanVideoExtend,
    )

    NODE_CLASS_MAPPINGS.update(
        {
            "HappyWan_TextToVideo": HappyWanTextToVideo,
            "HappyWan_ImageToVideo": HappyWanImageToVideo,
            "HappyWan_ReferenceToVideo": HappyWanReferenceToVideo,
            "HappyWan_VideoEdit": HappyWanVideoEdit,
            "HappyWan_VideoExtend": HappyWanVideoExtend,
        }
    )
    NODE_DISPLAY_NAME_MAPPINGS.update(
        {
            "HappyWan_TextToVideo": "HappyWan Text to Video",
            "HappyWan_ImageToVideo": "HappyWan Image to Video",
            "HappyWan_ReferenceToVideo": "HappyWan Reference to Video",
            "HappyWan_VideoEdit": "HappyWan Video Edit",
            "HappyWan_VideoExtend": "HappyWan Video Extend",
        }
    )
except ImportError as exc:  # pragma: no cover - only hit outside ComfyUI
    LOGGER.debug("[HappyWan] generation nodes not registered: %s", exc)

try:
    from .nodes.nodes_task import HappyWanQueryTask, HappyWanTaskList

    NODE_CLASS_MAPPINGS.update(
        {
            "HappyWan_QueryTask": HappyWanQueryTask,
            "HappyWan_TaskList": HappyWanTaskList,
        }
    )
    NODE_DISPLAY_NAME_MAPPINGS.update(
        {
            "HappyWan_QueryTask": "HappyWan Query Task",
            "HappyWan_TaskList": "HappyWan Task List",
        }
    )
except ImportError as exc:  # pragma: no cover - only hit outside ComfyUI
    LOGGER.debug("[HappyWan] task nodes not registered: %s", exc)

try:
    from .nodes.nodes_llm import BailianLLM

    NODE_CLASS_MAPPINGS["HappyWan_LLM"] = BailianLLM
    NODE_DISPLAY_NAME_MAPPINGS["HappyWan_LLM"] = "Bailian LLM"
except ImportError as exc:  # pragma: no cover - only hit outside ComfyUI
    LOGGER.debug("[HappyWan] LLM node not registered: %s", exc)

try:
    from .nodes.routes import register_routes

    register_routes()
except (ImportError, AttributeError) as exc:  # pragma: no cover - only outside ComfyUI
    LOGGER.debug("[HappyWan] HTTP routes not registered: %s", exc)

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS", "WEB_DIRECTORY"]
