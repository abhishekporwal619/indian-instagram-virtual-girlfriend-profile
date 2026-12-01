"""Romanised Hinglish -> Devanagari, for engines that only speak Devanagari.

IndicF5 is trained on Devanagari only: handed ``Aaj mausam kitna accha hai`` it renders an
English-ish babble, but handed ``आज मौसम कितना अच्छा है`` it is word-exact. So a Hinglish
line has to be transliterated before it reaches that engine.

Two layers, in order:

1. ``WORDS`` — a curated dictionary of the words that actually show up in Hinglish chat
   (``hai`` is है, never हई; ``mein`` is में, never मेइन). Rules alone cannot get these
   right, and they are the majority of tokens in a real sentence.
2. ``_rules`` — a deterministic Devanagari transliterator for anything not in the
   dictionary: longest-match consonant digraphs, matras, virama for clusters, and
   independent vowel forms at word start.

Nothing here is a general-purpose ITRANS/Harvard-Kyoto implementation. It targets the
casual romanisation people type (``kaise ho yaar``), and it deliberately leaves
already-Devanagari text untouched so mixed input is safe.
"""

from __future__ import annotations

import re

# --------------------------------------------------------------------------------------
# 1. Curated vocabulary (lower-case). Grouped by part of speech so additions stay tidy.
# --------------------------------------------------------------------------------------
_W = {
    # pronouns / possessives
    "main": "मैं", "mai": "मैं", "mein": "में", "me": "मे", "mera": "मेरा", "meri": "मेरी",
    "mere": "मेरे", "mujhe": "मुझे", "mujhko": "मुझको", "hum": "हम", "humara": "हमारा",
    "humari": "हमारी", "aap": "आप", "ap": "आप", "aapka": "आपका", "aapki": "आपकी",
    "aapke": "आपके", "tum": "तुम", "tumhara": "तुम्हारा", "tumhari": "तुम्हारी",
    "tumhe": "तुम्हें", "tumko": "तुमको", "tu": "तू", "tera": "तेरा", "teri": "तेरी",
    "tere": "तेरे", "tujhe": "तुझे", "wo": "वो", "voh": "वो", "woh": "वो", "ye": "ये",
    "yeh": "यह", "yah": "यह", "uska": "उसका", "uski": "उसकी", "uske": "उसके",
    "unka": "उनका", "inki": "इनकी", "iska": "इसका", "iski": "इसकी", "iske": "इसके",
    "koi": "कोई", "koyi": "कोई", "kuch": "कुछ", "kuchh": "कुछ", "sab": "सब", "sabhi": "सभी",
    "apna": "अपना", "apni": "अपनी", "apne": "अपने", "khud": "खुद", "khudh": "खुद",
    # particles / verbs
    "hai": "है", "hain": "हैं", "hainn": "हैं", "ha": "हाँ", "haan": "हाँ", "han": "हाँ",
    "nahi": "नहीं", "nahin": "नहीं", "nai": "नहीं", "na": "ना", "bhi": "भी", "to": "तो",
    "toh": "तो", "hi": "ही", "hii": "ही", "ab": "अब", "abhi": "अभी", "phir": "फिर",
    "fir": "फिर", "aur": "और", "ya": "या", "par": "पर", "pr": "पर", "lekin": "लेकिन",
    "magar": "मगर", "kyun": "क्यों", "kyu": "क्यों", "kyon": "क्यों", "kaise": "कैसे",
    "kaisa": "कैसा", "kaisi": "कैसी", "kya": "क्या", "kab": "कब", "kahan": "कहाँ",
    "kahaan": "कहाँ", "kaun": "कौन", "kitna": "कितना", "kitni": "कितनी", "kitne": "कितने",
    "kaafi": "काफ़ी", "bahut": "बहुत", "bohot": "बहुत", "bhot": "बहुत", "thoda": "थोड़ा",
    "thodi": "थोड़ी", "thode": "थोड़े", "zyada": "ज़्यादा", "jyada": "ज़्यादा",
    "sirf": "सिर्फ़", "bas": "बस", "bas2": "बस", "ek": "एक", "do": "दो", "teen": "तीन",
    "chaar": "चार", "paanch": "पाँच", "das": "दस", "sau": "सौ",
    "karo": "करो", "karna": "करना", "karti": "करती", "karta": "करता", "karte": "करते",
    "karenge": "करेंगे", "karunga": "करूँगा", "karungi": "करूँगी", "kiya": "किया",
    "kijiye": "कीजिए", "kar": "कर", "karne": "करने", "karra": "कर रहा",
    "chalo": "चलो", "chalein": "चलें", "chal": "चल", "chalte": "चलते", "chalti": "चलती",
    "aao": "आओ", "aaja": "आजा", "aajao": "आ जाओ", "aayi": "आई", "aaya": "आया",
    "aaye": "आए", "aayegi": "आएगी", "aayega": "आएगा", "jao": "जाओ", "jata": "जाता",
    "jaati": "जाती", "gaya": "गया", "gayi": "गई", "gaye": "गए",
    "bolo": "बोलो", "bolna": "बोलना", "bolti": "बोलती", "bola": "बोला", "suno": "सुनो",
    "suno2": "सुनो", "sunna": "सुनना", "sunta": "सुनता", "dekho": "देखो", "dekh": "देख",
    "dekha": "देखा", "dekhi": "देखी", "dekhna": "देखना", "samjho": "समझो",
    "samjha": "समझा", "samajh": "समझ", "jaanta": "जानता", "jaanti": "जानती",
    "jaanta2": "जानता", "pata": "पता", "chahiye": "चाहिए", "chahta": "चाहता",
    "chahti": "चाहती", "chahte": "चाहते", "lagta": "लगता", "lagti": "लगती",
    "lagta2": "लगता", "milte": "मिलते", "milta": "मिलता", "milti": "मिलती",
    "mile": "मिले", "milenge": "मिलेंगे", "milte2": "मिलते", "raha": "रहा",
    "rahi": "रही", "rahe": "रहे", "rahta": "रहता", "rahti": "रहती", "rahenge": "रहेंगे",
    "soch": "सोच", "socha": "सोचा", "sochti": "सोचती", "sochta": "सोचता",
    "sochti2": "सोचती", "jaan": "जान", "jaano": "जानो", "batao": "बताओ",
    "batana": "बताना", "bata": "बता", "baat": "बात", "baatein": "बातें",
    "baaton": "बातों", "baat2": "बात", "pasand": "पसंद", "yaad": "याद",
    "yaar": "यार", "dost": "दोस्त", "good": "गुड", "ok": "ओके",
    # nouns / adjectives people actually type
    "aaj": "आज", "kal": "कल", "parso": "परसों", "subah": "सुबह", "shaam": "शाम",
    "raat": "रात", "din": "दिन", "samay": "समय", "waqt": "वक़्त", "mausam": "मौसम",
    "ghar": "घर", "bahar": "बाहर", "andar": "अंदर", "paas": "पास", "door": "दूर",
    "saath": "साथ", "bina": "बिना", "sath": "साथ", "saamne": "सामने",
    "khana": "खाना", "khaana": "खाना", "chai": "चाय", "coffee": "कॉफ़ी",
    "pani": "पानी", "paani": "पानी", "kya2": "क्या", "namaaz": "नमाज़",
    "dil": "दिल", "zindagi": "ज़िंदगी", "jindagi": "ज़िंदगी", "pyaar": "प्यार",
    "pyar": "प्यार", "mohabbat": "मोहब्बत", "khushi": "खुशी", "dukhi": "दुखी",
    "accha": "अच्छा", "acha": "अच्छा", "achha": "अच्छा", "acchi": "अच्छी",
    "achhi": "अच्छी", "acche": "अच्छे", "bura": "बुरा", "badiya": "बढ़िया",
    "mast": "मस्त", "masti": "मस्ती", "pyaari": "प्यारी", "pyari": "प्यारी",
    "sundar": "सुंदर", "khubsurat": "खूबसूरत", "smart": "स्मार्ट",
    "chhota": "छोटा", "chhoti": "छोटी", "chhote": "छोटे", "chota": "छोटा",
    "choti": "छोटी", "chote": "छोटे", "bada": "बड़ा", "badi": "बड़ी", "bade": "बड़े",
    "ladki": "लड़की", "ladka": "लड़का", "bhai": "भाई", "didi": "दीदी",
    "behen": "बहन", "maa": "माँ", "papa": "पापा", "family": "फ़ैमिली",
    "kaam": "काम", "office": "ऑफ़िस", "school": "स्कूल", "college": "कॉलेज",
    "exam": "एग्ज़ाम", "padhai": "पढ़ाई", "padh": "पढ़", "padhna": "पढ़ना",
    "naukri": "नौकरी", "paisa": "पैसा", "paise": "पैसे", "kharcha": "खर्चा",
    "ghumna": "घूमना", "ghoom": "घूम", "ghoomna": "घूमना", "bazar": "बाज़ार",
    "film": "फ़िल्म", "movie": "मूवी", "gaana": "गाना", "gana": "गाना",
    "music": "म्यूज़िक", "song": "सॉन्ग", "phone": "फ़ोन", "mobile": "मोबाइल",
    "message": "मैसेज", "photo": "फ़ोटो", "selfie": "सेल्फ़ी", "video": "वीडियो",
    "mood": "मूड", "feel": "फ़ील", "time": "टाइम", "weekend": "वीकेंड",
    "plan": "प्लान", "dinner": "डिनर", "lunch": "लंच", "breakfast": "ब्रेकफ़ास्ट",
    "address": "एड्रेस", "problem": "प्रॉब्लम", "question": "क्वेश्चन",
    "answer": "आंसर", "sorry": "सॉरी", "please": "प्लीज़", "thanks": "थैंक्स",
    "thank": "थैंक", "you": "यू", "love": "लव", "miss": "मिस", "call": "कॉल",
    "party": "पार्टी", "happy": "हैप्पी", "sad": "सैड", "busy": "बिज़ी",
    "free": "फ़्री", "tired": "टायर्ड", "excited": "एक्साइटेड", "boring": "बोरिंग",
    "cute": "क्यूट", "beautiful": "ब्यूटीफ़ुल", "crazy": "क्रेज़ी", "best": "बेस्ट",
    "friend": "फ़्रेंड", "friends": "फ़्रेंड्स", "baby": "बेबी", "jaan2": "जान",
    "ji": "जी", "haan2": "हाँ", "hmm": "हम्म", "arre": "अरे", "arey": "अरे",
    "oye": "ओए", "wah": "वाह", "uff": "उफ़", "ohh": "ओह", "oh": "ओह",
    "matlab": "मतलब", "jaise": "जैसे", "wala": "वाला", "wali": "वाली",
    "wale": "वाले", "bana": "बना", "banaya": "बनाया", "banana": "बनाना",
    "lena": "लेना", "dena": "देना", "diya": "दिया", "liya": "लिया",
    "aana": "आना", "jaana": "जाना", "jana": "जाना", "baithe": "बैठे",
    "baitho": "बैठो", "baith": "बैठ", "utho": "उठो", "sota": "सोता",
    "baithte": "बैठते", "baithna": "बैठना", "baithti": "बैठती", "baithe": "बैठे",
    "uthna": "उठना", "uthi": "उठी", "haath": "हाथ", "haatho": "हाथों",
    "hoon": "हूँ", "hun": "हूँ", "hu": "हूँ", "hoon2": "हूँ", "thak": "थक",
    "thaki": "थकी", "tha": "था", "thi": "थी", "the": "थे", "thay": "थे",
    "hota": "होता", "hoti": "होती", "hote": "होते", "hua": "हुआ", "hui": "हुई",
    "hue": "हुए", "hoga": "होगा", "hogi": "होगी", "honge": "होंगे",
    "sona": "सोना", "soya": "सोया", "utha": "उठा", "ruk": "रुक", "ruko": "रुको",
    "chalo2": "चलो", "niklo": "निकलो", "nikal": "निकल", "aage": "आगे",
    "peeche": "पीछे", "upar": "ऊपर", "neeche": "नीचे", "yahan": "यहाँ",
    "wahan": "वहाँ", "idhar": "इधर", "udhar": "उधर", "jaldi": "जल्दी",
    "dhire": "धीरे", "dheere": "धीरे", "achanak": "अचानक", "hamesha": "हमेशा",
    "kabhi": "कभी", "roz": "रोज़", "aajkal": "आजकल", "pehle": "पहले",
    "baad": "बाद", "tak": "तक", "se": "से", "ka": "का", "ki": "की", "ke": "के",
    "ko": "को", "ne": "ने", "me": "मे", "par2": "पर", "liye": "लिए", "wajah": "वजह",
    "kyunki": "क्योंकि", "isliye": "इसलिए", "agar": "अगर", "toh2": "तो",
    "jab": "जब", "tab": "तब", "jahan": "जहाँ", "jo": "जो", "ki2": "कि",
    "sach": "सच", "jhooth": "झूठ", "sapna": "सपना", "sapne": "सपने",
    "duniya": "दुनिया", "log": "लोग", "bacche": "बच्चे", "bachcha": "बच्चा",
}

