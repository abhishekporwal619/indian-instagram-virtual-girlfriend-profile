"""Regression tests for reversible caption pairing (approval-gated publish handoff)."""

from sqlmodel import Session, select

from app.db import get_engine
from app.models import ContentItem


def test_pairing_roundtrip_restores_original_caption(db_init, persona, monkeypatch, tmp_path):
    from app.services import pairing

    with Session(get_engine()) as s:
        image = ContentItem(
            id="img-pair-test",
            persona_id=persona.id,
            kind="image",
            status="approved",
            caption="ORIGINAL IMAGE CAPTION",
            detail={"source": "test"},
        )
        caption = ContentItem(
            id="cap-pair-test",
            persona_id=persona.id,
            kind="caption",
            status="approved",
            caption="PAIRED CAPTION",
            detail={},
        )
        s.add(image)
        s.add(caption)
        s.commit()

        # Exercise apply/unpair directly. The planner normally only offers images with
        # an empty caption and a real asset on disk; here we want a *non-empty* original
        # caption to prove unpair restores it instead of keeping the paired text.
        monkeypatch.setattr(
            pairing, "_image_rows",
            lambda session, root, **kw: [session.get(ContentItem, "img-pair-test")],
        )
        monkeypatch.setattr(
            pairing, "_caption_rows",
            lambda session: [session.get(ContentItem, "cap-pair-test")],
        )

        applied = pairing.apply(s, root=tmp_path, caption_ids=["cap-pair-test"])
        assert len(applied) == 1
        assert applied[0]["caption_chars"] == len("PAIRED CAPTION")
        s.commit()  # the API caller commits after apply()

        s.refresh(image)
        assert image.caption == "PAIRED CAPTION"
        assert image.detail["caption_before_pairing"] == "ORIGINAL IMAGE CAPTION"
        assert image.detail["paired_at"]

        detail = pairing.paired_detail(s, "img-pair-test")
        assert detail["caption"] == "PAIRED CAPTION"
        assert detail["caption_id"] == "cap-pair-test"
        assert detail["image_id"] == "img-pair-test"
        assert detail["paired_at"]

        result = pairing.unpair(s, "img-pair-test")
        assert result["unpaired"] == 1

        s.commit()  # the API caller commits after unpair()
        s.refresh(image)
        s.refresh(caption)
        assert image.caption == "ORIGINAL IMAGE CAPTION"
        assert image.status == "approved"
        assert caption.status == "approved"
        assert "paired_from" not in image.detail
        assert "caption_before_pairing" not in image.detail
        assert "paired_into" not in caption.detail

        with Session(get_engine()) as check:
            assert check.get(ContentItem, "img-pair-test").caption == "ORIGINAL IMAGE CAPTION"


def test_paired_detail_rejects_unpaired_image(db_init, persona, tmp_path):
    from app.services import pairing

    with Session(get_engine()) as s:
        s.add(
            ContentItem(
                id="img-unpaired-test",
                persona_id=persona.id,
                kind="image",
                status="approved",
                caption="untouched",
            )
        )
        s.commit()
        detail = pairing.paired_detail(s, "img-unpaired-test")
        assert detail == {}
        assert pairing.unpair(s, "img-unpaired-test")["unpaired"] == 0
        assert s.get(ContentItem, "img-unpaired-test").caption == "untouched"
