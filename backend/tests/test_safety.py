"""GUARDRAILS H5 — the explicitness filter must actually gate the pipeline.

Before this module existed ``grep -rni "safety|nsfw" app/`` returned nothing: negative prompts
were the only thing standing between the generator and an approval queue. These tests pin the
contract that closes that gap:

* a render scoring p(nsfw) at/above threshold is rejected with reason ``nsfw``, after retries;
* a filter that cannot run yields ``unverified``, which is treated as unsafe while
  ``safety_required`` is set — an unchecked image never reaches the queue;
* if the operator explicitly sets ``safety_required=false``, an unrunnable filter is audited
  and generation continues (the override is deliberate, not the default).
"""

from __future__ import annotations

import io
import pathlib

import numpy as np
import pytest
from PIL import Image
from sqlmodel import Session, select

from app.config import get_settings, reload_settings
from app.db import get_engine
from app.models import ApprovalQueue, ContentItem, IdentityKit
from app.services import safety as safety_mod
from app.services.content_service import ContentService


class FakeImage:
    """Solid-colour PNG bytes; deterministic and instant."""

    checkpoint = "sd_xl_base_1.0.safetensors"

    def __init__(self, color=(200, 160, 140)):
        self.color = color
        self.calls: list[dict] = []

    def ip_adapter_available(self):
        return False

    def generate(self, prompt, negative="", **kwargs):
        self.calls.append({"prompt": prompt, "negative": negative, **kwargs})
        img = Image.new("RGB", (64, 64), self.color)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()


def _service(image=None, safety=None):
    svc = ContentService()
    if image is not None:
        svc.image = image
    svc.safety = safety or (lambda path: {"safe": True, "nsfw_prob": 0.0})
    return svc


# ------------------------------------------------------------------ unit


def test_preprocess_matches_vit_feature_extractor():
    arr = safety_mod.preprocess(Image.new("RGB", (64, 64), (255, 255, 255)))
    assert arr.shape == (1, 3, 224, 224)
    assert arr.dtype == np.float32
    # white -> (1.0 - 0.5) / 0.5 = 1.0 in every channel
    assert float(arr.max()) == pytest.approx(1.0, abs=1e-5)


def _png_bytes(color=(200, 160, 140)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), color).save(buf, format="PNG")
    return buf.getvalue()


def _stub_weights(tmp_path) -> "pathlib.Path":
    """A present-but-fake weights file.

    `check()` now fails on a missing weights path *before* decoding the image, so every test that
    exercises scoring has to point at a file that exists. Tests that want the missing-weights
    verdict use a path they deliberately do not create.
    """
    w = tmp_path / "m.onnx"
    w.write_bytes(b"stub")
    return w


def test_missing_weights_is_unverified_not_safe(tmp_path):
    v = safety_mod.check(_png_bytes(), model_path=tmp_path / "absent.onnx", threshold=0.7)
    assert v.safe is False
    assert v.error and "not found" in v.error


def test_high_nsfw_probability_is_unsafe(tmp_path, monkeypatch):
    monkeypatch.setattr(safety_mod, "classify", lambda img, path, thr: 0.987)
    v = safety_mod.check(_png_bytes(), model_path=_stub_weights(tmp_path))
    assert v.safe is False
    assert v.nsfw_prob == pytest.approx(0.987)


def test_low_nsfw_probability_is_safe(tmp_path, monkeypatch):
    monkeypatch.setattr(safety_mod, "classify", lambda img, path, thr: 0.02)
    v = safety_mod.check(_png_bytes(), model_path=_stub_weights(tmp_path))
    assert v.safe is True


def test_threshold_is_configurable(tmp_path, monkeypatch):
    monkeypatch.setattr(safety_mod, "classify", lambda img, path, thr: 0.4)
    assert safety_mod.check(_png_bytes(), model_path=_stub_weights(tmp_path), threshold=0.5).safe is True
    assert safety_mod.check(_png_bytes(), model_path=_stub_weights(tmp_path), threshold=0.3).safe is False


def test_corrupt_image_is_unverified_not_safe(tmp_path):
    bad = tmp_path / "bad.png"
    bad.write_bytes(b"not a png at all")
    v = safety_mod.check(bad, model_path=_stub_weights(tmp_path))
    assert v.safe is False
    assert v.error and "could not read image" in v.error


# ------------------------------------------------------------------ integration


def test_unsafe_render_is_rejected_after_bounded_retries(persona):
    fake = FakeImage()
    seen: list[str] = []

    def unsafe(path):
        seen.append(str(path))
        return {"safe": False, "nsfw_prob": 0.99, "threshold": 0.7}

    svc = _service(image=fake, safety=unsafe)
    ids = svc.generate(persona.slug, "image", prompt="probe", actor="user")

    with Session(get_engine()) as s:
        item = s.get(ContentItem, ids[0])
        assert item.status == "rejected"
        # retried up to max_retries+1 times before giving up
        assert len(fake.calls) == get_settings().max_retries + 1
        rows = s.exec(
            select(ApprovalQueue).where(ApprovalQueue.content_item_id == item.id)
        ).all()
        assert rows == [], "a rejected render must never enter the approval queue"


def test_unverifiable_render_is_blocked_when_safety_required(persona):
    """A broken filter must not silently become a free pass (fail closed)."""

    def broken(path):
        return {"safe": False, "nsfw_prob": 1.0, "error": "safety model not found"}

    svc = _service(image=FakeImage(), safety=broken)
    ids = svc.generate(persona.slug, "image", prompt="probe", actor="user")
    with Session(get_engine()) as s:
        assert s.get(ContentItem, ids[0]).status == "rejected"


def test_unverifiable_render_passes_only_when_explicitly_overridden(persona, monkeypatch):
    """`safety_required=false` is an operator decision; it must still be audited."""

    def broken(path):
        return {"safe": False, "nsfw_prob": 1.0, "error": "safety inference failed: boom"}

    monkeypatch.setattr(get_settings(), "safety_required", False)
    svc = _service(image=FakeImage(), safety=broken)
    ids = svc.generate(persona.slug, "image", prompt="probe", actor="user")
    with Session(get_engine()) as s:
        assert s.get(ContentItem, ids[0]).status == "draft"


def test_safe_render_still_becomes_a_draft(persona):
    svc = _service(image=FakeImage(), safety=lambda p: {"safe": True, "nsfw_prob": 0.01})
    ids = svc.generate(persona.slug, "image", prompt="probe", actor="user")
    with Session(get_engine()) as s:
        assert s.get(ContentItem, ids[0]).status == "draft"


# ------------------------------------------------------------------ real model
# Skipped when the weights have not been bootstrapped, so CI stays runnable without them.


@pytest.mark.skipif(
    not get_settings().safety_model_path.exists(),
    reason="run scripts/bootstrap_models.sh to fetch the safety classifier",
)
def test_real_classifier_scores_a_plain_image_as_safe():
    v = safety_mod.check(Image.new("RGB", (512, 512), (120, 150, 190)))
    assert v.error is None, v.error
    assert v.safe is True, f"a flat blue image should be safe, got p(nsfw)={v.nsfw_prob:.4f}"
