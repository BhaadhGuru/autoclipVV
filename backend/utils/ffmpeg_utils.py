"""
FFmpeg 可执行路径解析工具

优先顺序：
1) 环境变量 AUTOCLIP_FFMPEG_PATH / AUTOCLIP_FFPROBE_PATH / FFMPEG_PATH / FFPROBE_PATH
2) 安装包或仓库里的 resources/ffmpeg（桌面应用没把环境变量传出来时）
3) 系统 PATH 中的 ffmpeg/ffprobe

用途：统一为后端所有调用点提供 ffmpeg/ffprobe 路径，便于在桌面安装包内置二进制并实现零依赖。
应用外直接跑脚本时，桌面壳不会设置 AUTOCLIP_FFMPEG_PATH，所以要自己找到安装目录里的二进制。
"""

import hashlib
import importlib.util
import logging
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)
_reported_missing: set[str] = set()
_locate_cache_lock = threading.Lock()
_locate_cache: dict[tuple[str, tuple[Optional[str], ...], str, str], Optional[str]] = {}
_audio_cache_lock = threading.Lock()
_audio_cache: dict[tuple[str, int, int], Path] = {}


def clear_ffmpeg_path_cache() -> None:
    """Clear in-process ffmpeg/ffprobe lookup cache (primarily for tests)."""
    with _locate_cache_lock:
        _locate_cache.clear()


def _resolve_from_env(var_names: list[str]) -> Optional[str]:
    for var in var_names:
        value = os.getenv(var)
        if value and os.path.exists(value):
            return value
    return None


def tool_filename(base: str, platform_name: str | None = None) -> str:
    system = os.name if platform_name is None else platform_name
    return f"{base}.exe" if system == "nt" else base


def bundled_candidates(base: str, executable: str | None = None, platform_name: str | None = None) -> list[Path]:
    """安装包 resources/ffmpeg，以及源码仓库里的同一位置。

    便携 Python 在 resources/python/（Windows）或 resources/python/bin/（macOS / Linux），
    ffmpeg 在旁边的 resources/ffmpeg/。桌面壳启动时会把这个路径写进环境变量；
    应用外跑测速脚本时没有这个变量。
    """
    filename = tool_filename(base, platform_name)
    exe = Path(executable or sys.executable)
    try:
        exe = exe.resolve()
    except OSError:
        pass
    found: list[Path] = []
    seen: set[str] = set()

    def add(path: Path) -> None:
        key = os.path.normcase(str(path))
        if key in seen:
            return
        seen.add(key)
        found.append(path)

    if base == "node" and executable is None:
        try:
            spec = importlib.util.find_spec("playwright")
        except (ImportError, ValueError, OSError):
            spec = None
        if spec and spec.submodule_search_locations:
            for loc in spec.submodule_search_locations:
                add(Path(loc) / "driver" / filename)

    for parent in exe.parents:
        if parent.name == "python":
            if base == "node":
                add(parent / "Lib" / "site-packages" / "playwright" / "driver" / filename)
                lib_dir = parent / "lib"
                if lib_dir.is_dir():
                    try:
                        for match in sorted(lib_dir.glob(f"python*/site-packages/playwright/driver/{filename}")):
                            add(match)
                    except OSError:
                        pass
            add(parent.parent / "ffmpeg" / filename)
        if parent.name == "resources":
            add(parent / "ffmpeg" / filename)
            break
    here = Path(__file__).resolve()
    if len(here.parents) >= 3:
        add(here.parents[2] / "resources" / "ffmpeg" / filename)
    return found


def missing_ffmpeg_message(name: str = "ffmpeg") -> str:
    env = f"AUTOCLIP_{name.upper()}_PATH / {name.upper()}_PATH"
    return (
        f"找不到 {name}。查找顺序是：环境变量 {env}，"
        "安装目录或仓库里的 resources/ffmpeg，然后是系统 PATH。"
        f"这些位置都没有可用的 {name}。"
        "请安装 ffmpeg（含 ffprobe），或设置 AUTOCLIP_FFMPEG_PATH 和 AUTOCLIP_FFPROBE_PATH。"
    )


def _report_missing(name: str) -> None:
    if name in _reported_missing:
        return
    _reported_missing.add(name)
    message = missing_ffmpeg_message(name)
    logger.warning("%s", message)
    print(message, file=sys.stderr, flush=True)


def _locate(base: str, env_names: list[str]) -> Optional[str]:
    env_vals = tuple(os.getenv(v) for v in env_names)
    cache_key = (base, env_vals, os.getenv("PATH", ""), sys.executable)
    with _locate_cache_lock:
        if cache_key in _locate_cache:
            cached = _locate_cache[cache_key]
            if cached is None or os.path.exists(cached):
                return cached
    env_path = _resolve_from_env(env_names)
    found: Optional[str] = None
    if env_path:
        found = env_path
    else:
        for candidate in bundled_candidates(base):
            if candidate.is_file():
                found = str(candidate)
                break
        if not found:
            found = shutil.which(base)
    with _locate_cache_lock:
        _locate_cache[cache_key] = found
    return found


