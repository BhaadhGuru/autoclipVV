"""Pull HTTP status and UpstreamErrorType from workspace/logs. Never keep bodies or keys."""
from __future__ import annotations

import re
from pathlib import Path
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.core.llm_telemetry import sanitize_upstream_error_type
from backend.core.upstream_errors import classify_upstream_error

try:
    from .mask import redact_text
except ImportError:
    from scripts.provider_e2e.mask import redact_text

_STATUS = re.compile(r'(?:Error code|status(?:[_ ]code)?|HTTP)\D+(\d{3})\b', re.I)
_FAIL_LINE = re.compile(r'(OpenAI调用失败|Gemini调用失败|API调用失败|Error code:\s*\d{3}).*', re.I)


def http_status_of(value: Any) -> int | None:
    try:
        status = int(value)
    except (TypeError, ValueError):
        return None
    if 400 <= status <= 599:
        return status
    return None


def classify_http(status: int | None, blob: str | None = None) -> str | None:
    if status is None and not blob:
        return None
    classified = classify_upstream_error(status, blob)
    return sanitize_upstream_error_type(classified.error_type.value)


def excerpt(text: str, limit: int = 180) -> str:
    clean = redact_text(text or '')
    clean = re.sub(r'https?://[^\s]+', lambda match: match.group(0).split('/')[2], clean)
    return clean[:limit]


def from_workspace(workspace: dict[str, Any]) -> dict[str, Any]:
    generation = workspace.get('generation') or {}
    analysis = workspace.get('analysis') or {}
    status = (
        http_status_of(generation.get('http_status'))
        or http_status_of(analysis.get('http_status'))
    )
    blob = excerpt(str(generation.get('error') or analysis.get('error') or ''))
    return {
        'http_status': status,
        'error_class': classify_http(status, blob or None),
        'log_excerpt': blob or None,
    }


def from_backend_log(path: Path | None) -> dict[str, Any]:
    if path is None or not path.is_file():
        return {'http_status': None, 'error_class': None, 'log_excerpt': None}
    text = redact_text(path.read_text(encoding='utf-8', errors='replace'))
    statuses = [http_status_of(item) for item in _STATUS.findall(text)]
    status = next((item for item in reversed(statuses) if item), None)
    lines = [line.strip() for line in text.splitlines() if _FAIL_LINE.search(line)]
    snippet = excerpt(lines[-1]) if lines else None
    return {
        'http_status': status,
        'error_class': classify_http(status, snippet),
        'log_excerpt': snippet,
    }


def merge_diagnosis(*parts: dict[str, Any]) -> dict[str, Any]:
    out = {'http_status': None, 'error_class': None, 'log_excerpt': None}
    for part in parts:
        if not part:
            continue
        if out['http_status'] is None:
            out['http_status'] = part.get('http_status')
        if out['error_class'] is None:
            out['error_class'] = part.get('error_class')
        if out['log_excerpt'] is None:
            out['log_excerpt'] = part.get('log_excerpt')
    if out['http_status'] and not out['error_class']:
        out['error_class'] = classify_http(out['http_status'])
    return out


_CLOUD_KEY_ENVS = (
    'OPENAI_API_KEY', 'API_OPENAI_API_KEY', 'DASHSCOPE_API_KEY', 'API_DASHSCOPE_API_KEY',
    'DEEPSEEK_API_KEY', 'GEMINI_API_KEY', 'GOOGLE_API_KEY', 'SILICONFLOW_API_KEY',
    'API88_API_KEY', 'INFISTAR_API_KEY', 'APIMART_API_KEY', 'COMETAPI_API_KEY',
    'NOVITA_API_KEY', 'POYO_API_KEY', 'SEED_API_KEY', 'KIMI_API_KEY', 'GLM_API_KEY', 'GROK_API_KEY',
)

_SAMPLE_EN_SRT = """1
00:00:00,000 --> 00:00:04,500
Welcome to the podcast. Today we are talking about why local AI video editing beats cloud latency.

2
00:00:04,500 --> 00:00:09,500
First, running a fourteen billion parameter model locally removes per-minute API costs and keeps raw footage private.

3
00:00:09,500 --> 00:00:15,000
Second, when captions are aligned directly with sentence boundaries, viewers retain forty percent more of the clip.

4
00:00:15,000 --> 00:00:21,000
Third, encoding with NVENC hardware acceleration cuts export wait times from minutes down to a few seconds.

5
00:00:21,000 --> 00:00:27,000
Finally, keeping temporary audio and model weights on a fast secondary drive avoids filling up the system disk.
"""


