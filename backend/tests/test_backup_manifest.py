"""Backup manifest must state, in the artifact, that the token key is not included.

Encrypted Instagram tokens are useless without ``data/.token_key``, which is excluded on
purpose. Learning that from a silent failure after moving a backup is a bad way to find
out, so the manifest and the API response both say it explicitly.
"""

from __future__ import annotations

import json
import shutil

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(monkeypatch, db_init):
    from app import main as app_main

    monkeypatch.setattr(app_main.scheduler, "start", lambda: None)
    monkeypatch.setattr(app_main.scheduler, "shutdown", lambda: None)
    monkeypatch.setattr(app_main.worker, "start", lambda: None)
    monkeypatch.setattr(app_main.worker, "shutdown", lambda wait=False: None)
    with TestClient(app_main.app) as c:
        yield c


def test_backup_manifest_declares_the_token_key_is_excluded(client):
    from app.api import core as api_core

    r = client.post("/api/system/backup", json={"reason": "token-key manifest test"})
    assert r.status_code == 200, r.text
    body = r.json()
    try:
        assert body["ok"] is True
        assert body["token_key_included"] is False
        assert ".token_key" in body["token_key_path"]
        assert "copy it separately" in body["token_key_note"].lower()

        backup_dir = api_core.BACKUPS_DIR / body["name"]
        meta = json.loads((backup_dir / "meta.json").read_text(encoding="utf-8"))
        assert meta["token_key_included"] is False
        assert meta["token_key_note"]
        # The secret itself must never end up inside a backup.
        assert not [p for p in backup_dir.rglob("*") if p.name == ".token_key"]
    finally:
        shutil.rmtree(api_core.BACKUPS_DIR / body["name"], ignore_errors=True)