# Words that are already Devanagari, or are pure punctuation/numbers, pass through.
_DEVANAGARI = re.compile(r"[\u0900-\u097F]")
_WORD = re.compile(r"[A-Za-z]+")

# --------------------------------------------------------------------------------------
# 2. Consonants and vowels (longest match first)
# --------------------------------------------------------------------------------------
# romanisation -> (consonant, is_retroflex_nukta)
_CONS = [
    ("chh", "छ"), ("cch", "च्छ"), ("shh", "ष"), ("kh", "ख"), ("gh", "घ"), ("ch", "च"),
    ("jh", "झ"), ("th", "थ"), ("dh", "ध"), ("ph", "फ"), ("bh", "भ"), ("rh", "ढ़"),
    ("nh", "ञ"), ("zh", "श"), ("sh", "श"), ("ss", "स"), ("tt", "ट"), ("dd", "ड"),
    ("nn", "ण"), ("ll", "ल"), ("mm", "म"), ("pp", "प"), ("bb", "ब"), ("kk", "क"),
    ("gg", "ग"), ("jj", "ज"), ("yy", "य"), ("vv", "व"), ("ff", "फ़"), ("zz", "ज़"),
    ("q", "क़"), ("x", "क्स"), ("k", "क"), ("g", "ग"), ("c", "क"), ("j", "ज"),
    ("t", "त"), ("d", "द"), ("n", "न"), ("p", "प"), ("b", "ब"), ("m", "म"),
    ("y", "य"), ("r", "र"), ("l", "ल"), ("v", "व"), ("w", "व"), ("s", "स"),
    ("h", "ह"), ("f", "फ़"), ("z", "ज़"),
]

