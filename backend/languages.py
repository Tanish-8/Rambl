"""Language customization mapping, script compliance guards, and business/space template packs."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from backend.config import DEFAULT_FLASH_TELUGU_SPEAKER

LanguageMix = Literal[
    "te-en",
    "hi-en",
    "hi",
    "en",
    "ta-en",
    "kn-en",
    "mr-en",
    "bn-en",
    "gu-en",
    "pa-en",
    "ml-en",
    "od-en",
]
ScriptMode = Literal["native", "roman"]
ProfileKind = Literal["business", "student", "family"]

VALID_LANGUAGE_MIXES: tuple[str, ...] = (
    "te-en",
    "hi-en",
    "hi",
    "en",
    "ta-en",
    "kn-en",
    "mr-en",
    "bn-en",
    "gu-en",
    "pa-en",
    "ml-en",
    "od-en",
)
VALID_SCRIPTS: tuple[str, ...] = ("native", "roman")

_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_BENGALI_RE = re.compile(r"[\u0980-\u09FF]")
_GURMUKHI_RE = re.compile(r"[\u0A00-\u0A7F]")
_GUJARATI_RE = re.compile(r"[\u0A80-\u0AFF]")
_ODIA_RE = re.compile(r"[\u0B00-\u0B7F]")
_TAMIL_RE = re.compile(r"[\u0B80-\u0BFF]")
_TELUGU_RE = re.compile(r"[\u0C00-\u0C7F]")
_KANNADA_RE = re.compile(r"[\u0C80-\u0CFF]")
_MALAYALAM_RE = re.compile(r"[\u0D00-\u0D7F]")

_SCRIPT_REGEXES: dict[str, re.Pattern[str]] = {
    "devanagari": _DEVANAGARI_RE,
    "bengali": _BENGALI_RE,
    "gurmukhi": _GURMUKHI_RE,
    "gujarati": _GUJARATI_RE,
    "odia": _ODIA_RE,
    "tamil": _TAMIL_RE,
    "telugu": _TELUGU_RE,
    "kannada": _KANNADA_RE,
    "malayalam": _MALAYALAM_RE,
}

_ALLOWED_NATIVE_SCRIPT: dict[str, str | None] = {
    "te-en": "telugu",
    "hi-en": "devanagari",
    "hi": "devanagari",
    "en": None,
    "ta-en": "tamil",
    "kn-en": "kannada",
    "mr-en": "devanagari",
    "bn-en": "bengali",
    "gu-en": "gujarati",
    "pa-en": "gurmukhi",
    "ml-en": "malayalam",
    "od-en": "odia",
}


@dataclass(frozen=True)
class LanguageSpec:
    """Mapping from language_mix to Sarvam TTS code, verified default speaker, and prompt rules."""

    language_mix: LanguageMix
    label: str
    tts_language_code: str
    flash_default_speaker: str | None
    native_instruction: str
    roman_instruction: str


LANGUAGE_SPECS: dict[str, LanguageSpec] = {
    "te-en": LanguageSpec(
        language_mix="te-en",
        label="Telugu + English",
        tts_language_code="te-IN",
        flash_default_speaker=DEFAULT_FLASH_TELUGU_SPEAKER,
        native_instruction=(
            "Write in warm, natural Telugu-English code-mix using ONLY Telugu script (తెలుగు) "
            "and English (Latin) words. NEVER output Hindi or Devanagari script."
        ),
        roman_instruction=(
            "Write in natural Romanized Telugu-English code-mix using ONLY Latin letters. "
            "NEVER output Telugu script or Devanagari script."
        ),
    ),
    "hi-en": LanguageSpec(
        language_mix="hi-en",
        label="Hinglish (Hindi + English)",
        tts_language_code="hi-IN",
        flash_default_speaker=None,
        native_instruction=(
            "Write in warm, natural Hinglish using Devanagari Hindi script for Hindi words "
            "and English (Latin) words for English terms. NEVER output Telugu script."
        ),
        roman_instruction=(
            "Write in natural Roman Hinglish using ONLY Latin letters (no Devanagari, no Telugu "
            "script). Keep phrasing warm and conversational."
        ),
    ),
    "hi": LanguageSpec(
        language_mix="hi",
        label="Hindi",
        tts_language_code="hi-IN",
        flash_default_speaker=None,
        native_instruction=(
            "Write in clear, natural Hindi using Devanagari script. NEVER output Telugu script."
        ),
        roman_instruction=(
            "Write in natural Romanized Hindi using ONLY Latin letters (no Devanagari or Telugu)."
        ),
    ),
    "en": LanguageSpec(
        language_mix="en",
        label="English",
        tts_language_code="en-IN",
        flash_default_speaker=None,
        native_instruction=(
            "Write in clear, warm Indian English using ONLY English (Latin) letters. "
            "NEVER output Devanagari or Telugu script."
        ),
        roman_instruction=(
            "Write in clear, warm Indian English using ONLY English (Latin) letters. "
            "NEVER output Devanagari or Telugu script."
        ),
    ),
    "ta-en": LanguageSpec(
        language_mix="ta-en",
        label="Tamil + English",
        tts_language_code="ta-IN",
        flash_default_speaker=None,
        native_instruction=(
            "Write in natural Tamil-English code-mix using Tamil script and English words. "
            "NEVER output Devanagari or Telugu script."
        ),
        roman_instruction=(
            "Write in natural Romanized Tamil-English using ONLY Latin letters. "
            "NEVER output Tamil, Devanagari, or Telugu script."
        ),
    ),
    "kn-en": LanguageSpec(
        language_mix="kn-en",
        label="Kannada + English",
        tts_language_code="kn-IN",
        flash_default_speaker=None,
        native_instruction=(
            "Write in natural Kannada-English code-mix using Kannada script and English words. "
            "NEVER output Devanagari or Telugu script."
        ),
        roman_instruction=(
            "Write in natural Romanized Kannada-English using ONLY Latin letters. "
            "NEVER output Kannada, Devanagari, or Telugu script."
        ),
    ),
    "mr-en": LanguageSpec(
        language_mix="mr-en",
        label="Marathi + English",
        tts_language_code="mr-IN",
        flash_default_speaker=None,
        native_instruction=(
            "Write in natural Marathi-English code-mix using Devanagari Marathi and English "
            "words. NEVER output Telugu script."
        ),
        roman_instruction=(
            "Write in natural Romanized Marathi-English using ONLY Latin letters. "
            "NEVER output Devanagari or Telugu script."
        ),
    ),
    "bn-en": LanguageSpec(
        language_mix="bn-en",
        label="Bengali + English (বাংলা)",
        tts_language_code="bn-IN",
        flash_default_speaker=None,
        native_instruction=(
            "Write in natural Bengali-English code-mix using Bengali script (বাংলা) and "
            "English words. NEVER output Devanagari or other Indic scripts."
        ),
        roman_instruction=(
            "Write in natural Romanized Bengali-English using ONLY Latin letters. "
            "NEVER output Bengali, Devanagari, or other Indic scripts."
        ),
    ),
    "gu-en": LanguageSpec(
        language_mix="gu-en",
        label="Gujarati + English (ગુજરાતી)",
        tts_language_code="gu-IN",
        flash_default_speaker=None,
        native_instruction=(
            "Write in warm, natural Gujarati-English code-mix using Gujarati script (ગુજરાતી) "
            "and English words. NEVER output Devanagari, Telugu, or other Indic scripts."
        ),
        roman_instruction=(
            "Write in natural Romanized Gujarati-English using ONLY Latin letters. "
            "NEVER output Gujarati, Devanagari, or other Indic scripts."
        ),
    ),
    "pa-en": LanguageSpec(
        language_mix="pa-en",
        label="Punjabi + English (ਪੰਜਾਬੀ)",
        tts_language_code="pa-IN",
        flash_default_speaker=None,
        native_instruction=(
            "Write in warm, natural Punjabi-English code-mix using Gurmukhi script (ਪੰਜਾਬੀ) "
            "and English words. NEVER output Devanagari, Telugu, or other Indic scripts."
        ),
        roman_instruction=(
            "Write in natural Romanized Punjabi-English using ONLY Latin letters. "
            "NEVER output Gurmukhi, Devanagari, or other Indic scripts."
        ),
    ),
    "ml-en": LanguageSpec(
        language_mix="ml-en",
        label="Malayalam + English (മലയാളം)",
        tts_language_code="ml-IN",
        flash_default_speaker=None,
        native_instruction=(
            "Write in warm, natural Malayalam-English code-mix using Malayalam script (മലയാളം) "
            "and English words. NEVER output Devanagari, Telugu, Tamil, or other Indic scripts."
        ),
        roman_instruction=(
            "Write in natural Romanized Malayalam-English using ONLY Latin letters. "
            "NEVER output Malayalam, Devanagari, or other Indic scripts."
        ),
    ),
    "od-en": LanguageSpec(
        language_mix="od-en",
        label="Odia + English (ଓଡ଼ିଆ)",
        tts_language_code="od-IN",
        flash_default_speaker=None,
        native_instruction=(
            "Write in warm, natural Odia-English code-mix using Odia script (ଓଡ଼ିଆ) "
            "and English words. NEVER output Devanagari, Bengali, Telugu, or other Indic scripts."
        ),
        roman_instruction=(
            "Write in natural Romanized Odia-English using ONLY Latin letters. "
            "NEVER output Odia, Devanagari, or other Indic scripts."
        ),
    ),
}


@dataclass(frozen=True)
class TemplatePack:
    """Starting topic, vocabulary, and watchlist defaults for a space type."""

    key: str
    kind: ProfileKind
    briefing_topics: tuple[str, ...]
    vocabulary: tuple[str, ...]
    watch_items: tuple[str, ...]


TEMPLATE_PACKS: dict[str, TemplatePack] = {
    "jewellery": TemplatePack(
        key="jewellery",
        kind="business",
        briefing_topics=("gold", "silver", "bullion", "hallmark"),
        vocabulary=(
            "22K",
            "24K",
            "916",
            "IBJA",
            "karigar",
            "hallmark",
            "making charges",
            "udhaar",
        ),
        watch_items=(
            "IBJA AM/PM rate session change",
            "22K vs 24K spread before quoting",
            "Silver per kg movement",
        ),
    ),
    "kirana": TemplatePack(
        key="kirana",
        kind="business",
        briefing_topics=("FMCG", "grocery retail", "wholesale supply"),
        vocabulary=("udhaar", "khata", "wholesaler", "margin", "stock", "MRP"),
        watch_items=(
            "Fast-moving staples stock levels",
            "Daily cash vs udhaar collection",
            "Distributor delivery schedule",
        ),
    ),
    "egg-wholesale": TemplatePack(
        key="egg-wholesale",
        kind="business",
        briefing_topics=("poultry", "egg supply", "wholesale logistics"),
        vocabulary=("tray", "carton", "rate", "udhaar", "mandi", "dispatch"),
        watch_items=(
            "Morning tray dispatch count",
            "Breakage and storage check",
            "Top wholesale customer dues",
        ),
    ),
    "pharmacy": TemplatePack(
        key="pharmacy",
        kind="business",
        briefing_topics=("pharma", "healthcare", "generic medicines"),
        vocabulary=("expiry", "batch", "strip", "distributor", "stockist", "reorder"),
        watch_items=(
            "Near-expiry medicine batch audit",
            "Chronic-care stock reorder",
            "Distributor credit settlement",
        ),
    ),
    "student": TemplatePack(
        key="student",
        kind="student",
        briefing_topics=("AI model", "LLM", "AI agent"),
        vocabulary=("assignment", "lab", "referee", "commit", "internship", "exam"),
        watch_items=(
            "Upcoming lab and assignment deadlines",
            "Top AI papers and releases",
        ),
    ),
    "family": TemplatePack(
        key="family",
        kind="family",
        briefing_topics=(),
        vocabulary=("electricity bill", "groceries", "school", "doctor", "maintenance"),
        watch_items=(
            "Monthly utility bill due dates",
            "Family appointments and errands",
        ),
    ),
}


def get_language_spec(language_mix: str) -> LanguageSpec:
    """Return the LanguageSpec for language_mix, defaulting safely to te-en."""
    return LANGUAGE_SPECS.get(language_mix, LANGUAGE_SPECS["te-en"])


def get_llm_language_instruction(language_mix: str, script: str = "native") -> str:
    """Return explicit LLM phrasing instruction for language_mix + script."""
    spec = get_language_spec(language_mix)
    return spec.roman_instruction if script == "roman" else spec.native_instruction


def contains_devanagari(text: str) -> bool:
    """Return True if text contains Devanagari characters (U+0900..U+097F)."""
    return bool(_DEVANAGARI_RE.search(text))


def contains_telugu(text: str) -> bool:
    """Return True if text contains Telugu characters (U+0C00..U+0C7F)."""
    return bool(_TELUGU_RE.search(text))


def user_input_has_hindi(texts: Sequence[str]) -> bool:
    """Return True if any user-provided text contains Devanagari script."""
    return any(_DEVANAGARI_RE.search(t) for t in texts)


def check_script_compliance(
    text: str,
    language_mix: str,
    script: str = "native",
    *,
    allow_user_devanagari: bool = False,
) -> tuple[bool, str]:
    """Validate that generated text obeys the space's language_mix and script rules.

    Unknown language mixes fall back cleanly to te-en rules.
    """
    resolved_mix = get_language_spec(language_mix).language_mix

    if script == "roman" or resolved_mix == "en":
        for script_name, pattern in _SCRIPT_REGEXES.items():
            if pattern.search(text):
                return False, f"indic_script_{script_name}_in_{resolved_mix}_{script}"
        return True, "ok"

    allowed_script = _ALLOWED_NATIVE_SCRIPT.get(resolved_mix, "telugu")
    for script_name, pattern in _SCRIPT_REGEXES.items():
        if script_name == allowed_script:
            continue
        if resolved_mix == "te-en" and script_name == "devanagari" and allow_user_devanagari:
            continue
        if pattern.search(text):
            return False, f"wrong_script_{script_name}_in_{resolved_mix}"

    return True, "ok"


def get_template_pack(kind: str, business_type: str = "") -> TemplatePack | None:
    """Return matching starting template pack for a business_type or kind."""
    slug = business_type.strip().lower()
    if slug and slug in TEMPLATE_PACKS:
        return TEMPLATE_PACKS[slug]
    if kind in TEMPLATE_PACKS:
        return TEMPLATE_PACKS[kind]
    return None


_LANG_SWITCH_PATTERNS: tuple[tuple[re.Pattern[str], LanguageMix, ScriptMode], ...] = (
    (
        re.compile(r"\b(hinglish)\b", re.IGNORECASE),
        "hi-en",
        "roman",
    ),
    (
        re.compile(
            r"\b(hindi\s+lo|hindi\s+mein|in\s+hindi|switch\s+to\s+hindi|speak\s+hindi)\b"
            r"|हिंदी\s*(में|लो)",
            re.IGNORECASE,
        ),
        "hi-en",
        "native",
    ),
    (
        re.compile(
            r"\b(english\s+lo|english\s+mein|in\s+english|switch\s+to\s+english|only\s+english)\b",
            re.IGNORECASE,
        ),
        "en",
        "native",
    ),
    (
        re.compile(
            r"\b(telugu\s+lone|telugu\s+lo|in\s+telugu|switch\s+to\s+telugu)\b|తెలుగులో",
            re.IGNORECASE,
        ),
        "te-en",
        "native",
    ),
    (
        re.compile(r"\b(tamil\s+lo|in\s+tamil|switch\s+to\s+tamil)\b", re.IGNORECASE),
        "ta-en",
        "native",
    ),
    (
        re.compile(r"\b(kannada\s+lo|in\s+kannada|switch\s+to\s+kannada)\b", re.IGNORECASE),
        "kn-en",
        "native",
    ),
    (
        re.compile(r"\b(marathi\s+lo|in\s+marathi|switch\s+to\s+marathi)\b", re.IGNORECASE),
        "mr-en",
        "native",
    ),
    (
        re.compile(r"\b(bengali\s+lo|in\s+bengali|switch\s+to\s+bengali)\b", re.IGNORECASE),
        "bn-en",
        "native",
    ),
    (
        re.compile(
            r"\b(gujarati\s+lo|gujarati\s+maa?|gujarati\s+mein|gujarati\s+bol|"
            r"in\s+gujarati|switch\s+to\s+gujarati|speak\s+gujarati)\b|ગુજરાતી",
            re.IGNORECASE,
        ),
        "gu-en",
        "native",
    ),
    (
        re.compile(
            r"\b(punjabi\s+lo|punjabi\s+ch|punjabi\s+[vw]ich|punjabi\s+mein|"
            r"in\s+punjabi|switch\s+to\s+punjabi|speak\s+punjabi)\b|ਪੰਜਾਬੀ",
            re.IGNORECASE,
        ),
        "pa-en",
        "native",
    ),
    (
        re.compile(
            r"\b(malayalam\s+lo|malayalathil|malayalamil|malayalam\s+mein|"
            r"in\s+malayalam|switch\s+to\s+malayalam|speak\s+malayalam)\b|മലയാളം|മലയാളത്തിൽ",
            re.IGNORECASE,
        ),
        "ml-en",
        "native",
    ),
    (
        re.compile(
            r"\b(odia\s+lo|odia\s*re|oriya\s+lo|oriya\s*re|odia\s+mein|oriya\s+mein|"
            r"in\s+odia|in\s+oriya|switch\s+to\s+odia|switch\s+to\s+oriya|"
            r"speak\s+odia|speak\s+oriya)\b|ଓଡ଼ିଆ",
            re.IGNORECASE,
        ),
        "od-en",
        "native",
    ),
)


def detect_language_switch_intent(text: str) -> tuple[LanguageMix, ScriptMode] | None:
    """Detect explicit voice/text language-change requests (e.g. 'naaku Hindi lo cheppu')."""
    if not text or not text.strip():
        return None
    for pattern, lang_mix, script in _LANG_SWITCH_PATTERNS:
        if pattern.search(text):
            if "roman" in text.lower():
                return lang_mix, "roman"
            return lang_mix, script
    return None
