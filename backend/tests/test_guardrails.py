"""Owner-authorized internal guardrail override (single toggle).

Scope after Phase 0: the toggle covers *content policy* only (content gate,
approval queue). Safety filter, AI disclosure and the kill switches are always
on — see docs/GUARDRAILS.md section 4a.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from PIL import Image
from sqlmodel import Session, select


@pytest.fixture()
def guardrail_toggle(db_init):
    """Turn the override on for one test and always restore the safe default."""
    from app.services import guardrails

    guardrails.set_enabled(False)
    try:
        yield guardrails
    finally:
        guardrails.set_enabled(True)


def test_guardrails_default_on_and_toggle_persists(db_init):
    """The override is off by default and survives a settings reload."""
    from app.config import reload_settings
    from app.db import read_guardrails
    from app.services import guardrails

    assert guardrails.state()["enabled"] is True
    assert read_guardrails() is True

    guardrails.set_enabled(False)
    assert guardrails.state()["enabled"] is False
    assert read_guardrails() is False

    reload_settings()
    assert guardrails.state()["enabled"] is False
    guardrails.set_enabled(True)  # restore default for subsequent tests


def test_state_exposes_exact_scope_and_never_allows_unattended_publish(guardrail_toggle):
    """The single toggle has a declared, bounded scope."""
    state = guardrail_toggle.state()
    assert set(state["bypassed"]) == {"content_gate", "approval_queue"}
    assert set(state["always_on"]) == {"safety_filter", "ai_label", "kill_switch"}
    assert state["unattended_publish"] is False
    assert state["explicit_publish_required"] is True
    assert "official_graph_api_only" in state["non_overridable"]


def test_guardrails_off_keeps_kill_switch_and_persona_status_active(guardrail_toggle):
    """The emergency brake is not overridable: kill switches keep blocking."""
    from app.config import get_settings

    s = get_settings()
    s.global_kill_switch = True
    assert guardrail_toggle.halted(s) is True
    assert guardrail_toggle.persona_killed(SimpleNamespace(status="killed"), s) is True
    s.global_kill_switch = False


def test_guardrails_off_never_bypasses_safety_filter_or_label(guardrail_toggle):
    """require_safety / require_label stay True whatever the toggle says."""
    assert guardrail_toggle.require_safety() is True
    assert guardrail_toggle.require_label() is True
    assert guardrail_toggle.require_content_gate() is False
    assert guardrail_toggle.require_approval() is False


def _render_env(monkeypatch, tmp_path):
    """Common Blender-render scaffolding: fake binary, fake frame."""
    from app.config import get_settings
    from app.services import blender as svc

    s = get_settings()
    s.assets_dir = tmp_path / "assets"
    s.blender_scenes_dir = s.assets_dir / "blender"
    s.blender_output_dir = s.blender_scenes_dir / "rendered"
    s.blender_scenes_dir.mkdir(parents=True, exist_ok=True)
    s.blender_output_dir.mkdir(parents=True, exist_ok=True)
    (s.blender_scenes_dir / "studio_card.blend").write_bytes(b"scene")
    s.global_kill_switch = False
    raw = s.blender_output_dir / "raw.png"
    Image.new("RGB", (8, 8), (255, 0, 0)).save(raw)

    monkeypatch.setattr(svc, "find_blender", lambda: "blender.exe")
    monkeypatch.setattr(svc, "blender_version", lambda _binary: "test")
    monkeypatch.setattr(svc.subprocess, "run",
                        lambda *a, **k: SimpleNamespace(returncode=0, stdout="", stderr=""))
    monkeypatch.setattr(svc, "_rendered_png", lambda _base: raw)
    return s, svc, raw


def test_guardrails_off_still_rejects_unsafe_render(guardrail_toggle, monkeypatch, tmp_path):
    """An unsafe render is rejected even with the override on — no silent bypass."""
    _s, svc, _raw = _render_env(monkeypatch, tmp_path)
    monkeypatch.setattr(svc, "safety_check", lambda _path: {
        "safe": False, "nsfw_prob": 0.99, "threshold": 0.7, "error": None,
    })

    with pytest.raises(RuntimeError, match="safety filter"):
        svc.render_scene_job("studio_card", "ananya-iyer", "bypassed", kind="blender_render")

    from app.db import get_engine
    from app.models import ContentItem

    with Session(get_engine()) as session:
        assert session.exec(select(ContentItem)).all() == []


def test_guardrails_off_still_blocks_on_kill_switch(guardrail_toggle, monkeypatch, tmp_path):
    """The kill switch halts renders even when the override is off."""
    s, svc, _raw = _render_env(monkeypatch, tmp_path)
    s.global_kill_switch = True
    monkeypatch.setattr(svc, "safety_check", lambda _path: {
        "safe": True, "nsfw_prob": 0.0, "threshold": 0.7, "error": None,
    })

    with pytest.raises(RuntimeError, match="kill switch"):
        svc.render_scene_job("studio_card", "ananya-iyer", "bypassed", kind="blender_render")


def test_guardrails_off_keeps_label_and_drops_only_the_queue(
        guardrail_toggle, monkeypatch, tmp_path):
    """Gate and queue are overridable; the AI label is still burned in."""
    s, svc, _raw = _render_env(monkeypatch, tmp_path)
    monkeypatch.setattr(svc, "safety_check", lambda _path: {
        "safe": True, "nsfw_prob": 0.0, "threshold": 0.7, "error": None,
    })

    class FailingGate:
        def __init__(self, *_args, **_kwargs):
            pass

        def score(self, *_args, **_kwargs):
            return SimpleNamespace(passed=False, violations=["test violation"])

    monkeypatch.setattr(svc, "ContentGate", FailingGate)

    result = svc.render_scene_job("studio_card", "ananya-iyer", "a caption", kind="blender_render")

    assert result["status"] == "draft"
    assert result["safety"] == "pass"
    assert result["gate_passed"] is None    # gate overridden, not evaluated
    assert result["gate_bypassed"] is True
    assert result["disclosure"] is True     # label not overridable
    assert any("labeled" in p.name for p in s.blender_output_dir.iterdir())

    from app.db import get_engine
    from app.models import ApprovalQueue, ContentItem

    with Session(get_engine()) as session:
        item = session.exec(select(ContentItem).where(ContentItem.id == result["content_id"])).first()
        assert item is not None
        assert item.disclosure is True
        assert item.disclosure_label_path != ""
        assert item.c2pa_path != ""
        assert session.exec(select(ApprovalQueue).where(
            ApprovalQueue.content_item_id == result["content_id"]
        )).first() is None


def test_guardrails_off_drops_the_queue_but_never_auto_publishes(
        guardrail_toggle, db_init, persona):
    """Removing the queue never auto-publishes: publish still needs an explicit call."""
    from app.db import get_engine
    from app.models import ContentItem, Persona
    from app.services.approval import assert_publishable

    with Session(get_engine()) as session:
        p = session.get(Persona, persona.id)
        p.disclosure_line = "AI-generated content"
        item = ContentItem(
            persona_id=p.id, kind="image", status="draft", caption="A drafted caption",
            payload_path="assets/test.png", disclosure=True,
        )
        session.add(item)
        session.commit()
        session.refresh(item)

        checked, queue = assert_publishable(session, item.id)
        assert checked.id == item.id
        assert queue is None  # no approval queue exists when guardrails are off
        assert checked.status == "draft"  # nothing was published by asking


@pytest.fixture()
def api_client(monkeypatch, db_init):
    """A test client with background loops disabled."""
    from app import main as app_main
    from fastapi.testclient import TestClient

    monkeypatch.setattr(app_main.scheduler, "start", lambda: None)
    monkeypatch.setattr(app_main.scheduler, "shutdown", lambda: None)
    monkeypatch.setattr(app_main.worker, "start", lambda: None)
    monkeypatch.setattr(app_main.worker, "shutdown", lambda wait=False: None)
    app_main.seed_personas()
    with TestClient(app_main.app) as c:
        yield c


def test_guardrails_api_round_trip_health_and_audit(api_client):
    """One endpoint flips the switch, is visible in health, and is audited."""
    health = api_client.get("/api/health").json()
    assert health["guardrails"]["enabled"] is True
    assert health["guardrails"]["unattended_publish"] is False

    r = api_client.post("/api/guardrails", json={"enabled": False})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["enabled"] is False
    assert set(body["bypassed"]) == {"content_gate", "approval_queue"}
    assert set(body["always_on"]) == {"safety_filter", "ai_label", "kill_switch"}
    assert api_client.get("/api/guardrails").json()["enabled"] is False
    assert api_client.get("/api/health").json()["guardrails"]["enabled"] is False

    audit = api_client.get("/api/audit?action=guardrails_override&limit=5").json()
    assert any(row["detail"].get("to") is False for row in audit)

    # Restore the safe default before the fixture tears down.
    assert api_client.post("/api/guardrails", json={"enabled": True}).json()["enabled"] is True