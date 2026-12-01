"""Hinglish -> Devanagari transliteration (the bridge to the IndicF5 engine)."""

from __future__ import annotations

import pytest

from app.services import translit
from app.services.translit import devanagari_ratio, hinglish_to_devanagari


@pytest.mark.parametrize(
    ("hinglish", "expected"),
    [
        # dictionary path: the words chat actually contains
        ("Aaj mausam kitna accha hai na?", "आज मौसम कितना अच्छा है ना?"),
        ("Tumhe pata hai, mujhe tumhari yaad aati hai.",
         "तुम्हें पता है, मुझे तुम्हारी याद आती है."),
        ("Main soch rahi thi tum kab miloge.", "मैं सोच रही थी तुम कब मिलोगे."),
        ("Chalo thodi der baithte hain.", "चलो थोड़ी देर बैठते हैं."),
        ("Thak gayi hoon yaar.", "थक गई हूँ यार."),
        ("Kuch plan hai weekend ke liye?", "कुछ प्लान है वीकेंड के लिए?"),
    ],
)
def test_common_hinglish_lines_transliterate_word_exact(hinglish: str, expected: str) -> None:
    assert hinglish_to_devanagari(hinglish) == expected


def test_rules_handle_unknown_words():
    """Words outside the dictionary still land on real Devanagari, not Latin."""
    out = hinglish_to_devanagari("Vishwakarma nagar mein naya dhaba khula")
    assert devanagari_ratio(out) == 1.0
    assert "नगर" in out  # "nagar" via rules
    assert "में" in out


def test_word_final_vowels_are_long():
    # -a/-i/-u at the end of a romanised word are long in Hindi
    assert translit.word_to_devanagari("thoda") == "थोड़ा"
    assert translit.word_to_devanagari("kya") == "क्या"
    assert translit.word_to_devanagari("chhoti") == "छोटी"


def test_mixed_input_keeps_devanagari_untouched():
    src = "अरे tum aa gaye!"
    out = hinglish_to_devanagari(src)
    assert out.startswith("अरे ")
    assert devanagari_ratio(out) > 0.9


def test_pure_devanagari_passes_through_unchanged():
    src = "मैं सोच रही थी तुम कब मिलोगे।"
    assert hinglish_to_devanagari(src) == src


def test_empty_and_punctuation_only():
    assert hinglish_to_devanagari("") == ""
    assert hinglish_to_devanagari("...!?") == "...!?"


def test_english_loanwords_use_their_usual_spelling():
    assert "कॉफ़ी" in hinglish_to_devanagari("chalo coffee peete hain")
    assert "ऑफ़िस" in hinglish_to_devanagari("office mein kaam hai")


def test_devanagari_ratio():
    assert devanagari_ratio("मैं ठीक हूँ") == 1.0
    assert devanagari_ratio("main theek hoon") == 0.0
    assert devanagari_ratio("") == 0.0