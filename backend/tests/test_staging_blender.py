"""R10: Blender renders are staging-only, never persona media (decision recorded in plan)."""

from __future__ import annotations

import json

import pytest
from app.db import get_engine
from app.models import ApprovalQueue, ContentItem
from app.services import approval as approval_svc
from app.services.export_bundle import ExportError, build_bundle
from sqlmodel import Session


def _staging_item(persona_id="p1", *, status="draft", detail=None):
    item = ContentItem(
        persona_id=persona_id, kind="image", status=status, disclosure=True,
        payload_path="assets/blender.png", c2pa_path="assets/blender.png.c2pa.json",
        caption="staging render", detail=detail if detail is not None else {
            "source": "blender", "staging_only": True, "persona_media": False,
        },
    )
    with Session(get_engine()) as s:
        s.add(item)
        s.flush()
        s.add(ApprovalQueue(content_item_id=item.id, status="pending"))
        s.commit()
        s.refresh(item)
        return item.id


def test_is_staging_reads_dict_or_json_detail():
    item = ContentItem(persona_id="p", kind="image", status="draft")
    item.detail = {"staging_only": True}
    assert approval_svc.is_staging(item) is True
    item.detail = json.dumps({"staging_only": True})
    assert approval_svc.is_staging(item) is True
    item.detail = {"source": "comfy"}
    assert approval_svc.is_staging(item) is False
    item.detail = None
    assert approval_svc.is_staging(item) is False


def test_staging_render_cannot_be_approved(db_init):
    cid = _staging_item()
    with Session(get_engine()) as s:
        with pytest.raises(approval_svc.ApprovalError, match="staging-only"):
            approval_svc.decide(s, cid, "approve", actor="user")
        # Rejection is still allowed — bad staging renders must be disposable.
        rejected = approval_svc.decide(s, cid, "reject", actor="user")
        assert rejected.status == "rejected"


def test_staging_render_cannot_be_published_even_if_marked_approved(db_init):
    cid = _staging_item(status="approved")
    with Session(get_engine()) as s:
        with pytest.raises(approval_svc.ApprovalError, match="staging-only"):
            approval_svc.assert_publishable(s, cid)


def test_export_bundle_skips_staging_render(db_init):
    cid = _staging_item(status="approved")
    with pytest.raises(ExportError):
        build_bundle(Session(get_engine()), [cid], root=db_init)
