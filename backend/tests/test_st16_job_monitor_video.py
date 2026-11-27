from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.api import core
from app.config import get_settings
from app.services import video_fallback


@pytest.fixture
def client(monkeypatch, db_init):
    from app import main as app_main

    monkeypatch.setattr(app_main.scheduler, "start", lambda: None)
    monkeypatch.setattr(app_main.scheduler, "shutdown", lambda: None)
    monkeypatch.setattr(app_main.worker, "start", lambda: None)
    monkeypatch.setattr(app_main.worker, "shutdown", lambda wait=False: None)
    app_main.seed_personas()
    with TestClient(app_main.app) as c:
        yield c


def test_video_kind_is_rejected_verbatim_when_disabled(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "feature_video", False)
    r = client.post("/api/generate", json={
        "persona_slug": "ananya-iyer", "kind": "video", "prompt": "rain",
    })
    assert r.status_code == 400
    assert "video module is disabled" in r.json()["detail"]


def test_video_job_is_queued_and_produces_labeled_asset(client, tmp_path, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "feature_video", True)
    monkeypatch.setattr(settings, "assets_dir", tmp_path / "assets")

    captured = {}

    def fake_submit(fn, **kwargs):
        captured["fn"] = fn
        captured["kwargs"] = kwargs
        return "job-video-1"

    monkeypatch.setattr(client.app.state.worker, "submit", fake_submit)
    r = client.post("/api/generate", json={
        "persona_slug": "ananya-iyer", "kind": "video", "prompt": "rain",
    })
    assert r.status_code == 200
    assert r.json() == {"job_id": "job-video-1", "status": "queued"}
    assert captured["kwargs"]["kind"] == "video"

    # Source still exists where the job expects it.
    src = tmp_path / "src.png"
    src.write_bytes(b"png")

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, model, item_id):
            return SimpleNamespace(payload_path=Path("src.png"), caption="AI caption")

    monkeypatch.setattr(core, "Session", lambda *a, **kw: FakeSession())
    monkeypatch.setattr(client.app.state.content_svc, "generate",
                        lambda *a, **kw: ["content-1"])

    def fake_ken_burns(paths, out, *, caption="", label=""):
        out = Path(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"mp4")
        assert label == "AI-GENERATED"
        assert caption == "AI caption"
        return out

    monkeypatch.setattr(video_fallback, "ken_burns", fake_ken_burns)
    result = captured["fn"](**captured["kwargs"])

    assert result["label"] == "AI-GENERATED"
    assert result["source_ids"] == ["content-1"]
    assert Path(result["video_path"]).is_file()


def test_job_status_and_list_surface_error_verbatim(client, monkeypatch):
    reason = "RuntimeError: egress-blocked: non-loopback endpoint refused (no fallback)"
    monkeypatch.setattr(client.app.state.worker, "get", lambda job_id: {
        "id": job_id, "kind": "image", "status": "error", "error": reason,
        "created_at": "2026-11-27T00:00:00Z", "finished_at": "2026-11-27T00:00:04Z",
    })
    monkeypatch.setattr(client.app.state.worker, "list_jobs", lambda limit=50: [{
        "id": "job-1", "kind": "image", "status": "error", "error": reason,
        "created_at": "2026-11-27T00:00:00Z", "finished_at": "2026-11-27T00:00:04Z",
    }])

    detail = client.get("/api/jobs/job-1")
    assert detail.status_code == 200
    assert detail.json()["error"] == reason

    listing = client.get("/api/jobs?limit=5")
    assert listing.status_code == 200
    assert listing.json()[0]["error"] == reason


def test_ken_burns_fails_loudly_when_feature_video_is_off(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "feature_video", False)
    with pytest.raises(RuntimeError, match="video module is disabled"):
        video_fallback.ken_burns([tmp_path / "still.png"], tmp_path / "out.mp4")
