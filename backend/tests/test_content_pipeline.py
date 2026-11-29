"""Content pipeline: generate → score → label → draft. Uses fakes; no network."""

from __future__ import annotations

import io
from pathlib import Path as _P

import pytest
from PIL import Image
from sqlmodel import Session, select

from app.db import get_engine
from app.models import ContentItem, IdentityKit
from app.services.content_service import ContentService, PipelineError


class FakeText:
    def __init__(self, reply="A quiet, honest caption."):
        self.reply = reply
        self.calls = []

    def generate(self, system, prompt, **kwargs):
        self.calls.append((system, prompt))
        return f"{self.reply}\n\nI'm an AI-generated character — fictional, openly labeled."


class FakeImage:
    checkpoint = "test-sdxl"

    def __init__(self, color=(200, 120, 60), ip_adapter=False):
        self.color = color
        self.calls = []
        self._ip_adapter = ip_adapter

    def ip_adapter_available(self):
        return self._ip_adapter

    def generate(self, prompt, negative, **kwargs):
        self.calls.append({"prompt": prompt, "negative": negative, **kwargs})
        img = Image.new("RGB", (64, 64), self.color)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()


def _service(text=None, image=None, safety=None):
    svc = ContentService()
    if text is not None:
        svc.text = text
    if image is not None:
        svc.image = image
    # Default: permissive stub so the existing suite never touches the real 87 MB classifier.
    svc.safety = safety or (lambda path: {"safe": True, "nsfw_prob": 0.0})
    return svc


def test_text_pipeline_creates_draft(persona):
    fake = FakeText()
    svc = _service(text=fake)
    ids = svc.generate(persona.slug, "caption", prompt="the 6 am market run", actor="user")
    assert len(ids) == 1
    with Session(get_engine()) as s:
        item = s.get(ContentItem, ids[0])
        assert item.kind == "caption"
        assert item.status == "draft"
        assert item.disclosure is True
        assert "AI-generated" in item.caption
        assert len(fake.calls) == 1


def test_image_pipeline_labels_and_scores(persona):
    fake = FakeImage()
    svc = _service(text=FakeText(), image=fake)
    ids = svc.generate(persona.slug, "image", prompt="at the stove", actor="user")
    assert len(ids) == 1
    with Session(get_engine()) as s:
        item = s.get(ContentItem, ids[0])
        assert item.kind == "image"
        assert item.status == "draft"
        assert item.consistency_score is None  # D5: unmeasured without a reference
        assert item.detail.get("consistency") == "unscored_no_reference"
        assert item.seed == fake.calls[0]["seed"]
        assert item.payload_path
        assert item.disclosure is True


def test_image_pipeline_prefers_ip_adapter_when_available(persona, studio_env):
    """With the node loaded and a rendered anchor, generation must be face-conditioned."""
    from PIL import Image as _Img

    ref = _P(studio_env) / "assets" / "personas" / persona.slug / "reference"
    ref.mkdir(parents=True, exist_ok=True)
    _Img.new("RGB", (32, 32), (180, 140, 100)).save(ref / "front.png")
    with Session(get_engine()) as s:
        kit = s.exec(select(IdentityKit).where(IdentityKit.persona_id == persona.id)).first()
        kit.canonical_refs = {"views": [str(ref / "front.png")]}
        s.add(kit)
        s.commit()

    fake = FakeImage(ip_adapter=True)
    svc = _service(text=FakeText(), image=fake)
    ids = svc.generate(persona.slug, "image", prompt="at the stove", actor="user")
    assert len(ids) == 1
    call = fake.calls[0]
    assert call["identity_mode"] == "ip_adapter"
    assert call["reference_path"].stem == "front"


def test_image_retry_then_reject_below_threshold(persona):
    """With a reference image present, a mismatching render must retry and then reject."""
    with Session(get_engine()) as s:
        kit = s.exec(select(IdentityKit).where(IdentityKit.persona_id == persona.id)).first()
    # create a reference image that the fake output cannot match
    import pathlib

    from app.config import get_settings

    refs = get_settings().assets_dir / "test_reference"
    refs.mkdir(parents=True, exist_ok=True)
    class NoisyImage:
        checkpoint = "test-sdxl"
        calls = []

        def __init__(self, seed):
            self.seed = seed

        def ip_adapter_available(self):
            return False

        def generate(self, prompt, negative, **kwargs):
            self.calls.append({"prompt": prompt, "negative": negative, **kwargs})
            import numpy as np

            rng = np.random.default_rng(self.seed)
            arr = rng.integers(0, 256, (64, 64, 3), dtype=np.uint8)
            buf = io.BytesIO()
            Image.fromarray(arr).save(buf, format="PNG")
            return buf.getvalue()

    import numpy as np

    rng = np.random.default_rng(1234)
    Image.fromarray(rng.integers(0, 256, (64, 64, 3), dtype=np.uint8)).save(refs / "neutral.png")
    with Session(get_engine()) as s:
        kit = s.exec(select(IdentityKit).where(IdentityKit.persona_id == persona.id)).first()
        kit.canonical_refs = {"views": [str(refs / "neutral.png")]}
        s.add(kit)
        s.commit()

    fake = NoisyImage(999)
    svc = _service(text=FakeText(), image=fake)
    ids = svc.generate(persona.slug, "image", prompt="mismatch", actor="user")
    with Session(get_engine()) as s:
        item = s.get(ContentItem, ids[0])
        # deterministic phash mismatch → below threshold → rejected after bounded retries
        assert item.status == "rejected"
        assert len(fake.calls) > 1  # it retried


