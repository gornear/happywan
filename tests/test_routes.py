from nodes import routes


def test_register_routes_is_callable():
    assert callable(routes.register_routes)


def test_config_payload_has_no_secrets(monkeypatch):
    monkeypatch.setattr(routes.config, "list_api_key_names", lambda: ["A"])
    payload = routes._config_payload()
    assert payload == {"names": ["A"]}
    assert "apiKey" not in str(payload)
