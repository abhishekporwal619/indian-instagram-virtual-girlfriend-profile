"""Canonical reference import (CTO risk R4).

The renderer shipped four sheets per persona on disk but the seeded DB had no refs,
so every generated image was declared *unscored* even though measurable anchors
existed. These tests pin the disk -> DB bridge, including its refusal to destroy
an existing reference set.
"""

from __future__ import annotations

import json

import pytest
from app.audit import verify_chain
from app.db import get_engine
from app.models import IdentityKit, Persona
from app.services.identity_refs import (
    RefError,
    import_kit_refs,
    normalize_project_ref,
    read_matrix_summary,
)
from sqlmodel import Session, select

SLUG = "ananya-iyer"
VIEWS = ["front.png", "three_quarter.png", "profile.png", "neutral.png"]


def _prepare(root, views=VIEWS):
    refdir = root / "assets" / "personas" / SLUG / "reference"
    refdir.mkdir(parents=True, exist_ok=True)
    for name in views:
        (refdir / name).write_bytes(b"png-bytes")
    kit_file = root / "assets" / "personas" / SLUG / "identity_kit.json"
    kit_file.write_text(json.dumps({
        "canonical_refs": {"views": [f"assets\\personas\\{SLUG}\\reference\\{v}" for v in views]},
        "face_embedding_ref": f"assets\\personas\\{SLUG}\\reference\\neutral.png",
    }), encoding="utf-8")
    return kit_file


def _kit(session):
    p = session.exec(select(Persona).where(Persona.slug == SLUG)).first()
    assert p is not None
    return session.exec(select(IdentityKit).where(IdentityKit.persona_id == p.id)).first()


def test_normalize_windows_paths_and_reject_unsafe(db_init, tmp_path):
    root = tmp_path / "project"
    ref = root / "assets" / "p" / "reference" / "front.png"
    ref.parent.mkdir(parents=True)
    ref.write_bytes(b"x")
    assert normalize_project_ref("assets\\p\\reference\\front.png", root=root) == \
        "assets/p/reference/front.png"
    for bad in ["../secret.png", str(root / "seed.png"), "assets/p/missing.png", ""]:
        with pytest.raises(RefError):
            normalize_project_ref(bad, root=root)


def test_import_uses_disk_refs_and_audits(db_init, tmp_path):
    root = tmp_path / "project"
    _prepare(root)
    with Session(get_engine()) as s:
        res = import_kit_refs(s, SLUG, root=root)
        s.commit()
    assert res["status"] == "imported"
    assert res["views"][0] == f"assets/personas/{SLUG}/reference/front.png"
    with Session(get_engine()) as s:
        kit = _kit(s)
        assert kit.canonical_refs["views"] == res["views"]
        assert kit.face_embedding_ref.endswith("/neutral.png")
        assert verify_chain(s)[0] is True


def test_import_is_idempotent(db_init, tmp_path):
    root = tmp_path / "project"
    _prepare(root)
    from app.db import get_engine
    with Session(get_engine()) as s:
        assert import_kit_refs(s, SLUG, root=root)["status"] == "imported"
        s.commit()
    with Session(get_engine()) as s:
        assert import_kit_refs(s, SLUG, root=root)["status"] == "unchanged"


def test_import_refuses_to_overwrite_other_refs(db_init, tmp_path):
    root = tmp_path / "project"
    _prepare(root)
    from app.db import get_engine
    with Session(get_engine()) as s:
        kit = _kit(s)
        kit.canonical_refs = {"views": ["assets/other/front.png"]}
        # Existing refs count as evidence even when their file is missing;
        # they must never be silently overwritten by the importer.
        res = import_kit_refs(s, SLUG, root=root)
        assert res["status"] == "conflict"
        (root / "assets" / "other").mkdir(parents=True)
        (root / "assets" / "other" / "front.png").write_bytes(b"x")
        res = import_kit_refs(s, SLUG, root=root)
        assert res["status"] == "conflict"
        res = import_kit_refs(s, SLUG, root=root, force=True)
        assert res["status"] == "imported"
        s.commit()


def test_missing_kit_file_and_unknown_persona(db_init, tmp_path):
    root = tmp_path / "project"
    from app.db import get_engine
    with Session(get_engine()) as s:
        assert import_kit_refs(s, SLUG, root=root)["status"] == "skipped"
        assert import_kit_refs(s, "does-not-exist", root=root)["status"] == "skipped"


def test_matrix_summary_requires_real_embedder_and_existing_shots(tmp_path):
    mdir = tmp_path / "assets" / "personas" / SLUG / "matrix"
    mdir.mkdir(parents=True)
    payload = {
        "matrix_pass": True, "passed": 12, "threshold": 0.62,
        "embedder": "insightface-buffalo_l", "scored_at": "2026-11-29T00:00:00Z",
        "scores": [{"shot": f"shot_{i:02d}.png", "verdict": "pass"} for i in range(1, 13)],
    }
    for shot in payload["scores"]:
        (mdir / shot["shot"]).write_bytes(b"png")
    (mdir / "scores.json").write_text(json.dumps(payload), encoding="utf-8")
    ok = read_matrix_summary(SLUG, root=tmp_path)
    assert ok["matrix_pass"] is True and ok["shots"] == 12

    payload["embedder"] = "phash-fallback"
    (mdir / "scores.json").write_text(json.dumps(payload), encoding="utf-8")
    assert read_matrix_summary(SLUG, root=tmp_path)["matrix_pass"] is False

    payload["embedder"] = "insightface-buffalo_l"
    (mdir / "scores.json").write_text(json.dumps(payload), encoding="utf-8")
    (mdir / "shot_01.png").unlink()
    summary = read_matrix_summary(SLUG, root=tmp_path)
    assert summary["matrix_pass"] is False and summary["missing_files"] == ["shot_01.png"]


def test_matrix_certification_is_pinned_to_kit_model_hash(tmp_path):
    """A matrix must not certify an identity kit whose checkpoint hash is empty or changed."""
    mdir = tmp_path / "assets" / "personas" / SLUG / "matrix"
    mdir.mkdir(parents=True)
    payload = {
        "matrix_pass": True, "passed": 12, "threshold": 0.62,
        "embedder": "insightface-buffalo_l", "model_hash": "sha256:abc123",
        "scores": [{"shot": f"shot_{i:02d}.png", "verdict": "pass"} for i in range(1, 13)],
    }
    for shot in payload["scores"]:
        (mdir / shot["shot"]).write_bytes(b"png")
    scores_file = mdir / "scores.json"
    scores_file.write_text(json.dumps(payload), encoding="utf-8")

    good = read_matrix_summary(SLUG, root=tmp_path, kit_model_hash="sha256:abc123")
    assert good is not None and good["matrix_pass"] is True
    empty = read_matrix_summary(SLUG, root=tmp_path, kit_model_hash="")
    assert empty is not None and empty["matrix_pass"] is False and "model hash missing" in empty["reason"]
    changed = read_matrix_summary(SLUG, root=tmp_path, kit_model_hash="sha256:def456")
    assert changed is not None and changed["matrix_pass"] is False and changed["model_hash_verified"] is False
    assert "differs" in changed["reason"]
