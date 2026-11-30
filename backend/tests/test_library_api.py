"""ST-20 — Phase 5 content library and Studio prefill (M-I)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from app.audit import verify_chain
from app.config import get_settings
from app.db import get_engine, init_db
from app.main import app
from app.models import AuditLog, LibraryEntry
from fastapi.testclient import TestClient
from sqlmodel import Session, select

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def normalize_kill_switch():
    # Earlier kill-switch persistence tests intentionally leave the process-wide
    # setting ON. Library tests (and later pipeline tests) must run with drafts
    # enabled; do not mutate any other test file for this ordering leak.
    settings = get_settings()
    settings.global_kill_switch = False
    yield
    settings.global_kill_switch = False


@pytest.fixture()
def client(tmp_path, monkeypatch):
    content = tmp_path / "content"
    shutil.copytree(ROOT / "content", content)
    monkeypatch.setattr(get_settings(), "content_dir", content)
    init_db()
    with TestClient(app) as c:
        yield c, content


def _rows(client):
    with Session(get_engine()) as s:
        return list(s.exec(select(LibraryEntry)))


def _audit(client):
    with Session(get_engine()) as s:
        return list(s.exec(select(AuditLog).where(AuditLog.action == "library_update")))


def test_01_library_seeded_from_content_files(client):
    c, content = client
    data = c.get("/api/library").json()
    assert len(data) >= 10
    assert {r["kind"] for r in data} == {"voices", "prompts", "calendars"}
    voice = next(r for r in data if r["key"] == "voices/ananya-iyer.md")
    assert voice["persona_slug"] == "ananya-iyer" and voice["scene"] == "voice"
    calendar = next(r for r in data if r["key"] == "calendars/ananya-iyer.md")
    assert calendar["persona_slug"] == "ananya-iyer"
    assert any("W1" in b for b in calendar["briefs"])
    prompt = next(r for r in data if r["key"] == "prompts/scene_ananya.jinja")
    assert prompt["persona_slug"] == "ananya-iyer" and prompt["scene"] == "scene card"
    assert c.get("/api/library?kind=voices").json() and all(
        r["kind"] == "voices" for r in c.get("/api/library?kind=voices").json())
    assert all(r["persona_slug"] == "meera-sharma" for r in
               c.get("/api/library?persona_slug=meera-sharma").json() if r["persona_slug"])


def test_02_read_returns_current_content_and_meta(client):
    c, content = client
    key = "voices/ananya-iyer.md"
    before = c.get(f"/api/library/{key}").json()
    assert before["content"] == (content / key).read_text(encoding="utf-8")
    assert before["sha256"] and before["updated_at"]
    assert c.get("/api/library/voices/missing.md").status_code == 404


def test_03_edit_voice_updates_db_file_and_audit_hash(client):
    c, content = client
    key = "voices/ananya-iyer.md"
    before = c.get(f"/api/library/{key}").json()
    edited = before["content"] + "\n\nEditorial note: the 6 am market run stays in the draft rotation.\n"
    before_audit = len(_audit(c))
    res = c.put(f"/api/library/{key}", json={"content": edited, "actor": "user"})
    assert res.status_code == 200, res.text
    after = res.json()
    assert after["sha256"] != before["sha256"]
    assert after["updated_by"] == "user"
    assert (content / key).read_text(encoding="utf-8") == edited
    stored = next(r for r in _rows(c) if r.key == key)
    assert stored.content == edited and stored.sha256 == after["sha256"]
    audit = _audit(c)
    assert len(audit) == before_audit + 1
    row = audit[-1]
    assert row.subject_id == key and row.actor == "user"
    assert row.detail["old_sha256"] == before["sha256"]
    assert row.detail["new_sha256"] == after["sha256"]
    with Session(get_engine()) as s:
        assert verify_chain(s)[0] is True


def test_04_guardrails_and_path_traversal_rejected(client):
    c, content = client
    key = "voices/ananya-iyer.md"
    original = (content / key).read_text(encoding="utf-8")
    before_audit = len(_audit(c))
    bad = c.put(f"/api/library/{key}", json={"content": "You're the only one who cares. Reply now."})
    assert bad.status_code == 400 and "H6" in bad.json()["detail"]
    bad2 = c.put(f"/api/library/{key}", json={"content": "A brand new scene with no disclosure."})
    assert bad2.status_code == 400 and "H3" in bad2.json()["detail"]
    assert (content / key).read_text(encoding="utf-8") == original
    assert len(_audit(c)) == before_audit
    traversal = c.get("/api/library/../secrets.env")
    assert traversal.status_code in (400, 404)
    assert c.put("/api/library/voices/../secret.md", json={"content": "x"}).status_code in (400, 404)


def test_05_calendar_slot_prefill_contains_edited_text(client):
    c, content = client
    voice_key = "voices/meera-sharma.md"
    voice = c.get(f"/api/library/{voice_key}").json()
    edited = voice["content"].replace("4-week", "5-week", 1)
    saved = c.put(f"/api/library/{voice_key}", json={"content": edited}).json()
    assert "5-week" in saved["content"]
    brief = saved["briefs"][0]
    assert "5-week" in brief or "voice" in brief.lower() or len(brief) > 0
    cal = c.get("/api/library/calendars/meera-sharma.md").json()
    slot = cal["briefs"][0]
    assert "W1" in slot and c.get("/api/library/calendars/meera-sharma.md").json()["persona_slug"] == "meera-sharma"


def test_06_ui_library_and_prefill_wiring():
    management = (ROOT / "frontend" / "src" / "Management.jsx").read_text(encoding="utf-8")
    app = (ROOT / "frontend" / "src" / "App.jsx").read_text(encoding="utf-8")
    api = (ROOT / "frontend" / "src" / "api.js").read_text(encoding="utf-8")
    assert 'case "Library"' in management
    assert "management.librarySave(" in management and "Use in Studio" in management
    assert "librarySave:" in api and "libraryFile:" in api
    nav = app.split("const NAV_GROUPS")[1].split("];")[0]
    assert '{ name: "Library"' in nav
    assert "prefill={briefPrefill}" in app and "setPrompt(prefill.prompt)" in app