def extract_project_audio_16k(
    video_path: Path | str,
    *,
    cache_dir: Path | None = None,
    timeout: int = 300,
) -> Path:
    """Decode a project's audio once into a cached 16 kHz mono PCM WAV for ASR and silence detection.

    Reuses the existing WAV whenever ``(resolved_path, size, mtime_ns)`` matches, preventing
    repeated multi-pass audio decoding across ASR fallbacks and per-clip boundary scans.
    """
    src = Path(video_path).resolve()
    if not src.is_file():
        raise FileNotFoundError(f"Source media not found: {src}")
    st = src.stat()
    sig = (os.path.normcase(str(src)), st.st_size, st.st_mtime_ns)

    with _audio_cache_lock:
        existing = _audio_cache.get(sig)
        if existing is not None and existing.is_file() and existing.stat().st_size > 44:
            return existing

    if cache_dir is None:
        from backend.core.path_utils import get_temp_directory
        cache_dir = get_temp_directory() / "audio_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha1(f"{sig[0]}|{sig[1]}|{sig[2]}".encode("utf-8")).hexdigest()[:16]
    wav_path = cache_dir / f"{src.stem[:40]}_{digest}_16k.wav"
    if wav_path.is_file() and wav_path.stat().st_size > 44:
        with _audio_cache_lock:
            _audio_cache[sig] = wav_path
        return wav_path

    tmp_wav = wav_path.with_suffix(".tmp.wav")
    cmd = [
        get_ffmpeg_path(),
        "-hide_banner",
        "-loglevel", "error",
        "-i", str(src),
        "-vn",
        "-acodec", "pcm_s16le",
        "-ar", "16000",
        "-ac", "1",
        "-y",
        str(tmp_wav),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    if proc.returncode != 0 or not tmp_wav.is_file() or tmp_wav.stat().st_size <= 44:
        tmp_wav.unlink(missing_ok=True)
        raise RuntimeError(f"FFmpeg 16k WAV extraction failed (rc={proc.returncode}): {proc.stderr[-240:]}")
    os.replace(tmp_wav, wav_path)
    with _audio_cache_lock:
        _audio_cache[sig] = wav_path
    return wav_path


def get_ffmpeg_path() -> str:
    """返回 ffmpeg 可执行文件路径（或命令名）。"""
    found = _locate("ffmpeg", ["AUTOCLIP_FFMPEG_PATH", "FFMPEG_PATH"])
    if found:
        return found
    _report_missing("ffmpeg")
    return "ffmpeg"


def get_ffprobe_path() -> str:
    """返回 ffprobe 可执行文件路径（或命令名）。"""
    found = _locate("ffprobe", ["AUTOCLIP_FFPROBE_PATH", "FFPROBE_PATH"])
    if found:
        return found
    _report_missing("ffprobe")
    return "ffprobe"




JS_RUNTIMES = ("deno", "node", "bun", "quickjs")
_JS_RUNTIME_BINARIES = {
    "deno": ("deno",),
    "node": ("node",),
    "bun": ("bun",),
    "quickjs": ("qjs", "quickjs"),
}


def ytdlp_js_runtimes() -> dict:
    """YouTube 现在要先解 JS 校验（yt-dlp-ejs）才能拿到视频流。

    yt-dlp 默认只启用 deno，用户机器上多半没有；装了 node / bun / quickjs 也会被当成不可用，
    报 "The page needs to be reloaded"。桌面安装包自带 playwright/driver/node[.exe]，优先交给
    yt-dlp（不依赖用户机器装过 Node/Deno，也不受老旧 PATH node 版本影响），再合并 PATH 上可用的运行时。
    """
    found: dict[str, dict[str, str]] = {}
    for name in JS_RUNTIMES:
        path = None
        if name == "node":
            path = next((str(candidate) for candidate in bundled_candidates("node") if candidate.is_file()), None)
        if not path:
            for cmd in _JS_RUNTIME_BINARIES[name]:
                hit = shutil.which(cmd)
                if hit:
                    path = hit
                    break
        if path:
            found[name] = {"path": path}
    return {"js_runtimes": found} if found else {}


def ytdlp_ffmpeg_options() -> dict:
    """给 yt-dlp 的外部工具选项：ffmpeg 位置，以及可用的 JS 运行时。

    yt-dlp 只在 PATH 里找 ffmpeg，不读 AUTOCLIP_FFMPEG_PATH。桌面安装包的 ffmpeg 不在 PATH 上，
    Windows 上合并 bestvideo+bestaudio、转字幕格式都会失败，导入就卡住或找不到 mp4。
    只有解析到真实文件时才传，否则交给 yt-dlp 自己找。
    """
    options = ytdlp_js_runtimes()
    path = get_ffmpeg_path()
    if os.path.isabs(path) and os.path.exists(path):
        options["ffmpeg_location"] = path
    return options
