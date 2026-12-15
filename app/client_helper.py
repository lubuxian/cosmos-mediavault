#!/usr/bin/env python3
from __future__ import annotations

import argparse
from array import array as pyarray
import base64
import copy
import importlib.util
import io
import json
import math
import mimetypes
import os
import platform
import plistlib
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from urllib.parse import parse_qs, urlparse
import uuid
import xml.sax.saxutils as saxutils
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 18923


def _ensure_homebrew_path() -> None:
    """Prepend local helper bin/ and Homebrew /usr/local bin directories so LaunchAgent locates ffmpeg/ffprobe."""
    current = os.environ.get("PATH", "")
    parts = [p for p in current.split(os.pathsep) if p]
    local_bin = str(Path(__file__).resolve().parent.parent / "bin")
    for extra in ("/usr/local/bin", "/opt/homebrew/bin", local_bin):
        if os.path.isdir(extra) and extra not in parts:
            parts.insert(0, extra)
    os.environ["PATH"] = os.pathsep.join(parts)


_ensure_homebrew_path()

_INSTALL_LOCK = threading.Lock()
_INSTALL_STATE: dict[str, Any] = {
    "running": False,
    "ok": None,
    "message": "",
    "logs": [],
}


def _find_config_file() -> Path:
    env_p = os.environ.get("VAULT_CONFIG_PATH", "").strip()
    if env_p and Path(env_p).exists():
        return Path(env_p)
    root = Path(__file__).resolve().parent.parent
    cfg = root / "config.json"
    if cfg.exists():
        return cfg
    return root / "config.example.json"


def load_helper_config() -> dict[str, Any]:
    cfg_path = _find_config_file()
    data: dict[str, Any] = {}
    if cfg_path.exists():
        try:
            with cfg_path.open("r", encoding="utf-8") as fh:
                data = json.load(fh)
        except Exception:
            data = {}
    paths = data.get("paths") or {}
    mh = data.get("mac_helper") or {}
    mounts = paths.get("mounts") or []
    return {
        "mounts": mounts,
        "host": str(mh.get("host") or DEFAULT_HOST),
        "port": int(mh.get("port") or DEFAULT_PORT),
        "project_root": str(Path(__file__).resolve().parent.parent),
    }


def _find_project_python(project_root: str) -> str:
    if sys.prefix != getattr(sys, "base_prefix", sys.prefix):
        return sys.executable
    root = Path(project_root)
    for cand in (
        root / ".venv" / "bin" / "python",
        Path.home() / ".cosmos-mediavault" / ".venv" / "bin" / "python",
        root / ".venv" / "Scripts" / "python.exe",
    ):
        if cand.exists():
            return str(cand)
    return sys.executable


def _probe_python_module(python_exe: str, mod_name: str) -> bool:
    try:
        if os.path.realpath(python_exe) == os.path.realpath(sys.executable):
            return importlib.util.find_spec(mod_name) is not None
        proc = subprocess.run(
            [python_exe, "-c", f"import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('{mod_name}') else 1)"],
            capture_output=True,
            timeout=6,
            check=False,
        )
        return proc.returncode == 0
    except Exception:
        return False


def _get_helper_data_dir(cfg: dict[str, Any]) -> Path:
    raw = os.environ.get("VAULT_DATA_DIR", "").strip()
    if raw:
        data_dir = Path(raw).expanduser().resolve()
    else:
        local_home = Path.home() / ".cosmos-mediavault"
        if str(cfg.get("project_root", "")).startswith(str(local_home)):
            data_dir = (local_home / "data").resolve()
        else:
            data_dir = (Path(cfg["project_root"]) / "data").resolve()
    (data_dir / "cache" / "whisper").mkdir(parents=True, exist_ok=True)
    (data_dir / "cache" / "tmp").mkdir(parents=True, exist_ok=True)
    return data_dir


def _get_packaging_refs_dir(cfg: dict[str, Any]) -> Path:
    d = _get_helper_data_dir(cfg) / "cache" / "packaging_refs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _get_packaging_ext_audio_dir(cfg: dict[str, Any]) -> Path:
    d = _get_helper_data_dir(cfg) / "cache" / "packaging_ext_audio"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _validate_link_key(raw: str) -> str:
    clean = str(raw or "").strip()
    if not re.fullmatch(r"[a-zA-Z0-9_-]{4,48}", clean):
        raise ValueError("无效的链接标识符")
    return clean


def _create_zero_copy_symlink(link_dir: Path, key: str, target_path: Path) -> Path:
    safe_key = _validate_link_key(key)
    for old in list(link_dir.glob(f"{safe_key}.*")):
        try:
            old.unlink(missing_ok=True)
        except OSError:
            pass
    ext = target_path.suffix.lower() or ".bin"
    link_path = link_dir / f"{safe_key}{ext}"
    if link_path.exists() or link_path.is_symlink():
        link_path.unlink(missing_ok=True)
    link_path.symlink_to(target_path.resolve())
    return link_path


def _resolve_zero_copy_symlink(link_dir: Path, key: str) -> Path | None:
    safe_key = _validate_link_key(key)
    for cand in sorted(link_dir.glob(f"{safe_key}.*")):
        try:
            resolved = cand.resolve()
            if resolved.is_file():
                return resolved
        except OSError:
            pass
    return None


