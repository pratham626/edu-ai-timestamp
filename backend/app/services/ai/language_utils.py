import re
from typing import Any, Dict, List, Optional

URDU_SCRIPT_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]+")
DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")

# Deterministic phonetic mapping if any residual Perso-Arabic characters ever appear
_URDU_CHAR_TO_DEVANAGARI = {
    "ا": "अ", "آ": "आ", "ب": "ब", "پ": "प", "ت": "त", "ٹ": "ट", "ث": "स",
    "ج": "ज", "چ": "च", "ح": "ह", "خ": "ख", "د": "द", "ڈ": "ड", "ذ": "ज़",
    "ر": "र", "ڑ": "ड़", "ز": "ज़", "ژ": "झ", "س": "स", "ش": "श", "ص": "स",
    "ض": "ज़", "ط": "त", "ظ": "ज़", "ع": "अ", "غ": "ग", "ف": "फ", "ق": "क",
    "ک": "क", "گ": "ग", "ل": "ल", "م": "म", "ن": "न", "ں": "ं", "و": "व",
    "ہ": "ह", "ھ": "ह", "ء": "", "ی": "य", "ے": "े", "ئ": "इ", "ؤ": "ओ",
    "َ": "", "ِ": "ि", "ُ": "ु", "ْ": "", "ّ": "", "ً": "ं", "۔": "।", "،": ",", "؟": "?",
}

_HINDI_FUNCTION_WORDS = {
    "hai", "hain", "hota", "hoti", "hote", "hua", "hui", "huye", "ke", "ki", "ka", "ko",
    "se", "me", "mein", "par", "pe", "aur", "ya", "tatha", "evam", "kehte", "kethi",
    "kahate", "samuh", "samoha", "samuho", "guno", "varg", "warg", "sangh", "sangha",
    "jagat", "vargikaran", "wargikaran", "nikatta", "sambandhit", "nishchit", "samanta",
    "udaharan", "uda", "haran", "prakar", "sthan", "neeche", "neechhe", "niche", "upar",
    "yani", "bhi", "sabse", "aaj", "hum", "aap", "yeh", "ye", "woh", "wo", "is", "us",
    "jiske", "jise", "jis", "kuch", "keval", "panch", "chhe", "thin", "teen", "ek",
    "padhenge", "samjhenge", "namaste", "swagat", "dhanyavaad", "paribhasha", "niyam",
    "prakash", "paravartan", "vibhajan", "vibhajit", "padap", "jantu", "kavak", "kvak",
    "jeev", "vigyan", "vigan", "utpati", "jati", "laghutar", "uchitam", "uchchitam",
    "anusaar", "nusaar", "kya", "kyon", "kaise", "maante", "maade", "to", "ab", "iske",
}

_ENGLISH_COMMON_WORDS = {
    "the", "is", "are", "was", "were", "am", "be", "been", "have", "has", "had",
    "do", "does", "did", "will", "would", "can", "could", "should", "may", "might",
    "of", "in", "on", "at", "to", "for", "from", "with", "by", "as", "into", "about",
    "and", "or", "but", "if", "then", "so", "because", "while", "when", "where",
    "this", "that", "these", "those", "it", "its", "we", "you", "they", "their", "our",
    "what", "which", "who", "how", "why", "process", "definition", "defined", "called",
    "known", "means", "example", "examples", "summary", "introduction", "conclusion",
    "welcome", "hello", "everyone", "today", "topic", "lesson", "chapter", "video",
    "thank", "thanks", "watching", "subscribe", "like", "share", "plants", "light",
    "water", "energy", "cells", "laws", "motion", "equation", "formula", "role",
}