def run_local_six_step_diagnostic(
    *,
    model: str = 'qwen2.5:14b',
    base_url: str = 'http://localhost:11434/v1',
    num_ctx: int = 16384,
    output_language: str = 'en',
) -> dict[str, Any]:
    """Run all 6 pipeline steps locally against Ollama with cloud keys stripped."""
    import json
    import os
    import tempfile
    import time

    for key in _CLOUD_KEY_ENVS:
        os.environ.pop(key, None)
    os.environ['AUTOCLIP_LOCAL_ONLY'] = '1'
    os.environ['AUTOCLIP_OUTPUT_LANGUAGE'] = output_language
    os.environ['AUTOCLIP_OLLAMA_NUM_CTX'] = str(num_ctx)
    os.environ['LLM_PROVIDER'] = 'ollama'
    os.environ['LLM_MODEL'] = model
    os.environ['OPENAI_BASE_URL'] = base_url

    from backend.core import llm_manager as lm_mod
    from backend.pipeline.step1_outline import run_step1_outline
    from backend.pipeline.step2_timeline import run_step2_timeline
    from backend.pipeline.step3_scoring import run_step3_scoring
    from backend.pipeline.step4_title import run_step4_title
    from backend.pipeline.step5_clustering import run_step5_clustering
    from backend.pipeline.step6_video import run_step6_video

    with tempfile.TemporaryDirectory(prefix='autoclip_diag_', ignore_cleanup_errors=True) as tmp:
        root = Path(tmp)
        os.environ['AUTOCLIP_DATA_DIR'] = str(root / 'data')
        lm_mod._llm_manager = None  # force fresh isolated local-only manager

        meta_dir = root / 'metadata'
        clips_dir = root / 'clips'
        collections_dir = root / 'collections'
        meta_dir.mkdir(parents=True, exist_ok=True)
        clips_dir.mkdir(parents=True, exist_ok=True)
        collections_dir.mkdir(parents=True, exist_ok=True)

        srt_path = root / 'input.srt'
        srt_path.write_text(_SAMPLE_EN_SRT, encoding='utf-8')
        sample_video = REPO_ROOT / 'backend' / 'assets' / 'example' / 'source.mp4'

        info = lm_mod.get_llm_manager().get_current_provider_info()
        report: dict[str, Any] = {
            'provider': info.get('provider'),
            'model': info.get('model'),
            'base_url': info.get('base_url'),
            'num_ctx': num_ctx,
            'output_language': output_language,
            'steps': {},
        }

        t0 = time.monotonic()
        outlines = run_step1_outline(srt_path, metadata_dir=meta_dir, output_language=output_language)
        report['steps']['step1_outline'] = {'ok': bool(outlines), 'count': len(outlines), 'sec': round(time.monotonic() - t0, 2)}

        t1 = time.monotonic()
        timeline = run_step2_timeline(meta_dir / 'step1_outline.json', metadata_dir=meta_dir, output_language=output_language)
        report['steps']['step2_timeline'] = {'ok': bool(timeline), 'count': len(timeline), 'sec': round(time.monotonic() - t1, 2)}

        t2 = time.monotonic()
        scored = run_step3_scoring(meta_dir / 'step2_timeline.json', metadata_dir=meta_dir, output_language=output_language)
        report['steps']['step3_scoring'] = {'ok': bool(scored), 'count': len(scored), 'sec': round(time.monotonic() - t2, 2)}

        t3 = time.monotonic()
        titled = run_step4_title(meta_dir / 'step3_high_score_clips.json', metadata_dir=str(meta_dir), output_language=output_language)
        report['steps']['step4_title'] = {'ok': bool(titled), 'count': len(titled), 'sec': round(time.monotonic() - t3, 2)}

        t4 = time.monotonic()
        collections = run_step5_clustering(meta_dir / 'step4_titles.json', metadata_dir=str(meta_dir), output_language=output_language)
        report['steps']['step5_clustering'] = {'ok': isinstance(collections, list), 'count': len(collections), 'sec': round(time.monotonic() - t4, 2)}

        t5 = time.monotonic()
        if sample_video.is_file():
            step6_res = run_step6_video(
                clips_with_titles_path=meta_dir / 'step4_titles.json',
                collections_path=meta_dir / 'step5_collections.json',
                input_video=sample_video,
                output_dir=root / 'output',
                clips_dir=str(clips_dir),
                collections_dir=str(collections_dir),
                metadata_dir=str(meta_dir),
            )
            generated_clips = list(clips_dir.glob('*.mp4'))
            report['steps']['step6_video'] = {
                'ok': bool(generated_clips) or bool(step6_res),
                'clips_written': len(generated_clips),
                'sec': round(time.monotonic() - t5, 2),
            }
        else:
            report['steps']['step6_video'] = {'ok': False, 'error': 'sample_video_missing', 'sec': 0.0}

        # Verify zero CJK leaks in English outputs
        cjk_re = re.compile(r'[\u4e00-\u9fff]')
        blob = json.dumps({'outlines': outlines, 'titled': titled, 'collections': collections}, ensure_ascii=False)
        report['cjk_leaks'] = bool(cjk_re.search(blob)) if output_language == 'en' else False
        report['all_passed'] = all(s.get('ok') for s in report['steps'].values()) and not report['cjk_leaks']
        return report


if __name__ == '__main__':
    import argparse
    import json

    parser = argparse.ArgumentParser(description='Verify local Ollama qwen2.5:14b 6-step pipeline with zero cloud keys.')
    parser.add_argument('--model', default='qwen2.5:14b')
    parser.add_argument('--base-url', default='http://localhost:11434/v1')
    parser.add_argument('--num-ctx', type=int, default=16384)
    parser.add_argument('--lang', default='en')
    args = parser.parse_args()
    result = run_local_six_step_diagnostic(
        model=args.model,
        base_url=args.base_url,
        num_ctx=args.num_ctx,
        output_language=args.lang,
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))
    raise SystemExit(0 if result.get('all_passed') else 1)
