"""Async client for the Model Studio HappyWan video generation API.

This talks to the generation plane directly over httpx. Auth is an API key sent
as ``Authorization: Bearer <key>``. Every create request must also carry
``X-DashScope-Async: enable``: the API is asynchronous only and rejects a
synchronous call without that header.
"""

import asyncio
import logging

import httpx

from .constants import DEFAULT_POLL_INTERVAL, DEFAULT_TIMEOUT

LOGGER = logging.getLogger("happywan")

CREATE_PATH = "/api/v1/services/aigc/video-generation/video-synthesis"
TASKS_PATH = "/api/v1/tasks"
CHAT_PATH = "/compatible-mode/v1/chat/completions"
MODELS_PATH = "/api/v1/models"

# Per-request timeout. The read timeout only covers a single HTTP round trip;
# the overall wait for a video is bounded by the node's `timeout` parameter.
REQUEST_TIMEOUT = httpx.Timeout(connect=10.0, read=60.0, write=60.0, pool=10.0)

# Task states that mean the task will not change again.
TERMINAL_STATUSES = {"SUCCEEDED", "FAILED", "CANCELED", "UNKNOWN"}

# How many consecutive network errors a poll may hit before the wait gives up.
MAX_NETWORK_RETRIES = 5


class HappyWanError(Exception):
    """An error returned by the Model Studio API, or a failure talking to it."""

    def __init__(self, code: str, message: str, status: int | None = None):
        self.code = code
        self.message = message
        self.status = status
        super().__init__(f"[HappyWan] API error {code}: {message}")

    @classmethod
    def from_response(cls, status: int, payload: dict) -> "HappyWanError":
        output = payload.get("output") if isinstance(payload, dict) else None
        if isinstance(output, dict) and output.get("code"):
            code = str(output["code"])
            message = str(output.get("message") or payload)
        else:
            code = f"HTTP{status}"
            message = str(payload)
        return cls(code, message, status)


def base_url(workspace_id: str, region: str) -> str:
    """Return the API host for a workspace and region."""
    return f"https://{workspace_id}.{region}.maas.aliyuncs.com"


def _headers(api_key: str) -> dict:
    return {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}


async def _request(method: str, url: str, api_key: str, **kwargs) -> dict:
    async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as http:
        try:
            response = await http.request(method, url, headers=_headers(api_key), **kwargs)
        except httpx.HTTPError as exc:
            raise HappyWanError("NetworkError", f"{method} {url} failed: {exc}") from exc
    if response.status_code >= 400:
        try:
            payload = response.json()
        except ValueError:
            payload = {"output": {"code": f"HTTP{response.status_code}", "message": response.text}}
        raise HappyWanError.from_response(response.status_code, payload)
    if not response.content:
        return {}
    return response.json()


async def create_task(api_key: str, workspace_id: str, region: str, body: dict) -> str:
    """Create a generation task and return its id."""
    url = f"{base_url(workspace_id, region)}{CREATE_PATH}"
    async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as http:
        try:
            response = await http.request(
                "POST",
                url,
                headers={**_headers(api_key), "X-DashScope-Async": "enable"},
                json=body,
            )
        except httpx.HTTPError as exc:
            raise HappyWanError("NetworkError", f"POST {url} failed: {exc}") from exc
    if response.status_code >= 400:
        try:
            payload = response.json()
        except ValueError:
            payload = {"output": {"code": f"HTTP{response.status_code}", "message": response.text}}
        raise HappyWanError.from_response(response.status_code, payload)
    payload = response.json()
    task_id = (payload.get("output") or {}).get("task_id")
    if not task_id:
        raise HappyWanError("MissingTaskId", f"Create task response had no task_id: {payload}")
    LOGGER.info("[HappyWan] created task %s (model=%s)", task_id, body.get("model"))
    return str(task_id)


async def get_task(api_key: str, workspace_id: str, region: str, task_id: str) -> dict:
    """Return the current state of one task."""
    url = f"{base_url(workspace_id, region)}{TASKS_PATH}/{task_id}"
    payload = await _request("GET", url, api_key)
    return payload.get("output") or {}


async def list_tasks(api_key: str, workspace_id: str, region: str, **params) -> dict:
    """Return a page of recent tasks."""
    url = f"{base_url(workspace_id, region)}{TASKS_PATH}"
    return await _request("GET", url, api_key, params=params)


async def cancel_task(api_key: str, workspace_id: str, region: str, task_id: str) -> None:
    """Cancel a task. The API only allows this while the task is still queued."""
    url = f"{base_url(workspace_id, region)}{TASKS_PATH}/{task_id}/cancel"
    await _request("POST", url, api_key)
    LOGGER.info("[HappyWan] cancelled task %s", task_id)


