from __future__ import annotations

import copy
import hashlib
from pathlib import Path

from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine, select

from app.api import core
from app.audit import append_audit, verify_chain
from app.config import get_settings
from app.main import app
from app.models import AuditLog


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _scratch(monkeypatch, tmp_path: Path):
    """Point the System endpoints at an isolated DB/content/backups tree."""
    db_path = tmp_path / "scratch.db"
    content_dir = tmp_path / "content"
    content_dir.mkdir(parents=True, exist_ok=True)
    backups_dir = tmp_path / "backups"
    logs_dir = tmp_path / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)

    engine = create_engine(f"sqlite:///{db_path}")
    SQLModel.metadata.create_all(engine)

    settings = copy.copy(get_settings())
    settings.db_path = db_path
    settings.content_dir = content_dir
    settings.llm_api_key = "super-secret-test-key"
    settings.llm_base_url = "http://127.0.0.1:18435/v1?token=super-secret-query"
    monkeypatch.setattr(core, "get_settings", lambda: settings)
    monkeypatch.setattr(core, "get_engine", lambda: engine)
    monkeypatch.setattr(core, "BACKUPS_DIR", backups_dir)
    monkeypatch.setattr(core, "LOGS_DIR", logs_dir)
    monkeypatch.setattr(core, "_probe", lambda origin, path="/": "200")
    return engine, settings, db_path, content_dir


def test_settings_health_and_logs_redact_secrets(db_init, monkeypatch, tmp_path):
    engine, _, _, _ = _scratch(monkeypatch, tmp_path)
    (core.LOGS_DIR / "backend.log").write_text(
        "token=abc123 secret-value\ncurl -H 'Authorization: Bearer xyz.token' ok\n"
        "postgres://alice:hunter2@127.0.0.1/db\n",
        encoding="utf-8",
    )
    with TestClient(app) as client:
        health = client.get("/api/system/health")
        assert health.status_code == 200
        body = health.json()
        assert body["healthy"] is True
        assert {"llm", "comfy", "backend"} <= set(body["services"])
        assert "db" in body and "disk" in body and "gpu" in body and "ffmpeg" in body
        assert "scheduler" in body and "global_kill_switch" in body
        assert "super-secret-query" not in health.text

        settings = client.get("/api/system/settings")
        assert settings.status_code == 200
        payload = settings.text
        assert "super-secret-test-key" not in payload
        assert "super-secret-query" not in payload
        assert "llm_base_url" in settings.json()

        logs = client.get("/api/system/logs", params={"service": "backend", "lines": 10})
        assert logs.status_code == 200
        text = "\n".join(logs.json()["files"][0]["lines"])
        assert "abc123" not in text
        assert "xyz.token" not in text
        assert "hunter2" not in text
        assert text.count("[REDACTED]") >= 3


def test_backup_restore_roundtrip_and_force_guard(db_init, monkeypatch, tmp_path):
    engine, _, db_path, content_dir = _scratch(monkeypatch, tmp_path)
    note = content_dir / "note.txt"
    note.write_text("backup-copy", encoding="utf-8")
    with Session(engine) as s:
        append_audit(s, actor="user", action="persona.create", subject_type="system", subject_id="seed")
        s.commit()
    core._checkpoint_db()
    original_hash = _sha(db_path)

    with TestClient(app) as client:
        backup = client.post("/api/system/backup", json={"reason": "unit round-trip"})
        assert backup.status_code == 200, backup.text
        info = backup.json()
        assert info["ok"] is True
        name = info["name"]
        assert name.startswith("backup-")
        # The backup audit row is written before the copy, so the backup hash
        # reflects that row and may differ from the pre-request file hash.
        backup_hash = info["db_sha256"]
        assert backup_hash == _sha(core.BACKUPS_DIR / name / "studio.db")
        assert (core.BACKUPS_DIR / name / "meta.json").is_file()
        assert (core.BACKUPS_DIR / name / "studio.db").is_file()
        assert (core.BACKUPS_DIR / name / "content" / "note.txt").is_file()

        with Session(engine) as s:
            actions = s.exec(select(AuditLog.action)).all()
        assert "system_backup" in actions

        listing = client.get("/api/system/backups")
        assert listing.status_code == 200
        assert any(b["name"] == name for b in listing.json()["backups"])

        # Newer live data: add an audit row and change a content file.
        with Session(engine) as s:
            append_audit(s, actor="user", action="persona.update", subject_type="system", subject_id="later")
            s.commit()
        note.write_text("newer-live-copy", encoding="utf-8")
        core._checkpoint_db()
        assert _sha(db_path) != backup_hash

        assert client.post("/api/system/restore", json={"name": name}).status_code == 400
        blocked = client.post("/api/system/restore", json={"name": name, "confirm": True})
        assert blocked.status_code == 409
        assert "newer" in blocked.json()["detail"]

        restored = client.post("/api/system/restore", json={"name": name, "confirm": True, "force": True})
        assert restored.status_code == 200, restored.text
        assert restored.json()["db_sha256"] == backup_hash
        # Restoring replaces the DB verbatim: the sha256 must round-trip.
        assert _sha(db_path) == backup_hash
        assert note.read_text(encoding="utf-8") == "backup-copy"
        assert (core.BACKUPS_DIR / "restore-log.jsonl").is_file()


def test_restore_rejects_unsafe_names(db_init, monkeypatch, tmp_path):
    _scratch(monkeypatch, tmp_path)
    with TestClient(app) as client:
        traversal = client.post("/api/system/restore", json={"name": "../etc", "confirm": True, "force": True})
        assert traversal.status_code == 400
        missing = client.post("/api/system/restore", json={"name": "backup-nope", "confirm": True, "force": True})
        assert missing.status_code == 404


def test_restore_retries_windows_sharing_lock_and_verifies_chain(db_init, monkeypatch, tmp_path):
    """WinError 5 on the first replace must not make a valid restore fail."""
    _, _, db_path, _ = _scratch(monkeypatch, tmp_path)
    with TestClient(app) as client:
        backup = client.post("/api/system/backup", json={"reason": "windows lock test"})
        assert backup.status_code == 200, backup.text
        name, backup_hash = backup.json()["name"], backup.json()["db_sha256"]
        # Make the live DB newer so force=True is required.
        with Session(core.get_engine()) as s:
            append_audit(s, actor="user", action="persona.update",
                         subject_type="system", subject_id="later")
            s.commit()
        core._checkpoint_db()

        original_replace = core.os.replace
        attempts = {"locked": 0}

        def flaky_replace(src, dst):
            if Path(dst) == db_path and attempts["locked"] == 0:
                attempts["locked"] += 1
                locked = OSError(5, "Access is denied")
                locked.winerror = 5
                raise locked
            return original_replace(src, dst)

        monkeypatch.setattr(core.os, "replace", flaky_replace)
        result = client.post("/api/system/restore",
                             json={"name": name, "confirm": True, "force": True})
        assert result.status_code == 200, result.text
        assert attempts["locked"] == 1
        assert result.json()["db_sha256"] == backup_hash == _sha(db_path)
        with Session(core.get_engine()) as s:
            ok, count, problem = verify_chain(s)
        assert ok is True, problem
        assert count == 1  # the backup snapshot's audit chain, restored verbatim
