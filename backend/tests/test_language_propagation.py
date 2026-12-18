"""Regression tests for output language propagation and zero-CJK English outputs."""
from __future__ import annotations

import json
import re
from pathlib import Path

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


def test_english_prompt_templates_exist_mirrored_and_zero_cjk():
    from pathlib import Path

    repo_root = Path(__file__).resolve().parents[2]
    be_en = repo_root / "backend" / "prompt" / "en"
    root_en = repo_root / "prompt" / "en"

    be_files = sorted(p.relative_to(be_en).as_posix() for p in be_en.rglob("*.txt"))
    root_files = sorted(p.relative_to(root_en).as_posix() for p in root_en.rglob("*.txt"))
    assert len(be_files) == 41
    assert be_files == root_files

    cjk_ext_re = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf\u3000-\u303f\uff00-\uffef]")
    for rel in be_files:
        be_bytes = (be_en / rel).read_bytes()
        root_bytes = (root_en / rel).read_bytes()
        assert be_bytes == root_bytes, f"mirror mismatch for {rel}"
        assert not cjk_ext_re.search(be_bytes.decode("utf-8")), f"CJK found in {rel}"


def test_every_english_outline_and_recommendation_contract():
    from pathlib import Path
    from types import SimpleNamespace

    repo_root = Path(__file__).resolve().parents[2]
    be_en = repo_root / "backend" / "prompt" / "en"

    outline_paths = [be_en / "outline.txt"] + sorted(be_en.glob("*/outline.txt"))
    assert len(outline_paths) == 8
    extractor = OutlineExtractor.__new__(OutlineExtractor)
    for path in outline_paths:
        source = path.read_text(encoding="utf-8")
        examples = re.findall(r"```json\s*(\[.*?\])\s*```", source, re.S)
        assert examples, path
        for example in examples:
            assert extractor._parse_outline_response(example, 0), path

    rec_paths = [be_en / "recommendation.txt"] + sorted(be_en.glob("*/recommendation.txt"))
    assert len(rec_paths) == 8
    for path in rec_paths:
        calls = []
        client = SimpleNamespace(
            call_with_retry=lambda prompt, data, _calls=calls: _calls.append((prompt, data)) or '[{"id":"8","final_score":0.8}]',
            parse_json_response=json.loads,
        )
        result = LLMScoringBackend(
            client,
            path.read_text(encoding="utf-8"),
            output_language="en",
        ).score([{"id": "8", "outline": "topic", "transcript": "spoken words"}])
        assert result[0]["final_score"] == 0.8
        assert not has_cjk(calls[0][0])


def test_category_prompt_resolution_and_custom_override_under_english(tmp_path):
    from backend.core.shared_config import get_prompt_files

    categories = ("default", "business", "content_review", "entertainment", "experience", "knowledge", "opinion", "speech")
    for category in categories:
        en_files = get_prompt_files(category, output_language="en")
        assert "/prompt/en/" in en_files["outline"].as_posix()
        if category != "default":
            assert f"/prompt/en/{category}/" in en_files["outline"].as_posix()

    zh_business = get_prompt_files("business", output_language="zh")
    outline = OutlineExtractor(metadata_dir=tmp_path, prompt_files=zh_business, output_language="en")
    timeline = TimelineExtractor(metadata_dir=tmp_path, prompt_files=zh_business, output_language="en")
    scorer = ClipScorer(prompt_files=zh_business, metadata_dir=tmp_path, output_language="en")
    titler = TitleGenerator(metadata_dir=tmp_path, prompt_files=zh_business, output_language="en")
    clusterer = ClusteringEngine(metadata_dir=tmp_path, prompt_files=zh_business, output_language="en")

    for text in (
        outline.outline_prompt,
        timeline.timeline_prompt,
        scorer.recommendation_prompt,
        scorer.scoring_backend.prompt,
        titler.title_prompt,
        clusterer.clustering_prompt,
    ):
        assert not has_cjk(text)
    assert "Business & Finance" in outline.outline_prompt

    custom_prompt = tmp_path / "custom_cluster.txt"
    custom_prompt.write_text("CUSTOM_CLUSTER_PROMPT", encoding="utf-8")
    custom_clusterer = ClusteringEngine(
        metadata_dir=tmp_path,
        prompt_files={"clustering": custom_prompt},
        output_language="en",
    )
    assert custom_clusterer.clustering_prompt == "CUSTOM_CLUSTER_PROMPT"