def _probe_audio_duration_sec(filepath: Path, proj_root: str) -> float:
    ffprobe_bin = _find_tool_path("ffprobe", proj_root)
    if not ffprobe_bin:
        return 0.0
    try:
        proc = subprocess.run(
            [
                ffprobe_bin,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(filepath),
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return max(0.0, round(float(proc.stdout.strip()), 2))
    except Exception:
        pass
    return 0.0


def _dir_size_and_count(path: Path) -> tuple[int, int]:
    total_bytes = 0
    count = 0
    if not path.exists():
        return 0, 0
    for root, _, files in os.walk(path):
        for fname in files:
            fp = Path(root) / fname
            try:
                total_bytes += fp.stat().st_size
                count += 1
            except OSError:
                pass
    return total_bytes, count


def _clear_dir_contents(path: Path) -> dict[str, int]:
    removed = 0
    freed_bytes = 0
    if not path.exists():
        return {"removed": 0, "freed_bytes": 0}
    for entry in list(path.iterdir()):
        try:
            if entry.is_dir():
                sz, cnt = _dir_size_and_count(entry)
                shutil.rmtree(entry, ignore_errors=True)
                freed_bytes += sz
                removed += cnt
            elif entry.is_file():
                freed_bytes += entry.stat().st_size
                entry.unlink(missing_ok=True)
                removed += 1
        except OSError:
            pass
    return {"removed": removed, "freed_bytes": freed_bytes}


def get_helper_cache_stats(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    if cfg is None:
        cfg = load_helper_config()
    data_dir = _get_helper_data_dir(cfg)
    whisper_dir = data_dir / "cache" / "whisper"
    tmp_dir = data_dir / "cache" / "tmp"
    wb, wc = _dir_size_and_count(whisper_dir)
    tb, tc = _dir_size_and_count(tmp_dir)
    return {
        "ok": True,
        "data_dir": str(data_dir),
        "whisper": {"bytes": wb, "count": wc, "path": str(whisper_dir)},
        "tmp": {"bytes": tb, "count": tc, "path": str(tmp_dir)},
    }


def _find_tool_path(tool: str, project_root: str = "") -> str:
    """Resolve executable path for ffmpeg/ffprobe across project bin/, Homebrew, and PATH."""
    cands: list[Path] = []
    if project_root:
        cands.append(Path(project_root) / "bin" / tool)
    cands.extend(
        [
            Path(__file__).resolve().parent.parent / "bin" / tool,
            Path.home() / ".cosmos-mediavault" / "bin" / tool,
            Path.home() / ".cosmos-mediavault" / "bin" / tool,
            Path("/opt/homebrew/bin") / tool,
            Path("/usr/local/bin") / tool,
        ]
    )
    for cand in cands:
        try:
            if cand.is_file() and os.access(cand, os.X_OK):
                return str(cand)
        except OSError:
            pass
    found = shutil.which(tool) or ""
    if found and os.access(found, os.X_OK):
        return found
    return ""


def check_local_environment(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """Inspect ffmpeg, ffprobe, and local ASR backend availability on this client machine."""
    _ensure_homebrew_path()
    if cfg is None:
        cfg = load_helper_config()

    os_name = platform.system()
    arch = platform.machine()
    hostname = socket.gethostname()
    py_exe = _find_project_python(cfg["project_root"])

    ffmpeg_path = _find_tool_path("ffmpeg", cfg["project_root"])
    ffprobe_path = _find_tool_path("ffprobe", cfg["project_root"])

    has_mlx = (os_name == "Darwin" and arch == "arm64" and _probe_python_module(py_exe, "mlx_whisper"))
    has_fw = _probe_python_module(py_exe, "faster_whisper")
    asr_engine = "mlx-whisper" if has_mlx else ("faster-whisper" if has_fw else "none")

    mac_whisper_pkg = "mlx-whisper faster-whisper" if arch == "arm64" else "faster-whisper"
    install_commands = {
        "mac": f'brew install ffmpeg && "{py_exe}" -m pip install {mac_whisper_pkg}',
        "windows": f'winget install -e --id Gyan.FFmpeg; "{py_exe}" -m pip install faster-whisper',
    }

    return {
        "ok": True,
        "os_name": os_name,
        "arch": arch,
        "hostname": hostname,
        "python_exe": py_exe,
        "ffmpeg": bool(ffmpeg_path),
        "ffmpeg_path": ffmpeg_path,
        "ffprobe": bool(ffprobe_path),
        "ffprobe_path": ffprobe_path,
        "has_mlx_whisper": has_mlx,
        "has_faster_whisper": has_fw,
        "asr_engine": asr_engine,
        "all_ready": bool(ffmpeg_path and ffprobe_path and asr_engine != "none"),
        "install_commands": install_commands,
    }


def get_install_status() -> dict[str, Any]:
    with _INSTALL_LOCK:
        snap = dict(_INSTALL_STATE)
        snap["logs"] = list(_INSTALL_STATE.get("logs") or [])
        return snap


def _verify_binary_runnable(bin_path: Path) -> bool:
    try:
        if not (bin_path.is_file() and os.access(bin_path, os.X_OK)):
            return False
        proc = subprocess.run([str(bin_path), "-version"], capture_output=True, timeout=10, check=False)
        return proc.returncode == 0
    except Exception:
        return False


def _download_static_ffmpeg_macos(bin_dir: Path, log_fn=None) -> tuple[bool, str]:
    """Download native arm64/amd64 static ffmpeg & ffprobe binaries for macOS without requiring Homebrew."""
    is_arm = platform.machine().lower() in ("arm64", "aarch64")
    mr_arch = "arm64" if is_arm else "amd64"
    gh_arch = "arm64" if is_arm else "x64"
    bin_dir.mkdir(parents=True, exist_ok=True)
    targets = ("ffmpeg", "ffprobe")

    try:
        for tool in targets:
            existing = _find_tool_path(tool, str(bin_dir.parent))
            if existing and _verify_binary_runnable(Path(existing)):
                continue

            extracted_path = bin_dir / tool
            sources = [
                ("martin-riedl.de", "zip", f"https://ffmpeg.martin-riedl.de/redirect/latest/macos/{mr_arch}/snapshot/{tool}.zip"),
                ("GitHub ffmpeg-static", "bin", f"https://github.com/eugeneware/ffmpeg-static/releases/download/b6.1.1/{tool}-darwin-{gh_arch}"),
                ("gh-proxy 国内镜像", "bin", f"https://gh-proxy.com/https://github.com/eugeneware/ffmpeg-static/releases/download/b6.1.1/{tool}-darwin-{gh_arch}"),
            ]

            installed_ok = False
            last_err = ""
            for src_label, kind, url in sources:
                try:
                    if log_fn:
                        log_fn(f"正在免 Homebrew 下载静态原生 {tool} ({mr_arch} · {src_label})...")
                    req = urllib.request.Request(url, headers={"User-Agent": "MediaVault/1.0"})
                    with urllib.request.urlopen(req, timeout=120) as resp:
                        raw_bytes = resp.read()
                    if not raw_bytes or len(raw_bytes) < 1024 * 1024:
                        last_err = f"{src_label} 返回内容异常"
                        continue

                    if kind == "zip":
                        with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
                            member = next(
                                (m for m in zf.infolist() if not m.is_dir() and Path(m.filename).name == tool),
                                None,
                            )
                            if member is None:
                                last_err = f"{src_label} 压缩包内未找到 {tool}"
                                continue
                            with zf.open(member) as src_fh, extracted_path.open("wb") as dst_fh:
                                shutil.copyfileobj(src_fh, dst_fh)
                    else:
                        extracted_path.write_bytes(raw_bytes)

                    os.chmod(extracted_path, 0o755)
                    subprocess.run(["xattr", "-dr", "com.apple.quarantine", str(extracted_path)], capture_output=True, check=False)
                    subprocess.run(["codesign", "--force", "--sign", "-", str(extracted_path)], capture_output=True, check=False)
                    if _verify_binary_runnable(extracted_path):
                        installed_ok = True
                        break
                    last_err = f"{src_label} 下载的 {tool} 无法通过 -version 校验"
                except Exception as exc:
                    last_err = f"{src_label} 下载失败: {exc}"

            if not installed_ok:
                return False, last_err or f"{tool} 多源下载均失败"

        cur_path = os.environ.get("PATH", "")
        parts = [p for p in cur_path.split(os.pathsep) if p]
        if str(bin_dir) not in parts:
            os.environ["PATH"] = os.pathsep.join([str(bin_dir), *parts])

        if _find_tool_path("ffmpeg", str(bin_dir.parent)) and _find_tool_path("ffprobe", str(bin_dir.parent)):
            return True, f"静态原生 FFmpeg & FFprobe ({mr_arch}) 安装并校验成功"
        return False, "静态 FFmpeg/FFprobe 解压完成但无法在路径中定位"
    except Exception as exc:
        return False, f"静态下载 FFmpeg 失败: {exc}"


def start_client_install(cfg: dict[str, Any] | None = None) -> tuple[bool, str]:
    """Run safe allowlisted local installation of ffmpeg + Whisper in a background thread."""
    if cfg is None:
        cfg = load_helper_config()
    with _INSTALL_LOCK:
        if _INSTALL_STATE["running"]:
            return False, "已有安装任务正在运行中"
        _INSTALL_STATE["running"] = True
        _INSTALL_STATE["ok"] = None
        _INSTALL_STATE["message"] = "正在检测并准备安装缺失依赖..."
        _INSTALL_STATE["logs"] = []

    def _worker() -> None:
        env_info = check_local_environment(cfg)
        os_name = env_info["os_name"]
        arch = env_info["arch"]
        py_exe = env_info["python_exe"]
        logs: list[str] = []

        def _log(msg: str) -> None:
            logs.append(msg)
            with _INSTALL_LOCK:
                _INSTALL_STATE["message"] = msg
                _INSTALL_STATE["logs"] = list(logs[-20:])

        try:
            # Step 1: FFmpeg
            if not env_info["ffmpeg"] or not env_info["ffprobe"]:
                if os_name == "Darwin":
                    bin_dir = Path(cfg.get("project_root") or Path(__file__).resolve().parent.parent) / "bin"
                    ok_static, static_msg = _download_static_ffmpeg_macos(bin_dir, _log)
                    if not ok_static:
                        brew_bin = shutil.which("brew") or ("/opt/homebrew/bin/brew" if Path("/opt/homebrew/bin/brew").exists() else "")
                        if not brew_bin:
                            raise RuntimeError(f"{static_msg}；且本机未安装 Homebrew")
                        _log("静态下载受阻，回退通过 Homebrew 安装 ffmpeg...")
                        proc = subprocess.run([brew_bin, "install", "ffmpeg"], capture_output=True, text=True, check=False)
                        if proc.returncode != 0:
                            raise RuntimeError(f"brew install ffmpeg 失败: {proc.stderr[-300:]}")
                elif os_name == "Windows":
                    _log("正在通过 winget 安装 FFmpeg...")
                    proc = subprocess.run(
                        ["winget", "install", "-e", "--id", "Gyan.FFmpeg", "--accept-package-agreements", "--accept-source-agreements"],
                        capture_output=True, text=True, check=False,
                    )
                    if proc.returncode != 0:
                        raise RuntimeError(f"winget 安装 FFmpeg 失败: {proc.stderr[-300:]}")
                else:
                    raise RuntimeError("当前系统请使用包管理器手动安装 ffmpeg")

            # Step 2: Local Whisper ASR package
            if env_info["asr_engine"] == "none":
                pkgs = ["faster-whisper>=1.1.0"]
                if os_name == "Darwin" and arch == "arm64":
                    pkgs.append("mlx-whisper>=0.4.0")
                _log(f"正在安装本地语音转写依赖: {' '.join(pkgs)}...")
                proc = subprocess.run(
                    [py_exe, "-m", "pip", "install", "-i", "https://pypi.tuna.tsinghua.edu.cn/simple", *pkgs],
                    capture_output=True, text=True, check=False,
                )
                if proc.returncode != 0:
                    # Fallback to default PyPI if mirror failed
                    proc2 = subprocess.run([py_exe, "-m", "pip", "install", *pkgs], capture_output=True, text=True, check=False)
                    if proc2.returncode != 0:
                        raise RuntimeError(f"pip 安装转写依赖失败: {proc2.stderr[-300:]}")

            _log("所有依赖校验通过，环境已就绪！")
            with _INSTALL_LOCK:
                _INSTALL_STATE["ok"] = True
                _INSTALL_STATE["running"] = False
        except Exception as exc:
            _log(str(exc))
            with _INSTALL_LOCK:
                _INSTALL_STATE["ok"] = False
                _INSTALL_STATE["running"] = False

    threading.Thread(target=_worker, daemon=True).start()
    return True, "已启动本地依赖自动安装"


def _sanitize_config_for_helper(cfg: dict[str, Any], local_home_placeholder: str = "") -> dict[str, Any]:
    """Deep-copy config and scrub all API keys, secrets, tokens, or passwords before packaging."""
    cleaned = copy.deepcopy(cfg or {})
    sensitive_tokens = ("api_key", "secret", "token", "password")

    def _scrub(node: Any) -> Any:
        if isinstance(node, dict):
            out: dict[str, Any] = {}
            for k, v in node.items():
                kl = str(k).lower()
                if any(tok in kl for tok in sensitive_tokens):
                    if isinstance(v, str):
                        out[k] = ""
                    else:
                        continue
                else:
                    out[k] = _scrub(v)
            return out
        if isinstance(node, list):
            return [_scrub(x) for x in node]
        return node

    sanitized = _scrub(cleaned)
    if not isinstance(sanitized, dict):
        sanitized = {}

    if local_home_placeholder:
        sanitized.setdefault("storage", {})["data_dir"] = f"{local_home_placeholder}/data"

    keep: dict[str, Any] = {}
    for key in ("site", "paths", "mac_helper", "asr", "storage"):
        if key in sanitized:
            keep[key] = sanitized[key]
    return keep


def _build_mac_installer_command_script(
    *,
    local_home_name: str,
    launch_label: str,
    url_scheme: str,
    app_display_name: str,
) -> str:
    """Generate the self-contained macOS .command installer script (no Homebrew / no CLT prompt)."""
    script = r'''#!/usr/bin/env bash
set -euo pipefail

NO_PAUSE=0
for arg in "$@"; do
  if [ "$arg" = "--no-pause" ]; then
    NO_PAUSE=1
  fi
done

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PAYLOAD_DIR="$SCRIPT_DIR/.payload"
LOCAL_HOME="$HOME/__LOCAL_HOME_NAME__"
BIN_DIR="$LOCAL_HOME/bin"
VENV_DIR="$LOCAL_HOME/.venv"
LOG_DIR="$LOCAL_HOME/logs"
APP_DST="$HOME/Applications/__APP_DISPLAY_NAME__.app"
LAUNCH_LABEL="__LAUNCH_LABEL__"
URL_SCHEME="__URL_SCHEME__"
APP_DISPLAY_NAME="__APP_DISPLAY_NAME__"
PLIST_DST="$HOME/Library/LaunchAgents/${LAUNCH_LABEL}.plist"
LSREG="/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister"
UID_NUM="$(id -u)"

echo "============================================================"
echo "  ${APP_DISPLAY_NAME} · macOS 本机算力一键安装"
echo "  安装位置: $LOCAL_HOME"
echo "============================================================"

if [ ! -d "$PAYLOAD_DIR/app" ]; then
  echo "❌ 未找到安装包负载目录: $PAYLOAD_DIR/app"
  exit 1
fi

echo ""
echo "==> [1/6] 查找或自动安装独立 Python 3.11 环境..."
mkdir -p "$LOCAL_HOME/app" "$BIN_DIR" "$LOG_DIR" "$LOCAL_HOME/data/cache/whisper" "$LOCAL_HOME/data/cache/tmp" "$HOME/Applications" "$HOME/Library/LaunchAgents"

find_python310_plus() {
  local cand
  local -a cands=(
    "$LOCAL_HOME/python/bin/python3"
    "/opt/homebrew/bin/python3.11"
    "/opt/homebrew/bin/python3.12"
    "/opt/homebrew/bin/python3.13"
    "/usr/local/bin/python3.11"
    "/usr/local/bin/python3.12"
    "/Library/Frameworks/Python.framework/Versions/3.11/bin/python3"
    "/Library/Frameworks/Python.framework/Versions/3.12/bin/python3"
  )
  # Only probe system command python3 when Xcode CLT is already installed to avoid GUI CLT prompt
  if xcode-select -p >/dev/null 2>&1; then
    local sys_py
    sys_py="$(command -v python3 2>/dev/null || true)"
    if [ -n "$sys_py" ]; then
      cands+=("$sys_py")
    fi
  fi
  for cand in "${cands[@]}"; do
    if [ -n "$cand" ] && [ -x "$cand" ]; then
      if "$cand" -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >/dev/null 2>&1; then
        echo "$cand"
        return 0
      fi
    fi
  done
  return 1
}

BASE_PY="$(find_python310_plus || true)"
if [ -z "$BASE_PY" ]; then
  ARCH="$(uname -m)"
  if [ "$ARCH" = "arm64" ]; then
    PBS_URL="https://github.com/astral-sh/python-build-standalone/releases/download/20250212/cpython-3.11.11+20250212-aarch64-apple-darwin-install_only_stripped.tar.gz"
  else
    PBS_URL="https://github.com/astral-sh/python-build-standalone/releases/download/20250212/cpython-3.11.11+20250212-x86_64-apple-darwin-install_only_stripped.tar.gz"
  fi
  PBS_TAR="/tmp/mv_py311_$$.tar.gz"
  echo "    本机未检测到 Python 3.10+，正在自动下载便携 Python 3.11..."
  if ! curl -fL --connect-timeout 15 --max-time 240 -o "$PBS_TAR" "$PBS_URL"; then
    echo "    官方源连接较慢，正在切换国内加速镜像..."
    curl -fL --connect-timeout 15 --max-time 300 -o "$PBS_TAR" "https://ghfast.top/$PBS_URL"
  fi
  rm -rf "$LOCAL_HOME/python"
  tar -xzf "$PBS_TAR" -C "$LOCAL_HOME"
  rm -f "$PBS_TAR"
  BASE_PY="$LOCAL_HOME/python/bin/python3"
fi
echo "    使用 Python: $BASE_PY ($("$BASE_PY" --version 2>&1))"

echo ""
echo "==> [2/6] 同步助手源码与脱敏挂载配置..."
cp -f "$PAYLOAD_DIR"/app/*.py "$LOCAL_HOME/app/"

"$BASE_PY" - "$PAYLOAD_DIR/config.json" "$LOCAL_HOME/config.json" "$LOCAL_HOME/data" <<'PY'
import json
import sys
from pathlib import Path

src = Path(sys.argv[1])
dst = Path(sys.argv[2])
local_data_dir = sys.argv[3]

new_data = {}
if src.exists():
    try:
        new_data = json.loads(src.read_text(encoding="utf-8", errors="ignore"))
    except Exception:
        new_data = {}

existing = {}
if dst.exists():
    try:
        existing = json.loads(dst.read_text(encoding="utf-8", errors="ignore"))
    except Exception:
        existing = {}

merged = dict(existing) if isinstance(existing, dict) else {}
for k in ("site", "mac_helper", "asr"):
    if isinstance(new_data.get(k), dict) and k not in merged:
        merged[k] = new_data[k]

old_mounts = (merged.get("paths") or {}).get("mounts") or []
inc_mounts = (new_data.get("paths") or {}).get("mounts") or []
seen_ids = set()
dedup_mounts = []
for m in [*old_mounts, *inc_mounts]:
    if not isinstance(m, dict):
        continue
    key = (str(m.get("id") or ""), str(m.get("mac_prefix") or ""))
    if key in seen_ids:
        continue
    seen_ids.add(key)
    dedup_mounts.append(m)

merged.setdefault("paths", {})["mounts"] = dedup_mounts
merged.setdefault("storage", {})["data_dir"] = local_data_dir
dst.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
PY

echo ""
echo "==> [3/6] 创建虚拟环境并安装算力与本地转写依赖..."
if [ ! -x "$VENV_DIR/bin/python" ]; then
  "$BASE_PY" -m venv "$VENV_DIR"
fi
VENV_PY="$VENV_DIR/bin/python"
"$VENV_PY" -m pip install --upgrade pip --timeout 20 --retries 1 >/dev/null 2>&1 || true

HELPER_PKGS=("httpx>=0.27.0" "Pillow>=10.4.0" "pillow-heif>=0.18.0" "opencv-python-headless>=4.10.0" "faster-whisper>=1.1.0")
if [ "$(uname -m)" = "arm64" ]; then
  HELPER_PKGS+=("mlx-whisper>=0.4.0")
fi

if ! "$VENV_PY" -c "import httpx, PIL, pillow_heif, cv2, faster_whisper" >/dev/null 2>&1 || { [ "$(uname -m)" = "arm64" ] && ! "$VENV_PY" -c "import mlx_whisper" >/dev/null 2>&1; }; then
  echo "    正在安装本地音视频与 Whisper 引擎（清华镜像优先）..."
  if ! "$VENV_PY" -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple --timeout 60 "${HELPER_PKGS[@]}"; then
    echo "    清华镜像超时，切换官方 PyPI 重试..."
    "$VENV_PY" -m pip install --timeout 90 "${HELPER_PKGS[@]}"
  fi
else
  echo "    Python 算力与 Whisper 依赖已就绪。"
fi

echo ""
echo "==> [4/6] 自动检查与配置原生 FFmpeg / FFprobe（免 Homebrew · 三源冗余）..."
LAUNCH_PATH="$BIN_DIR:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
FF_ARCH="amd64"
GH_ARCH="x64"
if [ "$(uname -m)" = "arm64" ]; then
  FF_ARCH="arm64"
  GH_ARCH="arm64"
fi

find_launch_tool() {
  local tool="$1"
  local IFS=':'
  local dir
  for dir in $LAUNCH_PATH; do
    if [ -x "$dir/$tool" ] && "$dir/$tool" -version >/dev/null 2>&1; then
      echo "$dir/$tool"
      return 0
    fi
  done
  return 1
}

for tool in ffmpeg ffprobe; do
  if find_launch_tool "$tool" >/dev/null 2>&1; then
    continue
  fi
  TMP_ZIP="/tmp/mv_${tool}_$$.zip"
  TMP_UNPACK="/tmp/mv_${tool}_unpack_$$"
  TOOL_OK=0

  echo "    [1/3] 尝试从 martin-riedl.de 下载静态原生 ${tool} (${FF_ARCH})..."
  rm -rf "$TMP_UNPACK" "$TMP_ZIP"
  mkdir -p "$TMP_UNPACK"
  if curl -fL --connect-timeout 15 --max-time 180 -o "$TMP_ZIP" "https://ffmpeg.martin-riedl.de/redirect/latest/macos/${FF_ARCH}/snapshot/${tool}.zip"; then
    unzip -o -q "$TMP_ZIP" -d "$TMP_UNPACK" || true
    FOUND_BIN="$(find "$TMP_UNPACK" -type f -name "$tool" | head -n 1 || true)"
    if [ -n "$FOUND_BIN" ]; then
      mv -f "$FOUND_BIN" "$BIN_DIR/$tool"
      chmod +x "$BIN_DIR/$tool"
      xattr -dr com.apple.quarantine "$BIN_DIR/$tool" >/dev/null 2>&1 || true
      codesign --force --sign - "$BIN_DIR/$tool" >/dev/null 2>&1 || true
      if "$BIN_DIR/$tool" -version >/dev/null 2>&1; then
        TOOL_OK=1
      fi
    fi
  fi
  rm -rf "$TMP_ZIP" "$TMP_UNPACK"

  if [ "$TOOL_OK" -eq 0 ]; then
    echo "    [2/3] 尝试从 GitHub ffmpeg-static 下载 ${tool} (${GH_ARCH})..."
    if curl -fL --connect-timeout 15 --max-time 180 -o "$BIN_DIR/$tool" "https://github.com/eugeneware/ffmpeg-static/releases/download/b6.1.1/${tool}-darwin-${GH_ARCH}"; then
      chmod +x "$BIN_DIR/$tool"
      xattr -dr com.apple.quarantine "$BIN_DIR/$tool" >/dev/null 2>&1 || true
      codesign --force --sign - "$BIN_DIR/$tool" >/dev/null 2>&1 || true
      if "$BIN_DIR/$tool" -version >/dev/null 2>&1; then
        TOOL_OK=1
      fi
    fi
  fi

  if [ "$TOOL_OK" -eq 0 ]; then
    echo "    [3/3] 尝试从国内 gh-proxy 镜像下载 ${tool} (${GH_ARCH})..."
    if curl -fL --connect-timeout 15 --max-time 240 -o "$BIN_DIR/$tool" "https://gh-proxy.com/https://github.com/eugeneware/ffmpeg-static/releases/download/b6.1.1/${tool}-darwin-${GH_ARCH}"; then
      chmod +x "$BIN_DIR/$tool"
      xattr -dr com.apple.quarantine "$BIN_DIR/$tool" >/dev/null 2>&1 || true
      codesign --force --sign - "$BIN_DIR/$tool" >/dev/null 2>&1 || true
      if "$BIN_DIR/$tool" -version >/dev/null 2>&1; then
        TOOL_OK=1
      fi
    fi
  fi

  if [ "$TOOL_OK" -eq 0 ]; then
    rm -f "$BIN_DIR/$tool"
  fi
done

FFMPEG_FOUND="$(find_launch_tool ffmpeg || true)"
FFPROBE_FOUND="$(find_launch_tool ffprobe || true)"
if [ -n "$FFMPEG_FOUND" ] && [ -n "$FFPROBE_FOUND" ]; then
  echo "    FFmpeg  就绪: $FFMPEG_FOUND"
  echo "    FFprobe 就绪: $FFPROBE_FOUND"
else
  echo "    ⚠️ FFmpeg ($FFMPEG_FOUND) / FFprobe ($FFPROBE_FOUND) 未完全就绪，可安装完成后在网页「系统设置」点击补装。"
fi

echo ""
echo "==> [5/6] 注册本地唤醒 App 与开机自启服务..."
TMP_SCPT="$(mktemp /tmp/mv_helper_XXXX.applescript)"
cat >"$TMP_SCPT" <<AS_EOF
on open location this_URL
	do shell script "launchctl kickstart -k gui/${UID_NUM}/${LAUNCH_LABEL} >/dev/null 2>&1 || launchctl bootstrap gui/${UID_NUM} '${PLIST_DST}' >/dev/null 2>&1 || true"
end open location

on run
	do shell script "launchctl kickstart -k gui/${UID_NUM}/${LAUNCH_LABEL} >/dev/null 2>&1 || launchctl bootstrap gui/${UID_NUM} '${PLIST_DST}' >/dev/null 2>&1 || true"
	display notification "Mac 本机算力助手已在后台待命 (127.0.0.1:18923)" with title "${APP_DISPLAY_NAME}"
end run
AS_EOF

rm -rf "$APP_DST"
osacompile -o "$APP_DST" "$TMP_SCPT"
rm -f "$TMP_SCPT"

"$BASE_PY" - "$APP_DST/Contents/Info.plist" "$LAUNCH_LABEL" "$APP_DISPLAY_NAME" "$URL_SCHEME" <<'PY'
import plistlib
import sys
from pathlib import Path

p = Path(sys.argv[1])
label = sys.argv[2]
app_name = sys.argv[3]
scheme = sys.argv[4]
with p.open("rb") as fh:
    data = plistlib.load(fh)

data["CFBundleIdentifier"] = f"{label}.app"
data["CFBundleName"] = app_name
data["LSUIElement"] = True
data["OSAAppletShowStartupScreen"] = False
data["NSLocalNetworkUsageDescription"] = "本机算力助手需要访问局域网内的媒体库服务，以协助转码与口播转写。"
data["CFBundleURLTypes"] = [
    {
        "CFBundleURLName": app_name,
        "CFBundleURLSchemes": [scheme],
    }
]
with p.open("wb") as fh:
    plistlib.dump(data, fh)
PY

codesign --force --deep --sign - "$APP_DST" >/dev/null 2>&1 || true
if [ -x "$LSREG" ]; then
  "$LSREG" -f "$APP_DST" >/dev/null 2>&1 || true
fi

"$BASE_PY" - "$PLIST_DST" "$LAUNCH_LABEL" "$VENV_PY" "$LOCAL_HOME" "$BIN_DIR" "$LOG_DIR" <<'PY'
import plistlib
import sys
from pathlib import Path

plist_dst = Path(sys.argv[1])
label = sys.argv[2]
venv_py = sys.argv[3]
local_home = sys.argv[4]
bin_dir = sys.argv[5]
log_dir = sys.argv[6]

payload = {
    "Label": label,
    "ProgramArguments": [venv_py, f"{local_home}/app/mac_helper.py"],
    "EnvironmentVariables": {
        "PATH": f"{bin_dir}:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
        "VAULT_CONFIG_PATH": f"{local_home}/config.json",
        "VAULT_DATA_DIR": f"{local_home}/data",
    },
    "RunAtLoad": True,
    "KeepAlive": True,
    "StandardOutPath": f"{log_dir}/mac_helper.out.log",
    "StandardErrorPath": f"{log_dir}/mac_helper.err.log",
}
with plist_dst.open("wb") as fh:
    plistlib.dump(payload, fh)
PY

launchctl bootout "gui/${UID_NUM}/${LAUNCH_LABEL}" >/dev/null 2>&1 || true
launchctl unload "$PLIST_DST" >/dev/null 2>&1 || true
launchctl bootstrap "gui/${UID_NUM}" "$PLIST_DST" 2>/dev/null || launchctl load -w "$PLIST_DST"
launchctl kickstart -k "gui/${UID_NUM}/${LAUNCH_LABEL}" >/dev/null 2>&1 || true

echo ""
echo "==> [6/6] 正在验证本机算力助手上线状态..."
READY=0
for _ in {1..15}; do
  if curl -fsS http://127.0.0.1:18923/health >/dev/null 2>&1; then
    READY=1
    break
  fi
  sleep 0.4
done

if [ "$READY" -eq 1 ]; then
  echo "Health: $(curl -fsS http://127.0.0.1:18923/health)"
  echo "Env:    $(curl -fsS http://127.0.0.1:18923/env/check)"
  osascript -e "display notification \"已连接 (127.0.0.1:18923)，可以回到浏览器使用全部本机算力功能！\" with title \"${APP_DISPLAY_NAME} 安装成功\"" >/dev/null 2>&1 || true
  echo ""
  echo "✅ 本机算力助手安装完成并已开启开机自启！现在可以直接回到浏览器使用。"
else
  echo "⚠️ 服务已注册开机自启，但 18923 端口暂未响应，请查看日志: $LOG_DIR/mac_helper.err.log"
  exit 1
fi

if [ "$NO_PAUSE" -eq 0 ]; then
  echo ""
  read -n 1 -s -r -p "按任意键关闭此窗口..."
fi
'''
    return (
        script.replace("__LOCAL_HOME_NAME__", local_home_name)
        .replace("__LAUNCH_LABEL__", launch_label)
        .replace("__URL_SCHEME__", url_scheme)
        .replace("__APP_DISPLAY_NAME__", app_display_name)
    )


def build_mac_helper_installer_zip(
    cfg: dict[str, Any],
    *,
    local_home_name: str,
    launch_label: str,
    url_scheme: str,
    app_display_name: str,
) -> bytes:
    """Build a self-contained zip containing .command installer + /app/*.py + sanitized config.json."""
    app_dir = Path(__file__).resolve().parent
    root_folder = "安装本机算力助手"
    sanitized_cfg = _sanitize_config_for_helper(cfg, f"~/{local_home_name}")
    cfg_bytes = json.dumps(sanitized_cfg, ensure_ascii=False, indent=2).encode("utf-8")
    cmd_text = _build_mac_installer_command_script(
        local_home_name=local_home_name,
        launch_label=launch_label,
        url_scheme=url_scheme,
        app_display_name=app_display_name,
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for py_file in sorted(app_dir.glob("*.py")):
            zi = zipfile.ZipInfo(f"{root_folder}/.payload/app/{py_file.name}")
            zi.create_system = 3
            zi.external_attr = (0o100644 << 16)
            zf.writestr(zi, py_file.read_bytes())

        zi_cfg = zipfile.ZipInfo(f"{root_folder}/.payload/config.json")
        zi_cfg.create_system = 3
        zi_cfg.external_attr = (0o100644 << 16)
        zf.writestr(zi_cfg, cfg_bytes)

        zi_cmd = zipfile.ZipInfo(f"{root_folder}/双击一键安装本机助手.command")
        zi_cmd.create_system = 3
        zi_cmd.external_attr = (0o100755 << 16)
        zf.writestr(zi_cmd, cmd_text.encode("utf-8"))

    return buf.getvalue()


def build_mac_helper_install_sh(server_origin: str) -> str:
    """Build a one-line curl|bash installer that fetches installer.zip and runs the setup non-interactively."""
    origin = str(server_origin or "").strip().rstrip("/")
    return f"""#!/usr/bin/env bash
set -euo pipefail

ORIGIN="{origin}"
TMP_DIR="$(mktemp -d /tmp/mv_helper_install_XXXXXX)"
cleanup() {{
  rm -rf "$TMP_DIR"
}}
trap cleanup EXIT

echo "==> 正在从 ${{ORIGIN}} 下载 Mac 本机算力助手安装包..."
curl -fsSL "${{ORIGIN}}/api/helper/installer.zip" -o "$TMP_DIR/installer.zip"
unzip -o -q "$TMP_DIR/installer.zip" -d "$TMP_DIR"
bash "$TMP_DIR/安装本机算力助手/双击一键安装本机助手.command" --no-pause
"""


def is_safe_local_path(raw_path: str, cfg: dict[str, Any]) -> bool:
    if not raw_path or "\x00" in raw_path or ".." in Path(raw_path).parts:
        return False
    real = os.path.realpath(raw_path)
    blocked = ("/System", "/Library", "/bin", "/sbin", "/usr", "/etc", "/private/etc", "/var", "C:\\Windows")
    for bp in blocked:
        if real == bp or real.startswith(bp + os.sep):
            return False

    allowed = [
        "/Volumes",
        os.path.realpath(str(Path.home())),
        "/tmp",
        "/private/tmp",
        os.path.realpath(os.path.join(cfg["project_root"], "data", "uploads")),
    ]
    for m in cfg.get("mounts") or []:
        if isinstance(m, dict) and m.get("mac_prefix"):
            allowed.append(os.path.realpath(str(m["mac_prefix"])))

    if platform.system() == "Windows":
        # On Windows allow standard drive letters outside C:\Windows
        return len(real) >= 3 and real[1:3] == ":\\"
    return any(real == ar or real.startswith(ar + os.sep) for ar in allowed)


def resolve_target_file(body: dict[str, Any], cfg: dict[str, Any]) -> Path:
    source_path = str(body.get("source_path") or "").strip()
    mount_id = str(body.get("mount_id") or "").strip()
    rel_path = str(body.get("relative_path") or "").strip()

    if mount_id == "__uploads__" and rel_path:
        uploads_root = os.path.realpath(os.path.join(cfg["project_root"], "data", "uploads"))
        candidate = os.path.realpath(os.path.join(uploads_root, rel_path.lstrip("/")))
        if candidate != uploads_root and not candidate.startswith(uploads_root + os.sep):
            raise PermissionError(f"非法路径越界访问: {rel_path}")
        if Path(candidate).exists():
            return Path(candidate)
        # Fallback for Mac helper accessing NAS-staged uploads over mounted SMB share
        for m in cfg.get("mounts") or []:
            if isinstance(m, dict) and m.get("mac_prefix"):
                smb_cand = os.path.realpath(os.path.join(base, rel_path.lstrip("/")))
                if (smb_cand == base or smb_cand.startswith(base + os.sep)) and Path(smb_cand).exists():
                    return Path(smb_cand)
        return Path(candidate)

    if source_path and not source_path.startswith("/media/"):
        if not is_safe_local_path(source_path, cfg):
            raise PermissionError(f"非法路径越界访问: {source_path}")
        p = Path(os.path.realpath(source_path))
        if p.exists():
            return p

    if mount_id and rel_path:
        for m in cfg.get("mounts") or []:
            if isinstance(m, dict) and m.get("id") == mount_id and m.get("mac_prefix"):
                base = os.path.realpath(str(m["mac_prefix"]))
                candidate = os.path.realpath(os.path.join(base, rel_path.lstrip("/")))
                if candidate != base and not candidate.startswith(base + os.sep):
                    raise PermissionError(f"非法路径越界访问: {rel_path}")
                return Path(candidate)

    if source_path.startswith("/media/audio_vault/"):
        sub = source_path[len("/media/audio_vault/"):].lstrip("/")
        for m in cfg.get("mounts") or []:
            if isinstance(m, dict) and m.get("mac_prefix"):
                base = os.path.realpath(os.path.join(str(m["mac_prefix"]), "素材", "智能音频总库"))
                cand = os.path.realpath(os.path.join(base, sub))
                if (cand == base or cand.startswith(base + os.sep)) and Path(cand).exists():
                    return Path(cand)

    if rel_path:
        if not is_safe_local_path(rel_path, cfg):
            raise PermissionError(f"非法路径越界访问: {rel_path}")
        return Path(os.path.realpath(rel_path))

    raise ValueError("缺少 source_path 或 relative_path 参数")


def is_fcp_installed() -> bool:
    return platform.system() == "Darwin" and Path("/Applications/Final Cut Pro.app").exists()


def detect_open_fcp_libraries() -> list[Path]:
    """Detect currently open Final Cut Pro .fcpbundle libraries via running process file handles."""
    if platform.system() != "Darwin":
        return []
    try:
        pg = subprocess.run(["pgrep", "-x", "Final Cut Pro"], capture_output=True, text=True, check=False)
        pids = [p.strip() for p in pg.stdout.splitlines() if p.strip()]
        if not pids:
            return []
        lsof_proc = subprocess.run(
            ["lsof", "-p", ",".join(pids), "-Fn"],
            capture_output=True,
            text=True,
            timeout=4,
            check=False,
        )
        libs: list[Path] = []
        seen: set[str] = set()
        for line in lsof_proc.stdout.splitlines():
            if not line.startswith("n/"):
                continue
            path_str = line[1:]
            low = path_str.lower()
            idx = low.find(".fcpbundle/")
            if idx != -1:
                bundle = path_str[: idx + len(".fcpbundle")]
                if bundle not in seen and Path(bundle).exists():
                    seen.add(bundle)
                    libs.append(Path(bundle))
        return libs
    except Exception:
        return []


def _fps_to_frame_duration(fps: float) -> tuple[str, int, int]:
    """Map numeric frame rate to exact Final Cut Pro rational frameDuration."""
    presets: list[tuple[float, str, int, int]] = [
        (23.976, "1001/24000s", 1001, 24000),
        (24.0, "100/2400s", 100, 2400),
        (25.0, "100/2500s", 100, 2500),
        (29.97, "1001/30000s", 1001, 30000),
        (30.0, "100/3000s", 100, 3000),
        (50.0, "100/5000s", 100, 5000),
        (59.94, "1001/60000s", 1001, 60000),
        (60.0, "100/6000s", 100, 6000),
    ]
    if fps and fps > 1.0:
        best = min(presets, key=lambda p: abs(p[0] - fps))
        if abs(best[0] - fps) < 0.2:
            return best[1], best[2], best[3]
    return "100/3000s", 100, 3000


_GENERIC_FCP_KEYWORDS = frozenset({
    "视频", "空镜", "空镜素材", "素材", "画面", "片段", "实拍", "broll", "b-roll", "待分类",
    "音频", "音乐", "音效", "背景音乐",
})

_FCP_KEYWORD_SYNONYMS: dict[str, str] = {
    "书写": "书法书写",
    "写字": "书法书写",
    "毛笔写字": "书法书写",
    "写毛笔字": "书法书写",
    "毛笔书写": "书法书写",
    "挥毫": "书法书写",
    "练字": "书法书写",
    "写书法": "书法书写",
    "书法特写": "书法书写",
    "书写特写": "书法书写",
    "运笔": "书法书写",
    "书法创作": "书法书写",
    "国画": "国画绘制",
    "画画": "国画绘制",
    "水墨画": "国画绘制",
    "绘画": "国画绘制",
    "画国画": "国画绘制",
    "国画创作": "国画绘制",
    "研墨": "笔墨纸砚",
    "磨墨": "笔墨纸砚",
    "倒墨": "笔墨纸砚",
    "笔墨": "笔墨纸砚",
    "毛笔": "笔墨纸砚",
    "宣纸": "笔墨纸砚",
    "字帖": "碑帖字帖",
    "碑帖": "碑帖字帖",
    "拓片": "碑帖字帖",
    "临帖": "碑帖字帖",
    "盖章": "印章篆刻",
    "印章": "印章篆刻",
    "钤印": "印章篆刻",
    "篆刻": "印章篆刻",
}


def normalize_fcp_keyword(tag: str) -> str:
    """Normalize synonymous video/audio primary tags so FCP groups related clips into one collection."""
    clean = str(tag or "").strip()
    if not clean:
        return ""
    return _FCP_KEYWORD_SYNONYMS.get(clean.lower(), _FCP_KEYWORD_SYNONYMS.get(clean, clean))


def pick_primary_fcp_keyword(tags: list[str] | None, category_name: str = "") -> str:
    """Pick the single highest-weight non-generic keyword tag for clean FCP keyword-collection grouping."""
    clean_tags = [str(t).strip() for t in (tags or []) if str(t).strip()]
    for tag in clean_tags:
        if tag.lower() not in _GENERIC_FCP_KEYWORDS:
            return normalize_fcp_keyword(tag)
    if clean_tags:
        return normalize_fcp_keyword(clean_tags[0])
    cat = (category_name or "").strip()
    return normalize_fcp_keyword(cat) or "待分类"


def _assist_fcp_library_dialog(auto_confirm: bool) -> None:
    """
    If Final Cut Pro opens the '打开资源库' / 'Open Library' sheet after XML import:
    - Always highlight row 1 (topmost / active library).
    - ONLY auto-click '选取' / press Return when auto_confirm=True (strictly when exactly 1 library is open).
    Never raises or blocks if Accessibility permissions aren't granted yet.
    """
    confirm_block = (
        'delay 0.15\n'
        'try\n'
        '  click button "选取" of w\n'
        'on error\n'
        '  try\n'
        '    click button "Choose" of w\n'
        '  on error\n'
        '    keystroke return\n'
        '  end try\n'
        'end try\n'
        if auto_confirm
        else ""
    )
    script = (
        'tell application "System Events"\n'
        '  repeat 12 times\n'
        '    if exists process "Final Cut Pro" then\n'
        '      tell process "Final Cut Pro"\n'
        '        set targetWin to missing value\n'
        '        repeat with w in windows\n'
        '          set wn to name of w\n'
        '          if wn is "打开资源库" or wn is "Open Library" then\n'
        '            set targetWin to w\n'
        '            exit repeat\n'
        '          end if\n'
        '        end repeat\n'
        '        if targetWin is not missing value then\n'
        '          set w to targetWin\n'
        '          try\n'
        '            select row 1 of table 1 of scroll area 1 of w\n'
        '          end try\n'
        f'          {confirm_block}'
        '          return "handled"\n'
        '        end if\n'
        '      end tell\n'
        '    end if\n'
        '    delay 0.2\n'
        '  end repeat\n'
        'end tell\n'
    )
    try:
        subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=5, check=False)
    except Exception:
        pass


def _parse_rate_to_frame_dur(rate_str: str) -> tuple[int, int] | None:
    """Convert an ffprobe fractional fps string like '30000/1001' into FCP rational (num, den)."""
    s = str(rate_str or "").strip()
    if "/" in s:
        a_s, b_s = s.split("/", 1)
        try:
            fps_num, fps_den = int(a_s), int(b_s)
        except ValueError:
            return None
        if fps_num <= 0 or fps_den <= 0:
            return None
        # Normalize common SMPTE fractional timebases (e.g. 60000/1001 -> (1001, 60000))
        if fps_den in (1, 100, 1000, 1001):
            mult = 100 if fps_den == 1 else 1
            return (fps_den * mult, fps_num * mult)
        return _fps_to_frame_duration(fps_num / fps_den)[1:]
    try:
        fps_f = float(s)
    except ValueError:
        return None
    if fps_f <= 0:
        return None
    return _fps_to_frame_duration(fps_f)[1:]


def extract_timecode_from_ffprobe_info(info: dict[str, Any]) -> tuple[str, str]:
    """
    Extract SMPTE start timecode string and its fractional rate from ffprobe JSON
    in a way that matches Final Cut Pro's mediaRange interpretation:
    - Standard QuickTime 'tmcd' / timecode-handler track (e.g. DJI Pocket 3, ProRes/MOV cameras).
    - MXF containers with stream/format timecode tags.
    Ignores proprietary MP4 timed metadata tracks (e.g. Sony XAVC 'rtmd') and non-MXF
    format-level timecode tags, since Final Cut Pro sets mediaRange.start = 0 for those.
    """
    fmt = info.get("format") or {}
    streams = info.get("streams") or []
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None) or {}
    v_rate = ""
    for k in ("avg_frame_rate", "r_frame_rate"):
        cand = str(v_stream.get(k) or "").strip()
        if cand and cand != "0/0" and not cand.endswith("/0"):
            v_rate = cand
            break

    def _stream_rate(s: dict[str, Any]) -> str:
        for k in ("avg_frame_rate", "r_frame_rate"):
            cand = str(s.get(k) or "").strip()
            if cand and cand != "0/0" and not cand.endswith("/0"):
                return cand
        return v_rate

    # 1. Dedicated QuickTime 'tmcd' / TimeCodeHandler stream
    for s in streams:
        stags = s.get("tags") or {}
        tc = str(stags.get("timecode") or "").strip()
        if not tc:
            continue
        ctag = str(s.get("codec_tag_string") or "").lower()
        hname = str(stags.get("handler_name") or "").lower()
        if ctag == "tmcd" or "timecode" in hname:
            return tc, _stream_rate(s)

    # 2. MXF containers (stream tags first, then format tags)
    fmt_name = str(fmt.get("format_name") or "").lower()
    if "mxf" in fmt_name:
        for s in streams:
            tc = str((s.get("tags") or {}).get("timecode") or "").strip()
            if tc:
                return tc, _stream_rate(s)
        ftc = str((fmt.get("tags") or {}).get("timecode") or "").strip()
        if ftc:
            return ftc, v_rate

    return "", ""


def _find_ffprobe_bin() -> str | None:
    found = shutil.which("ffprobe")
    if found:
        return found
    for cand in ("/opt/homebrew/bin/ffprobe", "/usr/local/bin/ffprobe", "/usr/bin/ffprobe"):
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None


def probe_media_timecode(target: Path) -> tuple[str, str]:
    """Quickly probe container SMPTE start timecode via local ffprobe if available."""
    if not target.exists() or not target.is_file():
        return "", ""
    ffprobe_bin = _find_ffprobe_bin()
    if not ffprobe_bin:
        return "", ""
    try:
        proc = subprocess.run(
            [
                ffprobe_bin,
                "-v",
                "quiet",
                "-print_format",
                "json",
                "-show_format",
                "-show_streams",
                str(target),
            ],
            capture_output=True,
            text=True,
            timeout=4,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return "", ""
        return extract_timecode_from_ffprobe_info(json.loads(proc.stdout))
    except Exception:
        return "", ""


def _smpte_tc_to_video_frames(
    tc_str: str,
    tc_frame_dur: tuple[int, int],
    vid_frame_dur: tuple[int, int],
) -> tuple[int, str]:
    """
    Convert SMPTE HH:MM:SS[:;]FF timecode to integer frame count in vid_frame_dur timebase
    plus FCP tcFormat ('DF' or 'NDF').
    """
    m = re.match(r"^\s*(\d{1,2}):(\d{2}):(\d{2})([:;])(\d{2})\s*$", str(tc_str or ""))
    if not m:
        return 0, "NDF"
    hh, mm, ss = int(m.group(1)), int(m.group(2)), int(m.group(3))
    sep = m.group(4)
    ff = int(m.group(5))
    tc_num, tc_den = tc_frame_dur
    vid_num, vid_den = vid_frame_dur
    if tc_num <= 0 or tc_den <= 0 or vid_num <= 0 or vid_den <= 0:
        return 0, "NDF"

    nominal = round(tc_den / tc_num)
    if nominal <= 0:
        return 0, "NDF"
    is_df = sep == ";"
    tc_format = "DF" if is_df else "NDF"

    dropped = 0
    if is_df and nominal in (30, 60):
        drop_per_min = 4 if nominal >= 50 else 2
        total_min = hh * 60 + mm
        dropped = drop_per_min * (total_min - total_min // 10)

    tc_frames = ((hh * 3600 + mm * 60 + ss) * nominal + ff) - dropped
    if tc_frames <= 0:
        return 0, tc_format
    vid_frames = max(0, round(tc_frames * tc_num * vid_den / (tc_den * vid_num)))
    return vid_frames, tc_format


def _clean_mark_ranges(raw: Any, duration: float) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    if not isinstance(raw, list):
        return out
    for m in raw:
        try:
            a = max(0.0, float(m.get("in")))
            b = float(m.get("out"))
        except (TypeError, ValueError, AttributeError):
            continue
        if duration > 0:
            b = min(b, duration)
        if b - a >= 0.04:
            out.append((a, b))
    out.sort()
    return out


def build_fcpxml_for_assets(
    items: list[tuple[Path, dict[str, Any]]],
    library_path: Path | None = None,
    event_name: str | None = None,
) -> str:
    """
    Build zero-copy FCPXML 1.11 referencing original files in place:
    - Fixed isolated event: '历史资产' (or '音频资产' when all items are audio, unless overridden)
    - Supports video, image, and audio-only assets (hasVideo="0" hasAudio="1")
    - Primary keyword from tags (or category fallback, synonym-normalized)
    - If an asset has browser I/O range marks, each range becomes a keyword range
      (<keyword start= duration=>) so FCP lists the useful sections directly; otherwise full-length keyword.
    - Includes <import-options> targeting library_path ONLY when exactly 1 FCP library is open
    """
    resources: list[str] = []
    clips: list[str] = []
    all_audio = bool(items) and all(str(m.get("media_type") or "") == "audio" for _, m in items)
    resolved_event = (event_name or "").strip() or ("音频资产" if all_audio else "历史资产")

    for idx, (target, m) in enumerate(items, start=1):
        fid, aid = f"f{idx}", f"a{idx}"
        name = saxutils.escape(str(m.get("title_cn") or m.get("filename") or target.name))
        src_uri = saxutils.escape(Path(os.path.abspath(str(target))).as_uri())
        width = int(m.get("width") or 1920) or 1920
        height = int(m.get("height") or 1080) or 1080
        fps = float(m.get("fps") or 30.0)
        duration = float(m.get("duration") or 0.0)
        has_audio = bool(m.get("has_audio", 1))
        media_type = str(m.get("media_type") or "video")
        note_raw = str(m.get("user_notes") or m.get("summary") or "").strip()
        raw_tags = m.get("tags") if isinstance(m.get("tags"), list) else []
        primary_kw = saxutils.escape(pick_primary_fcp_keyword(raw_tags, str(m.get("category_name") or m.get("category") or "")))

        clean_note = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", note_raw)
        note_xml = f"\n                <note>{saxutils.escape(clean_note)}</note>" if clean_note else ""

        if media_type == "audio":
            sample_rate = int(m.get("sample_rate") or 48000) or 48000
            channels = int(m.get("channels") or 2) or 2
            safe_dur = max(0.2, duration)
            num, den = 100, 4800
            total_frames = max(1, round(safe_dur * den / num))
            clip_dur = f"{total_frames * num}/{den}s"
            audio_role = "music" if str(m.get("audio_kind") or "sfx") == "music" else "effects"
            resources.append(
                f'        <asset id="{aid}" name="{name}" start="0s" duration="{clip_dur}" '
                f'hasVideo="0" hasAudio="1" audioSources="1" audioChannels="{channels}" audioRate="{sample_rate}">\n'
                f'            <media-rep kind="original-media" src="{src_uri}"/>\n'
                '        </asset>'
            )
            ranges = _clean_mark_ranges(m.get("marks"), safe_dur)
            kw_lines: list[str] = []
            if ranges:
                for a, b in ranges:
                    f_in = max(0, min(total_frames - 1, round(a * den / num)))
                    f_out = min(total_frames, max(f_in + 1, round(b * den / num)))
                    kw_lines.append(
                        f'\n                <keyword start="{f_in * num}/{den}s" duration="{(f_out - f_in) * num}/{den}s" value="{primary_kw}"/>'
                    )
            else:
                kw_lines.append(f'\n                <keyword start="0s" duration="{clip_dur}" value="{primary_kw}"/>')
            clips.append(
                f'<asset-clip ref="{aid}" name="{name}" start="0s" duration="{clip_dur}" audioRole="{audio_role}">'
                f"{note_xml}{''.join(kw_lines)}"
                "\n            </asset-clip>"
            )
            continue

        frame_dur, num, den = _fps_to_frame_duration(fps)
        is_image = media_type == "image" or duration <= 0.0
        start_frames = 0
        tc_format = "NDF"
        if is_image:
            fmt_xml = f'<format id="{fid}" width="{width}" height="{height}" colorSpace="1-13-1"/>'
            asset_dur, clip_dur, audio_attrs = "0s", "5s", ""
            total_frames = 0
        else:
            total_frames = max(1, round(duration * den / num))
            clip_dur = f"{total_frames * num}/{den}s"
            asset_dur = clip_dur
            fmt_xml = f'<format id="{fid}" frameDuration="{frame_dur}" width="{width}" height="{height}" colorSpace="1-13-1"/>'
            audio_attrs = ' hasAudio="1" audioSources="1" audioChannels="2" audioRate="48000"' if has_audio else ""
            # Pre-import live timecode validation: when the local file and ffprobe are
            # available (Mac helper flow), trust live probe_media_timecode over cached DB values.
            if target.exists() and _find_ffprobe_bin():
                start_tc, start_tc_rate = probe_media_timecode(target)
            else:
                start_tc = str(m.get("start_tc") or "").strip()
                start_tc_rate = str(m.get("start_tc_rate") or "").strip()
            if start_tc:
                tc_fd = _parse_rate_to_frame_dur(start_tc_rate) or (num, den)
                start_frames, tc_format = _smpte_tc_to_video_frames(start_tc, tc_fd, (num, den))

        start_str = f"{start_frames * num}/{den}s" if start_frames > 0 else "0s"
        tc_attr = f' tcFormat="{tc_format}"' if (not is_image and start_frames > 0) else ""

        resources.append(
            f'        {fmt_xml}\n'
            f'        <asset id="{aid}" name="{name}" start="{start_str}" duration="{asset_dur}" hasVideo="1"{audio_attrs} format="{fid}">\n'
            f'            <media-rep kind="original-media" src="{src_uri}"/>\n'
            '        </asset>'
        )

        ranges = [] if is_image else _clean_mark_ranges(m.get("marks"), duration)
        kw_lines = []
        if ranges:
            for a, b in ranges:
                f_in = max(0, min(total_frames - 1, round(a * den / num)))
                f_out = min(total_frames, max(f_in + 1, round(b * den / num)))
                kw_start_frames = start_frames + f_in
                kw_lines.append(
                    f'\n                <keyword start="{kw_start_frames * num}/{den}s" duration="{(f_out - f_in) * num}/{den}s" value="{primary_kw}"/>'
                )
        else:
            kw_lines.append(f'\n                <keyword start="{start_str}" duration="{clip_dur}" value="{primary_kw}"/>')
        clips.append(
            f'<asset-clip ref="{aid}" name="{name}" start="{start_str}" duration="{clip_dur}" format="{fid}"{tc_attr}>'
            f"{note_xml}{''.join(kw_lines)}"
            "\n            </asset-clip>"
        )

    event_xml = f'<event name="{saxutils.escape(resolved_event)}">\n            ' + "\n            ".join(clips) + "\n        </event>"
    opts = [
        '        <option key="copy assets" value="0"/>\n',
        '        <option key="suppress warnings" value="1"/>\n',
    ]
    if library_path is not None:
        lib_uri = saxutils.escape(library_path.resolve().as_uri().rstrip("/") + "/")
        opts.insert(0, f'        <option key="library location" value="{lib_uri}"/>\n')
        body_xml = f'    <library location="{lib_uri}">\n        {event_xml}\n    </library>'
    else:
        body_xml = f"    {event_xml}"
    import_opts_xml = "    <import-options>\n" + "".join(opts) + "    </import-options>\n"

    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE fcpxml>\n'
        '<fcpxml version="1.11">\n'
        f'{import_opts_xml}'
        '    <resources>\n'
        + "\n".join(resources)
        + '\n    </resources>\n'
        f'{body_xml}\n'
        '</fcpxml>\n'
    )


def build_fcpxml_for_media(
    target: Path,
    meta: dict[str, Any] | None = None,
    library_path: Path | None = None,
    event_name: str | None = None,
) -> str:
    """Single-asset wrapper around build_fcpxml_for_assets (keeps existing callers working)."""
    return build_fcpxml_for_assets([(target, meta or {})], library_path, event_name=event_name)


def find_media_in_fcp_library(library_path: Path, target: Path) -> str | None:
    """
    Read-only check: inspect Original Media symlinks/files across event folders inside an open .fcpbundle.
    Returns the containing event folder name (e.g. '历史资产') if already imported, else None.
    """
    try:
        if not library_path.is_dir():
            return None
        target_real = os.path.realpath(str(target))
        for entry in library_path.iterdir():
            if not entry.is_dir():
                continue
            ename = entry.name
            if ename.startswith((".", "__")) or ename.startswith("Motion Templates"):
                continue
            orig_dir = entry / "Original Media"
            if not orig_dir.is_dir():
                continue
            try:
                for media_item in orig_dir.iterdir():
                    try:
                        if os.path.realpath(str(media_item)) == target_real:
                            return ename
                        if os.path.exists(media_item) and os.path.samefile(media_item, target_real):
                            return ename
                    except OSError:
                        continue
            except OSError:
                continue
    except OSError:
        return None
    return None


def _decode_nskeyed_plist(blob: bytes) -> Any:
    """Decode an NSKeyedArchiver binary plist blob into plain Python structures."""
    pl = plistlib.loads(blob)
    objs = pl.get("$objects") or []

    def _resolve(val: Any, depth: int = 0) -> Any:
        if depth > 12:
            return None
        if isinstance(val, plistlib.UID):
            idx = val.data
            return _resolve(objs[idx], depth + 1) if 0 <= idx < len(objs) else None
        if isinstance(val, dict):
            if "NS.keys" in val and "NS.objects" in val:
                out: dict[str, Any] = {}
                for k, v in zip(val["NS.keys"], val["NS.objects"]):
                    rk = _resolve(k, depth + 1)
                    if isinstance(rk, str):
                        out[rk] = _resolve(v, depth + 1)
                return out
            if "NS.objects" in val:
                return [_resolve(v, depth + 1) for v in val["NS.objects"]]
            if "NS.string" in val:
                return val["NS.string"]
            return {k: _resolve(v, depth + 1) for k, v in val.items() if k != "$class"}
        if isinstance(val, list):
            return [_resolve(v, depth + 1) for v in val]
        return None if val == "$null" else val

    return _resolve((pl.get("$top") or {}).get("root"))


def find_clip_keywords_in_fcp_event(library_path: Path, event_name: str, target: Path) -> list[str]:
    """
    Read-only lookup of existing FCP keyword collections assigned to `target` inside `event_name`.
    Always copies CurrentVersion.fcpevent to a local temp directory before opening SQLite read-only
    so SMB locks/leases on the live .fcpbundle are never touched.
    """
    try:
        ev_db = library_path / event_name / "CurrentVersion.fcpevent"
        if not ev_db.is_file() or ev_db.stat().st_size > 100 * 1024 * 1024:
            return []
        target_names = {target.name.lower(), target.stem.lower()}
        with tempfile.TemporaryDirectory() as td:
            dst = Path(td) / "ev.sqlite"
            shutil.copyfile(ev_db, dst)
            conn = sqlite3.connect(f"file:{dst}?mode=ro", uri=True)
            try:
                children: dict[int, list[int]] = {}
                for p, c in conn.execute(
                    "SELECT Z_3PARENTCOLLECTIONS, Z_3CHILDCOLLECTIONS FROM Z_3CHILDCOLLECTIONS"
                ).fetchall():
                    children.setdefault(p, []).append(c)
                rows = {
                    r[0]: (r[1], r[2])
                    for r in conn.execute(
                        "SELECT c.Z_PK, c.ZTYPE, m.ZDICTIONARYDATA "
                        "FROM ZCOLLECTION c LEFT JOIN ZCOLLECTIONMD m ON m.ZCOLLECTION = c.Z_PK"
                    ).fetchall()
                }
            finally:
                conn.close()

            keywords: list[str] = []
            for pk, (ztype, blob) in rows.items():
                if ztype != "FFAnchoredCollection" or not blob:
                    continue
                md = _decode_nskeyed_plist(blob)
                if not isinstance(md, dict):
                    continue
                dname = str(md.get("displayName") or "").strip().lower()
                if dname not in target_names:
                    continue
                candidate_pks: list[int] = []
                for ch in children.get(pk, []):
                    candidate_pks.append(ch)
                    candidate_pks.extend(children.get(ch, []))
                for mpk in candidate_pks:
                    mtype, mblob = rows.get(mpk, (None, None))
                    if mtype == "FFAnchoredKeywordMarker" and mblob:
                        mmd = _decode_nskeyed_plist(mblob)
                        if isinstance(mmd, dict):
                            for kw in ((mmd.get("metadata") or {}).get("keywords") or []):
                                s = str(kw or "").strip()
                                if s and s not in keywords:
                                    keywords.append(s)
            return keywords
    except Exception:
        return []


def _open_fcpxml_in_fcp(xml_path: Path) -> str:
    """Open ephemeral FCPXML in Final Cut Pro directly via macOS LaunchServices (`open -a`)."""
    subprocess.run(["open", "-a", "Final Cut Pro", str(xml_path)], check=True)
    return "open"


def import_media_into_fcp(target: Path, body: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    """Generate clean FCPXML 1.11 in local macOS temp dir (keeping <=3 recent XMLs) and import into FCP."""
    if not is_fcp_installed():
        raise FileNotFoundError("未检测到 Final Cut Pro（仅支持 macOS）")

    tmp_dir = Path(tempfile.gettempdir()) / "cosmos_fcp_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    old_xmls = sorted(tmp_dir.glob("fcp_import_*.fcpxml"), key=lambda p: p.stat().st_mtime, reverse=True)
    for stale in old_xmls[2:]:
        stale.unlink(missing_ok=True)

    open_libs = detect_open_fcp_libraries()
    single_lib_mode = len(open_libs) == 1
    chosen_lib = open_libs[0] if single_lib_mode else None
    raw_tags = body.get("tags") if isinstance(body.get("tags"), list) else []
    primary_kw = pick_primary_fcp_keyword(raw_tags, str(body.get("category_name") or ""))

    if single_lib_mode and chosen_lib is not None:
        existing_event = find_media_in_fcp_library(chosen_lib, target)
        if existing_event:
            existing_keywords = find_clip_keywords_in_fcp_event(chosen_lib, existing_event, target)
            return {
                "ok": True,
                "already_in_library": True,
                "existing_event": existing_event,
                "existing_keywords": existing_keywords,
                "auto_library": chosen_lib.name,
                "auto_library_stem": chosen_lib.stem,
                "primary_keyword": primary_kw,
                "path": str(target),
                "open_libraries_count": len(open_libs),
            }

    xml_text = build_fcpxml_for_media(target, body, chosen_lib, event_name=body.get("event_name"))
    xml_path = tmp_dir / f"fcp_import_{uuid.uuid4().hex[:8]}.fcpxml"
    xml_path.write_text(xml_text, encoding="utf-8")

    launch_via = _open_fcpxml_in_fcp(xml_path)
    if platform.system() == "Darwin":
        threading.Thread(
            target=_assist_fcp_library_dialog,
            args=(single_lib_mode,),
            daemon=True,
        ).start()

    return {
        "ok": True,
        "already_in_library": False,
        "launch_via": launch_via,
        "path": str(target),
        "xml_path": str(xml_path),
        "primary_keyword": primary_kw,
        "auto_library": chosen_lib.name if chosen_lib else "",
        "auto_confirm_single_lib": single_lib_mode,
        "open_libraries_count": len(open_libs),
    }


def import_batch_into_fcp(raw_items: list[dict[str, Any]], cfg: dict[str, Any], event_name: str | None = None) -> dict[str, Any]:
    """Batch-import multiple local/NAS media or audio assets into FCP via a single zero-copy FCPXML 1.11."""
    if not is_fcp_installed():
        raise FileNotFoundError("未检测到 Final Cut Pro（仅支持 macOS）")
    resolved: list[tuple[Path, dict[str, Any]]] = []
    for meta in raw_items:
        if not isinstance(meta, dict):
            continue
        target = resolve_target_file(meta, cfg)
        if not target.exists():
            raise FileNotFoundError(f"未找到文件（请确认共享磁盘已挂载）: {target}")
        resolved.append((target, meta))
    if not resolved:
        raise ValueError("请至少选择一条有效素材")

    tmp_dir = Path(tempfile.gettempdir()) / "cosmos_fcp_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    old_xmls = sorted(tmp_dir.glob("fcp_import_*.fcpxml"), key=lambda p: p.stat().st_mtime, reverse=True)
    for stale in old_xmls[2:]:
        stale.unlink(missing_ok=True)

    open_libs = detect_open_fcp_libraries()
    single_lib_mode = len(open_libs) == 1
    chosen_lib = open_libs[0] if single_lib_mode else None
    xml_text = build_fcpxml_for_assets(resolved, chosen_lib, event_name=event_name)
    xml_path = tmp_dir / f"fcp_import_{uuid.uuid4().hex[:8]}.fcpxml"
    xml_path.write_text(xml_text, encoding="utf-8")
    launch_via = _open_fcpxml_in_fcp(xml_path)
    if platform.system() == "Darwin":
        threading.Thread(
            target=_assist_fcp_library_dialog,
            args=(single_lib_mode,),
            daemon=True,
        ).start()
    return {
        "ok": True,
        "count": len(resolved),
        "launch_via": launch_via,
        "xml_path": str(xml_path),
        "auto_library": chosen_lib.name if chosen_lib else "",
        "auto_confirm_single_lib": single_lib_mode,
        "open_libraries_count": len(open_libs),
    }


class HelperJobTracker:
    """Thread-safe local Mac compute job runner matching NAS /api/jobs/current JSON schema."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._current: dict[str, Any] | None = None
        self._history: list[dict[str, Any]] = []
        self._running = False

    def start(self, title: str, target_fn: Any) -> tuple[bool, str]:
        with self._lock:
            if self._running:
                return False, "已有 Mac 本地算力任务正在运行，请稍候"
            self._running = True
            job_id = uuid.uuid4().hex[:12]
            now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            self._current = {
                "job_id": job_id,
                "title": title,
                "status": "running",
                "total": 0,
                "completed": 0,
                "processed": 0,
                "skipped": 0,
                "errors": 0,
                "current_file": "",
                "current_stage": "starting",
                "current_stage_label": "正在初始化 Mac 本机算力任务...",
                "recent_logs": [],
                "started_at": now_iso,
                "finished_at": "",
                "error_message": "",
            }

        def emit(ev: dict[str, Any]) -> None:
            with self._lock:
                if not self._current or self._current["job_id"] != job_id:
                    return
                if "total" in ev:
                    self._current["total"] = int(ev["total"])
                if "file" in ev:
                    self._current["current_file"] = str(ev["file"])
                if "stage" in ev:
                    self._current["current_stage"] = str(ev["stage"])
                if "stage_label" in ev:
                    self._current["current_stage_label"] = str(ev["stage_label"])
                ev_type = ev.get("type")
                if ev_type == "start":
                    self._current["current_stage_label"] = str(ev.get("message") or "正在处理...")
                elif ev_type == "item":
                    self._current["completed"] = max(int(self._current["completed"]), int(ev.get("index") or 0))
                    st = str(ev.get("stage") or "done")
                    if st == "error":
                        self._current["errors"] += 1
                    elif st == "skipped":
                        self._current["skipped"] += 1
                    else:
                        self._current["processed"] += 1
                    self._current["recent_logs"].insert(
                        0,
                        {"file": str(ev.get("file") or ""), "stage": st, "label": str(ev.get("stage_label") or "")},
                    )
                    self._current["recent_logs"] = self._current["recent_logs"][:30]

        def runner() -> None:
            try:
                target_fn(emit)
                with self._lock:
                    if self._current and self._current["job_id"] == job_id:
                        self._current["status"] = "completed"
                        self._current["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                        self._current["current_stage"] = "completed"
                        if self._current["total"] == 0:
                            self._current["current_stage_label"] = "暂无可处理文件"
                        else:
                            self._current["current_stage_label"] = f"全部完成 ({self._current['completed']}/{self._current['total']})"
            except Exception as exc:
                msg = str(exc)
                if any(k in msg for k in ("Errno 65", "No route to host", "EHOSTUNREACH")):
                    msg = (
                        "macOS 拦截了本机助手局域网权限 (Errno 65)："
                        "请在「系统设置 → 隐私与安全性 → 本地网络」中允许「空影本机助手 / Python」访问本地网络后重试"
                    )
                with self._lock:
                    if self._current and self._current["job_id"] == job_id:
                        self._current["status"] = "failed"
                        self._current["error_message"] = msg
                        self._current["current_stage_label"] = f"失败: {msg[:96]}"
                        self._current["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            finally:
                with self._lock:
                    self._running = False
                    if self._current and self._current["job_id"] == job_id:
                        entry = {
                            "job_id": self._current["job_id"],
                            "title": self._current["title"],
                            "status": self._current["status"],
                            "total": self._current["total"],
                            "completed": self._current["completed"],
                            "errors": self._current["errors"],
                            "started_at": self._current["started_at"],
                            "finished_at": self._current["finished_at"],
                            "current_stage_label": self._current["current_stage_label"],
                            "recent_logs": list(self._current["recent_logs"][:15]),
                        }
                        self._history = [h for h in self._history if h["job_id"] != entry["job_id"]]
                        self._history.insert(0, entry)
                        self._history = self._history[:10]

        threading.Thread(target=runner, daemon=True).start()
        return True, job_id

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            cur = None
            if self._current:
                cur = dict(self._current)
                cur["recent_logs"] = list(self._current["recent_logs"])
            return {"job": cur, "history": [dict(h) for h in self._history]}


_COMPUTE_JOB = HelperJobTracker()


def _ensure_app_on_syspath() -> None:
    app_dir = str(Path(__file__).resolve().parent)
    if app_dir not in sys.path:
        sys.path.insert(0, app_dir)


def _merge_mac_runtime_config(nas_cfg: dict[str, Any]) -> dict[str, Any]:
    """Keep Mac's local storage paths (so Whisper caches stay on local disk) while applying NAS scanner/ASR rules."""
    _ensure_app_on_syspath()
    from config import deep_merge, load_config

    local_cfg = load_config()
    merged = deep_merge(
        local_cfg,
        {
            "paths": nas_cfg.get("paths", {}),
            "scanner": nas_cfg.get("scanner", {}),
            "asr": nas_cfg.get("asr", {}),
        },
    )
    merged["storage"] = dict(local_cfg["storage"])
    merged["storage"]["data_dir"] = str(_get_helper_data_dir(load_helper_config()))
    merged["paths"]["active_root_mode"] = "mac"
    return merged


def _run_mac_compute_asr(nas_url: str, body: dict[str, Any], helper_cfg: dict[str, Any], emit: Any) -> None:
    _ensure_app_on_syspath()
    import httpx
    from asr import run_video_asr

    base = nas_url.rstrip("/")
    with httpx.Client(trust_env=False, timeout=30.0) as client:
        r = client.post(
            f"{base}/api/worker/asr-candidates",
            json={"asset_ids": body.get("asset_ids"), "force": bool(body.get("force", False))},
        )
        r.raise_for_status()
        payload = r.json()

    items = payload.get("items") or []
    runtime_cfg = _merge_mac_runtime_config({"asr": payload.get("asr") or {}})
    total = len(items)
    emit({"type": "start", "total": total, "message": f"Mac 本机 mlx-whisper 待转写 {total} 条视频"})

    with httpx.Client(trust_env=False, timeout=30.0) as client:
        for idx, asset in enumerate(items, start=1):
            fname = str(asset.get("filename") or f"asset_{asset.get('id')}")
            try:
                fpath = resolve_target_file(asset, helper_cfg)
            except Exception:
                fpath = None
            if not fpath or not fpath.exists():
                emit({"type": "item", "index": idx, "total": total, "file": fname, "stage": "skipped", "stage_label": "Mac 本机未访问到该路径，跳过"})
                continue

            emit({"type": "progress", "index": idx, "total": total, "file": fname, "stage": "asr", "stage_label": "Mac mlx-whisper 正在提取首尾音轨并转写"})
            try:
                res = run_video_asr(fpath, float(asset.get("duration") or 0), int(bool(asset.get("has_audio", 1))), runtime_cfg)
                post_r = client.post(
                    f"{base}/api/worker/asr-result",
                    json={
                        "asset_id": int(asset["id"]),
                        "voice_note": res.get("voice_note") or "",
                        "voice_tail": res.get("voice_tail") or "",
                        "voice_verdict": res.get("voice_verdict") or "silent",
                        "voice_keywords": list(res.get("voice_keywords") or []),
                        "matched_word": str(res.get("matched_word") or ""),
                    },
                )
                post_r.raise_for_status()
                reason = str(res.get("reason") or "")
                if reason == "engine_missing":
                    lbl = "未安装 Whisper 引擎"
                elif reason in ("silence", "no_audio"):
                    lbl = "静音已跳过"
                elif res.get("voice_verdict") == "negative":
                    lbl = f"口播判废（{res.get('matched_word') or '重拍'}）"
                elif res.get("voice_note") or res.get("voice_tail"):
                    lbl = f"Mac {res.get('engine', 'mlx')} 转写完成"
                else:
                    lbl = "已完成语音分析"
                emit({"type": "item", "index": idx, "total": total, "file": fname, "stage": "done", "stage_label": lbl})
            except Exception as exc:
                emit({"type": "item", "index": idx, "total": total, "file": fname, "stage": "error", "stage_label": f"转写失败: {str(exc)[:48]}"})


def _run_mac_compute_import(nas_url: str, body: dict[str, Any], helper_cfg: dict[str, Any], emit: Any) -> None:
    _ensure_homebrew_path()
    _ensure_app_on_syspath()
    import httpx
    from PIL import Image, ImageOps
    Image.MAX_IMAGE_PIXELS = None
    from asr import run_video_asr
    from config import map_mac_to_mount
    from db import extract_semantic_path
    from scanner import (
        _resolve_ext_type,
        compute_sample_timestamps,
        evaluate_video_quality,
        extract_frame_at,
        generate_proxy_video,
        has_media_bin,
        is_ignored_name,
        make_asset_uid,
        run_ffprobe,
        save_display_thumb,
    )

    base = nas_url.rstrip("/")
    with httpx.Client(trust_env=False, timeout=20.0) as client:
        r = client.get(f"{base}/api/worker/config")
        r.raise_for_status()
        cfg_data = r.json()

    cats = {int(c["id"]): c for c in (cfg_data.get("categories") or [])}
    cat_id = int(body["category_id"])
    cat = cats.get(cat_id)
    if not cat:
        raise ValueError(f"目标分类不存在 id={cat_id}")

    runtime_cfg = _merge_mac_runtime_config(cfg_data.get("config") or {})
    ignore_patterns = runtime_cfg["scanner"].get("ignore_patterns", [])
    subfolder_override = str(body.get("subfolder") or "").strip()
    do_proxy = bool(cat["enable_proxy"]) if body.get("enable_proxy") is None else bool(body.get("enable_proxy"))
    do_ai = bool(cat["enable_ai"]) if body.get("enable_ai") is None else bool(body.get("enable_ai"))
    force_ai = bool(body.get("force", False))

    discovered: list[tuple[Path, str]] = []
    seen_real: set[str] = set()
    for raw_p in body.get("paths") or []:
        p = Path(str(raw_p)).expanduser()
        if not p.exists():
            continue
        if p.is_file():
            if is_ignored_name(p.name, ignore_patterns):
                continue
            mtype = _resolve_ext_type(p.suffix, runtime_cfg)
            if not mtype:
                continue
            if (mtype == "video" and not cat["scan_videos"]) or (mtype == "image" and not cat["scan_images"]):
                continue
            rp = str(p.resolve())
            if rp not in seen_real:
                seen_real.add(rp)
                discovered.append((p.resolve(), subfolder_override or p.parent.name))
        elif p.is_dir():
            for cur_root, dirnames, filenames in os.walk(p.resolve()):
                dirnames[:] = sorted(d for d in dirnames if not is_ignored_name(d, ignore_patterns))
                for fname in sorted(filenames):
                    if is_ignored_name(fname, ignore_patterns):
                        continue
                    fp = Path(cur_root) / fname
                    mtype = _resolve_ext_type(fp.suffix, runtime_cfg)
                    if not mtype:
                        continue
                    if (mtype == "video" and not cat["scan_videos"]) or (mtype == "image" and not cat["scan_images"]):
                        continue
                    rp = str(fp.resolve())
                    if rp not in seen_real:
                        seen_real.add(rp)
                        discovered.append((fp.resolve(), subfolder_override or Path(cur_root).name))

    total = len(discovered)
    if total == 0:
        raise ValueError("所选路径下未发现可入库的图片或视频文件")
    if any(_resolve_ext_type(fp.suffix, runtime_cfg) == "video" for fp, _ in discovered) and (not has_media_bin("ffmpeg") or not has_media_bin("ffprobe")):
        raise RuntimeError("当前 Mac 缺少 FFmpeg/FFprobe 组件，请前往网页「系统设置」点击「⚡ 一键安装依赖」自动补装后重试")
    emit({"type": "start", "total": total, "message": f"Mac 本机发现 {total} 个待处理素材"})

    with httpx.Client(trust_env=False, timeout=180.0) as client:
        for idx, (fpath, subfolder) in enumerate(discovered, start=1):
            try:
                mtype = _resolve_ext_type(fpath.suffix, runtime_cfg) or "video"
                stat = fpath.stat()
                source_abs = str(fpath)
                mount_id, rel_path = map_mac_to_mount(runtime_cfg, source_abs)
                uid = make_asset_uid(source_abs)
                dir_level1, dir_level2, semantic_path = extract_semantic_path(rel_path, source_abs, subfolder, cat["name"], cfg=runtime_cfg)

                with tempfile.TemporaryDirectory(prefix="cosmos_mac_work_") as work_s:
                    work_dir = Path(work_s)
                    thumb_files: list[Path] = []
                    if mtype == "image":
                        emit({"type": "progress", "index": idx, "total": total, "file": fpath.name, "stage": "extracting", "stage_label": "Mac 正在生成高清缩略图"})
                        with Image.open(fpath) as im:
                            w, h = ImageOps.exif_transpose(im).convert("RGB").size
                        tf = work_dir / f"{uid}_t0.jpg"
                        save_display_thumb(fpath, tf, max_width=960)
                        thumb_files = [tf]
                        meta = {"duration": 0.0, "width": w, "height": h, "fps": 0.0, "codec": fpath.suffix.lstrip(".").lower(), "has_audio": 0, "captured_at": ""}
                        quality = {"sharpness_score": None, "brightness_score": None, "motion_score": None, "quality_issues": [], "status": "approved"}
                    else:
                        emit({"type": "progress", "index": idx, "total": total, "file": fpath.name, "stage": "probing", "stage_label": "Mac 正在解析视频参数"})
                        meta = run_ffprobe(fpath)
                        duration = float(meta["duration"])
                        timestamps = compute_sample_timestamps(duration)
                        emit({"type": "progress", "index": idx, "total": total, "file": fpath.name, "stage": "extracting", "stage_label": f"Mac FFmpeg 极速抽帧 ({len(timestamps)} 帧)"})
                        raw_dir = work_dir / "raw"
                        raw_dir.mkdir(exist_ok=True)
                        raw_frames: list[Path] = []
                        for f_idx, ts in enumerate(timestamps):
                            of = raw_dir / f"f_{f_idx}.jpg"
                            if extract_frame_at(fpath, ts, of):
                                raw_frames.append(of)
                        if not raw_frames:
                            raise RuntimeError("FFmpeg 未能抽取任何有效帧")

                        if str(cat.get("thumb_mode")) == "triple":
                            picks = [raw_frames[0], raw_frames[len(raw_frames) // 2], raw_frames[-1]]
                            for ti, src_f in enumerate(picks):
                                tf = work_dir / f"{uid}_t{ti}.jpg"
                                save_display_thumb(src_f, tf, max_width=640)
                                thumb_files.append(tf)
                        else:
                            tf = work_dir / f"{uid}_t0.jpg"
                            save_display_thumb(raw_frames[len(raw_frames) // 2], tf, max_width=640)
                            thumb_files.append(tf)

                        if cat.get("enable_quality_check"):
                            emit({"type": "progress", "index": idx, "total": total, "file": fpath.name, "stage": "quality", "stage_label": "Mac OpenCV 画质初筛"})
                            quality = evaluate_video_quality(fpath, raw_frames, duration, runtime_cfg["scanner"]["quality"], work_dir)
                        else:
                            quality = {"sharpness_score": None, "brightness_score": None, "motion_score": None, "quality_issues": [], "status": "approved"}

                    status = quality["status"]
                    ai_status = "pending" if (do_ai and status != "rejected") else "skipped"
                    voice_note = ""
                    voice_tail = ""
                    voice_verdict = ""
                    v_kws: list[str] = []
                    issues = list(quality["quality_issues"])

                    if mtype == "video" and runtime_cfg.get("asr", {}).get("enabled", True):
                        emit({"type": "progress", "index": idx, "total": total, "file": fpath.name, "stage": "asr", "stage_label": "Mac mlx-whisper 提取首尾语音"})
                        asr_res = run_video_asr(fpath, float(meta["duration"]), int(meta["has_audio"]), runtime_cfg)
                        voice_note = str(asr_res.get("voice_note") or "")
                        voice_tail = str(asr_res.get("voice_tail") or "")
                        voice_verdict = str(asr_res.get("voice_verdict") or "")
                        v_kws = list(asr_res.get("voice_keywords") or [])
                        if voice_verdict == "negative":
                            status = "rejected"
                            ai_status = "skipped"
                            msg = f"口播结语判废（{asr_res.get('matched_word') or '重拍'}）"
                            if msg not in issues:
                                issues.append(msg)
                        elif voice_verdict == "positive":
                            status = "approved"
                            issues = [iss for iss in issues if "AI" in iss]

                    proxy_file: Path | None = None
                    if do_proxy and mtype == "video" and status != "rejected":
                        emit({"type": "progress", "index": idx, "total": total, "file": fpath.name, "stage": "proxy", "stage_label": "Mac 硬件加速转码 720p 代理"})
                        pf = work_dir / f"{uid}_720p.mp4"
                        if generate_proxy_video(fpath, pf, runtime_cfg["scanner"]["proxy"], int(meta["has_audio"])):
                            proxy_file = pf

                    emit({"type": "progress", "index": idx, "total": total, "file": fpath.name, "stage": "ai", "stage_label": "正在回传 NAS 入库并调用云端 AI 识图"})
                    meta_payload = {
                        "asset_uid": uid,
                        "category_id": cat_id,
                        "mount_id": mount_id,
                        "source_path": source_abs,
                        "relative_path": rel_path,
                        "subfolder": subfolder,
                        "dir_level1": dir_level1,
                        "dir_level2": dir_level2,
                        "semantic_path": semantic_path,
                        "filename": fpath.name,
                        "ext": fpath.suffix.lower(),
                        "media_type": mtype,
                        "file_size": int(stat.st_size),
                        "mtime": float(stat.st_mtime),
                        "duration": float(meta["duration"]),
                        "width": int(meta["width"]),
                        "height": int(meta["height"]),
                        "fps": float(meta["fps"]),
                        "codec": str(meta["codec"]),
                        "has_audio": int(meta["has_audio"]),
                        "captured_at": str(meta["captured_at"]),
                        "start_tc": str(meta.get("start_tc") or ""),
                        "start_tc_rate": str(meta.get("start_tc_rate") or ""),
                        "sharpness_score": quality["sharpness_score"],
                        "motion_score": quality["motion_score"],
                        "brightness_score": quality["brightness_score"],
                        "quality_issues": issues,
                        "status": status,
                        "voice_note": voice_note,
                        "voice_tail": voice_tail,
                        "voice_verdict": voice_verdict,
                        "voice_keywords": v_kws,
                        "tags": list(dict.fromkeys(v_kws)),
                        "ai_status": ai_status,
                        "run_ai": do_ai,
                        "force_ai": force_ai,
                    }
                    files_param: list[tuple[str, tuple[str, Any, str]]] = []
                    open_handles: list[Any] = []
                    try:
                        for tf in thumb_files:
                            fh = tf.open("rb")
                            open_handles.append(fh)
                            files_param.append(("thumbs", (tf.name, fh, "image/jpeg")))
                        if proxy_file is not None and proxy_file.exists():
                            pfh = proxy_file.open("rb")
                            open_handles.append(pfh)
                            files_param.append(("proxy", (proxy_file.name, pfh, "video/mp4")))
                        resp = client.post(
                            f"{base}/api/worker/ingest-asset",
                            data={"meta_json": json.dumps(meta_payload, ensure_ascii=False)},
                            files=files_param,
                        )
                        resp.raise_for_status()
                        res_data = resp.json()
                    finally:
                        for fh in open_handles:
                            try:
                                fh.close()
                            except Exception:
                                pass

                    lbl = "AI识图完成" if res_data.get("ai_tagged") else ("口播判废" if voice_verdict == "negative" else "Mac算力处理并入库")
                    emit({"type": "item", "index": idx, "total": total, "file": fpath.name, "stage": "done", "stage_label": lbl})
            except Exception as exc:
                emit({"type": "item", "index": idx, "total": total, "file": fpath.name, "stage": "error", "stage_label": f"处理失败: {str(exc)[:48]}"})


def _get_artifact_dir(cfg: dict[str, Any]) -> Path:
    art_dir = _get_helper_data_dir(cfg) / "cache" / "tmp" / "artifacts"
    art_dir.mkdir(parents=True, exist_ok=True)
    return art_dir


def _prune_stale_artifacts(art_dir: Path, max_age_sec: float = 3600.0) -> None:
    if not art_dir.exists():
        return
    now = time.time()
    for entry in list(art_dir.iterdir()):
        try:
            if entry.is_file() and (now - entry.stat().st_mtime) > max_age_sec:
                entry.unlink(missing_ok=True)
        except OSError:
            pass


def _discover_local_media(body: dict[str, Any], helper_cfg: dict[str, Any]) -> dict[str, Any]:
    _ensure_app_on_syspath()
    from scanner import _resolve_ext_type, is_ignored_name

    cat = body.get("category") or {}
    runtime_cfg = _merge_mac_runtime_config(body.get("config") or {})
    ignore_patterns = runtime_cfg["scanner"].get("ignore_patterns", [])
    subfolder_override = str(body.get("subfolder") or "").strip()

    items: list[dict[str, str]] = []
    seen_real: set[str] = set()
    skipped_non_media = 0

    for raw_p in body.get("paths") or []:
        p = Path(str(raw_p)).expanduser()
        if not p.exists():
            continue
        if p.is_file():
            if is_ignored_name(p.name, ignore_patterns):
                continue
            mtype = _resolve_ext_type(p.suffix, runtime_cfg)
            if not mtype:
                skipped_non_media += 1
                continue
            if (mtype == "video" and not cat.get("scan_videos")) or (mtype == "image" and not cat.get("scan_images")):
                skipped_non_media += 1
                continue
            rp = str(p.resolve())
            if rp not in seen_real:
                seen_real.add(rp)
                items.append(
                    {
                        "path": rp,
                        "subfolder": subfolder_override or p.parent.name,
                        "filename": p.name,
                        "media_type": mtype,
                    }
                )
        elif p.is_dir():
            for cur_root, dirnames, filenames in os.walk(p.resolve()):
                dirnames[:] = sorted(d for d in dirnames if not is_ignored_name(d, ignore_patterns))
                for fname in sorted(filenames):
                    if is_ignored_name(fname, ignore_patterns):
                        continue
                    fp = Path(cur_root) / fname
                    mtype = _resolve_ext_type(fp.suffix, runtime_cfg)
                    if not mtype:
                        skipped_non_media += 1
                        continue
                    if (mtype == "video" and not cat.get("scan_videos")) or (mtype == "image" and not cat.get("scan_images")):
                        skipped_non_media += 1
                        continue
                    rp = str(fp.resolve())
                    if rp not in seen_real:
                        seen_real.add(rp)
                        items.append(
                            {
                                "path": rp,
                                "subfolder": subfolder_override or Path(cur_root).name,
                                "filename": fp.name,
                                "media_type": mtype,
                            }
                        )

    _prune_stale_artifacts(_get_artifact_dir(helper_cfg))
    return {"ok": True, "items": items, "total": len(items), "skipped_non_media": skipped_non_media}


def _process_one_local_media(body: dict[str, Any], helper_cfg: dict[str, Any]) -> dict[str, Any]:
    _ensure_homebrew_path()
    _ensure_app_on_syspath()
    from PIL import Image, ImageOps
    Image.MAX_IMAGE_PIXELS = None
    from asr import run_video_asr
    from config import map_mac_to_mount
    from db import extract_semantic_path
    from scanner import (
        _resolve_ext_type,
        compute_sample_timestamps,
        evaluate_video_quality,
        extract_frame_at,
        generate_proxy_video,
        has_media_bin,
        make_asset_uid,
        run_ffprobe,
        save_display_thumb,
    )

    cat = body.get("category") or {}
    cat_id = int(cat["id"])
    runtime_cfg = _merge_mac_runtime_config(body.get("config") or {})
    existing_asset = body.get("existing_asset")
    if isinstance(existing_asset, dict) and existing_asset:
        fpath = resolve_target_file(existing_asset, helper_cfg)
        if not fpath.exists() or not fpath.is_file():
            raise FileNotFoundError(f"接力源文件路径不存在或未挂载: {fpath}")
        if not is_safe_local_path(str(fpath), helper_cfg):
            raise PermissionError(f"路径不在允许范围内: {fpath}")
        subfolder = str(body.get("subfolder") or existing_asset.get("subfolder") or "").strip() or fpath.parent.name
    else:
        fpath = Path(str(body.get("path") or "")).expanduser().resolve()
        if not fpath.exists() or not fpath.is_file():
            raise FileNotFoundError(f"文件不存在: {fpath}")
        if not is_safe_local_path(str(fpath), helper_cfg):
            raise PermissionError(f"路径不在允许范围内: {fpath}")
        subfolder = str(body.get("subfolder") or "").strip() or fpath.parent.name

    do_proxy = bool(cat.get("enable_proxy", True)) if body.get("enable_proxy") is None else bool(body.get("enable_proxy"))
    do_ai = bool(cat.get("enable_ai", True)) if body.get("enable_ai") is None else bool(body.get("enable_ai"))
    force_ai = bool(body.get("force", False))

    mtype = _resolve_ext_type(fpath.suffix, runtime_cfg) or "video"
    if mtype == "video" and (not has_media_bin("ffmpeg") or not has_media_bin("ffprobe")):
        raise RuntimeError("当前 Mac 缺少 FFmpeg/FFprobe 组件，请前往网页「系统设置」点击「⚡ 一键安装依赖」自动补装后重试")
    stat = fpath.stat()
    if isinstance(existing_asset, dict) and existing_asset:
        source_abs = str(existing_asset.get("source_path") or fpath)
        mount_id = str(existing_asset.get("mount_id") or "")
        rel_path = str(existing_asset.get("relative_path") or "")
        uid = str(existing_asset.get("asset_uid") or make_asset_uid(source_abs))
        if mount_id == "__uploads__":
            dir_level1 = str(existing_asset.get("dir_level1") or "") or str(cat.get("name") or "")
            dir_level2 = str(existing_asset.get("dir_level2") or "") or "默认目录"
            semantic_path = str(existing_asset.get("semantic_path") or "") or dir_level1
        else:
            dir_level1, dir_level2, semantic_path = extract_semantic_path(rel_path, source_abs, subfolder, str(cat.get("name") or ""), cfg=runtime_cfg)
    else:
        source_abs = str(fpath)
        mount_id, rel_path = map_mac_to_mount(runtime_cfg, source_abs)
        uid = make_asset_uid(source_abs)
        dir_level1, dir_level2, semantic_path = extract_semantic_path(rel_path, source_abs, subfolder, str(cat.get("name") or ""), cfg=runtime_cfg)

    art_dir = _get_artifact_dir(helper_cfg)
    thumbs_out: list[dict[str, str]] = []
    proxy_out: dict[str, str] | None = None

    with tempfile.TemporaryDirectory(prefix="cosmos_one_") as work_s:
        work_dir = Path(work_s)
        if mtype == "image":
            with Image.open(fpath) as im:
                w, h = ImageOps.exif_transpose(im).convert("RGB").size
            art_name = f"{uuid.uuid4().hex}.jpg"
            save_display_thumb(fpath, art_dir / art_name, max_width=960)
            thumbs_out.append({"name": f"{uid}_t0.jpg", "artifact_id": art_name})
            meta = {"duration": 0.0, "width": w, "height": h, "fps": 0.0, "codec": fpath.suffix.lstrip(".").lower(), "has_audio": 0, "captured_at": ""}
            quality = {"sharpness_score": None, "brightness_score": None, "motion_score": None, "quality_issues": [], "status": "approved"}
        else:
            meta = run_ffprobe(fpath)
            duration = float(meta["duration"])
            timestamps = compute_sample_timestamps(duration)
            from scanner import _is_hdr_bt2020
            is_hdr = _is_hdr_bt2020(fpath)
            raw_dir = work_dir / "raw"
            raw_dir.mkdir(exist_ok=True)
            raw_frames: list[Path] = []
            for f_idx, ts in enumerate(timestamps):
                of = raw_dir / f"f_{f_idx}.jpg"
                if extract_frame_at(fpath, ts, of, is_hdr=is_hdr):
                    raw_frames.append(of)
            if not raw_frames:
                raise RuntimeError("FFmpeg 未能抽取任何有效帧")

            if str(cat.get("thumb_mode")) == "triple":
                picks = [raw_frames[0], raw_frames[len(raw_frames) // 2], raw_frames[-1]]
                for ti, src_f in enumerate(picks):
                    art_name = f"{uuid.uuid4().hex}.jpg"
                    save_display_thumb(src_f, art_dir / art_name, max_width=640)
                    thumbs_out.append({"name": f"{uid}_t{ti}.jpg", "artifact_id": art_name})
            else:
                art_name = f"{uuid.uuid4().hex}.jpg"
                save_display_thumb(raw_frames[len(raw_frames) // 2], art_dir / art_name, max_width=640)
                thumbs_out.append({"name": f"{uid}_t0.jpg", "artifact_id": art_name})

            if cat.get("enable_quality_check"):
                quality = evaluate_video_quality(fpath, raw_frames, duration, runtime_cfg["scanner"]["quality"], work_dir)
            else:
                quality = {"sharpness_score": None, "brightness_score": None, "motion_score": None, "quality_issues": [], "status": "approved"}

        status = quality["status"]
        ai_status = "pending" if (do_ai and status != "rejected") else "skipped"
        voice_note = ""
        voice_tail = ""
        voice_verdict = ""
        v_kws: list[str] = []
        issues = list(quality["quality_issues"])

        if mtype == "video" and runtime_cfg.get("asr", {}).get("enabled", True):
            asr_res = run_video_asr(fpath, float(meta["duration"]), int(meta["has_audio"]), runtime_cfg)
            voice_note = str(asr_res.get("voice_note") or "")
            voice_tail = str(asr_res.get("voice_tail") or "")
            voice_verdict = str(asr_res.get("voice_verdict") or "")
            v_kws = list(asr_res.get("voice_keywords") or [])
            if voice_verdict == "negative":
                status = "rejected"
                ai_status = "skipped"
                msg = f"口播结语判废（{asr_res.get('matched_word') or '重拍'}）"
                if msg not in issues:
                    issues.append(msg)
            elif voice_verdict == "positive":
                status = "approved"
                issues = [iss for iss in issues if "AI" in iss]

        if do_proxy and mtype == "video" and status != "rejected":
            p_art_name = f"{uuid.uuid4().hex}.mp4"
            p_art_path = art_dir / p_art_name
            if generate_proxy_video(fpath, p_art_path, runtime_cfg["scanner"]["proxy"], int(meta["has_audio"])):
                proxy_out = {"name": f"{uid}_720p.mp4", "artifact_id": p_art_name}

    meta_payload = {
        "asset_uid": uid,
        "category_id": cat_id,
        "mount_id": mount_id,
        "source_path": source_abs,
        "relative_path": rel_path,
        "subfolder": subfolder,
        "dir_level1": dir_level1,
        "dir_level2": dir_level2,
        "semantic_path": semantic_path,
        "filename": fpath.name,
        "ext": fpath.suffix.lower(),
        "media_type": mtype,
        "file_size": int(stat.st_size),
        "mtime": float(stat.st_mtime),
        "duration": float(meta["duration"]),
        "width": int(meta["width"]),
        "height": int(meta["height"]),
        "fps": float(meta["fps"]),
        "codec": str(meta["codec"]),
        "has_audio": int(meta["has_audio"]),
        "captured_at": str(meta["captured_at"]),
        "sharpness_score": quality["sharpness_score"],
        "motion_score": quality["motion_score"],
        "brightness_score": quality["brightness_score"],
        "quality_issues": issues,
        "status": status,
        "voice_note": voice_note,
        "voice_tail": voice_tail,
        "voice_verdict": voice_verdict,
        "voice_keywords": v_kws,
        "tags": list(dict.fromkeys(v_kws)),
        "ai_status": ai_status,
        "run_ai": do_ai,
        "force_ai": force_ai,
    }
    return {"ok": True, "meta": meta_payload, "thumbs": thumbs_out, "proxy": proxy_out}


def _asr_one_local_media(body: dict[str, Any], helper_cfg: dict[str, Any]) -> dict[str, Any]:
    _ensure_app_on_syspath()
    from asr import run_video_asr

    asset = body.get("asset") or {}
    try:
        fpath = resolve_target_file(asset, helper_cfg)
    except Exception as exc:
        return {"ok": False, "skipped": True, "reason": str(exc)}
    if not fpath or not fpath.exists():
        return {"ok": False, "skipped": True, "reason": "Mac 本机未访问到该路径，跳过"}
    runtime_cfg = _merge_mac_runtime_config({"asr": body.get("asr") or {}})
    res = run_video_asr(fpath, float(asset.get("duration") or 0), int(bool(asset.get("has_audio", 1))), runtime_cfg)
    return {"ok": True, "result": res}


def _proxy_one_local_media(body: dict[str, Any], helper_cfg: dict[str, Any]) -> dict[str, Any]:
    _ensure_app_on_syspath()
    from scanner import generate_proxy_video, make_asset_uid

    asset = body.get("asset") or {}
    fpath = resolve_target_file(asset, helper_cfg)
    if not fpath.exists() or not fpath.is_file():
        raise FileNotFoundError(f"原片路径不存在或未挂载: {fpath}")
    if not is_safe_local_path(str(fpath), helper_cfg):
        raise PermissionError(f"路径不在允许范围内: {fpath}")

    proxy_cfg = body.get("proxy_config") or {"max_height": 720, "fps": 30, "crf": 26, "preset": "fast"}
    uid = str(asset.get("asset_uid") or make_asset_uid(str(fpath)))
    art_dir = _get_artifact_dir(helper_cfg)
    _prune_stale_artifacts(art_dir)
    p_art_name = f"{uuid.uuid4().hex}.mp4"
    p_art_path = art_dir / p_art_name
    ok = generate_proxy_video(fpath, p_art_path, proxy_cfg, int(bool(asset.get("has_audio", 1))))
    if not ok or not p_art_path.exists():
        raise RuntimeError("FFmpeg 720p 代理转码失败")
    return {"ok": True, "proxy": {"name": f"{uid}_720p.mp4", "artifact_id": p_art_name}}


def _thumbs_one_local_media(body: dict[str, Any], helper_cfg: dict[str, Any]) -> dict[str, Any]:
    _ensure_app_on_syspath()
    from scanner import (
        _is_hdr_bt2020,
        compute_sample_timestamps,
        extract_frame_at,
        make_asset_uid,
        run_ffprobe,
        save_display_thumb,
    )

    asset = body.get("asset") or {}
    fpath = resolve_target_file(asset, helper_cfg)
    if not fpath.exists() or not fpath.is_file():
        raise FileNotFoundError(f"原片路径不存在或未挂载: {fpath}")
    if not is_safe_local_path(str(fpath), helper_cfg):
        raise PermissionError(f"路径不在允许范围内: {fpath}")

    uid = str(asset.get("asset_uid") or make_asset_uid(str(fpath)))
    art_dir = _get_artifact_dir(helper_cfg)
    _prune_stale_artifacts(art_dir)
    thumbs_out: list[dict[str, str]] = []

    if str(asset.get("media_type") or "") == "image":
        art_name = f"{uuid.uuid4().hex}.jpg"
        save_display_thumb(fpath, art_dir / art_name, max_width=960)
        thumbs_out.append({"name": f"{uid}_t0.jpg", "artifact_id": art_name})
        return {"ok": True, "thumbs": thumbs_out}

    duration = float(asset.get("duration") or 0)
    if duration <= 0:
        duration = float(run_ffprobe(fpath).get("duration") or 0)
    timestamps = compute_sample_timestamps(duration)
    is_hdr = _is_hdr_bt2020(fpath)
    thumb_mode = str(asset.get("category_thumb_mode") or (body.get("category") or {}).get("thumb_mode") or "triple")

    with tempfile.TemporaryDirectory(prefix="cosmos_rethumb_") as work_s:
        raw_frames: list[Path] = []
        for idx, ts in enumerate(timestamps):
            of = Path(work_s) / f"f_{idx}.jpg"
            if extract_frame_at(fpath, ts, of, is_hdr=is_hdr):
                raw_frames.append(of)
        if not raw_frames:
            raise RuntimeError("FFmpeg 未能抽取任何有效帧")

        if thumb_mode == "triple":
            picks = [raw_frames[0], raw_frames[len(raw_frames) // 2], raw_frames[-1]]
            for ti, src_f in enumerate(picks):
                art_name = f"{uuid.uuid4().hex}.jpg"
                save_display_thumb(src_f, art_dir / art_name, max_width=640)
                thumbs_out.append({"name": f"{uid}_t{ti}.jpg", "artifact_id": art_name})
        else:
            art_name = f"{uuid.uuid4().hex}.jpg"
            save_display_thumb(raw_frames[len(raw_frames) // 2], art_dir / art_name, max_width=640)
            thumbs_out.append({"name": f"{uid}_t0.jpg", "artifact_id": art_name})

    return {"ok": True, "thumbs": thumbs_out}


class ClientHelperHandler(BaseHTTPRequestHandler):
    server_version = "MediaVaultHelper/3.0"

    def _send_cors_headers(self) -> None:
        origin = self.headers.get("Origin") or "*"
        self.send_header("Access-Control-Allow-Origin", origin)
        self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "GET, HEAD, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Range")
        self.send_header("Access-Control-Expose-Headers", "Content-Range, Accept-Ranges, Content-Length")
        self.send_header("Access-Control-Allow-Private-Network", "true")

    def _send_file_range(self, filepath: Path, mime_type: str, head_only: bool = False) -> None:
        total = filepath.stat().st_size
        range_hdr = str(self.headers.get("Range") or "").strip()
        start = 0
        end = max(0, total - 1)
        is_partial = False
        max_open_chunk = 8 * 1024 * 1024
        if range_hdr.startswith("bytes="):
            spec = range_hdr[6:].split(",", 1)[0].strip()
            m_rng = re.fullmatch(r"(\d*)-(\d*)", spec)
            if m_rng:
                s_raw, e_raw = m_rng.group(1), m_rng.group(2)
                if s_raw == "" and e_raw != "":
                    suffix_len = min(int(e_raw), max_open_chunk)
                    start = max(0, total - suffix_len)
                    end = max(0, total - 1)
                    is_partial = True
                elif s_raw != "":
                    start = int(s_raw)
                    if start >= total and total > 0:
                        self.send_response(416)
                        self._send_cors_headers()
                        self.send_header("Content-Range", f"bytes */{total}")
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                    if e_raw != "":
                        end = min(int(e_raw), max(0, total - 1))
                    else:
                        end = min(max(0, total - 1), start + max_open_chunk - 1)
                    is_partial = True

        length = max(0, end - start + 1) if total > 0 else 0
        self.send_response(206 if is_partial else 200)
        self._send_cors_headers()
        self.send_header("Content-Type", mime_type)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-store")
        if is_partial:
            self.send_header("Content-Range", f"bytes {start}-{end}/{total}")
        self.send_header("Content-Length", str(length))
        self.end_headers()
        if head_only or length <= 0:
            return
        try:
            with filepath.open("rb") as fh:
                fh.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = fh.read(min(262144, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_HEAD(self) -> None:
        route = self.path.split("?")[0]
        cfg = load_helper_config()
        if route.startswith("/packaging/ref-video/"):
            pid = route.removeprefix("/packaging/ref-video/").strip("/")
            try:
                target = _resolve_zero_copy_symlink(_get_packaging_refs_dir(cfg), pid)
            except ValueError:
                self.send_response(400)
                self._send_cors_headers()
                self.end_headers()
                return
            if target is None or not target.is_file():
                self.send_response(404)
                self._send_cors_headers()
                self.end_headers()
                return
            ctype, _ = mimetypes.guess_type(str(target))
            if not ctype:
                ctype = "video/quicktime" if target.suffix.lower() == ".mov" else "video/mp4"
            self._send_file_range(target, ctype, head_only=True)
            return

        if route.startswith("/packaging/ext-audio/"):
            aid = route.removeprefix("/packaging/ext-audio/").strip("/")
            try:
                target = _resolve_zero_copy_symlink(_get_packaging_ext_audio_dir(cfg), aid)
            except ValueError:
                self.send_response(400)
                self._send_cors_headers()
                self.end_headers()
                return
            if target is None or not target.is_file():
                self.send_response(404)
                self._send_cors_headers()
                self.end_headers()
                return
            ctype, _ = mimetypes.guess_type(str(target))
            self._send_file_range(target, ctype or "audio/mpeg", head_only=True)
            return

        self.send_response(404)
        self._send_cors_headers()
        self.end_headers()

    def _send_json(self, code: int, payload: dict[str, Any]) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self._send_cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > 1024 * 1024:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self._send_cors_headers()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        route = self.path.split("?")[0]
        cfg = load_helper_config()

        if route == "/health":
            mounts = cfg.get("mounts") or []
            mounted = any(Path(str(m.get("mac_prefix") or "")).exists() for m in mounts if isinstance(m, dict))
            self._send_json(
                200,
                {
                    "ok": True,
                    "service": "空影 (koshow) 本地联动助手",
                    "os_name": platform.system(),
                    "root_mounted": mounted,
                    "fcp_installed": is_fcp_installed(),
                },
            )
            return

        if route == "/env/check":
            self._send_json(200, check_local_environment(cfg))
            return

        if route == "/env/install-status":
            with _INSTALL_LOCK:
                snap = dict(_INSTALL_STATE)
            self._send_json(200, snap)
            return

        if route == "/compute/job":
            self._send_json(200, _COMPUTE_JOB.snapshot())
            return

        if route == "/cache/stats":
            self._send_json(200, get_helper_cache_stats(cfg))
            return

        if route.startswith("/compute/artifact/"):
            art_id = route.removeprefix("/compute/artifact/").strip("/")
            if not re.fullmatch(r"[a-f0-9]{16,32}\.(jpg|mp4)", art_id):
                self._send_json(400, {"ok": False, "error": "invalid artifact_id"})
                return
            art_path = _get_artifact_dir(cfg) / art_id
            if not art_path.exists() or not art_path.is_file():
                self._send_json(404, {"ok": False, "error": "artifact not found"})
                return
            qs = parse_qs(urlparse(self.path).query)
            cleanup = str((qs.get("cleanup") or ["0"])[0]) == "1"
            try:
                raw = art_path.read_bytes()
                ctype = "image/jpeg" if art_id.endswith(".jpg") else "video/mp4"
                self.send_response(200)
                self._send_cors_headers()
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
            finally:
                if cleanup:
                    art_path.unlink(missing_ok=True)
            return

        if route.startswith("/packaging/ref-video/"):
            pid = route.removeprefix("/packaging/ref-video/").strip("/")
            try:
                target = _resolve_zero_copy_symlink(_get_packaging_refs_dir(cfg), pid)
            except ValueError:
                self._send_json(400, {"ok": False, "error": "invalid project_id"})
                return
            if target is None or not target.is_file():
                self._send_json(404, {"ok": False, "error": "reference video symlink not found"})
                return
            ctype, _ = mimetypes.guess_type(str(target))
            if not ctype:
                ext_l = target.suffix.lower()
                ctype = "video/quicktime" if ext_l == ".mov" else "video/mp4"
            self._send_file_range(target, ctype)
            return

        if route.startswith("/packaging/ext-audio/"):
            aid = route.removeprefix("/packaging/ext-audio/").strip("/")
            try:
                target = _resolve_zero_copy_symlink(_get_packaging_ext_audio_dir(cfg), aid)
            except ValueError:
                self._send_json(400, {"ok": False, "error": "invalid audio key"})
                return
            if target is None or not target.is_file():
                self._send_json(404, {"ok": False, "error": "external audio symlink not found"})
                return
            ctype, _ = mimetypes.guess_type(str(target))
            self._send_file_range(target, ctype or "audio/mpeg")
            return

        if route == "/net/check":
            qs = parse_qs(urlparse(self.path).query)
            nas_url = str((qs.get("nas_url") or ["http://192.168.1.210:8000"])[0]).strip().rstrip("/")
            if not nas_url.startswith(("http://", "https://")):
                self._send_json(400, {"ok": False, "error": "invalid nas_url"})
                return
            try:
                with urllib.request.urlopen(f"{nas_url}/api/health", timeout=4) as r:
                    self._send_json(200, {"ok": True, "nas_url": nas_url, "status": r.status})
            except Exception as exc:
                err_no = getattr(exc, "errno", None)
                if err_no is None and hasattr(exc, "reason"):
                    err_no = getattr(exc.reason, "errno", None)
                self._send_json(200, {"ok": False, "nas_url": nas_url, "errno": err_no, "error": str(exc)})
            return

        self._send_json(404, {"ok": False, "error": "未知端点"})

    def do_POST(self) -> None:
        route = self.path.split("?")[0]
        cfg = load_helper_config()

        if route == "/env/install":
            ok, msg = start_client_install(cfg)
            self._send_json(200 if ok else 409, {"ok": ok, "message": msg})
            return

        if route == "/cache/clear-whisper":
            res = _clear_dir_contents(_get_helper_data_dir(cfg) / "cache" / "whisper")
            self._send_json(200, {"ok": True, **res, "stats": get_helper_cache_stats(cfg)})
            return

        if route == "/cache/clear-tmp":
            res = _clear_dir_contents(_get_helper_data_dir(cfg) / "cache" / "tmp")
            self._send_json(200, {"ok": True, **res, "stats": get_helper_cache_stats(cfg)})
            return

        if route == "/compute/discover":
            try:
                body = self._read_json_body()
                self._send_json(200, _discover_local_media(body, cfg))
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": str(exc)})
            return

        if route == "/compute/process-one":
            try:
                body = self._read_json_body()
                self._send_json(200, _process_one_local_media(body, cfg))
            except PermissionError as exc:
                self._send_json(403, {"ok": False, "error": str(exc)})
            except FileNotFoundError as exc:
                self._send_json(404, {"ok": False, "error": str(exc)})
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": str(exc)})
            return

        if route == "/compute/asr-one":
            try:
                body = self._read_json_body()
                self._send_json(200, _asr_one_local_media(body, cfg))
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": str(exc)})
            return

        if route == "/compute/proxy-one":
            try:
                body = self._read_json_body()
                self._send_json(200, _proxy_one_local_media(body, cfg))
            except PermissionError as exc:
                self._send_json(403, {"ok": False, "error": str(exc)})
            except FileNotFoundError as exc:
                self._send_json(404, {"ok": False, "error": str(exc)})
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": str(exc)})
            return

        if route == "/compute/thumbs-one":
            try:
                body = self._read_json_body()
                self._send_json(200, _thumbs_one_local_media(body, cfg))
            except PermissionError as exc:
                self._send_json(403, {"ok": False, "error": str(exc)})
            except FileNotFoundError as exc:
                self._send_json(404, {"ok": False, "error": str(exc)})
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": str(exc)})
            return

        if route == "/compute/asr":
            try:
                body = self._read_json_body()
            except Exception:
                self._send_json(400, {"ok": False, "error": "请求 JSON 格式错误"})
                return
            nas_url = str(body.get("nas_url") or "").strip()
            if not nas_url.startswith(("http://", "https://")):
                self._send_json(400, {"ok": False, "error": "缺少有效 nas_url"})
                return
            ok, res = _COMPUTE_JOB.start(
                "Mac 本机 mlx-whisper 口播转写",
                lambda emit: _run_mac_compute_asr(nas_url, body, cfg, emit),
            )
            self._send_json(200 if ok else 409, {"ok": ok, "job_id": res if ok else "", "error": "" if ok else res})
            return

        if route == "/compute/import":
            try:
                body = self._read_json_body()
            except Exception:
                self._send_json(400, {"ok": False, "error": "请求 JSON 格式错误"})
                return
            nas_url = str(body.get("nas_url") or "").strip()
            if not nas_url.startswith(("http://", "https://")):
                self._send_json(400, {"ok": False, "error": "缺少有效 nas_url"})
                return
            if not body.get("paths"):
                self._send_json(400, {"ok": False, "error": "请至少选择一个文件或文件夹"})
                return
            ok, res = _COMPUTE_JOB.start(
                "Mac 本机算力扫描与转码导入",
                lambda emit: _run_mac_compute_import(nas_url, body, cfg, emit),
            )
            self._send_json(200 if ok else 409, {"ok": ok, "job_id": res if ok else "", "error": "" if ok else res})
            return

        if route == "/pick-files":
            if platform.system() != "Darwin":
                self._send_json(501, {"ok": False, "error": "当前仅 macOS 支持访达弹窗选片，Windows 请使用拖拽上传或粘贴路径"})
                return
            script = (
                'set chosen to choose file with prompt "请选择要归档的视频或图片（可多选）" with multiple selections allowed\n'
                'set out to ""\n'
                'repeat with f in chosen\n'
                '  set out to out & POSIX path of f & linefeed\n'
                'end repeat\n'
                'return out'
            )
            proc = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, check=False)
            if proc.returncode != 0:
                self._send_json(200, {"ok": True, "cancelled": True, "paths": []})
                return
            paths = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
            self._send_json(200, {"ok": True, "cancelled": False, "paths": paths})
            return

        if route == "/pick-audio-files":
            if platform.system() != "Darwin":
                self._send_json(501, {"ok": False, "error": "当前仅 macOS 支持访达弹窗选音频，请使用网页拖拽上传"})
                return
            script = (
                'set chosen to choose file of type {"public.audio"} with prompt "请选择要导入智能音频库的音乐或音效（可多选）" with multiple selections allowed\n'
                'set out to ""\n'
                'repeat with f in chosen\n'
                '  set out to out & POSIX path of f & linefeed\n'
                'end repeat\n'
                'return out'
            )
            proc = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, check=False)
            if proc.returncode != 0:
                self._send_json(200, {"ok": True, "cancelled": True, "paths": []})
                return
            paths = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
            self._send_json(200, {"ok": True, "cancelled": False, "paths": paths})
            return

        if route == "/packaging/pick-video":
            if platform.system() != "Darwin":
                self._send_json(501, {"ok": False, "error": "当前仅 macOS 支持访达弹窗选视频，请直接拖拽 720p 参考视频到页面"})
                return
            try:
                body = self._read_json_body()
            except Exception:
                body = {}
            project_id = str(body.get("project_id") or "").strip()
            script = (
                'set chosen to choose file of type {"public.movie"} with prompt "请选择 720p 参考成片（MP4 / MOV）"\n'
                'return POSIX path of chosen'
            )
            proc = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, check=False)
            if proc.returncode != 0:
                self._send_json(200, {"ok": True, "cancelled": True, "path": ""})
                return
            vpath = proc.stdout.strip()
            v_file = Path(vpath)
            stream_url = ""
            if project_id and re.fullmatch(r"[a-zA-Z0-9_-]{4,48}", project_id) and v_file.is_file():
                try:
                    _create_zero_copy_symlink(_get_packaging_refs_dir(cfg), project_id, v_file)
                    port = int(cfg.get("port") or DEFAULT_PORT)
                    stream_url = f"http://127.0.0.1:{port}/packaging/ref-video/{project_id}?t={int(time.time())}"
                except Exception:
                    stream_url = ""
            self._send_json(200, {
                "ok": True,
                "cancelled": False,
                "path": vpath,
                "filename": v_file.name,
                "stream_url": stream_url,
            })
            return

        if route == "/packaging/register-ref-video":
            try:
                body = self._read_json_body()
            except Exception:
                body = {}
            project_id = str(body.get("project_id") or "").strip()
            if not re.fullmatch(r"[a-zA-Z0-9_-]{4,48}", project_id):
                self._send_json(400, {"ok": False, "error": "无效的 project_id"})
                return
            raw_path = str(body.get("path") or "").strip()
            refs_dir = _get_packaging_refs_dir(cfg)
            target: Path | None = None
            if raw_path:
                cand = Path(raw_path).expanduser()
                if cand.is_file():
                    try:
                        _create_zero_copy_symlink(refs_dir, project_id, cand)
                        target = cand.resolve()
                    except Exception:
                        target = None
            if target is None:
                target = _resolve_zero_copy_symlink(refs_dir, project_id)
            if target is None or not target.is_file():
                self._send_json(200, {"ok": True, "exists": False})
                return
            port = int(cfg.get("port") or DEFAULT_PORT)
            self._send_json(200, {
                "ok": True,
                "exists": True,
                "path": str(target),
                "filename": target.name,
                "stream_url": f"http://127.0.0.1:{port}/packaging/ref-video/{project_id}?t={int(time.time())}",
            })
            return

        if route == "/packaging/extract-ref-peaks":
            try:
                body = self._read_json_body()
            except Exception:
                body = {}
            project_id = str(body.get("project_id") or "").strip()
            raw_path = str(body.get("path") or "").strip()
            target: Path | None = None
            if project_id:
                try:
                    target = _resolve_zero_copy_symlink(_get_packaging_refs_dir(cfg), project_id)
                except ValueError:
                    target = None
            if target is None and raw_path:
                cand = Path(raw_path).expanduser()
                if cand.is_file():
                    target = cand.resolve()
            if target is None or not target.is_file():
                self._send_json(404, {"ok": False, "error": "参考视频不存在或尚未建立零拷贝挂载"})
                return

            proj_root = str(cfg.get("project_root") or Path(__file__).resolve().parent.parent)
            ffmpeg_bin = _find_tool_path("ffmpeg", proj_root)
            ffprobe_bin = _find_tool_path("ffprobe", proj_root)
            dur = _probe_audio_duration_sec(target, proj_root)
            fps = 30.0
            if ffprobe_bin:
                try:
                    p_fps = subprocess.run(
                        [
                            ffprobe_bin,
                            "-v",
                            "error",
                            "-select_streams",
                            "v:0",
                            "-show_entries",
                            "stream=avg_frame_rate,r_frame_rate",
                            "-of",
                            "default=noprint_wrappers=1:nokey=1",
                            str(target),
                        ],
                        capture_output=True,
                        text=True,
                        timeout=10,
                        check=False,
                    )
                    for line in p_fps.stdout.splitlines():
                        line = line.strip()
                        if "/" in line:
                            num_s, den_s = line.split("/", 1)
                            if float(den_s or 0) > 0 and float(num_s or 0) > 0:
                                raw_fps = float(num_s) / float(den_s)
                                stds = [23.976, 24.0, 25.0, 29.97, 30.0, 50.0, 59.94, 60.0]
                                fps = min(stds, key=lambda x: abs(x - raw_fps))
                                break
                except Exception:
                    pass

            compact_peaks: list[float] = []
            hi_b64 = ""
            speech_segs: list[dict[str, float]] = []
            if ffmpeg_bin:
                try:
                    proc = subprocess.run(
                        [
                            ffmpeg_bin,
                            "-v",
                            "error",
                            "-i",
                            str(target),
                            "-vn",
                            "-ac",
                            "1",
                            "-ar",
                            "8000",
                            "-f",
                            "s16le",
                            "pipe:1",
                        ],
                        capture_output=True,
                        timeout=180,
                        check=False,
                    )
                    raw_pcm = proc.stdout or b""
                    n_samples = len(raw_pcm) // 2
                    if n_samples > 0:
                        samples = pyarray("h")
                        samples.frombytes(raw_pcm[: n_samples * 2])
                        if sys.byteorder == "big":
                            samples.byteswap()
                        if dur <= 0:
                            dur = round(n_samples / 8000.0, 2)

                        compact_bins = 2000
                        c_step = max(1, n_samples // compact_bins)
                        c_raw: list[float] = []
                        max_c = 1.0
                        for i in range(compact_bins):
                            s0 = i * c_step
                            if s0 >= n_samples:
                                c_raw.append(0.0)
                                continue
                            e0 = min(n_samples, s0 + c_step)
                            stride = max(1, (e0 - s0) // 16)
                            pk = 0
                            for j in range(s0, e0, stride):
                                av = abs(samples[j])
                                if av > pk:
                                    pk = av
                            if pk > max_c:
                                max_c = float(pk)
                            c_raw.append(float(pk))
                        compact_peaks = [
                            round(max(0.04, min(1.0, math.pow(v / max_c, 1.2))), 3)
                            for v in c_raw
                        ]

                        hi_bins = min(24000, max(4000, math.ceil(max(1.0, dur) * 24)))
                        h_step = max(1, n_samples // hi_bins)
                        h_raw: list[float] = []
                        max_h = 1.0
                        for i in range(hi_bins):
                            s0 = i * h_step
                            if s0 >= n_samples:
                                h_raw.append(0.0)
                                continue
                            e0 = min(n_samples, s0 + h_step)
                            stride = max(1, (e0 - s0) // 8)
                            pk = 0
                            for j in range(s0, e0, stride):
                                av = abs(samples[j])
                                if av > pk:
                                    pk = av
                            if pk > max_h:
                                max_h = float(pk)
                            h_raw.append(float(pk))
                        hi_bytes = bytearray(
                            max(10, min(255, int(math.pow(v / max_h, 1.25) * 255)))
                            for v in h_raw
                        )
                        hi_b64 = base64.b64encode(bytes(hi_bytes)).decode("ascii")

                        # Detect coarse speech energy windows at 8kHz (80ms = 640 samples)
                        win_samples = 640
                        win_rms: list[float] = []
                        peak_rms = 0.0
                        for off in range(0, n_samples - win_samples + 1, win_samples):
                            acc = 0.0
                            cnt = 0
                            for j in range(off, off + win_samples, 8):
                                val = samples[j] / 32768.0
                                acc += val * val
                                cnt += 1
                            rms = math.sqrt(acc / max(1, cnt))
                            if rms > peak_rms:
                                peak_rms = rms
                            win_rms.append(rms)
                        thresh = max(0.01, peak_rms * 0.08)
                        raw_sp: list[tuple[float, float]] = []
                        act_s: float | None = None
                        for wi, r_val in enumerate(win_rms):
                            t_val = wi * 0.08
                            if r_val >= thresh:
                                if act_s is None:
                                    act_s = t_val
                            elif act_s is not None:
                                if t_val - act_s >= 0.24:
                                    raw_sp.append((act_s, t_val))
                                act_s = None
                        if act_s is not None:
                            raw_sp.append((act_s, dur))
                        for sa, sb in raw_sp:
                            if not speech_segs or sa - speech_segs[-1]["end"] > 0.55:
                                speech_segs.append({"start": round(sa, 2), "end": round(sb, 2)})
                            else:
                                speech_segs[-1]["end"] = round(sb, 2)
                except Exception:
                    pass

            if not compact_peaks:
                compact_peaks = [0.14] * 400
            self._send_json(200, {
                "ok": True,
                "duration": dur,
                "fps": fps,
                "compact_peaks": compact_peaks,
                "hi_res_peaks_b64": hi_b64,
                "speech_segments": speech_segs,
            })
            return

        if route == "/packaging/transcribe-ref-range":
            try:
                body = self._read_json_body()
                project_id = str(body.get("project_id") or "").strip()
                r_in = max(0.0, float(body.get("range_in") or 0.0))
                r_out = max(r_in + 0.3, float(body.get("range_out") or (r_in + 10.0)))
                span = min(45.0, r_out - r_in)
                target = _resolve_zero_copy_symlink(_get_packaging_refs_dir(cfg), project_id) if project_id else None
                if target is None or not target.is_file():
                    self._send_json(200, {"ok": False, "engine": "no-video", "text": "", "segments": []})
                    return
                proj_root = str(cfg.get("project_root") or Path(__file__).resolve().parent.parent)
                ffmpeg_bin = _find_tool_path("ffmpeg", proj_root)
                if not ffmpeg_bin:
                    self._send_json(200, {"ok": False, "engine": "no-ffmpeg", "text": "", "segments": []})
                    return
                whisper_cache = Path(proj_root) / "data" / "cache" / "whisper"
                whisper_cache.mkdir(parents=True, exist_ok=True)
                hub_dir = whisper_cache / "hub"
                hub_dir.mkdir(parents=True, exist_ok=True)
                os.environ["HF_HOME"] = str(whisper_cache)
                os.environ["HF_HUB_CACHE"] = str(hub_dir)
                os.environ["HUGGINGFACE_HUB_CACHE"] = str(hub_dir)

                segments_out: list[dict[str, Any]] = []
                engine = "none"
                with tempfile.TemporaryDirectory() as td:
                    wav_fp = Path(td) / "ref_slice_16k.wav"
                    proc = subprocess.run(
                        [
                            ffmpeg_bin,
                            "-v",
                            "error",
                            "-y",
                            "-ss",
                            f"{r_in:.3f}",
                            "-t",
                            f"{span:.3f}",
                            "-i",
                            str(target),
                            "-vn",
                            "-ac",
                            "1",
                            "-ar",
                            "16000",
                            str(wav_fp),
                        ],
                        capture_output=True,
                        timeout=60,
                        check=False,
                    )
                    if proc.returncode != 0 or not wav_fp.is_file():
                        self._send_json(200, {"ok": False, "engine": "slice-failed", "text": "", "segments": []})
                        return
                    try:
                        from asr import has_speech_energy, strip_whisper_hallucinations
                        has_voice, _ = has_speech_energy(wav_fp)
                    except Exception:
                        has_voice = True
                        strip_whisper_hallucinations = lambda t: str(t or "").strip()  # noqa: E731
                    if not has_voice:
                        self._send_json(200, {"ok": True, "engine": "silence-skip", "text": "", "segments": []})
                        return
                    try:
                        import mlx_whisper  # type: ignore

                        engine = "mlx-whisper"
                        res = mlx_whisper.transcribe(
                            str(wav_fp),
                            path_or_hf_repo="mlx-community/whisper-small-mlx",
                            language="zh",
                            condition_on_previous_text=False,
                        )
                        for s in (res or {}).get("segments") or []:
                            txt = strip_whisper_hallucinations(str(s.get("text") or "").strip())
                            s_st = float(s.get("start") or 0.0)
                            s_en = min(span, float(s.get("end") or 0.0))
                            if txt and s_st < span + 0.1 and s_en > s_st:
                                segments_out.append({
                                    "start": round(r_in + s_st, 2),
                                    "end": round(r_in + s_en, 2),
                                    "text": txt,
                                })
                    except ImportError:
                        try:
                            from faster_whisper import WhisperModel  # type: ignore

                            engine = "faster-whisper"
                            model = WhisperModel("small", device="cpu", compute_type="int8", download_root=str(whisper_cache))
                            segs, _ = model.transcribe(str(wav_fp), language="zh", vad_filter=True)
                            for s in segs:
                                txt = strip_whisper_hallucinations(str(s.text or "").strip())
                                s_st = float(s.start or 0.0)
                                s_en = min(span, float(s.end or 0.0))
                                if txt and s_st < span + 0.1 and s_en > s_st:
                                    segments_out.append({
                                        "start": round(r_in + s_st, 2),
                                        "end": round(r_in + s_en, 2),
                                        "text": txt,
                                    })
                        except ImportError:
                            engine = "none"
                if len(segments_out) >= 3 and len({s["text"] for s in segments_out}) == 1:
                    segments_out = []
                if engine == "none":
                    self._send_json(200, {"ok": False, "engine": "none", "text": "", "segments": []})
                    return
                full_text = " ".join(s["text"] for s in segments_out).strip()
                self._send_json(200, {"ok": True, "engine": engine, "text": full_text, "segments": segments_out})
            except Exception as exc:
                self._send_json(200, {"ok": False, "engine": "error", "error": str(exc), "text": "", "segments": []})
            return

        if route == "/packaging/pick-audio":
            if platform.system() != "Darwin":
                self._send_json(501, {"ok": False, "error": "当前仅 macOS 支持访达弹窗选音频，请使用网页直接选择音频文件"})
                return
            script = (
                'set chosen to choose file of type {"public.audio"} with prompt "请选择本地音频素材（可多选，仅创建零拷贝软链接导入当前工程）" with multiple selections allowed\n'
                'set out to ""\n'
                'repeat with f in chosen\n'
                '  set out to out & POSIX path of f & linefeed\n'
                'end repeat\n'
                'return out'
            )
            proc = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, check=False)
            if proc.returncode != 0:
                self._send_json(200, {"ok": True, "cancelled": True, "items": []})
                return
            paths = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
            ext_dir = _get_packaging_ext_audio_dir(cfg)
            proj_root = str(cfg.get("project_root") or Path(__file__).resolve().parent.parent)
            port = int(cfg.get("port") or DEFAULT_PORT)
            items: list[dict[str, Any]] = []
            for p_str in paths:
                ap = Path(p_str)
                if not ap.is_file():
                    continue
                ext_id = f"ext_{uuid.uuid4().hex[:12]}"
                try:
                    _create_zero_copy_symlink(ext_dir, ext_id, ap)
                except Exception:
                    continue
                dur = _probe_audio_duration_sec(ap, proj_root)
                items.append({
                    "ext_id": ext_id,
                    "filename": ap.name,
                    "title_cn": ap.stem,
                    "mac_path": str(ap),
                    "duration": dur or 10.0,
                    "stream_url": f"http://127.0.0.1:{port}/packaging/ext-audio/{ext_id}",
                })
            self._send_json(200, {"ok": True, "cancelled": False, "items": items})
            return

        if route == "/packaging/pick-fcpxml":
            if platform.system() != "Darwin":
                self._send_json(501, {"ok": False, "error": "当前仅 macOS 支持访达原生选取 .fcpxmld 包，请直接将 XML 拖入页面"})
                return
            script = (
                'set chosen to choose file with prompt "请选择 Final Cut Pro 导出的 XML 文件（支持 .fcpxmld 与 .fcpxml）"\n'
                'return POSIX path of chosen'
            )
            proc = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, check=False)
            if proc.returncode != 0:
                self._send_json(200, {"ok": True, "cancelled": True, "filename": "", "fcpxml": ""})
                return
            chosen_raw = proc.stdout.strip().rstrip("/")
            chosen_path = Path(chosen_raw)
            xml_file: Path | None = None
            if chosen_path.is_dir():
                info_cand = chosen_path / "Info.fcpxml"
                if info_cand.is_file():
                    xml_file = info_cand
                else:
                    for ext in ("*.fcpxml", "*.xml"):
                        found = sorted(chosen_path.glob(ext))
                        if found:
                            xml_file = found[0]
                            break
            elif chosen_path.is_file():
                xml_file = chosen_path

            if xml_file is None or not xml_file.is_file():
                self._send_json(400, {"ok": False, "error": "未能从所选路径读取到有效的 Final Cut XML 文件"})
                return
            try:
                xml_text = xml_file.read_text(encoding="utf-8", errors="replace")
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": f"读取 XML 文件失败: {exc}"})
                return
            if "<fcpxml" not in xml_text:
                self._send_json(400, {"ok": False, "error": "所选文件不是有效的 Final Cut Pro FCPXML 文件"})
                return
            self._send_json(200, {
                "ok": True,
                "cancelled": False,
                "filename": chosen_path.name,
                "fcpxml": xml_text,
            })
            return

        if route == "/packaging/transcribe-local":
            try:
                body = self._read_json_body()
                raw_path = str(body.get("path") or "").strip()
                if not raw_path or not Path(raw_path).is_file():
                    self._send_json(400, {"ok": False, "error": "参考视频文件不存在或未授权本机路径"})
                    return
                proj_root = str(cfg.get("project_root") or Path(__file__).resolve().parent.parent)
                ffmpeg_bin = _find_tool_path("ffmpeg", proj_root)
                if not ffmpeg_bin:
                    self._send_json(400, {"ok": False, "error": "未检测到本机 FFmpeg，请先运行本机助手一键安装"})
                    return

                whisper_cache = Path(proj_root) / "data" / "cache" / "whisper"
                whisper_cache.mkdir(parents=True, exist_ok=True)
                hub_dir = whisper_cache / "hub"
                hub_dir.mkdir(parents=True, exist_ok=True)
                os.environ["HF_HOME"] = str(whisper_cache)
                os.environ["HF_HUB_CACHE"] = str(hub_dir)
                os.environ["HUGGINGFACE_HUB_CACHE"] = str(hub_dir)

                segments_out: list[dict[str, Any]] = []
                with tempfile.TemporaryDirectory() as td:
                    wav_fp = Path(td) / "ref_16k.wav"
                    proc = subprocess.run(
                        [ffmpeg_bin, "-v", "error", "-y", "-i", raw_path, "-vn", "-ac", "1", "-ar", "16000", str(wav_fp)],
                        capture_output=True,
                        text=True,
                        timeout=180,
                        check=False,
                    )
                    if proc.returncode != 0 or not wav_fp.exists():
                        self._send_json(500, {"ok": False, "error": "提取 16kHz 参考音轨失败"})
                        return

                    engine = "none"
                    try:
                        import mlx_whisper  # type: ignore

                        engine = "mlx-whisper"
                        res = mlx_whisper.transcribe(
                            str(wav_fp),
                            path_or_hf_repo="mlx-community/whisper-small-mlx",
                            language="zh",
                            condition_on_previous_text=False,
                        )
                        for s in (res or {}).get("segments") or []:
                            txt = str(s.get("text") or "").strip()
                            if txt:
                                segments_out.append({
                                    "start": round(float(s.get("start") or 0.0), 2),
                                    "end": round(float(s.get("end") or 0.0), 2),
                                    "text": txt,
                                })
                    except ImportError:
                        try:
                            from faster_whisper import WhisperModel  # type: ignore

                            engine = "faster-whisper"
                            model = WhisperModel("small", device="cpu", compute_type="int8", download_root=str(whisper_cache))
                            segs, _ = model.transcribe(str(wav_fp), language="zh", vad_filter=True)
                            for s in segs:
                                txt = str(s.text or "").strip()
                                if txt:
                                    segments_out.append({
                                        "start": round(float(s.start or 0.0), 2),
                                        "end": round(float(s.end or 0.0), 2),
                                        "text": txt,
                                    })
                        except ImportError:
                            engine = "none"

                if engine == "none":
                    self._send_json(400, {"ok": False, "error": "本机暂未安装 Whisper，可直接上传 .srt 字幕文件替代"})
                    return
                self._send_json(200, {"ok": True, "engine": engine, "segments": segments_out})
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": str(exc)})
            return

        if route == "/packaging/transcribe-audio-blob":
            try:
                body = self._read_json_body()
                raw_b64 = str(body.get("audio_wav_b64") or "").strip()
                offset_sec = float(body.get("offset_sec") or 0.0)
                if "," in raw_b64 and raw_b64.startswith("data:"):
                    raw_b64 = raw_b64.split(",", 1)[1].strip()
                if not raw_b64:
                    self._send_json(400, {"ok": False, "error": "缺少音频数据"})
                    return
                wav_bytes = base64.b64decode(raw_b64)
                if len(wav_bytes) > 8 * 1024 * 1024:
                    self._send_json(400, {"ok": False, "error": "区间音频切片超过 8MB 上限"})
                    return

                proj_root = str(cfg.get("project_root") or Path(__file__).resolve().parent.parent)
                whisper_cache = Path(proj_root) / "data" / "cache" / "whisper"
                whisper_cache.mkdir(parents=True, exist_ok=True)
                hub_dir = whisper_cache / "hub"
                hub_dir.mkdir(parents=True, exist_ok=True)
                os.environ["HF_HOME"] = str(whisper_cache)
                os.environ["HF_HUB_CACHE"] = str(hub_dir)
                os.environ["HUGGINGFACE_HUB_CACHE"] = str(hub_dir)

                segments_out: list[dict[str, Any]] = []
                engine = "none"
                with tempfile.TemporaryDirectory() as td:
                    wav_fp = Path(td) / "range_16k.wav"
                    wav_fp.write_bytes(wav_bytes)

                    wav_dur = 45.0
                    try:
                        import wave as _wave
                        with _wave.open(str(wav_fp), "rb") as _wf:
                            wav_dur = max(0.2, _wf.getnframes() / float(max(1, _wf.getframerate())))
                    except Exception:
                        pass

                    try:
                        from asr import has_speech_energy, strip_whisper_hallucinations
                        has_voice, _ = has_speech_energy(wav_fp)
                    except Exception:
                        has_voice = True
                        strip_whisper_hallucinations = lambda t: str(t or "").strip()  # noqa: E731

                    if not has_voice:
                        self._send_json(200, {"ok": True, "engine": "silence-skip", "text": "", "segments": []})
                        return

                    try:
                        import mlx_whisper  # type: ignore

                        engine = "mlx-whisper"
                        res = mlx_whisper.transcribe(
                            str(wav_fp),
                            path_or_hf_repo="mlx-community/whisper-small-mlx",
                            language="zh",
                            condition_on_previous_text=False,
                        )
                        for s in (res or {}).get("segments") or []:
                            txt = strip_whisper_hallucinations(str(s.get("text") or "").strip())
                            s_st = float(s.get("start") or 0.0)
                            s_en = min(wav_dur, float(s.get("end") or 0.0))
                            if txt and s_st < wav_dur + 0.1 and s_en > s_st:
                                segments_out.append({
                                    "start": round(offset_sec + s_st, 2),
                                    "end": round(offset_sec + s_en, 2),
                                    "text": txt,
                                })
                    except ImportError:
                        try:
                            from faster_whisper import WhisperModel  # type: ignore

                            engine = "faster-whisper"
                            model = WhisperModel("small", device="cpu", compute_type="int8", download_root=str(whisper_cache))
                            segs, _ = model.transcribe(str(wav_fp), language="zh", vad_filter=True)
                            for s in segs:
                                txt = strip_whisper_hallucinations(str(s.text or "").strip())
                                s_st = float(s.start or 0.0)
                                s_en = min(wav_dur, float(s.end or 0.0))
                                if txt and s_st < wav_dur + 0.1 and s_en > s_st:
                                    segments_out.append({
                                        "start": round(offset_sec + s_st, 2),
                                        "end": round(offset_sec + s_en, 2),
                                        "text": txt,
                                    })
                        except ImportError:
                            engine = "none"

                # Guard against identical Whisper loop hallucinations
                if len(segments_out) >= 3 and len({s["text"] for s in segments_out}) == 1:
                    segments_out = []

                if engine == "none":
                    self._send_json(200, {"ok": False, "engine": "none", "text": "", "segments": []})
                    return
                full_text = " ".join(s["text"] for s in segments_out).strip()
                self._send_json(200, {"ok": True, "engine": engine, "text": full_text, "segments": segments_out})
            except Exception as exc:
                self._send_json(200, {"ok": False, "engine": "error", "error": str(exc), "text": "", "segments": []})
            return

        if route == "/packaging/import-fcpxml":
            try:
                if not is_fcp_installed():
                    self._send_json(404, {"ok": False, "error": "未检测到 Final Cut Pro（仅支持 macOS）"})
                    return
                body = self._read_json_body()
                fcpxml_text = str(body.get("fcpxml") or "").strip()
                if not fcpxml_text or "<fcpxml" not in fcpxml_text:
                    self._send_json(400, {"ok": False, "error": "无效的 FCPXML 内容"})
                    return
                tmp_dir = Path(tempfile.gettempdir()) / "cosmos_fcp_tmp"
                tmp_dir.mkdir(parents=True, exist_ok=True)
                old_xmls = sorted(tmp_dir.glob("packaging_roundtrip_*.fcpxml"), key=lambda p: p.stat().st_mtime, reverse=True)
                for stale in old_xmls[2:]:
                    stale.unlink(missing_ok=True)
                xml_path = tmp_dir / f"packaging_roundtrip_{uuid.uuid4().hex[:8]}.fcpxml"
                xml_path.write_text(fcpxml_text, encoding="utf-8")

                open_libs = detect_open_fcp_libraries()
                single_lib_mode = len(open_libs) == 1
                launch_via = _open_fcpxml_in_fcp(xml_path)
                if platform.system() == "Darwin":
                    threading.Thread(
                        target=_assist_fcp_library_dialog,
                        args=(single_lib_mode,),
                        daemon=True,
                    ).start()
                self._send_json(200, {
                    "ok": True,
                    "launch_via": launch_via,
                    "xml_path": str(xml_path),
                    "auto_library": open_libs[0].name if single_lib_mode else "",
                })
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": str(exc)})
            return

        if route == "/import-fcp-batch":
            try:
                body = self._read_json_body()
                res = import_batch_into_fcp(body.get("items") or [], cfg, event_name=body.get("event_name"))
                self._send_json(200, res)
            except PermissionError as exc:
                self._send_json(403, {"ok": False, "error": str(exc)})
            except FileNotFoundError as exc:
                self._send_json(404, {"ok": False, "error": str(exc)})
            except ValueError as exc:
                self._send_json(400, {"ok": False, "error": str(exc)})
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": str(exc)})
            return

        if route == "/pick-folder":
            if platform.system() != "Darwin":
                self._send_json(501, {"ok": False, "error": "当前仅 macOS 支持访达弹窗选目录，Windows 请使用拖拽上传或粘贴路径"})
                return
            script = 'POSIX path of (choose folder with prompt "请选择要导入的素材文件夹")'
            proc = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, check=False)
            if proc.returncode != 0:
                self._send_json(200, {"ok": True, "cancelled": True, "paths": []})
                return
            p = proc.stdout.strip()
            self._send_json(200, {"ok": True, "cancelled": False, "paths": [p] if p else []})
            return

        if route == "/activate-fcp":
            if platform.system() != "Darwin":
                self._send_json(501, {"ok": False, "error": "仅 macOS 支持"})
                return
            subprocess.run(["open", "-a", "Final Cut Pro"], check=False, timeout=5)
            self._send_json(200, {"ok": True})
            return

        if route not in ("/reveal", "/import-fcp"):
            self._send_json(404, {"ok": False, "error": "未知端点"})
            return

        try:
            body = self._read_json_body()
        except Exception:
            self._send_json(400, {"ok": False, "error": "请求 JSON 格式错误"})
            return

        try:
            target = resolve_target_file(body, cfg)
        except PermissionError as exc:
            self._send_json(403, {"ok": False, "error": str(exc)})
            return
        except ValueError as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})
            return

        if not target.exists():
            self._send_json(404, {"ok": False, "error": f"未找到原片文件（请确认共享磁盘已挂载）: {target}"})
            return

        try:
            if route == "/reveal":
                if bool(body.get("reveal_folder")):
                    folder = target if target.is_dir() else target.parent
                    if platform.system() == "Darwin":
                        subprocess.run(["open", str(folder)], check=True)
                    elif platform.system() == "Windows":
                        subprocess.run(["explorer", str(folder)], check=False)
                    else:
                        subprocess.run(["xdg-open", str(folder)], check=False)
                    self._send_json(200, {"ok": True, "path": str(folder)})
                else:
                    if platform.system() == "Darwin":
                        subprocess.run(["open", "-R", str(target)], check=True)
                    elif platform.system() == "Windows":
                        subprocess.run(["explorer", f"/select,{target}"], check=False)
                    else:
                        subprocess.run(["xdg-open", str(target.parent)], check=False)
                    self._send_json(200, {"ok": True, "path": str(target)})
            else:
                try:
                    res = import_media_into_fcp(target, body, cfg)
                except FileNotFoundError as exc:
                    self._send_json(404, {"ok": False, "error": str(exc)})
                    return
                self._send_json(200, res)
        except subprocess.CalledProcessError as exc:
            self._send_json(500, {"ok": False, "error": f"系统命令执行失败: {exc}"})

    def log_message(self, format: str, *args: Any) -> None:
        pass


def _start_heartbeat_thread(server_url: str, cfg: dict[str, Any]) -> None:
    if not server_url:
        return
    base = server_url.rstrip("/")

    def _loop() -> None:
        while True:
            try:
                env = check_local_environment(cfg)
                payload = json.dumps(
                    {
                        "helper_id": f"{env['hostname']}-{env['os_name']}",
                        "hostname": env["hostname"],
                        "os_name": env["os_name"],
                        "arch": env["arch"],
                        "env": env,
                    },
                    ensure_ascii=False,
                ).encode("utf-8")
                req = urllib.request.Request(
                    f"{base}/api/helpers/register",
                    data=payload,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5):
                    pass
            except Exception:
                pass
            time.sleep(30)

    threading.Thread(target=_loop, daemon=True).start()


def main() -> None:
    _ensure_homebrew_path()
    cfg = load_helper_config()
    parser = argparse.ArgumentParser(description="空影 (koshow) · 个人IP历史素材管理平台 · 本机联动与环境自检助手")
    parser.add_argument("--host", default=cfg["host"], help="监听地址（默认 127.0.0.1）")
    parser.add_argument("--port", type=int, default=cfg["port"], help="监听端口（默认 18923）")
    parser.add_argument("--check", action="store_true", help="输出本机 FFmpeg / Whisper 环境自检结果并退出")
    parser.add_argument("--server", default="", help="可选：主服务端 URL（如 http://nas-ip:8080），定期上报本机状态")
    args = parser.parse_args()

    if args.check:
        print(json.dumps(check_local_environment(cfg), ensure_ascii=False, indent=2))
        return

    if args.server:
        _start_heartbeat_thread(args.server, cfg)

    httpd = ThreadingHTTPServer((args.host, args.port), ClientHelperHandler)
    print(f"[空影 MediaVault Helper] 监听 http://{args.host}:{args.port} ({platform.system()})")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
