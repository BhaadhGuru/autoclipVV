# Product Guidelines: AutoClip

## Voice & UX Principles
- **Local-First & Privacy-Preserving**: Keep user media, API keys, and personal paths strictly on-machine; never leak raw credentials, transcripts, or personal paths into logs, telemetry, or public artifacts.
- **Clarity Over Hype**: User-facing copy, titles, and failure hints must be grounded, actionable, and honest about failures (never silently succeed with zero clips).
- **20-Locale Parity**: All 20 UI locale files (`frontend/src/i18n/locales/*.json`) and the 41-code `failure_messages.json` catalog must remain 100% key-aligned (`scripts/check_locales.py --check` and `scripts/harness_check.py`).
- **Output-Language Fidelity**: Non-Chinese runs (`AUTOCLIP_OUTPUT_LANGUAGE=en` or user preference) must use localized prompts and emit zero unexpected CJK text while keeping Chinese (`zh`) support first-class.

## Engineering & Release Standards (from `AGENTS.md`)
- Use isolated data directories in every test; preserve unrelated user data and uncommitted work.
- Reproduce defects with a failing regression test before fixing, testing real boundaries across config, requests, persistence, runtime, and UI.
- Gate changes with `python scripts/harness_check.py`, targeted `pytest`, `npm run typecheck`, `npm run test`, and `scripts/quality_gate.py`.
