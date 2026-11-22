"""Hard photorealism rule (owner decision, kanban t_6a722fd6).

All media for every persona must be photorealistic — never illustrated / cartoon / anime /
painted / 3D-CGI. These tests pin both enforcement layers so neither can silently regress:
the shared prompt builder and the three identity kits' negative lists.
"""

from __future__ import annotations

import json
from pathlib import Path

from app.models import IdentityKit, Persona
from app.services.content_service import image_prompt_from_kit
from app.services.photo_realism import (PHOTO_REALISM_NEGATIVE, PHOTO_REALISM_POSITIVE)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SLUGS = ("ananya-iyer", "meera-sharma", "zoya-khan")


def _kit(negative=None, descriptors=None):
    return IdentityKit(
        persona_id="p",
        locked_descriptors=descriptors or {"face_shape": "soft oval", "hair": "black"},
        wardrobe_tokens=["linen shirt"],
        palette=["#F4E7D3"],
        negative_prompt_list=negative or [],
        seed_policy={"base_seed": 1, "jitter": 1},
        camera_defaults={"lens": "85mm", "aperture": "1.8"},
    )


def test_positive_prompt_always_carries_photorealism_terms():
    """No input can produce an image prompt without the photographic terms."""
    prompt = image_prompt_from_kit(_kit())
    for term in ("photorealistic photograph", "real young woman", "full-frame mirrorless"):
        assert term in prompt, f"missing hard-rule positive {term!r} in: {prompt}"


def test_positive_rule_is_unconditional_on_extra_and_kit():
    """The rule holds for any brief and regardless of kit contents."""
    for extra in ("", "the 6 am market run", "a rejected sketch", "outfit: linen"):
        prompt = image_prompt_from_kit(_kit(), extra=extra)
        assert "photorealistic photograph" in prompt


def test_negative_terms_are_joined_into_the_pipeline_negative_prompt():
    """Mirror the pipeline's negative assembly and assert the photorealism block is present."""
    from app.services.photo_realism import negatives

    kit_neg = ["nsfw", "watermark"]
    assembled = ", ".join([*kit_neg, negatives()])
    for bad in ("illustration", "cartoon", "anime", "3d render", "cgi", "uncanny valley"):
        assert bad in assembled


def test_every_kit_json_blocks_non_photoreal_styles():
    """The on-disk kits used to render anchors must carry the photorealism negatives."""
    for slug in SLUGS:
        path = PROJECT_ROOT / "assets" / "personas" / slug / "identity_kit.json"
        assert path.exists(), f"{slug}: identity_kit.json missing"
        data = json.loads(path.read_text(encoding="utf-8"))
        negatives = {n.strip().lower() for n in data.get("negative_prompt_list", [])}
        missing = [n for n in PHOTO_REALISM_NEGATIVE if n.lower() not in negatives]
        assert not missing, f"{slug}: kit is missing photorealism negatives: {missing}"


def test_rule_vocabulary_is_not_empty_or_duplicated():
    assert len(PHOTO_REALISM_POSITIVE) >= 5
    assert len(PHOTO_REALISM_NEGATIVE) >= 10
    assert len(set(PHOTO_REALISM_NEGATIVE)) == len(PHOTO_REALISM_NEGATIVE)


def test_seed_personas_still_resolve(tmp_path, monkeypatch):
    """Regression guard: seed loading still works after the content changes."""
    monkeypatch.setenv("STUDIO_DB_PATH", str(tmp_path / "studio.db"))
    from app.config import reload_settings

    reload_settings()
    try:
        from sqlmodel import Session, select

        from app.db import get_engine, init_db
        from app.seed import SEED_PERSONAS
        from app.main import seed_personas

        init_db()
        seed_personas()
        with Session(get_engine()) as s:
            personas = s.exec(select(Persona)).all()
            assert {p.slug for p in personas} == set(SLUGS)
            for p in personas:
                assert p.disclosure_line, f"{p.slug}: disclosure line lost"
    finally:
        reload_settings()