# romanisation -> (independent form, matra, absorbs-following-a)
_VOW = [
    ("aa", "आ", "ा"), ("ai", "ऐ", "ै"), ("au", "औ", "ौ"), ("ee", "ई", "ी"),
    ("ii", "ई", "ी"), ("oo", "ऊ", "ू"), ("uu", "ऊ", "ू"), ("ou", "औ", "ौ"),
    ("ea", "िया", "िया"), ("a", "अ", ""), ("i", "इ", "ि"), ("u", "उ", "ु"),
    ("e", "ए", "े"), ("o", "ओ", "ो"),
]

_VIRAMA = "्"
_ANUSVARA = "ं"


def _rules(word: str) -> str:
    """Deterministic transliteration for words the dictionary does not know."""
    w = word.lower()
    out: list[str] = []
    i = 0
    n = len(w)
    prev_was_cons = False
    while i < n:
        matched = None
        for pat, dev in _CONS:
            if w.startswith(pat, i):
                matched = (pat, dev)
                break
        if matched:
            pat, dev = matched
            if prev_was_cons:
                # previous consonant needs a virama before this one
                if out and out[-1] != _VIRAMA:
                    out.append(_VIRAMA)
            out.append(dev)
            prev_was_cons = True
            i += len(pat)
            # an immediately following vowel becomes a matra
            for vpat, _indep, matra in _VOW:
                if w.startswith(vpat, i):
                    if matra:
                        out.append(matra)
                    i += len(vpat)
                    prev_was_cons = False
                    break
            continue
        for vpat, indep, matra in _VOW:
            if w.startswith(vpat, i):
                out.append(indep if not prev_was_cons else matra)
                prev_was_cons = False
                i += len(vpat)
                break
        else:
            # digits / anything else: keep literal
            out.append(w[i])
            i += 1
            prev_was_cons = False
    text = "".join(out)
    # word-final "n"/"m" after a vowel is usually anusvara
    text = re.sub(r"([\u0900-\u097F]?[ािीुूेोौअआइईउऊएओ])[nm]$", r"\1" + _ANUSVARA, text)
    # word-final short vowels are long in Hindi romanisation: -a -> ा, -i -> ी, -u -> ू
    cons = "क-ह"
    if w.endswith("a") and re.search(f"[{cons}]$", text):
        text += "ा"
    elif w.endswith("i") and text.endswith("ि"):
        text = text[:-1] + "ी"
    elif w.endswith("u") and text.endswith("ु"):
        text = text[:-1] + "ू"
    return text


