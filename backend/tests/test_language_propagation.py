"""Regression tests for output language propagation and zero-CJK English outputs."""
from __future__ import annotations

import json
import re

import pytest

from backend.core import failure_codes
from backend.core.output_language import has_cjk, resolve_output_language
from backend.pipeline.quality import DurationProfile, align_scores
from backend.pipeline.scoring_backend import LLMScoringBackend
from backend.pipeline.step1_outline import OutlineExtractor
from backend.pipeline.step2_timeline import TimelineExtractor
from backend.pipeline.step3_scoring import ClipScorer
from backend.pipeline.step4_title import TitleGenerator
from backend.pipeline.step5_clustering import ClusteringEngine
from backend.services.platform_strategy import effective_language_for_strategy, platform_strategy
from backend.services.progress_message_adapter import ProgressMessageAdapter
from backend.services.studio import analysis_preferences as prefs, hooks, packaging, post_copy, titles
from backend.services.studio.models import Draft, Scene
from backend.utils.error_response import ErrorCode, ErrorResponse

CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def test_output_language_override_locks_chinese_platforms_to_english(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTOCLIP_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("AUTOCLIP_OUTPUT_LANGUAGE", "en")

    for pid in ("douyin", "xiaohongshu", "bilibili", "wechat_channels", "kuaishou", "original"):
        assert effective_language_for_strategy(pid) == "en"

    sent_prompts = []
    sent_payloads = []

    def fake_post_model(prompt, payload):
        sent_prompts.append(prompt)
        sent_payloads.append(payload)
        return {
            "posts": {
                "douyin": {
                    "title": "Why focused edits beat long intros",
                    "description": "Cut dead space and lead with the payoff.",
                    "tags": ["editing", "retention"],
                },
                "xiaohongshu": {
                    "title": "Three rules for cleaner podcast clips",
                    "description": "Align captions and keep the opening under three seconds.",
                    "tags": ["podcast", "captions"],
                },
            }
        }

    posts = post_copy.build_posts(
        "为什么专注剪辑更有效",
        ["Focused editing and aligned captions improve podcast retention."],
        ["douyin", "xiaohongshu"],
        call=fake_post_model,
    )
    assert not CJK_RE.search(sent_prompts[0])
    assert not CJK_RE.search(json.dumps(sent_payloads[0]["rules"], ensure_ascii=False))
    assert not CJK_RE.search(json.dumps(posts, ensure_ascii=False))


def test_packaging_uses_english_prompt_and_keeps_highlights_when_overriding_douyin(monkeypatch):
    monkeypatch.setenv("AUTOCLIP_OUTPUT_LANGUAGE", "en")
    prompts = []

    def fake_pkg_model(prompt, payload):
        prompts.append(prompt)
        return {
            "title_lines": ["Keep Editing Simple"],
            "accent_line": 0,
            "segments": [],
            "speakers": [],
            "tags": [{"line": 0, "text": "Cut the fluff"}],
            "highlights": [{"line": 0, "word": "simple"}],
        }

    draft = {"id": "d1", "title": "Keep it simple", "hook": "", "language": "source"}
    lines = [{"start": 0.0, "end": 3.0, "text": "Keep your editing workflow simple and focused."}]
    result = packaging.build_packaging(draft, lines, platform_strategy("douyin"), call=fake_pkg_model)
    assert result["audience_language"] == "en"
    assert not CJK_RE.search(prompts[0])
    assert not CJK_RE.search(json.dumps(result, ensure_ascii=False))
    assert result["highlights"] == [{"at": 0.0, "text": "simple"}]


def test_hooks_uses_english_prompt_and_strips_cjk_on_english_target(monkeypatch):
    monkeypatch.setenv("AUTOCLIP_OUTPUT_LANGUAGE", "en")
    captured = []

    def fake_llm(system_prompt, payload):
        captured.append((system_prompt, payload))
        return {
            "variants": [
                {"angle": "contrarian", "text": "Most clips fail in the first three seconds", "recommended_style": "editorial"},
                {"angle": "result", "text": "Five finished clips in ten minutes", "recommended_style": "comic"},
                {"angle": "question", "text": "Why do viewers drop off before the punchline?", "recommended_style": "frosted"},
            ],
            "highlights": [{"id": payload["candidates"][0]["id"], "reason": "Direct payoff quote"}],
        }

    draft = Draft(
        id="d-en",
        title="AI Editing Workflow",
        aspect="portrait",
        layout="crop",
        scenes=[Scene(id="s1", label="Intro", start=0.0, end=20.0, crop_x=0.5)],
    )
    cues = [
        (0.0, 2.0, "Welcome back to the studio"),
        (5.0, 8.0, "Most clips fail in the first three seconds"),
        (12.0, 15.0, "Five finished clips in ten minutes"),
    ]
    pkg = hooks.generate_hook_package(draft, cues, strategy_id="douyin", llm_fn=fake_llm)
    assert not CJK_RE.search(captured[0][0])
    assert not CJK_RE.search(captured[0][1]["platform_tone"])
    assert not CJK_RE.search(json.dumps(pkg, ensure_ascii=False))


def test_pipeline_steps_1_to_5_use_english_prompts_and_fallbacks(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTOCLIP_OUTPUT_LANGUAGE", "en")
    assert resolve_output_language() == "en"

    outline = OutlineExtractor(metadata_dir=tmp_path, output_language="en")
    timeline = TimelineExtractor(metadata_dir=tmp_path, output_language="en")
    scorer = ClipScorer(metadata_dir=tmp_path, output_language="en")
    titler = TitleGenerator(metadata_dir=tmp_path, output_language="en")
    clusterer = ClusteringEngine(metadata_dir=tmp_path, output_language="en")

    assert not has_cjk(outline.outline_prompt)
    assert not has_cjk(timeline.timeline_prompt)
    assert not has_cjk(scorer.recommendation_prompt)
    assert isinstance(scorer.scoring_backend, LLMScoringBackend)
    assert not has_cjk(scorer.scoring_backend.prompt)
    assert not has_cjk(titler.title_prompt)
    assert not has_cjk(clusterer.clustering_prompt)

    profile = DurationProfile("short", 120.0, 15.0, (20.0, 60.0), 90.0, (2, 4), 1, 5)
    assert not has_cjk(profile.prompt_hint("en"))

    aligned, _ = align_scores([{"id": "1", "outline": "Topic A"}], [])
    assert not has_cjk(aligned[0]["recommend_reason"])

    defaults = clusterer._create_default_collections(
        [{"id": "1", "final_score": 0.9}, {"id": "2", "final_score": 0.85}]
    )
    assert defaults and not has_cjk(json.dumps(defaults, ensure_ascii=False))


def test_progress_error_and_failure_helpers_respect_english_locale(monkeypatch, tmp_path):
    monkeypatch.setenv("AUTOCLIP_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("AUTOCLIP_OUTPUT_LANGUAGE", "en")

    simple = ProgressMessageAdapter.to_simple({"project_id": "p1", "progress": 42})
    assert simple["step_name"] == "Processing"
    assert not has_cjk(simple["step_name"])

    err = ErrorResponse(ErrorCode.VALIDATION_ERROR, "bad input")
    assert not has_cjk(err.user_message)

    localized = failure_codes.localized_sentence("provider_error", locale="en")
    assert localized and not has_cjk(localized)

    with pytest.raises(failure_codes.UserFacingError) as exc:
        titles.title_layout(" ".join(["extremelylongheadlineword"] * 10), "card", 100, 100, language="en")
    assert not has_cjk(str(exc.value))

    assert prefs.set_output_language("en") == "en"
    assert prefs.load().output_language == "en"
    assert prefs.set_output_language(None) is None
    assert "output_language" not in prefs.load().model_dump()
