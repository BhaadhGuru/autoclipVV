# Technology Stack: AutoClip

## Backend, CLI & MCP (`backend/`, `pyproject.toml`)
- **Language & Runtime**: Python 3.11+
- **Web & Realtime**: FastAPI, Uvicorn, Starlette, WebSockets, Pydantic v2 (`pydantic-settings`)
- **Persistence & Queue**: SQLAlchemy 2, SQLite (`data/autoclip.db`), Alembic, Celery + Redis (optional / Docker mode)
- **Media & ASR**: FFmpeg (NVENC/software fallback), `yt-dlp`, `faster-whisper`, `pysrt`, `webrtcvad-wheels`, Pillow, ONNX runtime
- **AI Providers & Agent Protocol**: OpenAI SDK, Google GenAI SDK, DashScope SDK, OpenAI-compatible local Ollama / LM Studio, MCP SDK (`autoclip-mcp`)
- **Testing & Quality**: `pytest`, `scripts/harness_check.py`, `scripts/quality_gate.py`, `scripts/check_locales.py`

## Frontend (`frontend/`)
- **Framework**: React 18, TypeScript 5, Vite 5
- **UI & Styling**: Ant Design 5, Tailwind CSS 4, `@ant-design/icons`
- **State, Routing & i18n**: Zustand, `react-router-dom` v6, `i18next` / `react-i18next` (20 locales)
- **Telemetry & Testing**: PostHog, Sentry, Node built-in test runner (`node --test`) + `happy-dom`, ESLint

## Desktop Shell (`src-tauri/`)
- **Framework**: Tauri 2 (Rust 2021 edition), Tokio, Reqwest, Serde
- **Packaging & OS Integration**: Windows NSIS (`windows-sys`), macOS bundle, system tray, auto-updater, single-instance deep links
