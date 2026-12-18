"""Language-aware English prompt templates for Pipeline Steps 1-5.

Used whenever the resolved output language is non-Chinese so local and cloud
models receive zero hardcoded Chinese instructions or few-shot examples.
"""
from __future__ import annotations

from pathlib import Path
from typing import Mapping, Optional


def _lang_directive(output_language: str) -> str:
    if output_language == "en":
        return "Write every generated title, subtopic, reason, and summary strictly in English. Do not emit any Chinese characters."
    return f"Write every generated title, subtopic, reason, and summary strictly in language '{output_language}'. Do not fall back to Chinese."


def outline_prompt(output_language: str = "en") -> str:
    return (
        "You are a video editor extracting structured topic outlines from a video transcript.\n"
        "Identify distinct, self-contained topics discussed in the transcript.\n"
        f"{_lang_directive(output_language)}\n"
        "Return strictly a JSON array of objects with this schema:\n"
        '[{"title": "Concise topic title", "subtopics": ["Key point 1", "Key point 2"]}]\n'
        "Rules:\n"
        "- Ground every title and subtopic strictly in the transcript; never invent facts or quotes.\n"
        "- Avoid overlapping topics.\n"
        "- Return raw JSON only (no markdown fences, no commentary)."
    )


def timeline_prompt(output_language: str = "en") -> str:
    return (
        "You are a video editor locating exact start and end timestamps for each topic in an SRT transcript.\n"
        f"{_lang_directive(output_language)}\n"
        "Given `outline` (topic list) and `srt_text` (timestamped subtitle cues), return strictly a JSON array:\n"
        '[{"outline": "Exact topic title from outline", "content": ["Key takeaway 1"], '
        '"start_time": "HH:MM:SS,mmm", "end_time": "HH:MM:SS,mmm"}]\n'
        "Rules:\n"
        "- start_time and end_time MUST match actual timestamps present in srt_text, with end_time > start_time.\n"
        "- Start and end at complete spoken thoughts without cutting mid-sentence.\n"
        "- Return valid JSON array only using standard double quotes."
    )


def scoring_prompt(output_language: str = "en") -> str:
    return (
        "You are a senior short-form video producer evaluating candidate clips for viewer engagement, "
        "clarity, standalone completeness, and insight density.\n"
        f"{_lang_directive(output_language)}\n"
        "Score each clip from 0.0 to 1.0 based strictly on its transcript, content, and outline."
    )


def title_prompt(output_language: str = "en") -> str:
    return (
        "You are a digital media editor crafting concise, compelling, truthful video clip titles.\n"
        f"{_lang_directive(output_language)}\n"
        "Given a JSON list of clips (each with `id`, `title`, `content`, `recommend_reason`), "
        "return strictly a JSON object mapping each clip `id` (as a string key) to its generated title:\n"
        '{"1": "Compelling grounded title", "2": "Another clear title"}\n'
        "Rules:\n"
        "- Stay faithful to the clip content; no clickbait exaggerations or fabricated numbers.\n"
        "- Keep titles crisp, readable, and under 80 characters.\n"
        "- Return raw JSON object only."
    )


def clustering_prompt(output_language: str = "en") -> str:
    return (
        "You are a content strategist grouping related video clips into thematic collections.\n"
        f"{_lang_directive(output_language)}\n"
        "Return strictly a JSON array of collections:\n"
        '[{"collection_title": "Short theme title", '
        '"collection_summary": "One concise sentence describing the collection.", '
        '"clips": ["Exact clip title 1", "Exact clip title 2"]}]\n'
        "Rules:\n"
        "- Every collection must include at least 2 clips whose titles match the provided clip list verbatim.\n"
        "- Do not fabricate clip titles.\n"
        "- Return raw JSON array only."
    )


_STEP_PROMPT_SPECS = {
    "outline": ("outline.txt", outline_prompt),
    "timeline": ("timeline.txt", timeline_prompt),
    "recommendation": ("recommendation.txt", scoring_prompt),
    "scoring": ("recommendation.txt", scoring_prompt),
    "title": ("title.txt", title_prompt),
    "clustering": ("clustering.txt", clustering_prompt),
}


def _stock_prompt_dirs() -> tuple[Path, ...]:
    from backend.core.shared_config import PROMPT_DIR

    candidates = [
        PROMPT_DIR,
        Path(__file__).resolve().parents[1] / "prompt",
        Path(__file__).resolve().parents[2] / "prompt",
    ]
    seen: list[Path] = []
    for candidate in candidates:
        try:
            resolved = candidate.resolve()
        except OSError:
            resolved = candidate
        if resolved not in seen:
            seen.append(resolved)
    return tuple(seen)


def _with_target_language_directive(text: str, output_language: str) -> str:
    if output_language != "en":
        return f"{text.rstrip()}\n\n{_lang_directive(output_language)}"
    return text


def load_localized_prompt(
    step_key: str,
    *,
    output_language: str = "en",
    prompt_files: Optional[Mapping[str, Path]] = None,
) -> str:
    """Resolve a localized prompt template for non-Chinese runs.

    Respects custom prompt files outside the stock prompt directories, while
    mapping stock Chinese prompt paths (including category-specific files) to
    their localized ``en/`` counterparts before falling back to inline prompts.
    """
    en_filename, fallback_fn = _STEP_PROMPT_SPECS[step_key]
    stock_dirs = _stock_prompt_dirs()
    category: Optional[str] = None

    if prompt_files is not None:
        candidate = prompt_files.get(step_key)
        if candidate is None and step_key == "recommendation":
            candidate = prompt_files.get("scoring")
        if candidate is not None:
            raw_path = Path(candidate)
            try:
                resolved = raw_path.resolve()
            except OSError:
                resolved = raw_path

            matched_rel: Optional[Path] = None
            for stock_dir in stock_dirs:
                try:
                    matched_rel = resolved.relative_to(stock_dir)
                    break
                except ValueError:
                    continue

            if matched_rel is None:
                # Custom user/test prompt path outside stock directories: preserve as-is.
                return raw_path.read_text(encoding="utf-8")

            parts = matched_rel.parts
            if parts and parts[0] in ("en", "languages"):
                if raw_path.is_file():
                    text = raw_path.read_text(encoding="utf-8")
                    return _with_target_language_directive(text, output_language) if parts[0] == "en" else text
            elif len(parts) >= 2:
                category = parts[0]

    if category:
        for stock_dir in stock_dirs:
            cat_path = stock_dir / "en" / category / en_filename
            if cat_path.is_file():
                return _with_target_language_directive(cat_path.read_text(encoding="utf-8"), output_language)
    for stock_dir in stock_dirs:
        default_en = stock_dir / "en" / en_filename
        if default_en.is_file():
            return _with_target_language_directive(default_en.read_text(encoding="utf-8"), output_language)

    return fallback_fn(output_language)