def test_inline_prompts_clip_finder_intelligence_and_provider_validation_zero_cjk(monkeypatch):
    from backend.pipeline import clip_finder
    from backend.services import provider_validation
    from backend.services.studio import intelligence

    sent_prompts = []

    def fake_clip_call(prompt, payload):
        sent_prompts.append(prompt)
        return {
            "clips": [
                {
                    "start": 0,
                    "end": 18,
                    "title": "Focused opening segment",
                    "reason": "Clear core insight in a complete thought.",
                    "score": 0.9,
                }
            ]
        }

    entries = [
        {"start_time": f"00:{i * 5 // 60:02d}:{i * 5 % 60:02d},000", "end_time": f"00:{(i + 1) * 5 // 60:02d}:{(i + 1) * 5 % 60:02d},000", "text": f"Sentence {i}."}
        for i in range(24)
    ]
    clips = clip_finder.find_clips(entries, fake_clip_call, threshold=0.7, output_language="en")
    assert clips and not has_cjk(sent_prompts[0])

    captured_text_json = []

    class _FakeLLMManager:
        def get_current_provider_info(self):
            return {"available": True}

    class _FakeLLMClient:
        llm_manager = _FakeLLMManager()

        def call_with_retry(self, prompt, data):
            captured_text_json.append(prompt)
            return '{"ok": true}'

    monkeypatch.setattr("backend.utils.llm_client.LLMClient", lambda: _FakeLLMClient())
    monkeypatch.setenv("AUTOCLIP_OUTPUT_LANGUAGE", "en")
    assert intelligence.text_json("Summarize in English.", {"text": "hello"}) == {"ok": True}
    assert captured_text_json and not has_cjk(captured_text_json[0])

    monkeypatch.setenv("AUTOCLIP_OUTPUT_LANGUAGE", "zh")
    assert intelligence.text_json("Summarize in English.", {"text": "hello"}) == {"ok": True}
    assert not has_cjk(captured_text_json[1])

    assert not has_cjk(provider_validation._load_outline_prompt(language="en"))


def test_cover_and_planning_prompts_zero_cjk_when_english(monkeypatch):
    from backend.services import cover_fidelity, cover_planner
    from backend.services.studio import cover_design, intelligence, planning

    monkeypatch.setenv("AUTOCLIP_OUTPUT_LANGUAGE", "en")

    captured_content = []
    monkeypatch.setattr(intelligence, "source_frame_analysis_allowed", lambda: True)
    monkeypatch.setattr(cover_design, "_thumb", lambda *_a, **_kw: "data:image/jpeg;base64,stub")
    monkeypatch.setattr("backend.services.studio.vision_settings.effective", lambda: {"model": "gpt-4o"})

    def fake_vision_call(content, config=None):
        captured_content.append(content)
        return {
            "best": 1,
            "runner_up": 0,
            "reason": "Clear subject framing on the left.",
            "rejection": "",
            "subject": "Speaker facing right.",
            "crop_boundary": "Keep shoulders and torso above waist.",
            "text_zone": "right",
            "composition": "Place title on dark background to the right.",
            "lines": ["Focus Over", "Speed"],
            "emphasis": "Focus",
            "typography": "Light top line, bold second line.",
            "accent": "#FF5500",
            "color_reason": "Contrasts cleanly against cool studio wall.",
        }

    monkeypatch.setattr(intelligence, "vision_call", fake_vision_call)
    ctx = {
        "title": "Focus Over Speed",
        "strategy": "youtube_shorts",
        "size": [720, 1280],
        "locked": False,
        "design": {"accent": "", "emphasis": ""},
    }
    outcome = cover_planner.inspect(
        [(b"frame-bytes", 1.5)],
        ctx,
        [{"start": 0.0, "end": 3.0, "text": "Focus over speed."}],
    )
    assert outcome["status"] == "planned"
    text_parts = [item["text"] for item in captured_content[0] if item.get("type") == "text"]
    assert text_parts and all(not has_cjk(part) for part in text_parts)
    assert any("Candidate 1" in part for part in text_parts)

    assert not has_cjk(cover_fidelity._locate_title_prompt("Focus Over Speed"))
    assert not has_cjk(cover_fidelity._read_title_crop_prompt("Focus Over Speed"))
    cmp_prompt, cmp_labels = cover_fidelity._compare_prompt_and_labels(True)
    assert not has_cjk(cmp_prompt)
    assert all(not has_cjk(label) for label in cmp_labels)

    screening = planning._screening_prompt(
        120.0,
        {"width": 1920, "height": 1080},
        no_audio=False,
        short=False,
        instruction="Highlight key insights.",
    )
    assert not has_cjk(screening)


