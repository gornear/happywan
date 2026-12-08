import asyncio
from nodes import routes


def test_models_payload_filters_to_text_and_vision(monkeypatch):
    captured = {}

    async def fake_list(api_key, workspace_id, region, **params):
        captured["params"] = params
        return [{"model": "qwen3.8-max", "provider": "qwen"}]

    monkeypatch.setattr(routes.client, "list_models", fake_list)
    monkeypatch.setattr(routes.config, "get_credentials", lambda name: {"apiKey": "k", "workspaceId": "ws", "region": "cn-beijing"})
    payload = asyncio.run(routes._models_payload("A"))
    assert payload == {"items": [{"model": "qwen3.8-max", "provider": "qwen"}]}
    assert captured["params"]["capabilities"] == ["TG", "VU"]
