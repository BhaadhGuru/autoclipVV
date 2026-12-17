# Product Definition: AutoClip

## Vision
AutoClip is an open-source, local-first AI video clipping suite that turns long-form videos, URLs, and live stream replays (podcasts, interviews, and gaming streams) into ready-to-post short-form clips with zero subscriptions or paywalls.

## Target Users
- **Solo Creators & Streamers**: Repurposing YouTube/Bilibili/Twitch/OBS recordings into vertical Shorts, Reels, TikTok, and Douyin clips locally.
- **Editors & Technical Teams**: Running deterministic local FFmpeg/Whisper pipelines with BYO cloud API keys or fully offline local models (Ollama / LM Studio).
- **AI Agent Users**: Driving end-to-end clipping, cover design, and export bundles via the built-in CLI (`autoclip`) and MCP server (`autoclip-mcp`).

## Core Capabilities
- **Multi-Source Ingest**: Local video/SRT files, YouTube/Bilibili links, and 6 live replay sources (OBS WebSocket, Twitch, YouTube, Kick, Discord, local recordings).
- **AI Analysis Pipeline**: Outline extraction, timestamp alignment, clip scoring, title generation, thematic collection clustering, and single-pass clip finding with language-aware prompts (`zh` / `en` / target output languages).
- **Studio & Style Templates**: 36 templates (including Brand-Variable flagships, local ONNX 3D depth templates, GSAP motion), AI Style Cloner (`.zip` packs), smart reframing, burned captions, cover planning/fidelity checks, and publish kits.
- **Global Localization**: 20-language desktop/web UI (including RTL Arabic) and localized backend prompts.
