"""Pairing approved captions with renders: plan, compose, and what must never move.

The risk this guards is subtle — pairing edits *two* content rows at once, one of them
already carrying a human approval. So the tests pin the two properties that make it
safe: the approved caption's text and status are untouched, and the composed image is
still a draft that needs its own approval before it can be published.
"""

from __future__ import annotations

import pytest
from app.db import get_engine
from app.models import ContentItem, Persona
from app.services import pairing
from fastapi.testclient import TestClient
from sqlmodel import Session, select


def _persona() -> str:
    with Session(get_engine()) as s:
        p = s.exec(select(Persona)).first()
        assert p is not None
        return p.id


def _caption(root, *, text="The ink still smells of rain and old paper.", status="approved"):
    item = ContentItem(persona_id=_persona(), kind="caption", status=status, caption=text,
                       disclosure=True)
    with Session(get_engine()) as s:
        s.add(item); s.commit(); s.refresh(item)
        return item.id


def _image(root, *, name, caption="", status="draft", create=True):
    path = f"assets/media/{name}.png"
    if create:
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"png")
    item = ContentItem(persona_id=_persona(), kind="image", status=status,
                       payload_path=path, caption=caption, disclosure=True)
    with Session(get_engine()) as s:
        s.add(item); s.commit(); s.refresh(item)
        return item.id


def _detail(cid):
    with Session(get_engine()) as s:
        return dict(s.get(ContentItem, cid).detail or {})


def test_plan_pairs_same_persona_and_skips_captioned_images(db_init):
    cap = _caption(db_init)
    taken = _image(db_init, name="taken", caption="already has a caption")
    free = _image(db_init, name="free")

    p = pairing.plan(Session(get_engine()), root=db_init)
    assert [r["image_id"] for r in p["pairs"]] == [free]
    assert taken not in {r["image_id"] for r in p["pairs"]}
    assert p["pairs"][0]["caption_id"] == cap
    assert p["pairs"][0]["caption_preview"].startswith("The ink still smells")
    assert p["unmatched"] == []


def test_plan_ignores_unapproved_captions_and_broken_media(db_init):
    _caption(db_init, text="draft caption, not approved", status="draft")
    missing = _image(db_init, name="missing", create=False)
    p = pairing.plan(Session(get_engine()), root=db_init)

    assert p["pairs"] == []
    assert missing not in {r["image_id"] for r in p["pairs"]}


def test_plan_reports_unmatched_instead_of_inventing_an_image(db_init):
    cap = _caption(db_init)
    # no images at all
    p = pairing.plan(Session(get_engine()), root=db_init)
    assert p["pairs"] == []
    assert [u["caption_id"] for u in p["unmatched"]] == [cap]
    assert "no uncaptioned render" in p["unmatched"][0]["reason"]


def test_plan_never_reuses_one_image_for_two_captions(db_init):
    _caption(db_init, text="first caption")
    _caption(db_init, text="second caption")
    only = _image(db_init, name="only")

    p = pairing.plan(Session(get_engine()), root=db_init)
    assert [r["image_id"] for r in p["pairs"]] == [only]
    assert len(p["unmatched"]) == 1  # the second caption has nowhere to go


def test_apply_composes_a_draft_and_leaves_the_caption_untouched(db_init):
    cap = _caption(db_init, text="The ink still smells of rain and old paper.")
    img = _image(db_init, name="free")

    with Session(get_engine()) as s:
        applied = pairing.apply(s, root=db_init)
        s.commit()

    text = "The ink still smells of rain and old paper."
    assert applied == [{"caption_id": cap, "image_id": img,
                        "persona": applied[0]["persona"], "caption_chars": len(text)}]
    with Session(get_engine()) as s:
        image = s.get(ContentItem, img)
        caption = s.get(ContentItem, cap)
    assert image.caption == "The ink still smells of rain and old paper."
    assert image.status == "draft", "a composed item must still need human approval"
    assert image.detail["paired_from"] == cap
    assert caption.caption == "The ink still smells of rain and old paper."
    assert caption.status == "approved"
    assert caption.detail["paired_into"] == img
    assert caption.detail["paired_at"]


def test_apply_is_not_repeatable_for_the_same_caption(db_init):
    _caption(db_init)
    _image(db_init, name="a")
    _image(db_init, name="b")

    with Session(get_engine()) as s:
        first = pairing.apply(s, root=db_init); s.commit()
    with Session(get_engine()) as s:
        second = pairing.apply(s, root=db_init); s.commit()

    assert len(first) == 1
    assert second == [], "an already-paired caption must not be paired again"


def test_apply_can_be_limited_to_chosen_captions(db_init):
    keep = _caption(db_init, text="keep me separate")
    pair_me = _caption(db_init, text="pair this one")
    _image(db_init, name="x"); _image(db_init, name="y")

    with Session(get_engine()) as s:
        applied = pairing.apply(s, root=db_init, caption_ids=[pair_me])
        s.commit()

    assert [a["caption_id"] for a in applied] == [pair_me]
    assert _detail(keep).get("paired_into") is None


# ------------------------------------------------------------------------- API ----

@pytest.fixture()
def client(db_init):
    import app.main as app_main

    with TestClient(app_main.app) as c:
        yield c


def test_api_plan_is_read_only(client, db_init):
    _caption(db_init)
    _image(db_init, name="free")

    body = client.get("/api/publish/pairing-plan").json()
    assert len(body["pairs"]) == 1
    assert body["available_images"] == 0
    assert "needs human approval" in body["note"]
    # nothing was written by asking
    assert _detail(body["pairs"][0]["caption_id"]).get("paired_into") is None


def test_api_pairing_applies_and_returns_count(client, db_init):
    cap = _caption(db_init)
    img = _image(db_init, name="free")

    r = client.post("/api/publish/pairing", json={"caption_ids": [cap]})
    assert r.status_code == 200, r.text
    assert r.json()["count"] == 1

    with Session(get_engine()) as s:
        assert s.get(ContentItem, img).caption.strip()
    assert client.get("/api/publish/pairing-plan").json()["pairs"] == []