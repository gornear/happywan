"""HTTP routes for the HappyWan frontend.

The task list node browses and cancels tasks over these routes so it keeps
working while the ComfyUI queue is busy. Routes return business data only and
never return API keys.
"""

import logging

from aiohttp import web

from . import client, config

LOGGER = logging.getLogger("happywan")


def _error(message: str, status: int = 400) -> web.Response:
    return web.json_response({"error": message}, status=status)


def _config_payload() -> dict:
    """Return the available credential names, never the secrets."""
    return {"names": config.list_api_key_names()}


async def handle_config(request: web.Request) -> web.Response:
    return web.json_response(_config_payload())


async def _models_payload(api_key_name: str) -> dict:
    """Return the text and vision models for the model picker."""
    creds = config.get_credentials(api_key_name)
    models = await client.list_models(
        creds["apiKey"], creds["workspaceId"], creds["region"], capabilities=["TG", "VU"]
    )
    return {"items": models}


async def handle_models(request: web.Request) -> web.Response:
    api_key_name = request.query.get("api_key_name", "")
    try:
        payload = await _models_payload(api_key_name)
    except (config.ConfigError, client.HappyWanError) as exc:
        return _error(str(exc))
    return web.json_response(payload)


async def handle_tasks(request: web.Request) -> web.Response:
    api_key_name = request.query.get("api_key_name", "")
    params: dict[str, object] = {}
    for key in ("status", "page_no", "page_size"):
        value = request.query.get(key)
        if value:
            params[key] = value
    try:
        creds = config.get_credentials(api_key_name)
        payload = await client.list_tasks(
            creds["apiKey"], creds["workspaceId"], creds["region"], **params
        )
    except (config.ConfigError, client.HappyWanError) as exc:
        return _error(str(exc))
    return web.json_response(payload)


async def handle_cancel(request: web.Request) -> web.Response:
    task_id = request.match_info.get("task_id", "")
    api_key_name = request.query.get("api_key_name", "")
    try:
        creds = config.get_credentials(api_key_name)
        await client.cancel_task(creds["apiKey"], creds["workspaceId"], creds["region"], task_id)
    except (config.ConfigError, client.HappyWanError) as exc:
        return _error(str(exc))
    return web.json_response({"cancelled": True})


def register_routes() -> None:
    """Attach the routes to ComfyUI's aiohttp server."""
    from server import PromptServer

    routes = PromptServer.instance.routes  # noqa: F841 - fails fast if no server
    routes.get("/happywan/config")(handle_config)
    routes.get("/happywan/models")(handle_models)
    routes.get("/happywan/tasks")(handle_tasks)
    routes.post("/happywan/tasks/{task_id}/cancel")(handle_cancel)
    LOGGER.info("[HappyWan] registered HTTP routes")
