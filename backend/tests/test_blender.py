"""Blender support: local render → labeled draft → approval queue (no auto-publish)."""

from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image
from sqlmodel import Session, select

from app.audit import verify_chain
from app.config import get_settings
from app.db import get_engine
from app.models import ApprovalQueue, AuditLog, ContentItem
from app.services import blender as svc


def _configure(monkeypatch, tmp_path: Path) -> tuple[Path, Path]:
    s = get_settings()
    scenes = s.assets_dir / "blender"
    renders = scenes / "rendered"
    scenes.mkdir(parents=True, exist_ok=True)
    renders.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(s, "blender_scenes_dir", scenes)
    monkeypatch.setattr(s, "blender_output_dir", renders)
    monkeypatch.setattr(s, "blender_bin", str(tmp_path / "blender.exe"))
    (tmp_path / "blender.exe").write_bytes(b"fake")
    monkeypatch.setattr(svc, "find_blender", lambda: str(tmp_path / "blender.exe"))
    monkeypatch.setattr(svc, "blender_version", lambda *_a, **_kw: "Blender Test 1.0")
    return scenes, renders


def _stub_render(monkeypatch):
    def fake_run(cmd, **kwargs):
        assert "--background" in cmd
        assert "--render-frame" in cmd
        base = cmd[cmd.index("--render-output") + 1][:-4]
        Image.new("RGB", (64, 64), (30, 20, 50)).save(base + "0001.png")
        return SimpleNamespace(returncode=0, stdout="Blender test render", stderr="")
    monkeypatch.setattr(svc, "subprocess", SimpleNamespace(run=fake_run,
                        TimeoutExpired=subprocess.TimeoutExpired))
    return fake_run


def test_safe_stem_rejects_traversal():
    assert svc.safe_stem("studio_card") == "studio_card"
    assert svc.safe_stem("studio_card.blend") == "studio_card"
    for bad in ("../secrets", "a/b", "..", "with space", ""):
        with pytest.raises(ValueError):
            svc.safe_stem(bad)


def test_list_scenes_reports_only_blend_files_with_preview(monkeypatch, tmp_path):
    scenes, _ = _configure(monkeypatch, tmp_path)
    (scenes / "studio_card.blend").write_bytes(b"blend")
    (scenes / "studio_card_preview.png").write_bytes(b"png")
    (scenes / "notes.txt").write_text("ignore me", encoding="utf-8")
    rows = svc.list_scenes()
    assert [r["name"] for r in rows] == ["studio_card"]
    assert rows[0]["preview"] == "/assets/blender/studio_card_preview.png"


def test_status_exposes_approval_guardrails(monkeypatch, tmp_path):
    _configure(monkeypatch, tmp_path)
    state = svc.status()
    assert state["installed"] is True
    assert state["approval_required"] is True
    assert state["unattended_publish"] is False


def test_render_creates_labeled_draft_not_approved(db_init, monkeypatch, tmp_path):
    scenes, renders = _configure(monkeypatch, tmp_path)
    (scenes / "studio_card.blend").write_bytes(b"blend")
    _stub_render(monkeypatch)
    monkeypatch.setattr(svc, "safety_check", lambda _p: {
        "safe": True, "nsfw_prob": 0.01, "threshold": 0.7, "error": None,
    })

    result = svc.render_scene_job("studio_card", "ananya-iyer", "A calm studio card.",
                                  kind="blender_render")

    assert result["status"] == "draft"
    assert result["safety"] == "pass"
    assert result["gate_passed"] is True
    assert result["image"].startswith("assets/blender/rendered/")
    assert "\\" not in result["image"]
    label_file = Path(str(get_settings().blender_output_dir)) / Path(result["image"]).name
    assert label_file.is_file()

    with Session(get_engine()) as s:
        item = s.get(ContentItem, result["content_id"])
        assert item is not None
        assert item.status == "draft"
        assert item.detail["source"] == "blender"
        assert item.detail["approval_required"] is True
        assert "AI-generated" in item.caption
        queues = s.exec(select(ApprovalQueue).where(
            ApprovalQueue.content_item_id == item.id)).all()
        assert len(queues) == 1
        assert queues[0].status == "pending"  # never auto-approved
        actions = {row.action for row in s.exec(select(AuditLog)).all()}
        assert {"blender_render", "label", "queue", "safety"} <= actions
        chain_ok, _, _ = verify_chain(s)
        assert chain_ok is True


@pytest.mark.parametrize("verdict", [
    {"safe": False, "nsfw_prob": 0.9, "threshold": 0.7, "error": None},
    {"safe": False, "nsfw_prob": 0.0, "threshold": 0.7, "error": "model unavailable"},
])
def test_unsafe_or_unavailable_render_fails_closed(db_init, monkeypatch, tmp_path, verdict):
    scenes, _ = _configure(monkeypatch, tmp_path)
    (scenes / "studio_card.blend").write_bytes(b"blend")
    _stub_render(monkeypatch)
    monkeypatch.setattr(svc, "safety_check", lambda _p: verdict)

    with pytest.raises(RuntimeError, match="safety filter"):
        svc.render_scene_job("studio_card", "ananya-iyer")
    with Session(get_engine()) as s:
        assert s.exec(select(ContentItem)).all() == []
        assert s.exec(select(ApprovalQueue)).all() == []