def word_to_devanagari(word: str) -> str:
    """One word: dictionary first, rules second. Preserves capitalisation of unknowns."""
    key = word.lower()
    if key in _W:
        return _W[key]
    # common inflections the dictionary misses: -ing, -ed, -s on known stems
    for suffix, repl in (("ing", "िंग"), ("ed", "ड"), ("s", "्स")):
        if key.endswith(suffix) and key[: -len(suffix)] in _W:
            return _W[key[: -len(suffix)]] + repl
    return _rules(word)


def hinglish_to_devanagari(text: str) -> str:
    """Transliterate romanised Hindi/Hinglish to Devanagari.

    - words already in Devanagari are left alone (safe on mixed input)
    - punctuation, digits and emoji are preserved
    - English words that are in the dictionary land on their usual Devanagari spelling
      (``phone`` -> फ़ोन); everything else falls back to rules.
    """
    if not text:
        return ""
    if _DEVANAGARI.search(text) and not _WORD.search(text):
        return text

    def repl(m: re.Match[str]) -> str:
        return word_to_devanagari(m.group(0))

    return _WORD.sub(repl, text)


def devanagari_ratio(text: str) -> float:
    """Share of letters that are Devanagari — used to pick an engine for mixed input."""
    letters = [ch for ch in text if ch.isalpha()]
    if not letters:
        return 0.0
    return sum(1 for ch in letters if _DEVANAGARI.match(ch)) / len(letters)