def test_wave5_studio_inline_prompts_language_routing(monkeypatch, tmp_path):
    from backend.api.v1 import studio as studio_api
    from backend.services.studio import cover_design, game_edits, intelligence, jobs, models, subtitle_promo

    # 1. game_edits._propose_edits
    ge_prompts = []
    monkeypatch.setattr(
        game_edits.intelligence,
        "text_json",
        lambda prompt, payload: ge_prompts.append(prompt) or {"edits": []},
    )
    shots = [{"start": 0.0, "end": 5.0, "label": "Clutch", "evidence": "Play"}]
    choices = [{0: (0.0, 2.0, "Nice!")}]
    monkeypatch.setenv("AUTOCLIP_OUTPUT_LANGUAGE", "en")
    assert game_edits._propose_edits(shots, {0}, choices, 15, 30, subtitle=True) == []
    assert ge_prompts[-1] == game_edits._PROMPT_EN and not has_cjk(ge_prompts[-1])
    monkeypatch.setenv("AUTOCLIP_OUTPUT_LANGUAGE", "zh")
    assert game_edits._propose_edits(shots, {0}, choices, 15, 30, subtitle=True) == []
    assert ge_prompts[-1] == game_edits._PROMPT

    # 2. cover_design._choose_with_vision
    cd_calls = []
    monkeypatch.setattr(intelligence, "source_frame_analysis_allowed", lambda: True)
    monkeypatch.setattr("backend.services.studio.vision_settings.effective", lambda: {"model": "gpt-4o"})
    monkeypatch.setattr(cover_design, "_thumb", lambda *_a, **_kw: "data:image/jpeg;base64,stub")
    monkeypatch.setattr(
        intelligence,
        "vision_call",
        lambda content, _cfg=None: cd_calls.append(content) or {"best": 1},
    )
    cands = [(b"img1", None, 10.0, True, 1.0)]
    monkeypatch.setenv("AUTOCLIP_OUTPUT_LANGUAGE", "en")
    assert cover_design._choose_with_vision(cands, "Alice", "Bob") == (0, True)
    en_parts = [c["text"] for c in cd_calls[-1] if c.get("type") == "text"]
    assert all(not has_cjk(t) for t in en_parts) and "Frame 1" in en_parts
    monkeypatch.setenv("AUTOCLIP_OUTPUT_LANGUAGE", "zh")
    assert cover_design._choose_with_vision(cands, "Alice", "Bob") == (0, True)
    zh_parts = [c["text"] for c in cd_calls[-1] if c.get("type") == "text"]
    assert any("画面 1" in t for t in zh_parts)

    # 3. jobs._burned_caption_language
    job_calls = []
    video_file = tmp_path / "clip.mp4"
    video_file.write_bytes(b"00")
    monkeypatch.setattr("backend.services.publish_export._probe", lambda _v: {"duration": 10.0})
    monkeypatch.setattr(
        "subprocess.run",
        lambda cmd, **_kw: Path(cmd[-1]).write_bytes(b"jpg"),
    )
    monkeypatch.setattr(
        intelligence,
        "vision_call",
        lambda content, _cfg=None: job_calls.append(content) or {"language": "en"},
    )
    monkeypatch.setenv("AUTOCLIP_OUTPUT_LANGUAGE", "en")
    assert jobs._burned_caption_language(video_file, True, title="Interview") == "en"
    assert job_calls[-1][0]["text"] == jobs.BURNED_LANGUAGE_PROMPT_EN
    assert not has_cjk(job_calls[-1][0]["text"])
    monkeypatch.setenv("AUTOCLIP_OUTPUT_LANGUAGE", "zh")
    assert jobs._burned_caption_language(video_file, True, title="Interview") == "en"
    assert job_calls[-1][0]["text"] == jobs.BURNED_LANGUAGE_PROMPT

    # 4. subtitle_promo.make_promos
    promo_calls = []
    monkeypatch.setattr(
        subtitle_promo,
        "make_highlights",
        lambda *_a, **_kw: [
            {
                "id": "d1",
                "title": "Sample",
                "hook": "Look",
                "scenes": [{"id": "s1", "start": 0.0, "end": 5.0}],
            }
        ],
    )
    monkeypatch.setattr(
        subtitle_promo,
        "_load_srt_entries",
        lambda _pid: [{"start_time": "00:00:00,500", "end_time": "00:00:04,500", "text": "Great workflow"}],
    )
    monkeypatch.setattr(
        subtitle_promo.intelligence,
        "text_json",
        lambda prompt, payload: promo_calls.append(prompt) or {
            "drafts": [{"candidate": 0, "title": "Clean Promo", "hook": "Start fast"}]
        },
    )
    out = subtitle_promo.make_promos("p1", [], models.Preferences(language="en"), 20.0)
    assert len(out) == 1
    assert promo_calls[-1] == subtitle_promo._PROMO_PROMPT_EN and not has_cjk(promo_calls[-1])

    # 5. api.v1.studio.rewrite
    rw_calls = []
    draft = models.Draft(
        id="d1",
        title="Original",
        hook="Hook",
        language="en",
        scenes=[models.Scene(id="s1", start=0.0, end=5.0)],
    )
    req = models.RewriteRequest(draft=draft, instruction="Tighten hook")
    monkeypatch.setattr(studio_api, "project_or_404", lambda _pid, _db: None)
    monkeypatch.setattr(studio_api.store, "read", lambda _pid: {"drafts": [{"id": "d1"}]})
    monkeypatch.setattr(
        studio_api.intelligence,
        "text_json",
        lambda prompt, payload: rw_calls.append(prompt) or {"title": "Sharper", "hook": "Tighter"},
    )
    rewritten = studio_api.rewrite("p1", req, db=None)
    assert rewritten.title == "Sharper"
    assert rw_calls[-1] == studio_api._REWRITE_PROMPT_EN and not has_cjk(rw_calls[-1])