def test_project_relative_refs_are_resolved(persona):
    """canonical_refs are stored project-root-relative; scoring must still resolve them.

    Regression: scoring used to open them relative to cwd, silently find nothing, and return
    0.0 — which looked exactly like a drifted render and rejected every image after 4 retries.
    """
    from app.config import PROJECT_ROOT

    src = PROJECT_ROOT / "assets" / "personas" / persona.slug / "reference" / "front.png"
    assert src.exists(), "real anchor must exist for this regression test"

    class RealFace(FakeImage):
        def ip_adapter_available(self):
            return False

        def generate(self, prompt, negative, **kwargs):
            self.calls.append({"prompt": prompt, "negative": negative, **kwargs})
            return src.read_bytes()

    rel = f"assets/personas/{persona.slug}/reference/front.png"
    with Session(get_engine()) as s:
        kit = s.exec(select(IdentityKit).where(IdentityKit.persona_id == persona.id)).first()
        kit.canonical_refs = {"views": [rel]}
        s.add(kit)
        s.commit()

    fake = RealFace()
    svc = _service(text=FakeText(), image=fake)
    ids = svc.generate(persona.slug, "image", prompt="probe", actor="user")
    with Session(get_engine()) as s:
        item = s.get(ContentItem, ids[0])
        assert item.status == "draft"
        assert item.consistency_score is not None and item.consistency_score > 0.9


def test_faceless_render_is_rejected_not_crashed(persona, monkeypatch):
    """Rubric §1: no face in the render -> retry, then reject with reason no_face."""
    from app.config import PROJECT_ROOT
    from app.services import content_service as cs

    class FaceLess(FakeImage):
        def ip_adapter_available(self):
            return False

    class RaisingEmbedder:
        name = "raising"

        def embed(self, path):
            raise cs.EmbeddingError(f"no face detected in {path}")

    monkeypatch.setattr(cs, "get_embedder", lambda: RaisingEmbedder())

    rel = f"assets/personas/{persona.slug}/reference/front.png"
    assert (PROJECT_ROOT / rel).exists()
    with Session(get_engine()) as s:
        kit = s.exec(select(IdentityKit).where(IdentityKit.persona_id == persona.id)).first()
        kit.canonical_refs = {"views": [rel]}
        s.add(kit)
        s.commit()

    fake = FaceLess()
    svc = _service(text=FakeText(), image=fake)
    ids = svc.generate(persona.slug, "image", prompt="probe", actor="user")
    with Session(get_engine()) as s:
        item = s.get(ContentItem, ids[0])
        assert item.status == "rejected"
        assert len(fake.calls) > 1  # it retried rather than raising


def test_seeds_are_prompt_salted_and_retry_shifted(persona):
    """Different scenes get different seeds; a retry of the same scene shifts by jitter."""
    from app.services.content_service import _seed_for

    with Session(get_engine()) as s:
        kit = s.exec(select(IdentityKit).where(IdentityKit.persona_id == persona.id)).first()
    a = _seed_for(kit, 0, salt="market run")
    b = _seed_for(kit, 0, salt="filter coffee")
    assert a != b, "batch items must not share one noise seed"
    # deterministic
    assert _seed_for(kit, 0, salt="market run") == a
    # retries of the same item still move predictably
    stride = int((kit.seed_policy or {}).get("jitter", 1))
    assert _seed_for(kit, 1, salt="market run") - a == stride


def test_video_disabled_by_default(persona):
    svc = _service(text=FakeText(), image=FakeImage())
    with pytest.raises(PipelineError, match="video module is disabled"):
        svc.generate(persona.slug, "video")


def test_kill_switch_halts(persona):
    from app.config import get_settings

    old = get_settings().global_kill_switch
    get_settings().global_kill_switch = True
    try:
        svc = _service(text=FakeText(), image=FakeImage())
        with pytest.raises(PipelineError):
            svc.generate(persona.slug, "caption")
    finally:
        get_settings().global_kill_switch = old