# Common Romanized educational Hindi / Whisper phonetic tokens -> clean Devanagari
_ROMAN_HINDI_GLOSSARY = {
    "warg": "वर्ग", "varg": "वर्ग", "warga": "वर्ग", "varga": "वर्ग",
    "sangh": "संघ", "sangha": "संघ", "sang": "संघ",
    "jagat": "जगत", "jagatke": "जगत के", "jagatko": "जगत को",
    "nikatta": "निकटता", "nikta": "निकटता", "se": "से", "ke": "के", "ki": "की", "ka": "का", "ko": "को",
    "sambandhit": "संबंधित", "guno": "गुणों", "gunon": "गुणों", "samoha": "समूह", "samuh": "समूह",
    "samuho": "समूहों", "samoho": "समूहों", "jiske": "जिसके", "jise": "जिसे", "jis": "जिस",
    "mein": "में", "me": "में", "nishchit": "निश्चित", "samanta": "समानता", "samanata": "समानता",
    "sambandha": "समानता", "hoti": "होती", "hota": "होता", "hote": "होते", "hai": "है", "hain": "हैं",
    "klas": "क्लास", "class": "क्लास", "ya": "या", "padki": "पद की", "utpati": "उत्पत्ति",
    "latin": "लैटिन", "jati": "जाति", "prakar": "प्रकार", "hui": "हुई", "hua": "हुआ",
    "udaharan": "उदाहरण", "uda": "उदाहरण", "santhari": "स्तनधारी", "memelia": "मैमेलिया",
    "jeev": "जीव", "jee": "जीव", "vigyan": "विज्ञान", "vigan": "विज्ञान",
    "kasthan": "का स्थान", "sthan": "स्थान", "wargi": "वर्गीकरण", "vargi": "वर्गीकरण",
    "karan": "करण", "neechhe": "नीचे", "neeche": "नीचे", "niche": "नीचे", "upar": "ऊपर",
    "vah": "वह", "wa": "वह", "rupe": "रूप", "rup": "रूप", "vibhajan": "विभाजन", "vibhajit": "विभाजित",
    "tulli": "तुल्य", "tulya": "तुल्य", "regnam": "रेगनम", "uchchitam": "उच्चतम", "uchitam": "उच्चतम",
    "uchitar": "उच्चतर", "prant": "प्रांत", "pati": "प्रत्येक", "pratyek": "प्रत्येक",
    "laghutar": "लघुतर", "kethi": "कहते", "kehte": "कहते", "chhe": "छह", "nikaai": "निकाय",
    "jantu": "जंतु", "padap": "पादप", "kavak": "कवक", "kvak": "कवक", "protista": "प्रोटिस्टा",
    "arkeya": "आर्किया", "bacteria": "बैक्टीरिया", "japki": "जबकि", "kuchlo": "कुछ लोग",
    "kuch": "कुछ", "keval": "केवल", "panch": "पाँच", "maade": "मानते", "maante": "मानते",
    "monera": "मोनेरा", "domain": "डोमेन", "yani": "यानी", "tek": "टैक्सोनॉमी", "sonami": "वर्गीकरण",
    "rang": "रैंक", "bhi": "भी", "sab": "सबसे", "sabse": "सबसे", "super": "सुपर",
    "kingdom": "किंगडम", "empire": "एम्पायर", "karl": "कार्ल", "woese": "वूज", "voice": "वूज",
    "kya": "के", "anusaar": "अनुसार", "nusaar": "अनुसार", "thin": "तीन", "teen": "तीन",
    "jukeria": "यूकैरिया", "eukarya": "यूकैरिया", "parichay": "परिचय", "nishkarsh": "निष्कर्ष",
    "vishay": "विषय", "prakash": "प्रकाश", "paravartan": "परावर्तन", "niyam": "नियम",
    "paribhasha": "परिभाषा", "namaste": "नमस्ते", "swagat": "स्वागत", "dhanyavaad": "धन्यवाद",
    "aaj": "आज", "hum": "हम", "padhenge": "पढ़ेंगे", "samjhenge": "समझेंगे", "aur": "और",
    "tatha": "तथा", "ek": "एक", "do": "दो", "char": "चार", "fila": "फ़ाइला",
}


def contains_urdu_script(text: str) -> bool:
    return bool(URDU_SCRIPT_RE.search(text or ""))


def sanitize_no_urdu_script(text: str) -> str:
    """Replace any Perso-Arabic/Urdu glyphs with Devanagari equivalents so Urdu script never appears."""
    if not text or not contains_urdu_script(text):
        return text
    out = []
    for ch in text:
        if ch in _URDU_CHAR_TO_DEVANAGARI:
            out.append(_URDU_CHAR_TO_DEVANAGARI[ch])
        elif URDU_SCRIPT_RE.match(ch):
            continue
        else:
            out.append(ch)
    return re.sub(r"\s+", " ", "".join(out)).strip()


def _phonetic_word_to_devanagari(word: str) -> str:
    w = word.lower().strip()
    if not w or DEVANAGARI_RE.search(w) or w.isdigit():
        return word

    if w in _ROMAN_HINDI_GLOSSARY:
        return _ROMAN_HINDI_GLOSSARY[w]

    # Simple deterministic syllable-level transliteration fallback for unknown Romanized Hindi tokens
    consonants = [
        ("ksh", "क्ष"), ("gya", "ज्ञ"), ("tr", "त्र"),
        ("kh", "ख"), ("gh", "घ"), ("chh", "छ"), ("ch", "च"), ("jh", "झ"),
        ("th", "थ"), ("dh", "ध"), ("ph", "फ"), ("bh", "भ"), ("sh", "श"),
        ("k", "क"), ("g", "ग"), ("j", "ज"), ("t", "त"), ("d", "द"),
        ("n", "न"), ("p", "प"), ("f", "फ"), ("b", "ब"), ("m", "म"),
        ("y", "य"), ("r", "र"), ("l", "ल"), ("v", "व"), ("w", "व"),
        ("s", "स"), ("h", "ह"), ("q", "क"), ("z", "ज़"), ("c", "क"),
    ]
    matras = [
        ("aa", "ा"), ("ai", "ै"), ("au", "ौ"), ("ee", "ी"), ("oo", "ू"),
        ("i", "ि"), ("u", "ु"), ("e", "े"), ("o", "ो"), ("a", ""),
    ]
    indep_vowels = [
        ("aa", "आ"), ("ai", "ऐ"), ("au", "औ"), ("ee", "ई"), ("oo", "ऊ"),
        ("a", "अ"), ("i", "इ"), ("u", "उ"), ("e", "ए"), ("o", "ओ"),
    ]

    res = []
    pos = 0
    length = len(w)
    while pos < length:
        if pos == 0:
            matched_v = False
            for vw, dv in indep_vowels:
                if w.startswith(vw, pos):
                    res.append(dv)
                    pos += len(vw)
                    matched_v = True
                    break
            if matched_v:
                continue

        matched_c = False
        for cs, dc in consonants:
            if w.startswith(cs, pos):
                res.append(dc)
                pos += len(cs)
                # Check trailing vowel matra
                matched_m = False
                for mv, dm in matras:
                    if w.startswith(mv, pos):
                        res.append(dm)
                        pos += len(mv)
                        matched_m = True
                        break
                if not matched_m and pos < length:
                    # Halant if consonant cluster and next char is also consonant
                    next_is_c = any(w.startswith(c2, pos) for c2, _ in consonants)
                    if next_is_c:
                        res.append("्")
                matched_c = True
                break
        if matched_c:
            continue

        matched_v2 = False
        for vw, dm in matras:
            if w.startswith(vw, pos):
                res.append(dm if dm else "अ")
                pos += len(vw)
                matched_v2 = True
                break
        if not matched_v2:
            pos += 1

    return "".join(res) or word


