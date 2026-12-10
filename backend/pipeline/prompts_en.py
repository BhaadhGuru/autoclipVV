"""Language-aware English prompt templates for Pipeline Steps 1-5.

Used whenever the resolved output language is non-Chinese so local and cloud
models receive zero hardcoded Chinese instructions or few-shot examples.
"""
from __future__ import annotations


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