def dictionary_coverage(text: str) -> float:
    """Share of words this module can spell authoritatively (dictionary or Devanagari).

    Rules are fine for Hindi proper nouns, but an English word run through the rules
    becomes a mangled Indic syllable. So the router only sends Hinglish to a
    Devanagari-only engine when most of the line is vocabulary we actually know.
    """
    words = [w for w in _WORD.findall(text)]
    if not words:
        return 0.0
    known = sum(1 for w in words if w.lower() in _W)
    return known / len(words)


# Common English words that show up inside Hinglish. They are NOT in _W (unless the
# loanword spelling is established, e.g. "coffee"), and running them through the rules
# produces nonsense like विर्तुअल — so their presence sends the line to Chatterbox,
# whose English is native and only its Hindi is shaky.
_EN = {
    "virtual", "girlfriend", "boyfriend", "actually", "basically", "seriously",
    "literally", "obviously", "probably", "definitely", "absolutely", "honestly",
    "amazing", "awesome", "terrible", "horrible", "wonderful", "perfect", "fantastic",
    "favourite", "favorite", "shopping", "meeting", "presentation", "email", "whatsapp",
    "instagram", "facebook", "youtube", "netflix", "series", "episode", "update",
    "screen", "camera", "laptop", "charger", "battery", "wifi", "network", "signal",
    "traffic", "metro", "uber", "ola", "ticket", "booking", "hotel", "restaurant",
    "menu", "order", "bill", "discount", "sale", "brand", "quality", "price", "budget",
    "salary", "bonus", "promotion", "boss", "team", "project", "deadline", "client",
    "schedule", "calendar", "internship", "interview", "resume", "profile", "account",
    "password", "screenshot", "forward", "reply", "status", "story", "reel", "post",
    "comment", "like", "share", "follow", "follower", "subscribe", "channel",
    "podcast", "playlist", "trailer", "concert", "gym", "yoga", "doctor", "hospital",
    "medicine", "fever", "headache", "allergy", "diet", "calories", "protein",
    "shampoo", "makeup", "perfume", "dress", "jeans", "shoes", "bag", "wallet",
    "phone", "iphone", "android", "app", "apps", "link", "website", "google",
    "search", "login", "logout", "download", "upload", "install", "update",
}


def english_leak_ratio(text: str) -> float:
    """Share of words that are English and not already an established loanword."""
    words = [w.lower() for w in _WORD.findall(text)]
    if not words:
        return 0.0
    leaked = sum(1 for w in words if (w in _EN or w.endswith("ing")) and w not in _W)
    return leaked / len(words)