async def wait_for_task(
    api_key: str,
    workspace_id: str,
    region: str,
    task_id: str,
    timeout: float = DEFAULT_TIMEOUT,
    poll_interval: float = DEFAULT_POLL_INTERVAL,
) -> dict:
    """Poll a task until it reaches a terminal state.

    Raises ``HappyWanError`` on failure or timeout. If ComfyUI's Cancel button
    is pressed while waiting, the remote task is cancelled and the interrupt is
    re-raised so ComfyUI can unwind normally.
    """
    import comfy.model_management as model_management

    elapsed = 0.0
    consecutive_network_errors = 0
    while True:
        model_management.throw_exception_if_processing_interrupted()
        try:
            task = await get_task(api_key, workspace_id, region, task_id)
        except HappyWanError as exc:
            # A transient network failure must not kill a task that is still
            # generating. Retry a bounded number of times before giving up.
            if exc.code != "NetworkError":
                raise
            consecutive_network_errors += 1
            if consecutive_network_errors > MAX_NETWORK_RETRIES:
                raise HappyWanError(
                    "NetworkError",
                    f"Task {task_id} could not be polled after "
                    f"{MAX_NETWORK_RETRIES} consecutive network errors: {exc.message}. "
                    f"The task may still be running; query it later with HappyWan Query Task.",
                ) from exc
            LOGGER.warning(
                "[HappyWan] task %s poll failed (%d/%d): %s",
                task_id,
                consecutive_network_errors,
                MAX_NETWORK_RETRIES,
                exc.message,
            )
            await asyncio.sleep(poll_interval)
            elapsed += poll_interval
            continue
        consecutive_network_errors = 0
        status = task.get("task_status")
        if status == "SUCCEEDED":
            return task
        if status in TERMINAL_STATUSES:
            raise HappyWanError(
                str(task.get("code") or status),
                str(task.get("message") or f"Task {task_id} ended with status {status}"),
            )
        if elapsed >= timeout:
            raise HappyWanError(
                "Timeout",
                f"Task {task_id} did not finish within {int(timeout)}s "
                f"(last status: {status}). The task may still be running; "
                f"query it later with HappyWan Query Task.",
            )
        LOGGER.info(
            "[HappyWan] task %s status=%s elapsed=%ds/%ds",
            task_id,
            status,
            int(elapsed),
            int(timeout),
        )
        try:
            await asyncio.sleep(poll_interval)
        except asyncio.CancelledError:
            await _cancel_quietly(api_key, workspace_id, region, task_id)
            raise
        elapsed += poll_interval


async def _cancel_quietly(api_key: str, workspace_id: str, region: str, task_id: str) -> None:
    try:
        await cancel_task(api_key, workspace_id, region, task_id)
    except Exception as exc:  # noqa: BLE001 - best effort during interrupt
        LOGGER.warning("[HappyWan] could not cancel task %s: %s", task_id, exc)


async def download_video(url: str) -> bytes:
    """Download a generated video into memory."""
    async with httpx.AsyncClient(timeout=httpx.Timeout(connect=10.0, read=300.0, write=60.0, pool=10.0)) as http:
        try:
            response = await http.get(url)
        except httpx.HTTPError as exc:
            raise HappyWanError("DownloadError", f"Could not download {url}: {exc}") from exc
    if response.status_code >= 400:
        raise HappyWanError("DownloadError", f"Download {url} returned HTTP {response.status_code}")
    return response.content


async def chat_completions(
    api_key: str, workspace_id: str, region: str, body: dict, timeout: float
) -> str:
    """Call the OpenAI-compatible chat completions endpoint and return the text."""
    url = f"{base_url(workspace_id, region)}{CHAT_PATH}"
    request_timeout = httpx.Timeout(connect=10.0, read=timeout, write=60.0, pool=10.0)
    async with httpx.AsyncClient(timeout=request_timeout) as http:
        try:
            response = await http.post(url, headers=_headers(api_key), json=body)
        except httpx.HTTPError as exc:
            raise HappyWanError("NetworkError", f"POST {url} failed: {exc}") from exc
    if response.status_code >= 400:
        try:
            payload = response.json()
        except ValueError:
            payload = {"error": {"code": f"HTTP{response.status_code}", "message": response.text}}
        raise HappyWanError.from_response(response.status_code, payload)
    payload = response.json()
    try:
        text = payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise HappyWanError("MissingContent", f"Chat response had no message content: {payload}") from exc
    LOGGER.info("[HappyWan] chat returned %d characters", len(text or ""))
    return text


async def list_models(api_key: str, workspace_id: str, region: str, **params) -> list[dict]:
    """Return every model the API lists for the given filters.

    The API pages at 20 by default, so this walks the pages until it has
    collected ``output.total`` models. Without this, third-party models such as
    DeepSeek, which sit past the first page, would never appear.
    """
    url = f"{base_url(workspace_id, region)}{MODELS_PATH}"
    page_size = 100
    page_no = 1
    models: list[dict] = []
    while True:
        payload = await _request(
            "GET", url, api_key, params={**params, "page_no": page_no, "page_size": page_size}
        )
        output = payload.get("output") or {}
        models.extend(output.get("models") or [])
        total = output.get("total")
        if not total or len(models) >= int(total):
            break
        page_no += 1
    return models
