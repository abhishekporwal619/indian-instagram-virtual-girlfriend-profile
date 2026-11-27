"""Shared test fixtures: hermetic temp DB/assets, no network, no real model calls."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from sqlmodel import Session, select

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))


@pytest.fixture(autouse=True, scope="session")
def studio_env(tmp_path_factory):
    root = tmp_path_factory.mktemp("studio")
    os.environ["STUDIO_DB_PATH"] = str(root / "studio.db")
    os.environ["STUDIO_ASSETS_DIR"] = str(root / "assets")
    os.environ["STUDIO_MODELS_DIR"] = str(root / "models")
    os.environ["STUDIO_DRY_RUN"] = "true"
    os.environ["STUDIO_FEATURE_VIDEO"] = "false"
    # The deterministic pHash fallback is opt-in in production. The hermetic suite
    # explicitly enables it so tests stay offline; test_st15_edit_lineage.py also
    # verifies the fail-closed path when the flag is absent.
    os.environ["STUDIO_ALLOW_HASH_EMBEDDER"] = "1"

    from app.config import reload_settings

    reload_settings()
    yield root
    reload_settings()


@pytest.fixture()
def db_init(studio_env):
    """Fresh DB per test so state never leaks between tests."""
    from sqlmodel import SQLModel

    from app.db import get_engine, init_db

    SQLModel.metadata.drop_all(get_engine())
    init_db()
    from app.main import seed_personas

    seed_personas()
    # Keep the suite hermetic: no test should accidentally read the real persona artwork
    # shipped under <project>/assets. Tests that need a reference create their own.
    from app.models import IdentityKit

    with Session(get_engine()) as s:
        for k in s.exec(select(IdentityKit)).all():
            k.canonical_refs = {}
            k.face_embedding_ref = ""
            s.add(k)
        s.commit()
    return studio_env


@pytest.fixture()
def persona(db_init):
    from sqlmodel import Session, select

    from app.db import get_engine
    from app.models import Persona, IdentityKit

    with Session(get_engine()) as s:
        p = s.exec(select(Persona)).first()
        assert p is not None, "personas not seeded"
        yield p


@pytest.fixture()
def session_scope():
    from app.db import session_scope as _scope

    with _scope() as s:
        yield s
