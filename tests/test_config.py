import json
import pytest
from nodes import config


def _write(tmp_path, monkeypatch, entries):
    p = tmp_path / "api_keys.json"
    p.write_text(json.dumps(entries), encoding="utf-8")
    monkeypatch.setattr(config, "API_KEYS_PATH", p)
    return p


def test_load_api_keys_missing_file(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "API_KEYS_PATH", tmp_path / "nope.json")
    with pytest.raises(config.ConfigError) as exc:
        config.load_api_keys()
    assert "api_keys.json" in str(exc.value)


def test_load_api_keys_malformed(tmp_path, monkeypatch):
    p = tmp_path / "api_keys.json"
    p.write_text("{not json", encoding="utf-8")
    monkeypatch.setattr(config, "API_KEYS_PATH", p)
    with pytest.raises(config.ConfigError):
        config.load_api_keys()


def test_list_api_key_names(tmp_path, monkeypatch):
    _write(tmp_path, monkeypatch, [{"customName": "A", "apiKey": "k1"}])
    assert config.list_api_key_names() == ["A"]


def test_list_api_key_names_missing_file_returns_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "API_KEYS_PATH", tmp_path / "nope.json")
    assert config.list_api_key_names() == []


def test_get_credentials_defaults_region_to_beijing(tmp_path, monkeypatch):
    _write(tmp_path, monkeypatch, [{"customName": "A", "apiKey": "k1", "workspaceId": "ws"}])
    creds = config.get_credentials("A")
    assert creds == {"apiKey": "k1", "workspaceId": "ws", "region": "cn-beijing"}


def test_get_credentials_keeps_explicit_region(tmp_path, monkeypatch):
    _write(tmp_path, monkeypatch, [{"customName": "A", "apiKey": "k1", "workspaceId": "ws", "region": "us-east-1"}])
    assert config.get_credentials("A")["region"] == "us-east-1"


def test_get_credentials_unknown_name(tmp_path, monkeypatch):
    _write(tmp_path, monkeypatch, [{"customName": "A", "apiKey": "k1", "workspaceId": "ws"}])
    with pytest.raises(config.ConfigError) as exc:
        config.get_credentials("B")
    assert "B" in str(exc.value)


def test_get_credentials_missing_workspace_id(tmp_path, monkeypatch):
    _write(tmp_path, monkeypatch, [{"customName": "A", "apiKey": "k1"}])
    with pytest.raises(config.ConfigError) as exc:
        config.get_credentials("A")
    assert "workspaceId" in str(exc.value)
