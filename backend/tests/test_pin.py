"""Optional local PIN gate (R7): off by default, fail-closed when configured."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(monkeypatch, db_init):
    from app import main as app_main

    monkeypatch.setattr(app_main.scheduler, "start", lambda: None)
    monkeypatch.setattr(app_main.scheduler, "shutdown", lambda: None)
    monkeypatch.setattr(app_main.worker, "start", lambda: None)
    monkeypatch.setattr(app_main.worker, "shutdown", lambda wait=False: None)
    monkeypatch.delenv("STUDIO_PIN", raising=False)
    from app.config import get_settings
    get_settings.cache_clear()
    with TestClient(app_main.app) as c:
        yield c, monkeypatch
    get_settings.cache_clear()


def test_pin_disabled_by_default(client):
    c, _ = client
    assert c.get("/api/auth/status").json() == {"required": False}
    assert c.get("/api/personas").status_code == 200


def test_pin_gate_protects_all_api_routes_but_status(client):
    c, monkeypatch = client
    from app.config import get_settings
    monkeypatch.setenv("STUDIO_PIN", "4281")
    get_settings.cache_clear()
    assert c.get("/api/auth/status").json() == {"required": True}
    for path in ("/api/personas", "/api/health", "/api/content", "/api/audit/verify"):
        r = c.get(path)
        assert r.status_code == 401, path
        assert r.json()["detail"] == "studio PIN required or invalid"
    assert c.get("/api/personas", headers={"X-Studio-PIN": "wrong"}).status_code == 401
    ok = c.get("/api/personas", headers={"X-Studio-PIN": "4281"})
    assert ok.status_code == 200
    assert isinstance(ok.json(), list)
    assert c.options("/api/personas", headers={"Origin": "http://127.0.0.1:5173",
                                               "Access-Control-Request-Method": "GET"}).status_code in (200, 204)
