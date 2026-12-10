"""Regression tests for Phase 2: local qwen2.5:14b priority, num_ctx, JSON guards, and air-gapped routing."""
from __future__ import annotations

import types

from backend.core import asr_model_catalog, llm_providers, llm_stream, local_presets, model_catalog, provider_failover
from backend.core.llm_manager import LLMManager
from backend.services import whisper_runtime
from backend.utils.llm_client import LLMClient
from backend.utils.speech_recognizer import resolve_local_whisper_backend


def test_ollama_preset_prioritizes_qwen25_14b_and_num_ctx(monkeypatch):
    monkeypatch.delenv("AUTOCLIP_OLLAMA_NUM_CTX", raising=False)
    monkeypatch.delenv("OLLAMA_CONTEXT_LENGTH", raising=False)

    preset = local_presets.LOCAL_PRESETS["ollama"]
    assert preset.default_model == "qwen2.5:14b"
    assert preset.base_url == "http://localhost:11434/v1"
    assert preset.default_num_ctx == 16384
    assert model_catalog.default_model_for("ollama") == "qwen2.5:14b"
    assert model_catalog.curated_models("ollama")[0] == "qwen2.5:14b"

    assert local_presets.resolve_ollama_num_ctx() == 16384
    monkeypatch.setenv("AUTOCLIP_OLLAMA_NUM_CTX", "32768")
    assert local_presets.resolve_ollama_num_ctx() == 32768

    req = {"model": "qwen2.5:14b", "messages": [{"role": "user", "content": "hi"}]}
    out = llm_providers._ollama_context_chat_kwargs("http://localhost:11434/v1", req)
    assert out["extra_body"]["options"]["num_ctx"] == 32768
    # Non-Ollama cloud endpoint must remain untouched
    cloud_out = llm_providers._ollama_context_chat_kwargs("https://api.openai.com/v1", req)
    assert "extra_body" not in cloud_out


def test_qwen_json_stripping_handles_thinking_preambles_and_unclosed_fences():
    client = LLMClient()
    raw = '<think>Checking timestamps carefully...</think>\nHere is the extracted JSON:\n```json\n[{"title": "Local AI", "subtopics": ["Privacy"]}]\n'
    parsed = client.parse_json_response(raw)
    assert parsed == [{"title": "Local AI", "subtopics": ["Privacy"]}]

    cleaned = llm_stream.strip_model_artifacts('<think>plan</think>\n```json\n{"ok": true}\n```')
    assert cleaned == '{"ok": true}'

    # Reasoning recovery now recovers top-level arrays too (Step 1 / Step 2)
    recovered = llm_stream._extract_json_from_reasoning('Let me list the topics:\n[{"title": "Topic 1"}]')
    assert recovered == '[{"title": "Topic 1"}]'


def test_air_gapped_local_only_blocks_cloud_providers_and_failover(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTOCLIP_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("AUTOCLIP_LOCAL_ONLY", "1")
    monkeypatch.delenv("AUTOCLIP_ALLOW_CLOUD_FAILOVER", raising=False)

    # Cloud ASR adapters return None in air-gapped mode
    assert asr_model_catalog.adapter("openai", "whisper-1") is None
    assert asr_model_catalog.adapter("dashscope", "qwen-audio-3.1-asr-flash") is None

    # Local-only LLMManager refuses cloud provider and defaults unset to ollama qwen2.5:14b
    settings_path = tmp_path / "settings.json"
    settings_path.write_text('{"api": {"api_provider": "deepseek", "api_keys": {"deepseek": "sk-test"}}}', encoding="utf-8")
    mgr = LLMManager(settings_file=settings_path)
    info = mgr.get_current_provider_info()
    assert info["provider"] == "ollama"
    assert info["model"] == "qwen2.5:14b"
    assert info["base_url"] == "http://localhost:11434/v1"

    # Cross-provider failover never hops from local Ollama to cloud connections
    cloud_conn = types.SimpleNamespace(
        id="c-cloud", provider="deepseek", catalog_provider_id="deepseek",
        base_url="https://api.deepseek.com", api_key="sk-cloud", validation_status="ok",
        quota_exhausted_at=None, enabled_model_ids=["deepseek-flash"], custom_models=[],
    )
    ollama_conn = types.SimpleNamespace(
        id="c-local", provider="ollama", catalog_provider_id="ollama",
        base_url="http://localhost:11434/v1", api_key="", validation_status="ok",
        quota_exhausted_at=None, enabled_model_ids=["qwen2.5:14b"], custom_models=[],
    )
    fake_settings = types.SimpleNamespace(
        connections=[ollama_conn, cloud_conn],
        analysis=types.SimpleNamespace(connection_id="c-local", model="qwen2.5:14b"),
        vision=None,
    )
    assert provider_failover.backup_analysis_connections(fake_settings, active_connection_id="c-local", active_provider="ollama") == []


def test_local_only_whisper_prefers_cuda_when_available(monkeypatch):
    monkeypatch.delenv("AUTOCLIP_WHISPER_DEVICE", raising=False)
    monkeypatch.setenv("AUTOCLIP_LOCAL_ONLY", "1")
    monkeypatch.setattr(whisper_runtime, "detect_cuda_available", lambda: True)
    assert resolve_local_whisper_backend() == ("cuda", "float16")

    monkeypatch.setattr(whisper_runtime, "detect_cuda_available", lambda: False)
    assert resolve_local_whisper_backend() == ("cpu", "int8")
