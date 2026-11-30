"""Manual publishing hand-off: packet contents, eligibility, recording, audit trail.

The manual lane is the only publishing path that works today, so these tests pin the
things that would make it dangerous rather than merely broken: handing out a packet for
an unapproved item, recording a post whose permalink is not an Instagram post, and
letting the same item be "published" twice with different URLs.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from app.db import get_engine
from app.models import ApprovalQueue, AuditLog, ContentItem, Persona
from app.services import handoff
from fastapi.testclient import TestClient
from sqlmodel import Session, select

DISCLOSURE = "AI-generated image · #AIart"  # only used when a persona has no line of its own


def _persona() -> str:
    with Session(get_engine()) as s:
        p = s.exec(select(Persona)).first()
        assert p is not None
        if not p.disclosure_line:
            p.disclosure_line = DISCLOSURE
            s.add(p)
            s.commit()
        return p.id


def _item(root: Path, *, status="approved", approve=True, caption="Delhi rooftop, 6pm.",
          create_asset=True, payload="assets/media/p.png"):
    pid = _persona()
    if create_asset:
        target = root / payload
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"fake-png-bytes")
        (target.parent / (target.name + ".c2pa.json")).write_text('{"ai_generated":true}',
                                                                 encoding="utf-8")
    item = ContentItem(persona_id=pid, kind="image", status=status, payload_path=payload,
                       caption=caption, disclosure=True)
    with Session(get_engine()) as s:
        s.add(item)
        s.commit()
        s.refresh(item)
        if approve:
            s.add(ApprovalQueue(content_item_id=item.id, status="approved", decided_by="user"))
            s.commit()
        return item.id


# ------------------------------------------------------------------ permalinks ---

@pytest.mark.parametrize("raw,expected", [
    ("https://www.instagram.com/p/CabcDEF123/", "https://www.instagram.com/p/CabcDEF123/"),
    ("https://instagram.com/reel/CabcDEF123", "https://instagram.com/reel/CabcDEF123/"),
    ("https://www.instagram.com/ananya.iyer/p/CabcDEF123/?igsh=MXk2bQ==",
     "https://www.instagram.com/ananya.iyer/p/CabcDEF123/"),
])
def test_permalink_forms_are_accepted_and_canonicalised(raw, expected):
    assert handoff.normalise_permalink(raw) == expected


@pytest.mark.parametrize("raw", [
    "", "   ",
    "https://www.instagram.com/ananya.iyer/",          # a profile, not a post
    "https://www.instagram.com/stories/CabcDEF123/",   # ephemeral, not a permalink
    "https://instagram.example.com/p/CabcDEF123/",     # look-alike host
    "http://www.instagram.com/p/CabcDEF123/",          # not https
    "https://www.instagram.com/p/abc",                 # shortcode too short
])
def test_permalink_rejects_everything_else(raw):
    with pytest.raises(handoff.HandoffError):
        handoff.normalise_permalink(raw)


# --------------------------------------------------------------------- packet ----

def test_packet_needs_approval_not_just_status(db_init):
    cid = _item(db_init, approve=False)  # status approved, but no queue row
    with pytest.raises(handoff.HandoffError):
        handoff.packet(Session(get_engine()), cid, root=db_init)


def test_packet_needs_a_draft_to_be_approved_first(db_init):
    cid = _item(db_init, status="draft", approve=False)
    with pytest.raises(handoff.HandoffError) as exc:
        handoff.packet(Session(get_engine()), cid, root=db_init)
    assert "approved" in str(exc.value)


def test_packet_carries_caption_media_and_checksum(db_init):
    cid = _item(db_init, caption="Delhi rooftop, 6pm.")
    pkt = handoff.packet(Session(get_engine()), cid, root=db_init)

    assert pkt["id"] == cid
    # disclosure is appended, not assumed: the operator cannot post an unlabelled image
    assert pkt["caption"].startswith("Delhi rooftop, 6pm.")
    with Session(get_engine()) as s:
        persona = s.exec(select(Persona).where(Persona.slug == pkt["persona"]["slug"])).one()
        line = persona.disclosure_line
    assert line, "seeded personas must carry a disclosure line"
    assert pkt["caption"].endswith(line)
    assert pkt["has_disclosure"] is True
    assert pkt["blocked"] == []
    assert pkt["media"]["url"].startswith("/assets/")
    assert pkt["media"]["bytes"] > 0 and len(pkt["media"]["sha256"]) == 64
    assert [s["kind"] for s in pkt["extras"]] == ["c2pa"]
    assert len(pkt["steps"]) == 4
    assert pkt["post_url"] == "https://www.instagram.com/"
    assert pkt["already_published_as"] is None


def test_asset_urls_are_not_double_prefixed(db_init):
    # Stored paths already start with "assets/" — re-prefixing made /assets/assets/...
    # which the dashboard's /assets proxy resolves to a 404.
    cid = _item(db_init, payload="assets/media/p.png")
    pkt = handoff.packet(Session(get_engine()), cid, root=db_init)
    assert pkt["media"]["url"] == "/assets/media/p.png"
    rows = handoff.ready(Session(get_engine()), root=db_init)
    assert all(r["thumb"] is None or r["thumb"].count("/assets/") == 1 for r in rows)


def test_packet_refuses_when_media_is_gone_from_disk(db_init):
    cid = _item(db_init)
    (db_init / "assets/media/p.png").unlink()
    with pytest.raises(handoff.HandoffError) as exc:
        handoff.packet(Session(get_engine()), cid, root=db_init)
    assert "missing" in str(exc.value)


def test_caption_drafts_are_not_offered_as_postable(db_init):
    # Instagram needs media; a caption with no image is a draft, not a post.
    pid = _persona()
    with Session(get_engine()) as s:
        item = ContentItem(persona_id=pid, kind="caption", status="approved",
                           caption="The ink on this final draft feels heavier than usual.",
                           disclosure=True)
        s.add(item); s.commit(); s.refresh(item)
        s.add(ApprovalQueue(content_item_id=item.id, status="approved", decided_by="user"))
        s.commit()
        cid = item.id

    row = next(r for r in handoff.ready(Session(get_engine()), root=db_init) if r["id"] == cid)
    assert row["ready"] is False
    assert "caption draft" in row["reasons"][0]
    with pytest.raises(handoff.HandoffError) as exc:
        handoff.packet(Session(get_engine()), cid, root=db_init)
    assert "caption draft" in str(exc.value)


def test_ready_points_at_the_image_a_caption_was_paired_into(db_init):
    pid = _persona()
    with Session(get_engine()) as s:
        cap = ContentItem(persona_id=pid, kind="caption", status="approved",
                          caption="The ink on this final draft feels heavier.", disclosure=True,
                          detail={"paired_into": "abc12345-6789-abcd-ef01-234567890abc"})
        s.add(cap); s.commit(); s.refresh(cap)
        s.add(ApprovalQueue(content_item_id=cap.id, status="approved", decided_by="user"))
        s.commit()
        cid = cap.id

    row = next(r for r in handoff.ready(Session(get_engine()), root=db_init) if r["id"] == cid)
    assert row["ready"] is False
    assert "approve that image" in row["reasons"][0]


def test_ready_list_flags_reasons_instead_of_hiding_items(db_init):
    ok = _item(db_init, payload="assets/media/ok.png")
    gone = _item(db_init, payload="assets/media/gone.png")
    (db_init / "assets/media/gone.png").unlink()

    rows = {r["id"]: r for r in handoff.ready(Session(get_engine()), root=db_init)}
    assert rows[ok]["ready"] is True and rows[ok]["reasons"] == []
    assert rows[gone]["ready"] is False
    assert any("missing" in reason for reason in rows[gone]["reasons"])
    assert rows[gone]["thumb"] is None


# -------------------------------------------------------------------- recording --

def _record(cid, url, note=""):
    """Service writes, caller commits — the same contract the API endpoint follows."""
    with Session(get_engine()) as s:
        result = handoff.record_manual(s, cid, url=url, note=note)
        s.commit()
    return result


def test_record_manual_marks_published_and_audits(db_init):
    cid = _item(db_init)
    result = _record(cid, "https://www.instagram.com/p/CabcDEF123/?igsh=x", note="posted from phone")

    assert result["published_as"] == "manual:https://www.instagram.com/p/CabcDEF123/"
    assert result["already_recorded"] is False

    with Session(get_engine()) as s:
        item = s.get(ContentItem, cid)
        assert item.status == "published"
        assert item.detail["publish"]["mode"] == "manual"
        assert item.detail["publish"]["note"] == "posted from phone"
        assert item.detail["publish"]["caption_sha256"]
        rows = s.exec(select(AuditLog).where(AuditLog.action == "publish_manual")).all()
        assert len(rows) == 1
        assert rows[0].subject_id == cid


def test_record_manual_is_idempotent_for_the_same_post(db_init):
    cid = _item(db_init)
    url = "https://www.instagram.com/reel/CabcDEF123/"
    _record(cid, url)
    again = _record(cid, url)
    assert again["already_recorded"] is True
    with Session(get_engine()) as s:
        assert len(s.exec(select(AuditLog).where(AuditLog.action == "publish_manual")).all()) == 1


def test_record_manual_refuses_second_different_post(db_init):
    cid = _item(db_init)
    _record(cid, "https://www.instagram.com/p/CabcDEF123/")
    with pytest.raises(handoff.HandoffError) as exc:
        _record(cid, "https://www.instagram.com/p/CzzzZZZ999/")
    assert "already recorded" in str(exc.value)


def test_record_manual_cannot_bypass_approval(db_init):
    cid = _item(db_init, approve=False)
    with pytest.raises(handoff.HandoffError):
        handoff.record_manual(Session(get_engine()), cid,
                              url="https://www.instagram.com/p/CabcDEF123/")
    with Session(get_engine()) as s:
        assert s.get(ContentItem, cid).status == "approved"


def test_record_manual_rejects_a_non_instagram_url(db_init):
    cid = _item(db_init)
    with pytest.raises(handoff.HandoffError):
        handoff.record_manual(Session(get_engine()), cid, url="https://example.com/p/CabcDEF123/")
    with Session(get_engine()) as s:
        assert s.get(ContentItem, cid).status == "approved"


# ------------------------------------------------------------------------ API ----

@pytest.fixture()
def client(db_init):
    import app.main as app_main

    with TestClient(app_main.app) as c:
        yield c


def test_api_ready_reports_lane_status(client, db_init):
    cid = _item(db_init)
    body = client.get("/api/publish/ready").json()
    assert body["lanes"]["manual"]["state"] == "active"
    assert body["lanes"]["graph_api"]["state"] == "dry_run"
    assert body["lanes"]["browser_automation"]["state"] == "not_implemented"
    assert [i["id"] for i in body["items"]] == [cid]


def test_api_packet_returns_422_for_ineligible_item(client, db_init):
    cid = _item(db_init, status="draft", approve=False)
    r = client.get(f"/api/publish/packet/{cid}")
    assert r.status_code == 422


def test_api_manual_publish_records_and_surfaces_in_content(client, db_init):
    cid = _item(db_init)
    r = client.post("/api/publish/manual", json={
        "content_item_id": cid, "url": "https://www.instagram.com/p/CabcDEF123/", "note": "ok"})
    assert r.status_code == 200, r.text
    assert r.json()["published_as"].startswith("manual:")

    content = client.get("/api/content").json()
    row = next(c for c in content if c["id"] == cid)
    assert row["status"] == "published"