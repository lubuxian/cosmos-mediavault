#!/usr/bin/env python3
from __future__ import annotations

import argparse
import importlib.util
import json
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
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 18923


def _ensure_homebrew_path() -> None:
    """Prepend Homebrew /usr/local bin directories so LaunchAgent processes locate ffmpeg/ffprobe."""
    current = os.environ.get("PATH", "")
    parts = [p for p in current.split(os.pathsep) if p]
    for extra in ("/opt/homebrew/bin", "/usr/local/bin"):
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


def check_local_environment(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """Inspect ffmpeg, ffprobe, and local ASR backend availability on this client machine."""
    _ensure_homebrew_path()
    if cfg is None:
        cfg = load_helper_config()

    os_name = platform.system()
    arch = platform.machine()
    hostname = socket.gethostname()
    py_exe = _find_project_python(cfg["project_root"])

    ffmpeg_path = shutil.which("ffmpeg") or ""
    ffprobe_path = shutil.which("ffprobe") or ""
    if not ffmpeg_path and Path("/opt/homebrew/bin/ffmpeg").exists():
        ffmpeg_path = "/opt/homebrew/bin/ffmpeg"
    if not ffprobe_path and Path("/opt/homebrew/bin/ffprobe").exists():
        ffprobe_path = "/opt/homebrew/bin/ffprobe"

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
                    brew_bin = shutil.which("brew") or ("/opt/homebrew/bin/brew" if Path("/opt/homebrew/bin/brew").exists() else "")
                    if not brew_bin:
                        raise RuntimeError("未检测到 Homebrew，请先访问 https://brew.sh 安装后再执行")
                    _log("正在通过 Homebrew 安装 ffmpeg...")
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

            # Step 2: Local Whisper ASR package (official PyPI first for global users, China mirror fallback)
            if env_info["asr_engine"] == "none":
                pkgs = ["faster-whisper>=1.1.0"]
                if os_name == "Darwin" and arch == "arm64":
                    pkgs.append("mlx-whisper>=0.4.0")
                _log(f"正在安装本地语音转写依赖（优先官方源）: {' '.join(pkgs)}...")
                proc = subprocess.run(
                    [py_exe, "-m", "pip", "install", "--timeout", "25", "--retries", "2", *pkgs],
                    capture_output=True, text=True, check=False,
                )
                if proc.returncode != 0:
                    _log("官方源连接较慢或受限，正在切换国内镜像源安装...")
                    proc2 = subprocess.run(
                        [py_exe, "-m", "pip", "install", "-i", "https://pypi.tuna.tsinghua.edu.cn/simple", "--timeout", "30", *pkgs],
                        capture_output=True, text=True, check=False,
                    )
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
        # Fallback: check local VAULT_DATA_DIR/uploads if specified
        env_data = os.environ.get("VAULT_DATA_DIR", "").strip()
        if env_data:
            cand = os.path.realpath(os.path.join(env_data, "uploads", rel_path.lstrip("/")))
            if Path(cand).exists():
                return Path(cand)
        return Path(candidate)

    if source_path:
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
})


def pick_primary_fcp_keyword(tags: list[str] | None, category_name: str = "") -> str:
    """Pick the single highest-weight non-generic keyword tag for clean FCP keyword-collection grouping."""
    clean_tags = [str(t).strip() for t in (tags or []) if str(t).strip()]
    for tag in clean_tags:
        if tag.lower() not in _GENERIC_FCP_KEYWORDS:
            return tag
    if clean_tags:
        return clean_tags[0]
    cat = (category_name or "").strip()
    return cat or "待分类"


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
) -> str:
    """
    Build zero-copy FCPXML 1.11 referencing original files in place:
    - Fixed isolated event: '历史资产'
    - Primary keyword from tags (or category fallback)
    - If an asset has browser I/O range marks, each range becomes a keyword range
      (<keyword start= duration=>) so FCP lists the useful sections directly; otherwise full-length keyword.
    - Includes <import-options> targeting library_path ONLY when exactly 1 FCP library is open
    """
    resources: list[str] = []
    clips: list[str] = []
    for idx, (target, m) in enumerate(items, start=1):
        fid, aid = f"f{idx}", f"a{idx}"
        name = saxutils.escape(str(m.get("filename") or target.name))
        src_uri = saxutils.escape(Path(os.path.abspath(str(target))).as_uri())
        width = int(m.get("width") or 1920) or 1920
        height = int(m.get("height") or 1080) or 1080
        fps = float(m.get("fps") or 30.0)
        duration = float(m.get("duration") or 0.0)
        has_audio = bool(m.get("has_audio", 1))
        media_type = str(m.get("media_type") or "video")
        note_raw = str(m.get("user_notes") or "").strip()
        raw_tags = m.get("tags") if isinstance(m.get("tags"), list) else []
        primary_kw = saxutils.escape(pick_primary_fcp_keyword(raw_tags, str(m.get("category_name") or "")))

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

        clean_note = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", note_raw)
        note_xml = f"\n                <note>{saxutils.escape(clean_note)}</note>" if clean_note else ""
        ranges = [] if is_image else _clean_mark_ranges(m.get("marks"), duration)
        kw_lines: list[str] = []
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

    event_xml = '<event name="历史资产">\n            ' + "\n            ".join(clips) + "\n        </event>"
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
) -> str:
    """Single-asset wrapper around build_fcpxml_for_assets (keeps existing callers working)."""
    return build_fcpxml_for_assets([(target, meta or {})], library_path)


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

    xml_text = build_fcpxml_for_media(target, body, chosen_lib)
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
                        "请在「系统设置 → 隐私与安全性 → 本地网络」中允许「MediaVault 本机助手 / Python」访问本地网络后重试"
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
    stat = fpath.stat()
    if isinstance(existing_asset, dict) and existing_asset:
        source_abs = str(existing_asset.get("source_path") or fpath)
        mount_id = str(existing_asset.get("mount_id") or "")
        rel_path = str(existing_asset.get("relative_path") or "")
        uid = str(existing_asset.get("asset_uid") or make_asset_uid(source_abs))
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
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Private-Network", "true")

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
                    "service": "MediaVault 本地联动助手",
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
    parser.add_argument("--server", default="", help="可选：主服务端 URL，定期上报本机状态")
    args = parser.parse_args()

    if args.check:
        print(json.dumps(check_local_environment(cfg), ensure_ascii=False, indent=2))
        return

    if args.server:
        _start_heartbeat_thread(args.server, cfg)

    httpd = ThreadingHTTPServer((args.host, args.port), ClientHelperHandler)
    print(f"[MediaVault Client Helper] 监听 http://{args.host}:{args.port} ({platform.system()})")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
