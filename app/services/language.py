"""
language.py

Which language to answer in, and whether a question is written in a different
language from the document it is about.
"""

from langdetect import DetectorFactory, LangDetectException, detect

# langdetect samples at random; a fixed seed makes it give repeatable results.
DetectorFactory.seed = 0

AUTO = "auto"

# code -> (English name used in prompts, native name shown to the reader)
LANGUAGES: dict[str, tuple[str, str]] = {
    "ar": ("Arabic", "العربية"),
    "bn": ("Bengali", "বাংলা"),
    "de": ("German", "Deutsch"),
    "en": ("English", "English"),
    "es": ("Spanish", "Español"),
    "fa": ("Persian", "فارسی"),
    "fr": ("French", "Français"),
    "gu": ("Gujarati", "ગુજરાતી"),
    "hi": ("Hindi", "हिन्दी"),
    "id": ("Indonesian", "Bahasa Indonesia"),
    "it": ("Italian", "Italiano"),
    "ja": ("Japanese", "日本語"),
    "kn": ("Kannada", "ಕನ್ನಡ"),
    "ko": ("Korean", "한국어"),
    "ml": ("Malayalam", "മലയാളം"),
    "mr": ("Marathi", "मराठी"),
    "nl": ("Dutch", "Nederlands"),
    "pa": ("Punjabi", "ਪੰਜਾਬੀ"),
    "pl": ("Polish", "Polski"),
    "pt": ("Portuguese", "Português"),
    "ro": ("Romanian", "Română"),
    "ru": ("Russian", "Русский"),
    "ta": ("Tamil", "தமிழ்"),
    "te": ("Telugu", "తెలుగు"),
    "tl": ("Filipino", "Filipino"),
    "tr": ("Turkish", "Türkçe"),
    "uk": ("Ukrainian", "Українська"),
    "ur": ("Urdu", "اردو"),
    "vi": ("Vietnamese", "Tiếng Việt"),
    "zh": ("Simplified Chinese", "简体中文"),
    "zh-hant": ("Traditional Chinese", "繁體中文"),
}


def normalize_language(value: str | None) -> str:
    """
    Turn a language tag ("es", "pt-BR", "zh-TW", "auto") into a supported code.

    Raises:
        ValueError: If the language is not supported
    """
    tag = (value or AUTO).strip().lower().replace("_", "-")
    if tag == AUTO or tag in LANGUAGES:
        return tag
    if tag.startswith("zh-"):
        parts = tag.split("-")
        traditional = "hant" in parts or (
            "hans" not in parts and any(region in parts for region in ("tw", "hk", "mo"))
        )
        return "zh-hant" if traditional else "zh"
    base = tag.split("-")[0]
    if base in LANGUAGES:
        return base
    raise ValueError(f"Unsupported language: {value}")


def answer_language_rule(language: str, same_as: str) -> str:
    """
    Prompt line that fixes the output language.

    Args:
        language: A supported code, or "auto"
        same_as: What "auto" should match, e.g. "the question"
    """
    code = normalize_language(language)
    if code == AUTO:
        return f"Write your whole reply in the same language as {same_as}."
    return f"Write your whole reply in {LANGUAGES[code][0]}, whatever language {same_as} is in."


def _detect(text: str) -> str | None:
    try:
        return detect(text).split("-")[0]
    except LangDetectException:
        return None  # nothing to go on, e.g. only digits


def languages_differ(question: str, document_sample: str) -> bool:
    """
    Whether the question looks like it is in another language than the document.

    Very short questions can be misread. That costs one unneeded translation
    call, which returns the question unchanged.
    """
    question_language = _detect(question)
    document_language = _detect(document_sample)
    return None not in (question_language, document_language) and question_language != document_language
