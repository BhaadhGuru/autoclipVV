# AutoClip — Antigravity prep brief

Source: @0xsojalsec reel, Dec 6, 2026 — "Stop paying for OpusClip. AutoClip does it for free on your own computer."
Repo: https://github.com/zhouxiaoka/autoclip — 23k stars, MIT license, actively maintained (last update Dec 7, 2026). Local clone: `~/workspace/autoclip`.

## What it is

A free, local-first desktop app that turns long video into short clips. Drop in a link, a video file, or a stream replay and it finds the best moments, follows the speaker, burns in captions, makes covers and titles, and exports for TikTok, Shorts, Reels, and YouTube. It can also clone the look of any viral clip into a reusable template in about a minute, and it pulls replays from OBS, Twitch, YouTube, and Kick. Everything renders on the machine — no subscription, no upload queue. It can run fully offline with Ollama and Whisper.

## Why test it

Brandon already has OpusClip on the test list (test plan written, never run) and AutoBroll (a talking-head B-roll editor). AutoClip is a different job from AutoBroll: it finds the moments worth clipping in the first place. If it works, it replaces a paid OpusClip seat for client work — long-form client video in, ready-to-post shorts out.

## Laptop fit

His Windows 11 laptop (i9, 64GB RAM) is more than enough. Easiest route is the desktop installer: download the `x64-setup.exe` from the repo's Releases page — Python and FFmpeg are bundled, nothing else to install. On first launch Windows SmartScreen will flag the unsigned build: click More info, then Run anyway. For a fully offline run, point it at Ollama or LM Studio plus Whisper instead of a cloud key.

## Antigravity angle

AutoClip ships an MCP server, so an agent can drive it directly: `uvx autoclip-mcp` (Python 3.10+, 3.11 recommended, plus FFmpeg). The repo carries two agent skills — `skills/autoclip/SKILL.md` and `skills/template-cloner/SKILL.md` — plus a `.mcp.json` that starts the server. Antigravity can install the skill the same way it takes other agent skills.

## Client test plan

1. Install the desktop app from Releases.
2. Feed it one real client long-form video — a link or a file.
3. Generate clips, check the moment picks, captions, covers, and titles.
4. Try the Style Cloner: drop in a viral reference clip, apply the client's brand colors, save it as a reusable template.
5. Compare the output against what OpusClip would have produced for the same video, and decide whether AutoClip becomes the client clipping service.

## GitHub status

A fork to Brandon's GitHub (BhaadhGuru) is pending — his GitHub connection's token refresh is failing, so the push can't run until he reconnects GitHub in Settings. Once reconnected, fork `zhouxiaoka/autoclip` and push this brief alongside it. Until then, this brief lives in Drive "AI stuff" where Antigravity can already see it.
