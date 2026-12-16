"""User-facing texts, one JSON file per language in locales/ (LANGUAGE=es → es.json).

t("key", name=...) formats the text with str.format. Missing keys fall back to Spanish
and, if still missing, to the key itself, so a partial translation never crashes.
"""

import json
import logging
from pathlib import Path

from . import settings

log = logging.getLogger("viciarr.i18n")

LOCALES = Path(__file__).resolve().parent.parent / "locales"
FALLBACK = "es"


def _load(lang: str) -> dict:
    try:
        return json.loads((LOCALES / f"{lang}.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        log.warning("no locales/%s.json, using %s", lang, FALLBACK)
        return {}


_texts = _load(FALLBACK)
if settings.LANGUAGE != FALLBACK:
    _texts = {**_texts, **_load(settings.LANGUAGE)}


def t(key: str, **kwargs) -> str:
    text = _texts.get(key, key)
    if isinstance(text, list):
        text = "\n".join(text)
    try:
        return text.format(**kwargs) if kwargs else text
    except (KeyError, IndexError, ValueError):
        log.warning("bad placeholders in text %s", key)
        return text


def season_short(n: int) -> str:
    """3 → 'T3' in Spanish, 'S3' in English."""
    return t("season_short", n=n)


def table(key: str) -> dict:
    """A dictionary from the locale (language names, etc.)."""
    value = _texts.get(key, {})
    return value if isinstance(value, dict) else {}


def language_name(name: str) -> str:
    """'Spanish (Latino)' → 'Latino' (locale 'audio_languages'), or the name itself."""
    return table("audio_languages").get(name, name)


def language_short(name: str) -> str:
    return table("audio_languages_short").get(name, language_name(name))


def subs_name(code: str) -> str:
    """'es' → 'español', 'es+ea' → 'español' (locale 'subs_languages')."""
    names = table("subs_languages")
    return names.get(code) or " + ".join(names.get(c, c) for c in code.split("+"))
