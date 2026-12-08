import asyncio
import pytest
from nodes import client


def test_chat_path_and_models_path():
    assert client.CHAT_PATH == "/compatible-mode/v1/chat/completions"
    assert client.MODELS_PATH == "/api/v1/models"


def test_chat_completions_returns_message_content(monkeypatch):
    import httpx

    class FakeResponse:
        status_code = 200
        content = b'{"choices": [{"message": {"content": "hello"}}]}'
        def json(self):
            return {"choices": [{"message": {"content": "hello"}}]}

    class FakeClient:
        async def __aenter__(self):
            return self
        async def __aexit__(self, *a):
            return False
        async def post(self, url, headers=None, json=None):
            return FakeResponse()

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: FakeClient())
    text = asyncio.run(client.chat_completions("k", "ws", "cn-beijing", {"model": "m"}, 60))
    assert text == "hello"


def test_chat_completions_raises_on_error_status(monkeypatch):
    import httpx

    class FakeResponse:
        status_code = 401
        content = b'{"error": {"code": "invalid_api_key", "message": "bad key"}}'
        def json(self):
            return {"error": {"code": "invalid_api_key", "message": "bad key"}}

    class FakeClient:
        async def __aenter__(self):
            return self
        async def __aexit__(self, *a):
            return False
        async def post(self, url, headers=None, json=None):
            return FakeResponse()

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: FakeClient())
    with pytest.raises(client.HappyWanError) as exc:
        asyncio.run(client.chat_completions("k", "ws", "cn-beijing", {"model": "m"}, 60))
    assert "bad key" in str(exc.value)


def test_list_models_returns_output_models(monkeypatch):
    import httpx

    class FakeResponse:
        status_code = 200
        content = b'{"output": {"models": [{"model": "qwen3.8-max"}]}}'
        def json(self):
            return {"output": {"models": [{"model": "qwen3.8-max"}]}}

    class FakeClient:
        async def __aenter__(self):
            return self
        async def __aexit__(self, *a):
            return False
        async def request(self, method, url, headers=None, params=None):
            return FakeResponse()

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: FakeClient())
    models = asyncio.run(client.list_models("k", "ws", "cn-beijing", capabilities=["TG", "VU"]))
    assert models == [{"model": "qwen3.8-max"}]


def test_list_models_pages_through_all_results(monkeypatch):
    import httpx

    pages = [
        {"output": {"total": 3, "models": [{"model": "a"}, {"model": "b"}]}},
        {"output": {"total": 3, "models": [{"model": "c"}]}},
    ]
    calls = {"n": 0}

    class FakeResponse:
        status_code = 200
        content = b"{}"
        def __init__(self, payload):
            self._payload = payload
        def json(self):
            return self._payload

    class FakeClient:
        async def __aenter__(self):
            return self
        async def __aexit__(self, *a):
            return False
        async def request(self, method, url, headers=None, params=None):
            payload = pages[calls["n"]]
            calls["n"] += 1
            return FakeResponse(payload)

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: FakeClient())
    models = asyncio.run(client.list_models("k", "ws", "cn-beijing", capabilities=["TG", "VU"]))
    assert [m["model"] for m in models] == ["a", "b", "c"]
    assert calls["n"] == 2
