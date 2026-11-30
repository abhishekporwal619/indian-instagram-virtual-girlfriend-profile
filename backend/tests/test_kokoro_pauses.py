"""Pause handling in the Kokoro service.

Kokoro pads each clause with ~0.6-0.9 s of its own trailing silence. Appending a pause
block on top of that produced 1.3 s of dead air between sentences, which the user heard
as "the gaps between words don't sound natural, a little big like a pause". The service
now trims each clause and inserts exactly one measured pause; these tests pin that.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
SR = 24000


@pytest.fixture(scope="module")
def svc():
    path = ROOT / "scripts" / "kokoro_server.py"
    spec = importlib.util.spec_from_file_location("kokoro_server_under_test", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _speech(seconds: float = 0.5, amp: float = 0.2) -> np.ndarray:
    return np.full(int(SR * seconds), amp, dtype=np.float32)


def test_trim_strips_inherited_padding(svc):
    padded = np.concatenate([
        np.zeros(SR, dtype=np.float32),        # 1 s lead
        _speech(0.5),                          # 0.5 s speech
        np.zeros(int(SR * 0.9), np.float32),   # 0.9 s tail, as Kokoro emits
    ])
    trimmed = svc._trim_silence(padded, SR)
    assert 0.5 * SR <= trimmed.size <= 0.62 * SR, f"trimmed to {trimmed.size / SR:.2f}s"


def test_trim_leaves_a_short_clip_alone(svc):
    short = np.zeros(100, dtype=np.float32)
    assert svc._trim_silence(short, SR).size == short.size


def test_pauses_are_conversational_not_stalled(svc):
    for stop, pause in svc.PAUSE_AFTER.items():
        assert 0.2 <= pause <= 0.4, f"{stop!r} -> {pause}s is outside the natural band"
    assert svc.PAUSE_AFTER["?"] > svc.PAUSE_AFTER["."], "questions should breathe slightly more"


def test_join_budget_matches_one_pause_per_clause(svc):
    """Sentence gap = trim slack + one pause, never trim slack + pause + more silence."""
    worst = max(svc.PAUSE_AFTER.values()) * svc.MOODS["soft"][1] * svc.PAUSE_MUL
    assert worst <= 0.55, f"soft mood gap would be {worst:.2f}s"


def test_lead_and_tail_are_tight(svc):
    assert svc.LEAD_S <= 0.1 and svc.TAIL_S <= 0.25