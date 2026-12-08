import base64
import io
import pytest
import torch
from PIL import Image
from nodes import nodes_llm


def _decode(data_url: str) -> Image.Image:
    assert data_url.startswith("data:image/jpeg;base64,")
    return Image.open(io.BytesIO(base64.b64decode(data_url.split(",", 1)[1])))


def test_encode_image_with_limit_scales_long_edge():
    t = torch.rand(1, 2000, 1000, 3)
    uri = nodes_llm.encode_image_with_limit(t, 1024, 1024, 95)
    assert max(_decode(uri).size) <= 1024


def test_encode_image_with_limit_keeps_small_image():
    t = torch.rand(1, 256, 256, 3)
    uri = nodes_llm.encode_image_with_limit(t, 1024, 1024, 95)
    assert _decode(uri).size == (256, 256)


def test_llm_schema():
    schema = nodes_llm.BailianLLM.define_schema()
    assert schema.node_id == "HappyWan_LLM"
    assert schema.category == "api node/HappyWan"
    names = {i.id for i in schema.inputs}
    assert {"api_key_name", "model", "system_prompt", "prompt", "images"} <= names
    assert {o.id for o in schema.outputs} == {"text"}


def test_llm_refuses_empty_prompt_and_no_images(monkeypatch):
    import asyncio
    from nodes import config

    monkeypatch.setattr(config, "get_credentials", lambda name: {"apiKey": "k", "workspaceId": "ws", "region": "cn-beijing"})
    with pytest.raises(ValueError) as exc:
        asyncio.run(
            nodes_llm.BailianLLM.execute(
                api_key_name="A", model="m", system_prompt="s", prompt="",
                temperature=0.0, top_k=0, top_p=0.3, presence_penalty=0.0,
                frequency_penalty=0.0, max_tokens=100, timeout=60,
                images=None, image_max_side=1024, image_max_kb=1024, image_quality=95,
            )
        )
    assert "prompt" in str(exc.value).lower()


def test_llm_refuses_empty_model(monkeypatch):
    import asyncio
    from nodes import config

    monkeypatch.setattr(config, "get_credentials", lambda name: {"apiKey": "k", "workspaceId": "ws", "region": "cn-beijing"})
    with pytest.raises(ValueError) as exc:
        asyncio.run(
            nodes_llm.BailianLLM.execute(
                api_key_name="A", model="", system_prompt="s", prompt="hi",
                temperature=0.0, top_k=0, top_p=0.3, presence_penalty=0.0,
                frequency_penalty=0.0, max_tokens=100, timeout=60,
                images=None, image_max_side=1024, image_max_kb=1024, image_quality=95,
            )
        )
    assert "model" in str(exc.value).lower()


def test_llm_sends_plain_string_content_without_images(monkeypatch):
    import asyncio
    from nodes import client, config

    captured = {}

    async def fake_chat(api_key, workspace_id, region, body, timeout):
        captured["body"] = body
        return "ok"

    monkeypatch.setattr(client, "chat_completions", fake_chat)
    monkeypatch.setattr(config, "get_credentials", lambda name: {"apiKey": "k", "workspaceId": "ws", "region": "cn-beijing"})
    out = asyncio.run(
        nodes_llm.BailianLLM.execute(
            api_key_name="A", model="m", system_prompt="s", prompt="hi",
            temperature=0.0, top_k=0, top_p=0.3, presence_penalty=0.0,
            frequency_penalty=0.0, max_tokens=100, timeout=60,
            images=None, image_max_side=1024, image_max_kb=1024, image_quality=95,
        )
    )
    assert captured["body"]["messages"][1]["content"] == "hi"
    assert out.args[0] == "ok"


def test_llm_sends_image_content_with_images(monkeypatch):
    import asyncio
    from nodes import client, config

    captured = {}

    async def fake_chat(api_key, workspace_id, region, body, timeout):
        captured["body"] = body
        return "ok"

    monkeypatch.setattr(client, "chat_completions", fake_chat)
    monkeypatch.setattr(config, "get_credentials", lambda name: {"apiKey": "k", "workspaceId": "ws", "region": "cn-beijing"})
    asyncio.run(
        nodes_llm.BailianLLM.execute(
            api_key_name="A", model="m", system_prompt="s", prompt="",
            temperature=0.0, top_k=0, top_p=0.3, presence_penalty=0.0,
            frequency_penalty=0.0, max_tokens=100, timeout=60,
            images={"image_1": torch.rand(1, 64, 64, 3)},
            image_max_side=1024, image_max_kb=1024, image_quality=95,
        )
    )
    content = captured["body"]["messages"][1]["content"]
    assert content[0]["type"] == "image_url"
    assert content[0]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert content[1] == {"type": "text", "text": "Describe the image."}