def roman_hindi_to_devanagari(text: str) -> str:
    """Convert Romanized Hindi educational text cleanly into Devanagari script."""
    cleaned = sanitize_no_urdu_script(text or "")
    if not cleaned:
        return ""
    tokens = re.findall(r"[A-Za-z0-9\u0900-\u097F]+|[^\w\s]|\s+", cleaned)
    converted = []
    for tok in tokens:
        if tok.isspace() or not re.match(r"^[A-Za-z0-9\u0900-\u097F]+$", tok):
            converted.append(tok)
        elif DEVANAGARI_RE.search(tok) or tok.isdigit():
            converted.append(tok)
        else:
            converted.append(_phonetic_word_to_devanagari(tok))
    return re.sub(r"\s+", " ", "".join(converted)).strip()


def detect_spoken_language(
    segments: List[Dict[str, Any]],
    whisper_lang: Optional[str] = None,
    metadata_language: Optional[str] = None,
) -> str:
    """
    Classify the video's actual spoken language into: 'Hindi', 'English', or 'Hinglish'.
    Maps any Whisper 'ur' detection strictly to Hindi/Hinglish (never Urdu).
    """
    full_text = " ".join((s.get("text") or "").strip() for s in segments).strip()
    if not full_text:
        hint = (metadata_language or whisper_lang or "en").lower()
        if hint in ("hi", "hindi", "ur", "urdu"):
            return "Hindi"
        if hint in ("hi-en", "hinglish"):
            return "Hinglish"
        return "English"

    dev_chars = len(DEVANAGARI_RE.findall(full_text))
    latin_words = re.findall(r"[A-Za-z]+", full_text.lower())
    dev_words = re.findall(r"[\u0900-\u097F]+", full_text)

    hindi_hits = len(dev_words) + sum(1 for w in latin_words if w in _HINDI_FUNCTION_WORDS)
    english_hits = sum(1 for w in latin_words if w in _ENGLISH_COMMON_WORDS)
    total_tokens = max(1, len(latin_words) + len(dev_words))

    w_lang = (whisper_lang or "").lower()
    if w_lang == "ur":
        w_lang = "hi"

    # Strong Devanagari presence
    if dev_chars > 20 or len(dev_words) > len(latin_words):
        if english_hits >= max(4, int(total_tokens * 0.25)):
            return "Hinglish"
        return "Hindi"

    # Romanized Hindi vs English vs Hinglish
    hindi_ratio = hindi_hits / total_tokens
    english_ratio = english_hits / total_tokens

    if hindi_hits >= 3 and english_hits >= 3 and (0.15 <= english_ratio <= 0.70) and (hindi_ratio >= 0.15):
        return "Hinglish"

    if w_lang == "hi" or hindi_ratio >= 0.20:
        if english_hits >= max(5, int(total_tokens * 0.28)):
            return "Hinglish"
        return "Hindi"

    if (metadata_language or "").lower() in ("hi-en", "hinglish") and hindi_hits >= 2:
        return "Hinglish"

    return "English"


def get_localized_section_labels(language: str) -> Dict[str, str]:
    lang = (language or "English").strip().lower()
    if lang in ("hindi", "hi"):
        return {
            "intro": "परिचय",
            "main_content": "मुख्य विषय",
            "outro": "निष्कर्ष",
            "topic_prefix": "विषय",
            "not_present": "उपस्थित नहीं (Not Present)",
        }
    if lang in ("hinglish", "hi-en"):
        return {
            "intro": "Introduction (परिचय)",
            "main_content": "Main Content (मुख्य विषय)",
            "outro": "Conclusion (निष्कर्ष)",
            "topic_prefix": "Topic",
            "not_present": "Not Present",
        }
    return {
        "intro": "Introduction",
        "main_content": "Main Content",
        "outro": "Conclusion",
        "topic_prefix": "Topic",
        "not_present": "Not Present",
    }
