"""Centralized output language resolution and CJK detection for pipeline and studio."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Literal

CJK_RE = re.compile(r"[\u3400-\u9fff]")
KANA_RE = re.compile(r"[\u3040-\u30ff]")
CJK_OR_KANA_RE = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]")

SupportedOutputLanguage = Literal["source", "en", "zh", "ja"]
_EXPLICIT_LANGUAGES = frozenset({"en", "zh", "ja"})


def has_cjk(text: str | None) -> bool:
    return bool(CJK_RE.search(text or ""))


def has_cjk_or_kana(text: str | None) -> bool:
    return bool(CJK_OR_KANA_RE.search(text or ""))


def normalize_language(lang: str | None) -> str | None:
    """Normalize a locale/language tag (e.g. 'en-US' -> 'en', 'zh_CN' -> 'zh')."""
    if not lang or not isinstance(lang, str):
        return None
    cleaned = lang.strip().lower().replace("_", "-")
    if not cleaned:
        return None
    if cleaned in ("source", "auto"):
        return "source"
    primary = cleaned.split("-", 1)[0]
    if primary in ("zh", "cn", "chs", "cht"):
        return "zh"
    if primary in ("en", "eng"):
        return "en"
    if primary in ("ja", "jp", "jpn"):
        return "ja"
    return primary


def configured_output_language() -> str | None:
    """Return an explicitly locked output language ('en', 'zh', 'ja') if configured.

    Checks ``AUTOCLIP_OUTPUT_LANGUAGE`` first, then saved preferences/settings.
    Returns ``None`` when no explicit override is configured (or set to 'source').
    """
    env_val = normalize_language(os.environ.get("AUTOCLIP_OUTPUT_LANGUAGE"))
    if env_val in _EXPLICIT_LANGUAGES:
        return env_val
    if env_val == "source":
        return None

    try:
        from backend.core.path_utils import get_data_directory
        data_dir = Path(get_data_directory())
    except Exception:  # noqa: BLE001
        return None

    for filename in ("analysis-preferences.json", "settings.json"):
        cfg_path = data_dir / filename
        if not cfg_path.is_file():
            continue
        try:
            raw = json.loads(cfg_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        if not isinstance(raw, dict):
            continue
        candidate = raw.get("output_language")
        if candidate is None and isinstance(raw.get("ui"), dict):
            candidate = raw["ui"].get("output_language")
        norm = normalize_language(candidate)
        if norm in _EXPLICIT_LANGUAGES:
            return norm
    return None


def resolve_output_language(
    requested: str | None = None,
    *,
    platform_default: str | None = None,
    fallback: str = "zh",
) -> str:
    """Resolve effective output language: explicit request > configured lock > platform default > fallback."""
    req = normalize_language(requested)
    if req and req != "source":
        return req
    locked = configured_output_language()
    if locked:
        return locked
    plat = normalize_language(platform_default)
    if plat and plat != "source":
        return plat
    fb = normalize_language(fallback)
    return fb or "zh"


def is_zh(lang: str | None) -> bool:
    return normalize_language(lang) == "zh"


def ui_locale(locale: str | None = None) -> str:
    """Resolve UI/message locale, preferring explicit arg, then configured output language, then 'en'."""
    norm = normalize_language(locale)
    if norm and norm != "source":
        return norm
    locked = configured_output_language()
    if locked:
        return locked
    env_locale = normalize_language(os.environ.get("AUTOCLIP_LOCALE"))
    if env_locale and env_locale != "source":
        return env_locale
    return "en"
