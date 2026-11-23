"""Provenance repairs (audit-chain findings #2, #3, #4).

Covers: score/safety audit rows carry a resolvable subject_id, image items record their
.c2pa.json sidecar, dangling payload paths are reported (never deleted), and the one-off
backfill repairs rows that predate c2pa_path.
"""

from __future__ import annotations

import io
from pathlib import Path as _P

from PIL import Image
from sqlmodel import Session, select

from app.db import get_engine
from app.models import AuditLog, ContentItem, IdentityKit
from app.services import provenance
from app.services.content_service import ContentService


class FakeText:
    def generate(self, system, prompt, **kwargs):
        return "A quiet, honest caption.\n\nI'm an AI-generated character — fictional, openly labeled."


class FakeImage:
    checkpoint = "test-sdxl"

    def __init__(self, color=(200, 120, 60)):
        self.color = color
        self.calls = []

    def ip_adapter_available(self):
        return False

    def generate(self, prompt, negative, **kwargs):
        self.calls.append({"prompt": prompt, "negative": negative, **kwargs})
        buf = io.BytesIO()
        Image.new("RGB", (64, 64), self.color).save(buf, format="PNG")
        return buf.getvalue()


def _service(image=None):
    svc = ContentService()
    svc.text = FakeText()
    svc.image = image or FakeImage()
    svc.safety = lambda path: {"safe": True, "nsfw_prob": 0.0}
    return svc


def test_image_item_records_c2pa_sidecar_path(persona):
    ids = _service().generate(persona.slug, "image", prompt="at the stove", actor="user")
    with Session(get_engine()) as s:
        item = s.get(ContentItem, ids[0])
        assert item.c2pa_path, "new image items must carry their sidecar path"
        sidecar = provenance.resolve_payload(item.c2pa_path)
        assert sidecar is not None and sidecar.exists(), item.c2pa_path
        assert sidecar.name.endswith(".c2pa.json")


def test_score_and_safety_rows_carry_subject_id(persona):
    """Finding #2: no score/safety audit row may have an empty subject_id."""
    from app.config import PROJECT_ROOT

    rel = f"assets/personas/{persona.slug}/reference/front.png"
    assert (PROJECT_ROOT / rel).exists(), "real anchor must exist"
    with Session(get_engine()) as s:
        kit = s.exec(select(IdentityKit).where(IdentityKit.persona_id == persona.id)).first()
        kit.canonical_refs = {"views": [rel]}
        s.add(kit)
        s.commit()

    ids = _service().generate(persona.slug, "image", prompt="probe", actor="user")
    with Session(get_engine()) as s:
        rows = s.exec(select(AuditLog).where(
            AuditLog.action.in_(["score", "safety"]))).all()
        assert rows, "expected at least one score/safety audit row"
        for r in rows:
            assert r.subject_id == ids[0], (r.action, r.subject_id)


def test_dangling_payload_is_reported_not_deleted(persona):
    ids = _service().generate(persona.slug, "image", prompt="at the stove", actor="user")
    with Session(get_engine()) as s:
        item = s.get(ContentItem, ids[0])
        payload = provenance.resolve_payload(item.payload_path)
        assert payload is not None and payload.exists()
        payload.unlink()
        dangling = provenance.dangling_payloads(s)
        assert any(d["content_item_id"] == ids[0] for d in dangling)
        # the row itself is audit history and must survive
        assert s.get(ContentItem, ids[0]) is not None


def test_backfill_repairs_c2pa_path(persona):
    ids = _service().generate(persona.slug, "image", prompt="at the stove", actor="user")
    with Session(get_engine()) as s:
        item = s.get(ContentItem, ids[0])
        item.c2pa_path = ""
        s.add(item)
        s.commit()
    with Session(get_engine()) as s:
        report = provenance.backfill_c2pa(s, commit=True)
        assert report["repaired"] == 1, report
        assert report["unresolvable"] == 0, report
    with Session(get_engine()) as s:
        item = s.get(ContentItem, ids[0])
        assert item.c2pa_path
        assert provenance.resolve_payload(item.c2pa_path).exists()


def test_provenance_report_counts(persona):
    _service().generate(persona.slug, "image", prompt="at the stove", actor="user")
    with Session(get_engine()) as s:
        report = provenance.provenance_report(s)
    assert report["dangling_count"] == 0
    assert report["missing_c2pa_path"] == 0
    assert report["dangling_payloads"] == []
