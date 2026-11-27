"""ST-21 — Phase 6 audit explorer (M-K)."""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlmodel import Session, col, select

from app.audit import append_audit
from app.db import get_engine
from app.main import app
from app.models import AuditLog, ContentItem, Persona

ROOT = __import__("pathlib").Path(__file__).resolve().parents[2]


def _seed(db_init):
    with Session(get_engine()) as s:
        ananya = s.exec(select(Persona).where(Persona.slug == "ananya-iyer")).first()
        meera = s.exec(select(Persona).where(Persona.slug == "meera-sharma")).first()
        assert ananya and meera
        item = ContentItem(persona_id=meera.id, kind="image", caption="draft")
        s.add(item)
        s.flush()
        append_audit(s, actor="user", action="generate", subject_type="persona",
                     subject_id=ananya.id, detail={"persona_slug": ananya.slug})
        append_audit(s, actor="system", action="publish", subject_type="content_item",
                     subject_id=item.id, detail={"persona_slug": meera.slug})
        append_audit(s, actor="user", action="review", subject_type="system",
                     subject_id="batch-1", detail={"note": "manual review"})
        s.commit()
        return ananya.slug, meera.slug


def _client(db_init):
    return TestClient(app)


def test_01_audit_filters(db_init):
    ananya, meera = _seed(db_init)
    with _client(db_init) as c:
        assert len(c.get("/api/audit").json()) == 3
        assert all(r["actor"] == "user" for r in c.get("/api/audit?actor=user").json())
        assert len(c.get("/api/audit?action=generate").json()) == 1
        assert len(c.get("/api/audit?persona=" + meera).json()) == 1
        assert c.get("/api/audit?persona=" + ananya).json()[0]["action"] == "generate"
        assert c.get("/api/audit?action=generate&actor=system").json() == []
        assert c.get("/api/audit?subject_type=content_item").json()[0]["subject_type"] == "content_item"
        future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
        past = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
        assert c.get("/api/audit", params={"since": future}).json() == []
        assert c.get("/api/audit", params={"until": past}).json() == []


def test_02_export_csv_json_matches_visible_rows_and_is_audited(db_init):
    _seed(db_init)
    with _client(db_init) as c:
        visible = c.get("/api/audit?action=generate").json()
        assert len(visible) == 1
        csv_res = c.post("/api/audit/export", json={"format": "csv", "action": "generate"})
        assert csv_res.status_code == 200
        assert "attachment" in csv_res.headers["content-disposition"]
        assert "audit-export.csv" in csv_res.headers["content-disposition"]
        reader = csv.DictReader(io.StringIO(csv_res.text))
        exported = list(reader)
        assert len(exported) == len(visible)
        assert exported[0]["id"] == str(visible[0]["id"])
        assert exported[0]["action"] == "generate"

        json_res = c.post("/api/audit/export", json={"format": "json", "action": "generate"})
        assert json_res.status_code == 200
        assert "audit-export.json" in json_res.headers["content-disposition"]
        assert [r["id"] for r in json_res.json()] == [r["id"] for r in visible]

        exports = [r for r in c.get("/api/audit?action=audit_export").json()]
        assert len(exports) == 2
        assert all(r["actor"] == "system:audit-export" for r in exports)
        assert {r["detail"]["exported_rows"] for r in exports} == {1}
        assert c.get("/api/audit/verify").json()["ok"] is True


def test_03_tampered_chain_reports_broken(db_init):
    _seed(db_init)
    with Session(get_engine()) as s:
        row = s.exec(select(AuditLog).order_by(col(AuditLog.id))).first()
        assert row is not None
        bad_id = row.id
        row.actor = "tampered"
        s.add(row)
        s.commit()
    with _client(db_init) as c:
        result = c.get("/api/audit/verify").json()
        assert result["ok"] is False
        assert result["first_bad_id"] == bad_id


def test_04_ui_audit_tab_wiring():
    app_jsx = (ROOT / "frontend" / "src" / "App.jsx").read_text(encoding="utf-8")
    api_js = (ROOT / "frontend" / "src" / "api.js").read_text(encoding="utf-8")
    assert "auditFilters" in app_jsx
    assert "Export CSV" in app_jsx and "Export JSON" in app_jsx
    assert "api.auditExport(" in app_jsx and "audit-export." in app_jsx
    assert "Verify chain" in app_jsx
    assert 'http.post("/audit/export", payload, { responseType: "blob" })' in api_js
