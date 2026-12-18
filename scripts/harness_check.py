#!/usr/bin/env python3
"""Zero-dependency deterministic pre-flight & contract verifier for AutoClip.

Hard checks (non-zero exit on failure):
  1. Cross-file version parity (pyproject.toml, src-tauri/tauri.conf.json, src-tauri/Cargo.toml)
  2. Failure catalog key parity (backend/core/failure_messages.json across all UI locale JSONs)
  3. Provider catalog integrity & no hardcoded product hosts in the five preset consumer files
  4. Skill frontmatter validation (skills/* and .agents/skills/*)
  5. Python AST syntax check across backend/ and modified scripts/
  6. Repository CI guards (scripts/ci_guards.py)

Advisory checks (warnings only):
  - Windows/local Python .venv interpreter, pytest, pip, and ruff readiness
  - FFmpeg / ffprobe and NVIDIA NVENC availability
  - Local Ollama reachability and qwen2.5:14b presence
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]

PRODUCT_HOSTS = (
    "api.deepseek.com",
    "api.moonshot.cn",
    "open.bigmodel.cn",
    "api.x.ai",
    "infistar.cc",
    "api.88api.ai",
    "localhost:11434",
    "localhost:1234",
    "dashscope.aliyuncs.com",
    "api.siliconflow.cn",
)
PRESET_CONSUMERS = (
    "backend/core/cloud_presets.py",
    "backend/core/local_presets.py",
    "backend/core/model_catalog.py",
    "frontend/src/features/settings/providers.ts",
    "frontend/src/features/settings/modelDefaults.ts",
)


def _utf8_subprocess_env() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _check_version_parity() -> tuple[bool, dict[str, Any]]:
    versions: dict[str, str | None] = {}

    pyproject = ROOT / "pyproject.toml"
    if pyproject.is_file():
        m = re.search(r'(?m)^version\s*=\s*"([^"]+)"', pyproject.read_text(encoding="utf-8"))
        versions["pyproject.toml"] = m.group(1) if m else None

    tauri_conf = ROOT / "src-tauri" / "tauri.conf.json"
    if tauri_conf.is_file():
        data = json.loads(tauri_conf.read_text(encoding="utf-8"))
        versions["src-tauri/tauri.conf.json"] = data.get("version")

    cargo_toml = ROOT / "src-tauri" / "Cargo.toml"
    if cargo_toml.is_file():
        m = re.search(r'(?m)^version\s*=\s*"([^"]+)"', cargo_toml.read_text(encoding="utf-8"))
        versions["src-tauri/Cargo.toml"] = m.group(1) if m else None

    unique = {v for v in versions.values() if v}
    bump_script = ROOT / "scripts" / "bump_version.py"
    bump_ok = True
    bump_targets = 0
    bump_error = ""
    if bump_script.is_file():
        proc = subprocess.run(
            [sys.executable, str(bump_script), "--check"],
            cwd=str(ROOT),
            env=_utf8_subprocess_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
        )
        bump_ok = proc.returncode == 0
        lines = [ln for ln in (proc.stdout or "").splitlines() if ln.strip()]
        bump_targets = sum(1 for ln in lines if re.search(r"\d+\.\d+\.\d+", ln) and "一致" not in ln)
        if not bump_ok:
            bump_error = (proc.stderr or proc.stdout or "").strip()[-240:]
    ok = bool(versions) and all(versions.values()) and len(unique) == 1 and bump_ok
    detail: dict[str, Any] = {"versions": versions, "aligned": ok, "bump_targets_checked": bump_targets}
    if bump_error:
        detail["bump_error"] = bump_error
    return ok, detail


def _check_failure_catalog_locales() -> tuple[bool, dict[str, Any]]:
    msg_path = ROOT / "backend" / "core" / "failure_messages.json"
    locales_dir = ROOT / "frontend" / "src" / "i18n" / "locales"
    if not msg_path.is_file() or not locales_dir.is_dir():
        return False, {"error": "failure_messages.json or locales directory missing"}

    messages = json.loads(msg_path.read_text(encoding="utf-8"))
    required_keys = set(messages.values())
    locale_files = sorted(locales_dir.glob("*.json"))
    missing_by_locale: dict[str, int] = {}
    for lf in locale_files:
        table = json.loads(lf.read_text(encoding="utf-8"))
        missing = required_keys - set(table.keys())
        if missing:
            missing_by_locale[lf.name] = len(missing)

    ok = len(locale_files) >= 8 and not missing_by_locale
    return ok, {
        "catalog_codes": len(messages),
        "locale_count": len(locale_files),
        "missing_by_locale": missing_by_locale,
    }


def _check_provider_presets_and_hosts() -> tuple[bool, dict[str, Any]]:
    catalog_path = ROOT / "backend" / "presets" / "provider_presets.json"
    if not catalog_path.is_file():
        return False, {"error": "provider_presets.json missing"}

    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    providers = catalog.get("providers") or {}
    ollama = providers.get("ollama") or {}

    violations: list[str] = []
    for rel in PRESET_CONSUMERS:
        fp = ROOT / rel
        if not fp.is_file():
            violations.append(f"missing consumer: {rel}")
            continue
        text = fp.read_text(encoding="utf-8")
        for host in PRODUCT_HOSTS:
            if host in text:
                violations.append(f"{rel} hardcodes {host}")

    ok = (
        catalog.get("schema_version") == 1
        and ollama.get("group") == "local"
        and bool(ollama.get("default_model"))
        and not violations
    )
    return ok, {
        "provider_count": len(providers),
        "ollama_default_model": ollama.get("default_model"),
        "host_violations": violations,
    }


def _check_skills_frontmatter() -> tuple[bool, dict[str, Any]]:
    checked: list[str] = []
    errors: list[str] = []
    for base in (ROOT / "skills", ROOT / ".agents" / "skills"):
        if not base.is_dir():
            continue
        for skill_md in sorted(base.glob("*/SKILL.md")):
            dir_name = skill_md.parent.name
            text = skill_md.read_text(encoding="utf-8")
            m = re.match(r"^---\r?\n(.*?)\r?\n---", text, re.DOTALL)
            if not m:
                errors.append(f"{skill_md.relative_to(ROOT)}: missing YAML frontmatter")
                continue
            fm = m.group(1)
            name_m = re.search(r"(?m)^name:\s*([^\r\n]+)", fm)
            desc_m = re.search(r"(?m)^description:\s*(.+)", fm)
            name = name_m.group(1).strip().strip("\"'") if name_m else ""
            if name != dir_name:
                errors.append(f"{skill_md.relative_to(ROOT)}: name '{name}' != dir '{dir_name}'")
            if not desc_m:
                errors.append(f"{skill_md.relative_to(ROOT)}: missing description")
            checked.append(str(skill_md.relative_to(ROOT)))
    return not errors, {"skills_checked": checked, "errors": errors}


def _check_python_syntax() -> tuple[bool, dict[str, Any]]:
    skip = {".venv", "venv", "node_modules", "__pycache__", "dist", "build"}
    targets: list[Path] = []
    for root_name in ("backend", "scripts"):
        root_dir = ROOT / root_name
        if not root_dir.is_dir():
            continue
        for p in root_dir.rglob("*.py"):
            if any(part in skip for part in p.parts):
                continue
            # scripts/winqa/summarize.py uses Python 3.12+ f-string backslashes
            if p.as_posix().endswith("scripts/winqa/summarize.py") and sys.version_info < (3, 12):
                continue
            targets.append(p)
    errors: list[str] = []
    for p in targets:
        try:
            ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
        except SyntaxError as exc:
            errors.append(f"{p.relative_to(ROOT)}:{exc.lineno}: {exc.msg}")
    return not errors, {"files_parsed": len(targets), "syntax_errors": errors}


def _check_ci_guards() -> tuple[bool, dict[str, Any]]:
    guard_script = ROOT / "scripts" / "ci_guards.py"
    if not guard_script.is_file():
        return False, {"error": "scripts/ci_guards.py missing"}
    proc = subprocess.run(
        [sys.executable, str(guard_script)],
        cwd=str(ROOT),
        env=_utf8_subprocess_env(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    return proc.returncode == 0, {
        "returncode": proc.returncode,
        "output": (proc.stdout or proc.stderr or "").strip()[:400],
    }


def _find_repo_venv_python() -> Path | None:
    rel = Path(".venv") / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    direct = ROOT / rel
    if direct.is_file():
        return direct
    # Inside git worktrees, resolve the shared parent repository root via --git-common-dir.
    try:
        common = subprocess.run(
            ["git", "rev-parse", "--git-common-dir"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=5,
        )
        if common.returncode == 0 and common.stdout.strip():
            common_dir = (ROOT / common.stdout.strip()).resolve()
            parent_venv = common_dir.parent / rel
            if parent_venv.is_file():
                return parent_venv
    except Exception:  # noqa: BLE001
        pass
    return None


def _check_toolchain_advisory() -> dict[str, Any]:
    warnings: list[str] = []
    venv_py = _find_repo_venv_python()
    venv_ok = venv_py is not None
    if not venv_ok:
        warnings.append("No repo .venv found; create with `uv venv --python 3.11 .venv && uv pip install --python .venv/Scripts/python.exe -r requirements.txt -r requirements/requirements-test.txt pip`")

    recommended_pytest = (
        f"{venv_py} -m pytest" if venv_ok else f"{sys.executable} -m pytest -p no:xonsh"
    )

    # Check pip inside .venv (needed by wheel installation test)
    venv_pip_ok = False
    if venv_ok:
        probe = subprocess.run(
            [str(venv_py), "-m", "pip", "--version"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        venv_pip_ok = probe.returncode == 0
        if not venv_pip_ok:
            warnings.append(".venv lacks pip (required by test_installed_wheel_loads_catalog_outside_the_repo); run `uv pip install --python .venv/Scripts/python.exe pip`")

    ffmpeg = os.getenv("AUTOCLIP_FFMPEG_PATH") or shutil.which("ffmpeg")
    nvenc_ok = False
    if ffmpeg:
        enc_probe = subprocess.run(
            [ffmpeg, "-hide_banner", "-encoders"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
        nvenc_ok = "h264_nvenc" in (enc_probe.stdout or "")
    else:
        warnings.append("ffmpeg not found on PATH or AUTOCLIP_FFMPEG_PATH")

    ollama_models: list[str] = []
    ollama_reachable = False
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=1.5) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
            ollama_models = [m.get("name", "") for m in data.get("models", []) if m.get("name")]
            ollama_reachable = True
    except Exception:  # noqa: BLE001
        warnings.append("Local Ollama not reachable on http://127.0.0.1:11434")

    if ollama_reachable and not any(m.startswith("qwen2.5:14b") for m in ollama_models):
        warnings.append("Ollama is reachable but qwen2.5:14b is not pulled (`ollama pull qwen2.5:14b`)")

    return {
        "venv_python": str(venv_py) if venv_ok else None,
        "venv_pip_ok": venv_pip_ok,
        "recommended_pytest": recommended_pytest,
        "ffmpeg": ffmpeg,
        "nvenc_available": nvenc_ok,
        "ollama_reachable": ollama_reachable,
        "ollama_models": ollama_models,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="AutoClip deterministic harness & contract checker.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    parser.add_argument("--skip-ci-guards", action="store_true", help="Skip scripts/ci_guards.py subprocess")
    args = parser.parse_args()

    checks: dict[str, dict[str, Any]] = {}
    all_ok = True

    def record(name: str, fn) -> None:
        nonlocal all_ok
        ok, detail = fn()
        checks[name] = {"ok": ok, **detail}
        if not ok:
            all_ok = False

    record("version_parity", _check_version_parity)
    record("failure_catalog_locales", _check_failure_catalog_locales)
    record("provider_presets_and_hosts", _check_provider_presets_and_hosts)
    record("skills_frontmatter", _check_skills_frontmatter)
    record("python_syntax", _check_python_syntax)
    if not args.skip_ci_guards:
        record("ci_guards", _check_ci_guards)

    advisory = _check_toolchain_advisory()
    payload = {"ok": all_ok, "checks": checks, "advisory": advisory}

    ensure_ascii = (sys.stdout.encoding or "").lower().replace("_", "-") not in ("utf-8", "utf8")
    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=ensure_ascii))
    else:
        status = "PASS" if all_ok else "FAIL"
        print(f"AutoClip Harness Check: {status}")
        for name, detail in checks.items():
            mark = "OK" if detail["ok"] else "FAIL"
            print(f"  [{mark}] {name}: {json.dumps({k: v for k, v in detail.items() if k != 'ok'}, ensure_ascii=ensure_ascii)}")
        print(f"  [INFO] recommended_pytest: {advisory['recommended_pytest']}")
        print(f"  [INFO] ffmpeg: {advisory['ffmpeg']} (nvenc={advisory['nvenc_available']})")
        print(f"  [INFO] ollama: reachable={advisory['ollama_reachable']} models={advisory['ollama_models']}")
        for warn in advisory["warnings"]:
            print(f"  [WARN] {warn}")

    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
