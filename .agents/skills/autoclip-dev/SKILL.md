---
name: autoclip-dev
description: >-
  Contributor engineering workflow and contract checklist for developing, refactoring,
  and testing the AutoClip codebase (backend Python, Tauri/Rust, 20-locale i18n,
  local Ollama qwen2.5:14b, CUDA faster-whisper, NVENC, and CI guards). Use when
  editing AutoClip source code, running tests, or diagnosing environment/contract failures.
---

# AutoClip Contributor Development Workflow

## 1. Fast Deterministic Pre-Flight

Before editing code or diagnosing environment issues, run the stdlib-only verifier:

```powershell
python scripts/harness_check.py                # full contract + ci_guards + toolchain readiness
python scripts/harness_check.py --skip-ci-guards --json  # ~2s instant check
```

## 2. Windows Python & Test Runner

- Always use the repo's Python 3.11 virtual environment for `pytest`, `ruff`, and scripts:
  ```powershell
  .venv\Scripts\python.exe -m pytest <test_paths> -v
  ```
- Avoid global `python -m pytest` on Windows (may pick Python 3.14 or trip the `xonsh` pytest plugin `NoConsoleScreenBufferError`; if global Python is ever unavoidable, pass `-p no:xonsh`).
- If `.venv` is missing, bootstrap with:
  ```powershell
  uv venv --python 3.11 .venv
  uv pip install --python .venv\Scripts\python.exe -r requirements.txt -r requirements/requirements-test.txt pip
  ```
  (`pip` inside `.venv` is required by `test_installed_wheel_loads_catalog_outside_the_repo`.)

## 3. High-Friction Repo Contracts (Check Before Editing)

1. **20-Locale Failure Catalog (`backend/core/failure_messages.json`)**:
   - Every sentence in `failure_messages.json` is an exact i18n key across all **20** files in `frontend/src/i18n/locales/*.json` (`test_failure_code_catalog.py`). Never edit `failure_messages.json` strings without updating all 20 locale JSONs; use `failure_codes.localized_sentence(code, locale)` for localized backend strings.
   - Non-test Python files under `backend/` must never duplicate a raw sentence literal from `failure_messages.json` (`scripts/ci_guards.py`).
2. **Provider Presets Single Source of Truth (`backend/presets/provider_presets.json`)**:
   - Never hardcode provider hostnames (e.g., `localhost:11434`, `api.deepseek.com`, `dashscope.aliyuncs.com`) inside `cloud_presets.py`, `local_presets.py`, `model_catalog.py`, `providers.ts`, or `modelDefaults.ts` (`test_provider_presets.py`). Always derive defaults from `get_catalog()`.
3. **CI Guard Bans (`scripts/ci_guards.py`)**:
   - Never name test files `test_r<N>*` / `test_i<N>*` or put review-round IDs in comments/docstrings.
   - Avoid casefold path/directory collisions on Windows/macOS.
4. **Strict API & Default Contracts**:
   - `GET /studio/analysis-preferences` default response must remain exact keys `{'analysis_mode': 'auto', 'allow_visual_screening': True}` when optional locks like `output_language` are unset (`test_analysis_routing.py`).
   - `video_encoder._candidates()` on Windows/Linux must stay `['h264_nvenc', 'h264_qsv', 'h264_amf']`; `resolve_local_whisper_backend()` defaults to `('cpu', 'int8')` unless `AUTOCLIP_WHISPER_DEVICE` or `AUTOCLIP_LOCAL_ONLY` is set.

## 4. Local-First Workstation Verification

- **Language propagation**: `.venv\Scripts\python.exe -m pytest backend/tests/test_explicit_language_815.py backend/tests/test_english_only.py backend/tests/test_language_propagation.py -v`
- **Local Ollama `qwen2.5:14b` 6-step diagnostic** (air-gapped, zero cloud keys):
  `.venv\Scripts\python.exe scripts/provider_e2e/diagnose.py`
- **Local FFmpeg/NVENC/VRAM benchmark**:
  `.venv\Scripts\python.exe scripts/fast_output_benchmark.py --local`
- **Python correctness lint (blocking)**:
  `.venv\Scripts\python.exe -m ruff check --select E9,F63,F7,F82 backend`
