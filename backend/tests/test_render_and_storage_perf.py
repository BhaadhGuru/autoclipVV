"""Regression tests for Phase 3: FFmpeg/audio caching, NVENC support, GPU VRAM lock, and E: storage isolation."""
from __future__ import annotations

import threading
import time
from pathlib import Path

from backend.core import path_utils
from backend.core.unified_paths import UnifiedPathManager
from backend.core.unified_storage import UnifiedStorageManager
from backend.services import concurrency_manager, path_manager, video_encoder
from backend.services.studio import boundaries
from backend.utils import ffmpeg_utils
from backend.utils.video_processor import VideoProcessor


def test_ffmpeg_path_cache_and_project_audio_single_pass_extraction(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTOCLIP_DATA_DIR", str(tmp_path))
    ffmpeg_utils.clear_ffmpeg_path_cache()

    src = Path(__file__).resolve().parents[1] / "assets" / "example" / "source.mp4"
    assert src.is_file()

    # Verify single-pass 16k WAV extraction caches and skips second FFmpeg decode
    calls = []
    real_run = ffmpeg_utils.subprocess.run

    def spy_run(*args, **kwargs):
        calls.append(args[0])
        return real_run(*args, **kwargs)

    monkeypatch.setattr(ffmpeg_utils.subprocess, "run", spy_run)
    wav1 = ffmpeg_utils.extract_project_audio_16k(src, cache_dir=tmp_path / "audio_cache")
    wav2 = ffmpeg_utils.extract_project_audio_16k(src, cache_dir=tmp_path / "audio_cache")
    assert wav1 == wav2
    assert wav1.is_file() and wav1.stat().st_size > 44
    assert len(calls) == 1


def test_audio_silences_memoizes_covering_windows(tmp_path, monkeypatch):
    import subprocess

    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        stderr = (
            "[silencedetect @ 000] silence_start: 1.5\n"
            "[silencedetect @ 000] silence_end: 2.1 | silence_duration: 0.6\n"
        )
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr=stderr)

    monkeypatch.setattr(subprocess, "run", fake_run)
    finder = boundaries.audio_silences(tmp_path / "video.mp4")
    r1 = finder(2.0, 5.0)
    r2 = finder(2.0, 5.0)
    r3 = finder(2.5, 4.5)  # covered by the padded first scan [1.0, 6.0]
    assert len(calls) == 1
    assert r1 == r2
    assert isinstance(r3, list)


def test_hevc_nvenc_and_clip_command_support(monkeypatch):
    args = video_encoder.hevc_args(1920, 1080, name="hevc_nvenc")
    assert args[:2] == ["-c:v", "hevc_nvenc"]

    hw_cmd = VideoProcessor.build_extract_clip_command(
        "ffmpeg", Path("in.mp4"), Path("out.mp4"), "00:00:00.000", 5.0, encoder_name="h264_nvenc"
    )
    assert hw_cmd[hw_cmd.index("-c:v") + 1] == "h264_nvenc"


def test_local_gpu_vram_slot_serializes_asr_and_ollama(monkeypatch):
    monkeypatch.setenv("AUTOCLIP_LOCAL_GPU_CONCURRENCY", "1")
    active = 0
    max_active = 0
    guard = threading.Lock()

    def worker(role: str):
        nonlocal active, max_active
        with concurrency_manager.acquire_local_gpu_slot(role):
            with guard:
                active += 1
                max_active = max(max_active, active)
            time.sleep(0.05)
            with guard:
                active -= 1

    t1 = threading.Thread(target=worker, args=("asr",))
    t2 = threading.Thread(target=worker, args=("ollama",))
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    assert max_active == 1


def test_unified_paths_storage_and_temp_follow_autoclip_data_dir(tmp_path, monkeypatch):
    custom_data = tmp_path / "e_projects_data"
    monkeypatch.setenv("AUTOCLIP_DATA_DIR", str(custom_data))

    upm = UnifiedPathManager()
    assert upm.data_directory == custom_data
    assert upm.temp_directory == custom_data / "temp"

    usm = UnifiedStorageManager()
    assert usm.data_dir == custom_data

    pm = path_manager.PathManager("proj-1")
    assert pm.project_dir == custom_data / "projects" / "proj-1"

    # Dynamic override updates immediately without re-instantiating UnifiedPathManager
    other_data = tmp_path / "e_projects_data_2"
    monkeypatch.setenv("AUTOCLIP_DATA_DIR", str(other_data))
    assert upm.data_directory == other_data
    assert path_utils.get_temp_directory() == other_data / "temp"


def test_windows_desktop_readonly_project_root_falls_back_to_appdata(tmp_path, monkeypatch):
    monkeypatch.delenv("AUTOCLIP_DATA_DIR", raising=False)
    monkeypatch.delenv("AUTOCLIP_APP_DIR", raising=False)
    monkeypatch.setenv("AUTOCLIP_DESKTOP_MODE", "true")
    fake_appdata = tmp_path / "roaming"
    monkeypatch.setenv("APPDATA", str(fake_appdata))
    monkeypatch.setattr(path_utils.os, "name", "nt")
    monkeypatch.setattr(path_utils, "get_project_root", lambda: tmp_path / "ProgramFilesAutoClip")

    # Writable project drive stays on project_root / data
    monkeypatch.setattr(path_utils, "_is_dir_writable", lambda p: True)
    assert path_utils.get_data_directory() == tmp_path / "ProgramFilesAutoClip" / "data"

    # Read-only install dir (e.g. C:\Program Files\AutoClip) falls back to %APPDATA%\AutoClip
    monkeypatch.setattr(path_utils, "_is_dir_writable", lambda p: False)
    assert path_utils.get_data_directory() == fake_appdata / "AutoClip"
