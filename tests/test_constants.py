from nodes import constants


def test_models_cover_both_happywan_ids():
    assert set(constants.MODELS) == {"happywan", "happywan-prime"}
    for spec in constants.MODELS.values():
        assert spec.model_id in {"happywan", "happywan-prime"}


def test_default_region_is_beijing_and_in_regions():
    assert constants.DEFAULT_REGION == "cn-beijing"
    assert constants.DEFAULT_REGION in constants.REGIONS


def test_regions_map_to_host_suffixes():
    assert constants.REGIONS["cn-beijing"] == "cn-beijing"
    assert constants.REGIONS["cn-hongkong"] == "cn-hongkong"


def test_media_limits_match_the_api():
    assert constants.IMAGE_MAX_BYTES == 30 * 1024 * 1024
    assert constants.IMAGE_MIN_EDGE == 240
    assert constants.IMAGE_MAX_EDGE == 8000
    assert constants.IMAGE_MAX_RATIO == 8.0
    assert constants.AUDIO_MAX_BYTES == 15 * 1024 * 1024
    assert constants.DURATION_MIN == 2
    assert constants.DURATION_MAX == 45
    assert constants.MAX_IMAGES == 50
    assert constants.MAX_VIDEOS == 10
    assert constants.MAX_AUDIOS == 10


def test_enums_match_the_api():
    assert constants.RESOLUTIONS == ["480P", "720P", "1080P"]
    assert constants.RATIOS == ["adaptive", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"]
    assert constants.REFERENCE_TASK_TYPES == ("reference", "edit", "extend")
    assert constants.OUTPUT_FORMATS == ["mp4", "mov"]
