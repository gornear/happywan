from nodes import nodes_video


def test_all_five_nodes_define_schema():
    for cls in (
        nodes_video.HappyWanTextToVideo,
        nodes_video.HappyWanImageToVideo,
        nodes_video.HappyWanReferenceToVideo,
        nodes_video.HappyWanVideoEdit,
        nodes_video.HappyWanVideoExtend,
    ):
        schema = cls.define_schema()
        assert schema.node_id.startswith("HappyWan_")
        assert schema.category == "api node/HappyWan"


def test_all_five_nodes_have_a_model_combo_defaulting_to_happywan():
    for cls in (
        nodes_video.HappyWanTextToVideo,
        nodes_video.HappyWanImageToVideo,
        nodes_video.HappyWanReferenceToVideo,
        nodes_video.HappyWanVideoEdit,
        nodes_video.HappyWanVideoExtend,
    ):
        schema = cls.define_schema()
        model = next(i for i in schema.inputs if i.id == "model")
        assert set(model.options) == {"happywan", "happywan-prime"}
        assert model.default == "happywan"


def test_all_five_nodes_default_resolution_to_480p():
    for cls in (
        nodes_video.HappyWanTextToVideo,
        nodes_video.HappyWanImageToVideo,
        nodes_video.HappyWanReferenceToVideo,
        nodes_video.HappyWanVideoEdit,
        nodes_video.HappyWanVideoExtend,
    ):
        schema = cls.define_schema()
        resolution = next(i for i in schema.inputs if i.id == "resolution")
        assert resolution.default == "480P"


def test_text_to_video_execute_uses_the_selected_model(monkeypatch):
    import asyncio
    from nodes import client, config

    captured = {}

    async def fake_create(api_key, workspace_id, region, body):
        captured["model"] = body["model"]
        return "task-1"

    monkeypatch.setattr(client, "create_task", fake_create)
    monkeypatch.setattr(config, "get_credentials", lambda name: {"apiKey": "k", "workspaceId": "ws", "region": "cn-beijing"})
    asyncio.run(
        nodes_video.HappyWanTextToVideo.execute(
            api_key_name="A", model="happywan", prompt="p", resolution="1080P",
            ratio="adaptive", duration=5, audio=True, return_last_frame=False,
            output_format="mp4", watermark=False, non_blocking=True,
            timeout=1800, poll_interval=10.0,
        )
    )
    assert captured["model"] == "happywan"


def test_text_to_video_has_no_media_inputs():
    schema = nodes_video.HappyWanTextToVideo.define_schema()
    names = {i.id for i in schema.inputs}
    assert "first_frame" not in names
    assert "reference_image_0" not in names


def test_image_to_video_has_first_and_last_frame():
    schema = nodes_video.HappyWanImageToVideo.define_schema()
    names = {i.id for i in schema.inputs}
    assert "first_frame" in names
    assert "last_frame" in names


def test_reference_to_video_has_autogrow_slots():
    schema = nodes_video.HappyWanReferenceToVideo.define_schema()
    names = {i.id for i in schema.inputs}
    assert "reference_images" in names
    assert "reference_videos" in names
    assert "reference_audios" in names


def test_edit_and_extend_require_reference_video():
    for cls in (nodes_video.HappyWanVideoEdit, nodes_video.HappyWanVideoExtend):
        schema = cls.define_schema()
        names = {i.id for i in schema.inputs}
        assert "reference_video" in names


def test_text_to_video_execute_returns_task_id_when_non_blocking(monkeypatch):
    import asyncio
    from nodes import client, config

    async def fake_create(api_key, workspace_id, region, body):
        assert body["model"] == "happywan-prime"
        return "task-1"

    monkeypatch.setattr(client, "create_task", fake_create)
    monkeypatch.setattr(config, "get_credentials", lambda name: {"apiKey": "k", "workspaceId": "ws", "region": "cn-beijing"})
    out = asyncio.run(
        nodes_video.HappyWanTextToVideo.execute(
            api_key_name="A", model="happywan-prime", prompt="p", resolution="1080P", ratio="adaptive",
            duration=5, audio=True, return_last_frame=False, output_format="mp4",
            watermark=False, non_blocking=True, timeout=1800, poll_interval=10.0,
        )
    )
    assert out.args[2] == "task-1"
