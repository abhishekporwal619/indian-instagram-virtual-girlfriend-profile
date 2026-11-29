"""Manual export bundle: fail-closed eligibility, manifest contents, audit trail."""

from __future__ import annotations

import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.db import get_engine
from app.models import AuditLog, ContentItem
from app.services.export_bundle import ExportError, build_bundle


def _item(root, status="approved", payload="assets/a.png", c2pa="assets/a.png.c2pa.json"):
    item = ContentItem(
        persona_id="p1", kind="image", status=status, payload_path=payload,
        caption="A caption #aibuild in English", disclosure=True,
        c2pa_path=c2pa, consistency_score=0.77, seed=42,
        detail={"consistency": {"score": 0.77, "verdict": "pass"}},
    )
    with Session(get_engine()) as s:
        s.add(item)
        s.commit()
        s.refresh(item)
        return item.id


def test_bundle_includes_labelled_asset_caption_and_provenance(db_init):
    root = db_init
    (root / "assets").mkdir(exist_ok=True)
    (root / "assets/a.png").write_bytes(b"fakepng")
    (root / "assets/a.png.c2pa.json").write_text('{"claim":"ai_generated"}', encoding="utf-8")
    cid = _item(root)

    result = build_bundle(Session(get_engine()), [cid], root=root)
    assert result["items"] == [cid]
    assert result["skipped"] == []
    with zipfile.ZipFile(result["zip"]) as z:
        names = z.namelist()
        manifest = json.loads(z.read("manifest.json"))
        assert manifest["schema"] == "studio-export-bundle/1"
        assert manifest["published"] is False
        assert manifest["approval_required"] is True
        assert manifest["guardrails"]["ai_label"] is True
        assert manifest["included"][0]["disclosure"] is True
        assert manifest["included"][0]["asset_sha256"]
        assert any(n.endswith("caption.txt") and z.read(n).startswith(b"A caption") for n in names)
        assert any(n.endswith(".c2pa.json") for n in names)
        assert any(n.endswith("/a.png") for n in names)


def test_bundle_fails_closed_on_drafts_and_missing_assets(db_init):
    root = db_init
    (root / "assets").mkdir(exist_ok=True)
    (root / "assets/a.png").write_bytes(b"fakepng")
    (root / "assets/a.png.c2pa.json").write_text("{}", encoding="utf-8")
    draft = _item(root, status="draft")
    absent = _item(root, payload="assets/nope.png", c2pa="assets/nope.png.c2pa.json")
    with pytest.raises(ExportError):
        build_bundle(Session(get_engine()), [draft, absent], root=root)


def test_bundle_rejects_paths_outside_root(db_init):
    cid = _item(db_init, payload="../../etc/passwd", c2pa="assets/a.png.c2pa.json")
    with pytest.raises(ExportError):
        build_bundle(Session(get_engine()), [cid], root=db_init)


@pytest.fixture()
def client(monkeypatch, db_init):
    from app import main as app_main

    monkeypatch.setattr(app_main.scheduler, "start", lambda: None)
    monkeypatch.setattr(app_main.scheduler, "shutdown", lambda: None)
    monkeypatch.setattr(app_main.worker, "start", lambda: None)
    monkeypatch.setattr(app_main.worker, "shutdown", lambda wait=False: None)
    with TestClient(app_main.app) as c:
        yield c


def test_export_endpoint_streams_zip_and_writes_audit(client, db_init):
    """The route must serve a real ZIP and leave a tamper-evident audit row."""
    asset = "assets\\personas\\meera-sharma\\generated\\meera-sharma_20261122_labeled.png"
    sidecar = asset + ".c2pa.json"
    cid = _item(db_init, payload=asset, c2pa=sidecar)

    response = client.post("/api/export/bundle", json={"ids": [cid]})
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/zip"
    assert response.headers["x-export-items"] == "1"
    with zipfile.ZipFile(io.BytesIO(response.content)) as z:
        manifest = json.loads(z.read("manifest.json"))
        assert manifest["included"][0]["id"] == cid
        assert isinstance(manifest["audit_chain"]["ok"], bool)
        assert isinstance(manifest["audit_chain"]["rows"], int)
    with Session(get_engine()) as s:
        rows = s.exec(select(AuditLog).where(AuditLog.action == "export_bundle")).all()
        assert rows and cid in (rows[-1].subject_id or "")


def test_export_endpoint_422_when_nothing_eligible(client, db_init):
    cid = _item(db_init, status="draft", payload="", c2pa="")
    response = client.post("/api/export/bundle", json={"ids": [cid]})
    assert response.status_code == 422
    assert "no approved item" in response.json()["detail"]
