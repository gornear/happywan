import pytest
from nodes import client


def test_base_url_uses_workspace_and_region():
    assert client.base_url("ws", "cn-beijing") == "https://ws.cn-beijing.maas.aliyuncs.com"


def test_base_url_other_region():
    assert client.base_url("ws", "us-east-1") == "https://ws.us-east-1.maas.aliyuncs.com"


def test_error_from_response_reads_output_code_and_message():
    payload = {"output": {"code": "InvalidParameter", "message": "bad media"}}
    err = client.HappyWanError.from_response(400, payload)
    assert err.code == "InvalidParameter"
    assert "bad media" in err.message


def test_error_from_response_falls_back_to_http_status():
    err = client.HappyWanError.from_response(500, {"message": "boom"})
    assert err.code == "HTTP500"


def test_terminal_statuses():
    assert client.TERMINAL_STATUSES == {"SUCCEEDED", "FAILED", "CANCELED", "UNKNOWN"}


def test_wait_for_task_retries_network_errors(monkeypatch):
    import asyncio
    import comfy.model_management

    monkeypatch.setattr(comfy.model_management, "throw_exception_if_processing_interrupted", lambda: None)

    calls = {"n": 0}

    async def fake_get_task(api_key, workspace_id, region, task_id):
        calls["n"] += 1
        if calls["n"] == 1:
            raise client.HappyWanError("NetworkError", "connect timeout")
        return {"task_status": "SUCCEEDED", "video_url": "https://x/y.mp4"}

    monkeypatch.setattr(client, "get_task", fake_get_task)
    task = asyncio.run(
        client.wait_for_task("k", "ws", "cn-beijing", "t1", timeout=60, poll_interval=0.01)
    )
    assert task["task_status"] == "SUCCEEDED"
    assert calls["n"] == 2


def test_wait_for_task_gives_up_after_repeated_network_errors(monkeypatch):
    import asyncio
    import comfy.model_management

    monkeypatch.setattr(comfy.model_management, "throw_exception_if_processing_interrupted", lambda: None)

    async def fake_get_task(api_key, workspace_id, region, task_id):
        raise client.HappyWanError("NetworkError", "connect timeout")

    monkeypatch.setattr(client, "get_task", fake_get_task)
    with pytest.raises(client.HappyWanError) as exc:
        asyncio.run(
            client.wait_for_task("k", "ws", "cn-beijing", "t1", timeout=60, poll_interval=0.01)
        )
    assert exc.value.code == "NetworkError"


def test_wait_for_task_does_not_retry_business_errors(monkeypatch):
    import asyncio
    import comfy.model_management

    monkeypatch.setattr(comfy.model_management, "throw_exception_if_processing_interrupted", lambda: None)

    calls = {"n": 0}

    async def fake_get_task(api_key, workspace_id, region, task_id):
        calls["n"] += 1
        return {"task_status": "FAILED", "code": "InvalidParameter", "message": "bad"}

    monkeypatch.setattr(client, "get_task", fake_get_task)
    with pytest.raises(client.HappyWanError) as exc:
        asyncio.run(
            client.wait_for_task("k", "ws", "cn-beijing", "t1", timeout=60, poll_interval=0.01)
        )
    assert exc.value.code == "InvalidParameter"
    assert calls["n"] == 1


def test_create_task_sends_async_header(monkeypatch):
    import asyncio
    import httpx

    captured = {}

    class FakeResponse:
        status_code = 200
        content = b'{"output": {"task_id": "t1"}}'
        def json(self):
            return {"output": {"task_id": "t1"}}

    class FakeClient:
        async def __aenter__(self):
            return self
        async def __aexit__(self, *a):
            return False
        async def request(self, method, url, headers=None, **kw):
            captured["headers"] = headers
            return FakeResponse()

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: FakeClient())
    task_id = asyncio.run(client.create_task("k", "ws", "cn-beijing", {"model": "happywan-prime"}))
    assert task_id == "t1"
    assert captured["headers"]["X-DashScope-Async"] == "enable"
