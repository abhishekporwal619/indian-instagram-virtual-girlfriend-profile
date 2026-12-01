"""Staging-only provenance and rejection-reason reporting.

Two defects this pins down:

1. ``is_staging`` used to read only ``detail["staging_only"]``. Blender renders written
   before that key existed carry only their provenance, so they read as ordinary persona
   media — approvable and publishable in violation of R10. Provenance now counts.
2. The Content view could only ever say "rejected": the API did not export a reason.
   These cases fix the wording the operator sees for each shape of rejection.
"""
import json

from app.api.core import _content_out, _is_staging_detail, _rejection_reason
from app.models import ContentItem
from app.services.approval import is_staging

# --- provenance -------------------------------------------------------------

BLENDER_CURRENT = {"source": "blender", "scene": "studio_card", "staging_only": True,
                   "persona_media": False, "gate_passed": True}
BLENDER_LEGACY = {"source": "blender", "scene": "studio_card", "raw_render":
                  "assets\\blender\\rendered\\studio_card_20261128T062827Z_0001.png",
                  "gate_passed": True, "approval_required": True}
ORDINARY = {"source": "comfy", "seed": 1}


def test_staging_flag_is_honoured():
    assert is_staging(ContentItem(id="a", detail=BLENDER_CURRENT)) is True


def test_legacy_blender_render_is_still_staging():
    # No `staging_only` key — provenance is all there is to go on.
    assert is_staging(ContentItem(id="a", detail=BLENDER_LEGACY)) is True


def test_raw_render_path_alone_marks_staging():
    assert is_staging(ContentItem(id="a", detail={"raw_render": "x.png"})) is True


def test_ordinary_persona_media_is_not_staging():
    assert is_staging(ContentItem(id="a", detail=ORDINARY)) is False
    assert is_staging(ContentItem(id="a", detail={})) is False
    assert is_staging(ContentItem(id="a", detail=None)) is False


def test_string_detail_is_parsed_and_garbage_is_not_staging():
    assert is_staging(ContentItem(id="a", detail='{"source": "blender"}')) is True
    assert is_staging(ContentItem(id="a", detail="not json")) is False


def test_api_badge_agrees_with_the_gate():
    for detail in (BLENDER_CURRENT, BLENDER_LEGACY, ORDINARY, {}, None):
        assert _is_staging_detail(detail) is is_staging(
            ContentItem(id="a", detail=detail))


# --- rejection reasons ------------------------------------------------------

def test_gate_rejection_names_the_rules():
    detail = {"gate_result": {"passed": False,
                              "violations": ["missing_disclosure", "dark_pattern_detected"],
                              "rules_failed": ["DisclosureRule", "DarkPatternRule"]}}
    assert _rejection_reason(detail) == (
        "content gate: missing_disclosure, dark_pattern_detected")


def test_render_time_gate_rejection_says_the_rules_are_unavailable():
    # The renderer hashed the violations into the audit payload; they cannot be read back.
    reason = _rejection_reason(BLENDER_LEGACY | {"gate_passed": False})
    assert reason is not None
    assert "content gate" in reason and "hashed" in reason


def test_consistency_and_dedupe_reasons():
    assert _rejection_reason(
        {"dedupe": "near_duplicate"}) == "near-duplicate of an already published item"
    assert _rejection_reason({"consistency": "below_threshold", "score": 0.41,
                              "threshold": 0.5}) == "consistency 0.410 below threshold 0.5"
    assert _rejection_reason(
        {"consistency": "unscored_no_reference"}) == (
        "not scored — the persona has no canonical reference to score against")


def test_empty_detail_yields_no_reason():
    assert _rejection_reason({}) is None
    assert _rejection_reason({"paired_from": "abc"}) is None


# --- what the API reports ----------------------------------------------------

def test_reason_is_reported_only_while_the_item_is_rejected():
    detail = {"gate_result": {"passed": False, "violations": ["missing_disclosure"]}}
    rejected = ContentItem(id="a", kind="image", status="rejected", detail=detail)
    assert _content_out(rejected)["rejection_reason"] == "content gate: missing_disclosure"

    # Same detail, but the item was approved later: a shipped row must not carry a
    # rejection reason, or the Content view marks it red.
    approved = ContentItem(id="a", kind="image", status="approved", detail=detail)
    assert _content_out(approved)["rejection_reason"] is None


def test_content_out_badges_a_legacy_render_as_staging_only():
    item = ContentItem(id="a", kind="image", status="rejected", detail=BLENDER_LEGACY)
    out = _content_out(item)
    assert out["staging_only"] is True
    # Detail itself stays out of the response: it can hold paths and internals.
    assert "detail" not in out
    json.dumps(out)  # response must remain JSON-serialisable
