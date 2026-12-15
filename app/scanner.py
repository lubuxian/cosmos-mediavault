from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable

try:
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    Image.MAX_IMAGE_PIXELS = None
    HAS_PIL = True
except ImportError:
    Image = ImageDraw = ImageFont = ImageOps = None  # type: ignore[assignment]
    HAS_PIL = False

try:
    import cv2
    import numpy as np
    HAS_CV2 = True
except ImportError:
    cv2 = None  # type: ignore[assignment]
    np = None  # type: ignore[assignment]
    HAS_CV2 = False

def resolve_media_bin(tool: str) -> str:
    """Resolve absolute executable path for ffmpeg/ffprobe across helper bin, Homebrew, and PATH."""
    cands = [
        Path(__file__).resolve().parent.parent / "bin" / tool,
        Path.home() / ".cosmos-mediavault" / "bin" / tool,
        Path("/opt/homebrew/bin") / tool,
        Path("/usr/local/bin") / tool,
    ]
    for p in cands:
        try:
            if p.is_file() and os.access(p, os.X_OK):
                return str(p)
        except OSError:
            pass
    return shutil.which(tool) or tool


def has_media_bin(tool: str) -> bool:
    """Return True if tool resolves to an existing executable binary."""
    resolved = resolve_media_bin(tool)
    if resolved != tool:
        return True
    found = shutil.which(tool)
    return bool(found and os.access(found, os.X_OK))


HAS_PROCESSING_LIBS = bool(HAS_PIL and HAS_CV2 and has_media_bin("ffmpeg") and has_media_bin("ffprobe"))

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
except Exception:
    pass


def _require_pil() -> None:
    if not HAS_PIL:
        raise RuntimeError("当前运行环境缺少 Pillow 图像处理库")


def _require_processing_libs() -> None:
    if not HAS_PROCESSING_LIBS:
        raise RuntimeError("当前运行环境缺少 FFmpeg / OpenCV（已自动交给 Mac 本机助手或等待接力处理）")

from asr import run_video_asr
from config import (
    deep_merge,
    get_cache_dirs,
    get_data_dir,
    get_db_path,
    get_mounts,
    is_running_in_docker,
    load_config,
    map_mac_to_mount,
    resolve_asset_host_path,
    safe_join_under,
    save_config_updates,
)
from db import (
    checkpoint_wal,
    extract_semantic_path,
    get_runtime_config,
    get_setting,
    init_db,
    list_categories,
    record_ai_usage,
    redact_secrets_text,
    set_setting,
    sync_asset_fts,
    utc_now_iso,
)
from models_api import GeminiClient, VisionResult, build_vision_prompt, detect_advanced_protocol, get_ai_client, redact_secrets

ProgressCallback = Callable[[dict[str, Any]], None]


def make_asset_uid(source_key: str) -> str:
    """Stable 20-char SHA1 identifier derived from normalized source path or relative path."""
    norm = source_key.replace("\\", "/").strip()
    return hashlib.sha1(norm.encode("utf-8")).hexdigest()[:20]


def is_ignored_name(name: str, patterns: list[str]) -> bool:
    import fnmatch

    for pat in patterns:
        if fnmatch.fnmatch(name, pat):
            return True
    return name.startswith(".")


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


def clear_tmp_cache(cfg: dict[str, Any], preserve_active_batch: bool = True, conn: Any = None) -> dict[str, Any]:
    """Clean temporary working files under data/cache/tmp/ without touching vault.db."""
    cache_dirs = get_cache_dirs(cfg)
    tmp_dir = cache_dirs["tmp"]
    protected_names: set[str] = set()

    if preserve_active_batch and conn is not None:
        rows = conn.execute(
            "SELECT asset_uids FROM batch_jobs WHERE state NOT IN ('JOB_STATE_SUCCEEDED', 'JOB_STATE_FAILED', 'JOB_STATE_CANCELLED')"
        ).fetchall()
        for r in rows:
            try:
                for uid in json.loads(r["asset_uids"] or "[]"):
                    protected_names.add(f"batch_{uid}_sheet.jpg")
                    protected_names.add(f"batch_{uid}_ai.jpg")
            except Exception:
                pass

    removed_files = 0
    freed_bytes = 0
    if tmp_dir.exists():
        for entry in list(tmp_dir.iterdir()):
            try:
                if entry.is_dir():
                    sz, cnt = _dir_size_and_count(entry)
                    shutil.rmtree(entry, ignore_errors=True)
                    freed_bytes += sz
                    removed_files += cnt
                elif entry.is_file():
                    if entry.name in protected_names:
                        continue
                    freed_bytes += entry.stat().st_size
                    entry.unlink(missing_ok=True)
                    removed_files += 1
            except OSError:
                pass
    return {"removed_files": removed_files, "freed_bytes": freed_bytes}


def delete_asset_proxy(conn: Any, cfg: dict[str, Any], asset_id: int) -> int:
    """Delete proxy file for a rejected/cleaned asset and clear proxy_path in SQLite."""
    row = conn.execute("SELECT proxy_path FROM media_assets WHERE id = ?", (asset_id,)).fetchone()
    if not row or not row["proxy_path"]:
        return 0
    data_dir = get_data_dir(cfg)
    proxy_file = data_dir / row["proxy_path"]
    freed = 0
    if proxy_file.exists() and proxy_file.is_file():
        try:
            freed = proxy_file.stat().st_size
            proxy_file.unlink(missing_ok=True)
        except OSError:
            freed = 0
    conn.execute("UPDATE media_assets SET proxy_path = '', updated_at = ? WHERE id = ?", (utc_now_iso(), asset_id))
    conn.commit()
    return freed


def enforce_proxy_lru_limit(conn: Any, cfg: dict[str, Any]) -> dict[str, Any]:
    """Evict least-recently-used 720p proxies when data/cache/proxies exceeds proxy_max_gb."""
    max_gb = float(cfg.get("storage", {}).get("proxy_max_gb", 50.0) or 50.0)
    if max_gb <= 0:
        return {"evicted": 0, "freed_bytes": 0}
    max_bytes = int(max_gb * (1024**3))
    data_dir = get_data_dir(cfg)
    proxies_dir = get_cache_dirs(cfg)["proxies"]

    total_bytes, _ = _dir_size_and_count(proxies_dir)
    if total_bytes <= max_bytes:
        return {"evicted": 0, "freed_bytes": 0}

    rows = conn.execute(
        "SELECT id, proxy_path, last_accessed_at, updated_at FROM media_assets WHERE proxy_path != ''"
    ).fetchall()
    row_by_proxy = {r["proxy_path"]: dict(r) for r in rows}

    candidates: list[tuple[str, float, Path, int | None]] = []
    for p in proxies_dir.glob("*.mp4"):
        try:
            st = p.stat()
            rel = f"cache/proxies/{p.name}"
            meta = row_by_proxy.get(rel)
            ts_str = (meta or {}).get("last_accessed_at") or (meta or {}).get("updated_at") or ""
            candidates.append((ts_str, st.st_atime or st.st_mtime, p, (meta or {}).get("id")))
        except OSError:
            pass

    # Oldest accessed first
    candidates.sort(key=lambda item: (item[0], item[1]))
    evicted = 0
    freed = 0
    for _, _, fpath, aid in candidates:
        if total_bytes <= max_bytes:
            break
        try:
            sz = fpath.stat().st_size
            fpath.unlink(missing_ok=True)
            total_bytes -= sz
            freed += sz
            evicted += 1
            if aid is not None:
                conn.execute("UPDATE media_assets SET proxy_path = '', updated_at = ? WHERE id = ?", (utc_now_iso(), aid))
        except OSError:
            pass

    if evicted:
        conn.commit()
    return {"evicted": evicted, "freed_bytes": freed}


def get_cache_stats(conn: Any, cfg: dict[str, Any]) -> dict[str, Any]:
    """Return disk footprint breakdown for consolidated data/cache/ and vault.db."""
    dirs = get_cache_dirs(cfg)
    db_path = get_db_path(cfg)
    thumb_b, thumb_c = _dir_size_and_count(dirs["thumbnails"])
    proxy_b, proxy_c = _dir_size_and_count(dirs["proxies"])
    whisper_b, whisper_c = _dir_size_and_count(dirs["whisper"])
    tmp_b, tmp_c = _dir_size_and_count(dirs["tmp"])
    pkg_proj_b, pkg_proj_c = _dir_size_and_count(get_data_dir(cfg) / "cache" / "packaging_projects")
    db_b = db_path.stat().st_size if db_path.exists() else 0
    ai_cache = {"total_bytes": 0, "total_count": 0}
    try:
        from audio_vault import get_ai_ephemeral_cache_stats

        ai_cache = get_ai_ephemeral_cache_stats()
    except Exception:
        pass
    return {
        "thumbnails": {"bytes": thumb_b, "count": thumb_c},
        "proxies": {"bytes": proxy_b, "count": proxy_c},
        "whisper": {"bytes": whisper_b, "count": whisper_c},
        "tmp": {"bytes": tmp_b + int(ai_cache.get("total_bytes") or 0), "count": tmp_c + int(ai_cache.get("total_count") or 0)},
        "packaging_projects": {"bytes": pkg_proj_b, "count": pkg_proj_c},
        "ai_audio_cache": ai_cache,
        "vault_db": {"bytes": db_b},
        "total_cache_bytes": thumb_b + proxy_b + whisper_b + tmp_b + pkg_proj_b + int(ai_cache.get("total_bytes") or 0),
        "proxy_max_gb": float(cfg.get("storage", {}).get("proxy_max_gb", 50.0)),
    }


def clear_whisper_cache(cfg: dict[str, Any]) -> dict[str, Any]:
    """Delete cached local Whisper weights under data/cache/whisper/ without touching vault.db."""
    whisper_dir = get_cache_dirs(cfg)["whisper"]
    freed = 0
    removed = 0
    if whisper_dir.exists():
        for entry in list(whisper_dir.iterdir()):
            try:
                if entry.is_dir():
                    sz, cnt = _dir_size_and_count(entry)
                    shutil.rmtree(entry, ignore_errors=True)
                    freed += sz
                    removed += cnt
                elif entry.is_file():
                    freed += entry.stat().st_size
                    entry.unlink(missing_ok=True)
                    removed += 1
            except OSError:
                pass
    return {"removed": removed, "freed_bytes": freed}


def clear_all_proxies(conn: Any, cfg: dict[str, Any]) -> dict[str, Any]:
    """Delete all 720p proxy MP4s and reset proxy_path without touching vault.db metadata."""
    proxies_dir = get_cache_dirs(cfg)["proxies"]
    freed = 0
    removed = 0
    if proxies_dir.exists():
        for fp in list(proxies_dir.glob("*")):
            if fp.is_file():
                try:
                    freed += fp.stat().st_size
                    fp.unlink(missing_ok=True)
                    removed += 1
                except OSError:
                    pass
    conn.execute("UPDATE media_assets SET proxy_path = '', updated_at = ? WHERE proxy_path != ''", (utc_now_iso(),))
    conn.commit()
    checkpoint_wal(conn)
    return {"removed": removed, "freed_bytes": freed}


def compute_sample_timestamps(duration: float) -> list[float]:
    """
    Adaptive segmented frame sampling capped at 6 frames:
    - < 30s: trim 10% head & 10% tail, sample 4 frames uniformly
    - 30s ~ 300s: trim 5% head & 5% tail, sample 4 frames uniformly
    - > 300s: 3 windows (first 2m, middle 2m, last 2m), 2 frames per window = 6 frames total
    """
    if duration <= 0.5:
        return [0.0]

    if duration < 30.0:
        start = duration * 0.10
        end = duration * 0.90
        if end <= start:
            return [round(duration * 0.5, 3)]
        step = (end - start) / 3.0
        return [round(start + i * step, 3) for i in range(4)]

    if duration <= 300.0:
        start = duration * 0.05
        end = duration * 0.95
        step = (end - start) / 3.0
        return [round(start + i * step, 3) for i in range(4)]

    w1 = [35.0, 85.0]
    mid = duration * 0.5
    w2 = [round(mid - 25.0, 3), round(mid + 25.0, 3)]
    w3 = [round(max(mid + 60.0, duration - 85.0), 3), round(max(mid + 65.0, duration - 35.0), 3)]
    pts = sorted({max(0.5, min(duration - 0.5, t)) for t in (w1 + w2 + w3)})
    return pts[:6]


def run_ffprobe(video_path: Path) -> dict[str, Any]:
    cmd = [
        resolve_media_bin("ffprobe"),
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(video_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0 or not proc.stdout.strip():
        return {"duration": 0.0, "width": 0, "height": 0, "fps": 0.0, "codec": "", "has_audio": 0, "captured_at": ""}
    info = json.loads(proc.stdout)
    fmt = info.get("format") or {}
    streams = info.get("streams") or []

    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None) or {}
    has_audio = 1 if any(s.get("codec_type") == "audio" for s in streams) else 0

    duration = float(v_stream.get("duration") or fmt.get("duration") or 0.0)
    width = int(v_stream.get("width") or 0)
    height = int(v_stream.get("height") or 0)

    tags = v_stream.get("tags") or {}
    rotate = 0
    if "rotate" in tags:
        try:
            rotate = int(tags["rotate"])
        except ValueError:
            rotate = 0
    for sd in v_stream.get("side_data_list") or []:
        if "rotation" in sd:
            try:
                rotate = int(sd["rotation"])
            except (TypeError, ValueError):
                pass
    if abs(rotate) in (90, 270) and width > 0 and height > 0:
        width, height = height, width

    fps = 0.0
    rate_str = str(v_stream.get("avg_frame_rate") or v_stream.get("r_frame_rate") or "0/1")
    if "/" in rate_str:
        num, den = rate_str.split("/", 1)
        try:
            n_val, d_val = float(num), float(den)
            if d_val > 0:
                fps = round(n_val / d_val, 3)
        except ValueError:
            fps = 0.0

    fmt_tags = fmt.get("tags") or {}
    captured_at = str(fmt_tags.get("creation_time") or tags.get("creation_time") or "")
    from client_helper import extract_timecode_from_ffprobe_info

    start_tc, start_tc_rate = extract_timecode_from_ffprobe_info(info)
    return {
        "duration": round(duration, 3),
        "width": width,
        "height": height,
        "fps": fps,
        "codec": str(v_stream.get("codec_name") or ""),
        "has_audio": has_audio,
        "captured_at": captured_at,
        "start_tc": start_tc,
        "start_tc_rate": start_tc_rate,
    }


def extract_frame_at(video_path: Path, timestamp: float, out_path: Path, is_hdr: bool | None = None) -> bool:
    if is_hdr is None:
        is_hdr = _is_hdr_bt2020(video_path)
    ts_str = f"{max(0.0, timestamp):.3f}"
    cmds: list[list[str]] = []
    if is_hdr:
        cmds.append(
            [
                resolve_media_bin("ffmpeg"), "-hide_banner", "-loglevel", "error",
                "-ss", ts_str, "-i", str(video_path),
                "-vf", "zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuvj420p",
                "-frames:v", "1", "-q:v", "2", "-y", str(out_path),
            ]
        )
    cmds.append(
        [
            resolve_media_bin("ffmpeg"), "-hide_banner", "-loglevel", "error",
            "-ss", ts_str, "-i", str(video_path),
            "-frames:v", "1", "-q:v", "2", "-y", str(out_path),
        ]
    )
    for cmd in cmds:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode == 0 and out_path.exists() and out_path.stat().st_size > 0:
            return True
    return False


def _load_badge_font(size: int = 24) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in (
        "/System/Library/Fonts/Helvetica.ttc",
        "/System/Library/Fonts/SFNS.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ):
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def build_contact_sheet(frame_paths: list[Path], out_path: Path, tile_width: int = 384, gap: int = 4) -> Path:
    """Stitch 4 frames (2x2) or 6 frames (3x2) into a temporary JPEG contact sheet for VLM review."""
    valid_imgs: list[Image.Image] = []
    for fp in frame_paths:
        if fp.exists():
            with Image.open(fp) as im:
                valid_imgs.append(ImageOps.exif_transpose(im).convert("RGB"))
    if not valid_imgs:
        raise ValueError("没有可用于合成接触表的有效帧")

    count = len(valid_imgs)
    cols = 2 if count <= 4 else 3
    rows = math.ceil(count / cols)

    scaled_heights = sorted(max(120, int(round(im.height * (tile_width / im.width)))) for im in valid_imgs)
    tile_height = scaled_heights[len(scaled_heights) // 2]

    canvas_w = cols * tile_width + (cols + 1) * gap
    canvas_h = rows * tile_height + (rows + 1) * gap
    canvas = Image.new("RGB", (canvas_w, canvas_h), (0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    font = _load_badge_font(24)

    for idx, im in enumerate(valid_imgs):
        r = idx // cols
        c = idx % cols
        x0 = gap + c * (tile_width + gap)
        y0 = gap + r * (tile_height + gap)

        contained = ImageOps.contain(im, (tile_width, tile_height), Image.Resampling.LANCZOS)
        ox = x0 + (tile_width - contained.width) // 2
        oy = y0 + (tile_height - contained.height) // 2
        canvas.paste(contained, (ox, oy))

        label = str(idx + 1)
        bx0, by0 = x0 + 8, y0 + 8
        draw.rounded_rectangle([bx0, by0, bx0 + 34, by0 + 32], radius=6, fill=(15, 15, 15))
        draw.text((bx0 + 10, by0 + 4), label, fill=(255, 255, 255), font=font)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="JPEG", quality=85, optimize=True)
    return out_path


def save_display_thumb(src_frame: Path, out_path: Path, max_width: int = 640) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src_frame) as im:
        rgb = ImageOps.exif_transpose(im).convert("RGB")
        aspect = rgb.width / max(1, rgb.height)
        if aspect >= 4.0:
            # Ultra-wide handscroll: preserve legible height so characters stay crisp
            target_h = min(420, rgb.height)
            target_w = max(1, int(round(rgb.width * (target_h / rgb.height))))
            if target_w > 4800:
                target_w = 4800
                target_h = max(120, int(round(rgb.height * (4800.0 / rgb.width))))
            rgb = rgb.resize((target_w, target_h), Image.Resampling.LANCZOS)
        elif rgb.width > max_width:
            new_h = max(1, int(round(rgb.height * (max_width / rgb.width))))
            rgb = rgb.resize((max_width, new_h), Image.Resampling.LANCZOS)
        rgb.save(out_path, format="JPEG", quality=86, optimize=True)


def build_scroll_ai_sheet(src_img: Path, out_path: Path, max_width: int = 1024) -> Path:
    """
    Prepare an AI-readable image:
    - Standard images (< 4:1 aspect): resized to max_width.
    - Ultra-wide calligraphy scrolls (>= 4:1 aspect): sliced right-to-left into 3-4 segments
      and stacked vertically so Gemini can clearly read characters in a single VLM call.
    """
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src_img) as im:
        rgb = ImageOps.exif_transpose(im).convert("RGB")
        w, h = rgb.size
        aspect = w / max(1, h)
        if aspect < 4.0:
            if w > max_width:
                new_h = max(1, int(round(h * (max_width / w))))
                rgb = rgb.resize((max_width, new_h), Image.Resampling.LANCZOS)
            rgb.save(out_path, format="JPEG", quality=85, optimize=True)
            return out_path

        slices = 4 if aspect >= 8.0 else 3
        seg_w = w / slices
        overlap = seg_w * 0.06
        strips: list[Image.Image] = []
        for idx in range(slices):
            # Right-to-left reading order for Chinese handscrolls
            right_edge = w - idx * seg_w
            left_edge = max(0, int(round(right_edge - seg_w - overlap)))
            right_px = min(w, int(round(right_edge + (overlap if idx > 0 else 0))))
            if right_px <= left_edge:
                continue
            crop = rgb.crop((left_edge, 0, right_px, h))
            cw, ch = crop.size
            scale = min(max_width / max(1, cw), 520.0 / max(1, ch))
            nw = max(1, int(round(cw * scale)))
            nh = max(1, int(round(ch * scale)))
            if nw != cw or nh != ch:
                crop = crop.resize((nw, nh), Image.Resampling.LANCZOS)
            strips.append(crop)

        if not strips:
            rgb.save(out_path, format="JPEG", quality=85, optimize=True)
            return out_path

        gap = 6
        canvas_w = max(s.width for s in strips)
        canvas_h = sum(s.height for s in strips) + gap * max(0, len(strips) - 1)
        canvas = Image.new("RGB", (canvas_w, canvas_h), (16, 16, 16))
        draw = ImageDraw.Draw(canvas)
        font = _load_badge_font(22)
        y = 0
        for idx, strip in enumerate(strips):
            ox = (canvas_w - strip.width) // 2
            canvas.paste(strip, (ox, y))
            draw.rounded_rectangle([ox + 8, y + 8, ox + 40, y + 36], radius=6, fill=(15, 15, 15))
            draw.text((ox + 17, y + 10), str(idx + 1), fill=(255, 255, 255), font=font)
            y += strip.height + gap
        canvas.save(out_path, format="JPEG", quality=85, optimize=True)
        return out_path


def evaluate_video_quality(
    video_path: Path,
    frame_paths: list[Path],
    duration: float,
    qcfg: dict[str, Any],
    tmp_parent: Path,
) -> dict[str, Any]:
    sharpness_vals: list[float] = []
    bright_vals: list[float] = []
    bright_stds: list[float] = []

    for fp in frame_paths:
        img = cv2.imread(str(fp), cv2.IMREAD_GRAYSCALE)
        if img is None:
            continue
        h, w = img.shape[:2]
        if w > 640:
            img = cv2.resize(img, (640, max(1, int(h * 640 / w))), interpolation=cv2.INTER_AREA)
        sharpness_vals.append(float(cv2.Laplacian(img, cv2.CV_64F).var()))
        bright_vals.append(float(np.mean(img)))
        bright_stds.append(float(np.std(img)))

    sharpness = round(float(np.median(sharpness_vals)), 2) if sharpness_vals else 0.0
    brightness = round(float(np.mean(bright_vals)), 2) if bright_vals else 0.0
    contrast_std = round(float(np.mean(bright_stds)), 2) if bright_stds else 0.0

    motion_score: float | None = None
    skip_over = float(qcfg.get("skip_shake_over_seconds", 180))
    if duration > 1.5 and duration <= skip_over:
        motion_score = _estimate_midpoint_shake(video_path, duration, tmp_parent)

    issues: list[str] = []
    rejected = False
    pending = False

    blur_reject = float(qcfg.get("blur_reject_threshold", 25.0))
    blur_review = float(qcfg.get("blur_review_threshold", 75.0))
    dark_reject = float(qcfg.get("dark_reject_threshold", 14.0))
    dark_review = float(qcfg.get("dark_review_threshold", 28.0))
    bright_review = float(qcfg.get("bright_review_threshold", 240.0))
    shake_reject = float(qcfg.get("shake_reject_threshold", 18.0))
    shake_review = float(qcfg.get("shake_review_threshold", 9.5))

    if brightness < dark_reject and contrast_std < 12.0:
        rejected = True
        issues.append(f"疑似黑屏或镜头盖遮挡 (亮度 {brightness:.1f})")
    elif brightness < dark_review:
        pending = True
        issues.append(f"画面整体偏暗 (亮度 {brightness:.1f})")
    elif brightness > bright_review and contrast_std < 18.0:
        pending = True
        issues.append(f"画面疑似过曝 (亮度 {brightness:.1f})")

    if sharpness < blur_reject:
        rejected = True
        issues.append(f"严重失焦或模糊 (锐度 {sharpness:.1f})")
    elif sharpness < blur_review:
        pending = True
        issues.append(f"清晰度处于临界值 (锐度 {sharpness:.1f})")

    if motion_score is not None:
        if motion_score > shake_reject:
            rejected = True
            issues.append(f"画面剧烈晃动 (抖动 {motion_score:.1f})")
        elif motion_score > shake_review:
            pending = True
            issues.append(f"疑似手持抖动 (抖动 {motion_score:.1f})")

    status = "rejected" if rejected else ("pending_review" if pending else "approved")
    return {
        "sharpness_score": sharpness,
        "brightness_score": brightness,
        "motion_score": motion_score,
        "quality_issues": issues,
        "status": status,
    }


def _estimate_midpoint_shake(video_path: Path, duration: float, tmp_parent: Path) -> float | None:
    mid_start = max(0.0, duration * 0.5 - 0.6)
    tmp_parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="mv_shake_", dir=str(tmp_parent)) as tmpdir:
        pattern = str(Path(tmpdir) / "f_%03d.jpg")
        cmd = [
            resolve_media_bin("ffmpeg"),
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            f"{mid_start:.3f}",
            "-t",
            "1.2",
            "-i",
            str(video_path),
            "-vf",
            "scale=320:-2,fps=10",
            "-q:v",
            "4",
            pattern,
        ]
        subprocess.run(cmd, capture_output=True, text=True, check=False)
        frames = sorted(Path(tmpdir).glob("f_*.jpg"))
        if len(frames) < 4:
            return None

        prev = cv2.imread(str(frames[0]), cv2.IMREAD_GRAYSCALE)
        if prev is None:
            return None

        displacements: list[tuple[float, float]] = []
        for fpath in frames[1:]:
            curr = cv2.imread(str(fpath), cv2.IMREAD_GRAYSCALE)
            if curr is None or curr.shape != prev.shape:
                continue
            pts = cv2.goodFeaturesToTrack(prev, maxCorners=60, qualityLevel=0.05, minDistance=12)
            if pts is not None and len(pts) >= 5:
                next_pts, st, _ = cv2.calcOpticalFlowPyrLK(prev, curr, pts, None)
                if next_pts is not None and st is not None:
                    good_new = next_pts[st == 1]
                    good_old = pts[st == 1]
                    if len(good_new) >= 4:
                        deltas = good_new - good_old
                        displacements.append((float(np.median(deltas[:, 0])), float(np.median(deltas[:, 1]))))
            prev = curr

        if len(displacements) < 3:
            return 0.0

        arr = np.array(displacements, dtype=np.float32)
        accel = np.diff(arr, axis=0)
        mags = np.linalg.norm(accel, axis=1)
        return round(float(np.mean(mags) + np.std(mags)), 2)


def _is_hdr_bt2020(src_path: Path) -> bool:
    """Detect HLG / PQ / BT.2020 wide-gamut HDR video via ffprobe color metadata."""
    cmd = [
        resolve_media_bin("ffprobe"),
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=color_transfer,color_primaries,color_space",
        "-of",
        "json",
        str(src_path),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=8)
        if proc.returncode != 0:
            return False
        streams = json.loads(proc.stdout or "{}").get("streams") or []
        if not streams:
            return False
        st = streams[0]
        ct = str(st.get("color_transfer") or "").lower()
        cp = str(st.get("color_primaries") or "").lower()
        cs = str(st.get("color_space") or "").lower()
        return (
            ct in ("arib-std-b67", "smpte2084")
            or cp == "bt2020"
            or cs in ("bt2020nc", "bt2020c")
        )
    except Exception:
        return False


def generate_proxy_video(src_path: Path, out_path: Path, proxy_cfg: dict[str, Any], has_audio: int) -> bool:
    """Transcode lightweight 720p 30fps H.264 Rec.709 MP4 proxy (with BT.2020 HDR tone-mapping)."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_out = out_path.with_suffix(".tmp.mp4")
    max_h = int(proxy_cfg.get("max_height", 720))
    fps = int(proxy_cfg.get("fps", 30))
    crf = int(proxy_cfg.get("crf", 26))
    preset = str(proxy_cfg.get("preset", "fast"))

    scale_filter = f"scale='if(gt(iw,ih),-2,min({max_h},iw))':'if(gt(iw,ih),min({max_h},ih),-2)'"
    is_hdr = _is_hdr_bt2020(src_path)
    audio_args = ["-c:a", "aac", "-b:a", "128k"] if has_audio else ["-an"]
    color_tags = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]

    vf_chains: list[str] = []
    if is_hdr:
        vf_chains.append(
            f"{scale_filter},zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p"
        )
    vf_chains.append(scale_filter)

    encoders: list[list[str]] = []
    if sys.platform == "darwin":
        encoders.append(["-c:v", "h264_videotoolbox", "-q:v", "65", "-allow_sw", "1", "-pix_fmt", "yuv420p"])
    encoders.append(["-c:v", "libx264", "-crf", str(crf), "-preset", preset, "-pix_fmt", "yuv420p"])

    for vf in vf_chains:
        for vcodec_args in encoders:
            if tmp_out.exists():
                tmp_out.unlink(missing_ok=True)
            cmd = [
                resolve_media_bin("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y",
                "-i", str(src_path),
                "-vf", vf, "-r", str(fps),
                *vcodec_args, *color_tags, *audio_args,
                "-movflags", "+faststart", str(tmp_out),
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
            if proc.returncode == 0 and tmp_out.exists() and tmp_out.stat().st_size > 0:
                tmp_out.replace(out_path)
                return True

    if tmp_out.exists():
        tmp_out.unlink(missing_ok=True)
    return False


def rebuild_album_grids(conn: Any, category: dict[str, Any], data_dir: Path) -> int:
    """Group grid9 assets by subfolder and stitch every 9 videos into a 3x3 collage under data/cache/grids/."""
    cat_id = category["id"]
    conn.execute("DELETE FROM album_grids WHERE category_id = ?", (cat_id,))

    rows = conn.execute(
        """
        SELECT id, subfolder, filename, thumb_paths
        FROM media_assets
        WHERE category_id = ? AND is_missing = 0 AND status != 'rejected'
        ORDER BY subfolder ASC, filename ASC
        """,
        (cat_id,),
    ).fetchall()

    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        sf = row["subfolder"] or "未分卷"
        grouped.setdefault(sf, []).append(dict(row))

    created = 0
    tile_w, tile_h, gap = 400, 225, 4
    now = utc_now_iso()

    for subfolder, items in grouped.items():
        for g_idx in range(0, len(items), 9):
            chunk = items[g_idx : g_idx + 9]
            grid_num = g_idx // 9
            canvas_w = 3 * tile_w + 4 * gap
            canvas_h = 3 * tile_h + 4 * gap
            canvas = Image.new("RGB", (canvas_w, canvas_h), (14, 15, 15))

            asset_ids: list[int] = []
            for cell_idx, asset in enumerate(chunk):
                asset_ids.append(int(asset["id"]))
                try:
                    tpaths = json.loads(asset["thumb_paths"] or "[]")
                except json.JSONDecodeError:
                    tpaths = []
                if not tpaths:
                    continue
                fp = data_dir / tpaths[0]
                if not fp.exists():
                    continue
                r = cell_idx // 3
                c = cell_idx % 3
                x0 = gap + c * (tile_w + gap)
                y0 = gap + r * (tile_h + gap)
                with Image.open(fp) as im:
                    fit = ImageOps.fit(
                        ImageOps.exif_transpose(im).convert("RGB"),
                        (tile_w, tile_h),
                        Image.Resampling.LANCZOS,
                    )
                    canvas.paste(fit, (x0, y0))

            slug_hash = hashlib.sha1(f"{cat_id}:{subfolder}:{grid_num}".encode("utf-8")).hexdigest()[:16]
            rel_grid = f"cache/grids/{slug_hash}_g{grid_num}.jpg"
            out_file = data_dir / rel_grid
            out_file.parent.mkdir(parents=True, exist_ok=True)
            canvas.save(out_file, format="JPEG", quality=86, optimize=True)

            conn.execute(
                """
                INSERT INTO album_grids (category_id, subfolder, grid_index, grid_image_path, asset_ids, item_count, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (cat_id, subfolder, grid_num, rel_grid, json.dumps(asset_ids), len(asset_ids), now),
            )
            created += 1

    conn.commit()
    return created


def _resolve_ext_type(ext: str, cfg: dict[str, Any]) -> str | None:
    ext_l = ext.lower()
    v_exts = {e.lower() for e in cfg["scanner"]["video_extensions"]}
    i_exts = {e.lower() for e in cfg["scanner"]["image_extensions"]}
    if ext_l in v_exts:
        return "video"
    if ext_l in i_exts:
        return "image"
    return None


def compute_dir_levels(
    rel_path: str,
    source_abs: str,
    subfolder: str,
    cat_name: str,
    cfg: dict[str, Any] | None = None,
) -> tuple[str, str]:
    """Derive semantic 2-level directory hierarchy (topic folder -> sub-tags)."""
    dl1, dl2, _ = extract_semantic_path(rel_path, source_abs, subfolder, cat_name, cfg=cfg)
    return dl1, dl2


def _emit_progress(cb: ProgressCallback | None, payload: dict[str, Any]) -> None:
    if cb:
        try:
            cb(payload)
        except Exception as exc:
            if type(exc).__name__ == "JobCancelledError":
                raise
            pass


def import_selected_paths(
    conn: Any,
    cfg: dict[str, Any],
    paths: list[str],
    category_id: int,
    subfolder_override: str = "",
    run_proxy: bool | None = None,
    run_ai: bool | None = None,
    force: bool = False,
    upload_mode: bool = False,
    progress_cb: ProgressCallback | None = None,
) -> dict[str, Any]:
    """
    Curated manual import of arbitrary scattered files and/or folders into a chosen Category Profile.
    Never modifies, moves, or copies original files (unless upload_mode=True where browser already uploaded to data/uploads).
    """
    _require_processing_libs()
    runtime_cfg = get_runtime_config(conn, cfg)
    data_dir = get_data_dir(runtime_cfg)
    cache_dirs = get_cache_dirs(runtime_cfg)
    ignore_patterns = runtime_cfg["scanner"].get("ignore_patterns", [])

    cat_row = conn.execute("SELECT * FROM categories WHERE id = ?", (category_id,)).fetchone()
    if not cat_row:
        raise ValueError(f"未找到分类 id={category_id}")
    cat = dict(cat_row)

    do_proxy = bool(cat["enable_proxy"]) if run_proxy is None else bool(run_proxy)
    do_ai = bool(cat["enable_ai"]) if run_ai is None else bool(run_ai)

    # Clear leftover tmp files before starting
    clear_tmp_cache(runtime_cfg, preserve_active_batch=True, conn=conn)

    # Expand selected files & folders
    discovered: list[tuple[Path, str]] = []
    seen_real: set[str] = set()
    for raw_p in paths:
        p = Path(raw_p).expanduser()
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
                sf = subfolder_override.strip() or p.parent.name
                discovered.append((p.resolve(), sf))
        elif p.is_dir():
            base_dir = p.resolve()
            for cur_root, dirnames, filenames in os.walk(base_dir):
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
                        sf = subfolder_override.strip() or Path(cur_root).name
                        discovered.append((fp.resolve(), sf))

    total = len(discovered)
    stats = {"total": total, "processed": 0, "skipped": 0, "proxies_created": 0, "ai_tagged": 0, "ai_queued_batch": 0, "errors": 0}
    _emit_progress(progress_cb, {"type": "start", "total": total, "message": f"共发现 {total} 个待处理素材"})

    batch_queue: list[tuple[str, str, Path, str]] = []

    try:
        for idx, (fpath, subfolder) in enumerate(discovered, start=1):
            mtype = _resolve_ext_type(fpath.suffix, runtime_cfg) or "video"
            stat = fpath.stat()
            file_size = int(stat.st_size)
            mtime = float(stat.st_mtime)
            source_abs = str(fpath)

            _ = upload_mode
            mount_id, rel_path = map_mac_to_mount(runtime_cfg, source_abs)
            uid = make_asset_uid(source_abs)

            existing = conn.execute("SELECT * FROM media_assets WHERE asset_uid = ?", (uid,)).fetchone()
            unchanged = (
                existing is not None
                and not force
                and int(existing["file_size"]) == file_size
                and abs(float(existing["mtime"]) - mtime) < 0.01
                and int(existing["category_id"]) == int(cat["id"])
            )
            thumbs_ok = False
            if existing:
                try:
                    tlist = json.loads(existing["thumb_paths"] or "[]")
                    thumbs_ok = bool(tlist) and all((data_dir / tp).exists() for tp in tlist)
                except Exception:
                    thumbs_ok = False

            is_newly_created = existing is None
            if unchanged and thumbs_ok and not int(existing["needs_processing"] or 0):
                if int(existing["is_missing"]) == 1:
                    conn.execute("UPDATE media_assets SET is_missing = 0, updated_at = ? WHERE id = ?", (utc_now_iso(), existing["id"]))
                    conn.commit()
                stats["skipped"] += 1
                asset_row = dict(existing)
                _emit_progress(
                    progress_cb,
                    {"type": "item", "index": idx, "total": total, "file": fpath.name, "stage": "skipped", "stage_label": "已入库跳过"},
                )
            else:
                try:
                    asset_row = _process_single_asset(
                        conn=conn,
                        cfg=runtime_cfg,
                        data_dir=data_dir,
                        cache_dirs=cache_dirs,
                        fpath=fpath,
                        source_abs=source_abs,
                        mount_id=mount_id,
                        rel_path=rel_path,
                        uid=uid,
                        cat=cat,
                        subfolder=subfolder,
                        media_type=mtype,
                        file_size=file_size,
                        mtime=mtime,
                        progress_cb=lambda st, lbl: _emit_progress(
                            progress_cb,
                            {"type": "progress", "index": idx, "total": total, "file": fpath.name, "stage": st, "stage_label": lbl},
                        ),
                    )
                    stats["processed"] += 1
                except Exception as exc:
                    if type(exc).__name__ == "JobCancelledError":
                        raise
                    stats["errors"] += 1
                    _emit_progress(
                        progress_cb,
                        {"type": "item", "index": idx, "total": total, "file": fpath.name, "stage": "error", "stage_label": f"处理失败: {exc}"},
                    )
                    continue

            # Local bounded ASR (head<=30s + tail<=30s, silence skip, verdict triage & calligraphy keywords)
            asr_note_log = ""
            if mtype == "video" and runtime_cfg.get("asr", {}).get("enabled", True) and (force or not asset_row.get("voice_verdict")):
                _emit_progress(
                    progress_cb,
                    {"type": "progress", "index": idx, "total": total, "file": fpath.name, "stage": "asr", "stage_label": "正在提取首尾语音并分析口播场记"},
                )
                asr_res = run_video_asr(fpath, float(asset_row.get("duration") or 0), int(asset_row.get("has_audio") or 0), runtime_cfg)
                verdict = asr_res["voice_verdict"]
                reason = str(asr_res.get("reason") or "")
                engine_used = str(asr_res.get("engine") or "none")
                if reason == "engine_missing":
                    asr_note_log = "语音未装引擎跳过"
                elif reason in ("silence", "no_audio"):
                    asr_note_log = "语音静音跳过"
                elif reason.startswith("error:"):
                    asr_note_log = f"语音异常({reason[6:36]})"
                elif asr_res.get("voice_note") or asr_res.get("voice_tail"):
                    asr_note_log = f"口播({engine_used})"

                v_kws = list(asr_res.get("voice_keywords") or [])
                try:
                    cur_tags = json.loads(asset_row.get("tags") or "[]")
                except json.JSONDecodeError:
                    cur_tags = []
                merged_tags = list(dict.fromkeys([*v_kws, *cur_tags]))

                try:
                    issues = json.loads(asset_row.get("quality_issues") or "[]")
                except json.JSONDecodeError:
                    issues = []

                new_status = asset_row["status"]
                new_ai_status = asset_row.get("ai_status") or "pending"
                if verdict == "negative":
                    new_status = "rejected"
                    new_ai_status = "skipped"
                    msg = f"口播结语判废（{asr_res.get('matched_word') or '重拍'}）"
                    if msg not in issues:
                        issues.append(msg)
                    delete_asset_proxy(conn, runtime_cfg, int(asset_row["id"]))
                elif verdict == "positive":
                    new_status = "approved"
                    issues = [iss for iss in issues if "AI" in iss]
                    if new_ai_status == "skipped" and cat["enable_ai"]:
                        new_ai_status = "pending"

                conn.execute(
                    """
                    UPDATE media_assets SET
                        voice_note = ?, voice_tail = ?, voice_verdict = ?, voice_keywords = ?,
                        tags = ?, status = ?, quality_issues = ?, ai_status = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        asr_res.get("voice_note") or "",
                        asr_res.get("voice_tail") or "",
                        verdict,
                        json.dumps(v_kws, ensure_ascii=False),
                        json.dumps(merged_tags, ensure_ascii=False),
                        new_status,
                        json.dumps(issues, ensure_ascii=False),
                        new_ai_status,
                        utc_now_iso(),
                        asset_row["id"],
                    ),
                )
                sync_asset_fts(conn, int(asset_row["id"]))
                conn.commit()
                asset_row["voice_note"] = asr_res.get("voice_note") or ""
                asset_row["voice_tail"] = asr_res.get("voice_tail") or ""
                asset_row["voice_verdict"] = verdict
                asset_row["voice_keywords"] = json.dumps(v_kws, ensure_ascii=False)
                asset_row["tags"] = json.dumps(merged_tags, ensure_ascii=False)
                asset_row["status"] = new_status
                asset_row["ai_status"] = new_ai_status

            # 720p Proxy transcode (skipped automatically when verdict rejected)
            if do_proxy and mtype == "video" and asset_row["status"] != "rejected":
                proxy_rel = f"cache/proxies/{uid}_720p.mp4"
                proxy_abs = data_dir / proxy_rel
                if force or not asset_row.get("proxy_path") or not proxy_abs.exists():
                    _emit_progress(
                        progress_cb,
                        {"type": "progress", "index": idx, "total": total, "file": fpath.name, "stage": "proxy", "stage_label": "正在转码 720p 预览代理"},
                    )
                    ok = generate_proxy_video(fpath, proxy_abs, runtime_cfg["scanner"]["proxy"], int(asset_row.get("has_audio", 0)))
                    if ok:
                        now_ts = utc_now_iso()
                        conn.execute(
                            "UPDATE media_assets SET proxy_path = ?, last_accessed_at = ?, updated_at = ? WHERE id = ?",
                            (proxy_rel, now_ts, now_ts, asset_row["id"]),
                        )
                        conn.commit()
                        asset_row["proxy_path"] = proxy_rel
                        stats["proxies_created"] += 1

            # Check optional skip_vision_when_voice_clear
            try:
                vk_list = json.loads(asset_row.get("voice_keywords") or "[]")
            except json.JSONDecodeError:
                vk_list = []
            skip_vision = (
                bool(runtime_cfg.get("asr", {}).get("skip_vision_when_voice_clear", False))
                and bool((asset_row.get("voice_note") or "").strip())
                and len(vk_list) > 0
            )
            if skip_vision and asset_row["status"] != "rejected" and asset_row.get("ai_status") in ("pending", "failed"):
                summary_text = (asset_row.get("summary") or "").strip() or (asset_row.get("voice_note") or "").strip()
                conn.execute(
                    "UPDATE media_assets SET summary = ?, ai_status = 'skipped', updated_at = ? WHERE id = ?",
                    (summary_text, utc_now_iso(), asset_row["id"]),
                )
                sync_asset_fts(conn, int(asset_row["id"]))
                conn.commit()
                asset_row["ai_status"] = "skipped"

            # AI Multimodal Tagging (using temporary contact sheet under data/cache/tmp/)
            ai_note_log = ""
            if do_ai and asset_row["status"] != "rejected" and (force or asset_row.get("ai_status") in ("pending", "failed")):
                _emit_progress(
                    progress_cb,
                    {"type": "progress", "index": idx, "total": total, "file": fpath.name, "stage": "ai", "stage_label": "正在联通 AI 视觉识别分析"},
                )
                gc_cfg = runtime_cfg.get("ai", {}).get("gemini", {})
                use_batch = (
                    runtime_cfg.get("ai", {}).get("mode") == "gemini"
                    and detect_advanced_protocol(gc_cfg.get("base_url", ""), gc_cfg.get("model", "")) == "gemini"
                    and bool(gc_cfg.get("use_batch_api", False))
                )
                ai_img_path = _prepare_ai_image(asset_row, fpath, cache_dirs["tmp"], is_batch=use_batch)
                if ai_img_path and ai_img_path.exists():
                    prompt = build_vision_prompt(
                        media_type=mtype,
                        is_contact_sheet=(mtype == "video"),
                        frame_count=6 if float(asset_row.get("duration") or 0) > 300 else 4,
                        duration=float(asset_row.get("duration") or 0),
                        category_hint=str(cat.get("ai_prompt_hint") or ""),
                        voice_note=str(asset_row.get("voice_note") or ""),
                        voice_keywords=vk_list,
                        custom_prompts=runtime_cfg.get("ai", {}).get("prompts"),
                    )
                    if use_batch:
                        batch_queue.append((uid, str(asset_row["id"]), ai_img_path, prompt))
                        ai_note_log = "AI异步队列"
                    else:
                        if _run_sync_ai_for_asset(conn, runtime_cfg, asset_row, ai_img_path, prompt):
                            stats["ai_tagged"] += 1
                            ai_note_log = "AI识图完成"
                        else:
                            ai_note_log = "AI识图失败"
                        ai_img_path.unlink(missing_ok=True)

            parts_lbl = [p for p in (asr_note_log, ai_note_log) if p]
            done_lbl = " · ".join(parts_lbl) if parts_lbl else "已完成入库"
            item_ev: dict[str, Any] = {
                "type": "item",
                "index": idx,
                "total": total,
                "file": fpath.name,
                "stage": "done",
                "stage_label": done_lbl,
            }
            if is_newly_created and asset_row.get("id"):
                item_ev["created_asset_id"] = int(asset_row["id"])
            _emit_progress(progress_cb, item_ev)

        if batch_queue:
            _emit_progress(
                progress_cb,
                {"type": "progress", "index": total, "total": total, "file": "Batch API", "stage": "ai", "stage_label": "正在提交 Gemini Batch 异步任务"},
            )
            stats["ai_queued_batch"] += _submit_batch_queue(conn, runtime_cfg, batch_queue)

        enforce_proxy_lru_limit(conn, runtime_cfg)
        return stats
    finally:
        clear_tmp_cache(runtime_cfg, preserve_active_batch=True, conn=conn)
        checkpoint_wal(conn)


def _process_single_asset(
    conn: Any,
    cfg: dict[str, Any],
    data_dir: Path,
    cache_dirs: dict[str, Path],
    fpath: Path,
    source_abs: str,
    mount_id: str,
    rel_path: str,
    uid: str,
    cat: dict[str, Any],
    subfolder: str,
    media_type: str,
    file_size: int,
    mtime: float,
    progress_cb: Callable[[str, str], None] | None = None,
) -> dict[str, Any]:
    now = utc_now_iso()
    thumb_mode = str(cat["thumb_mode"])

    if media_type == "image":
        if progress_cb:
            progress_cb("extracting", "正在读取原图并生成缩略图")
        with Image.open(fpath) as im:
            rgb = ImageOps.exif_transpose(im).convert("RGB")
            w, h = rgb.size
        thumb_rel = f"cache/thumbnails/{uid}_t0.jpg"
        save_display_thumb(fpath, data_dir / thumb_rel, max_width=960)
        meta = {"duration": 0.0, "width": w, "height": h, "fps": 0.0, "codec": fpath.suffix.lstrip(".").lower(), "has_audio": 0, "captured_at": ""}
        thumb_paths = [thumb_rel]
        quality = {"sharpness_score": None, "brightness_score": None, "motion_score": None, "quality_issues": [], "status": "approved"}
    else:
        if progress_cb:
            progress_cb("probing", "正在读取视频元数据")
        meta = run_ffprobe(fpath)
        duration = float(meta["duration"])
        timestamps = compute_sample_timestamps(duration)
        is_hdr = _is_hdr_bt2020(fpath)

        if progress_cb:
            progress_cb("extracting", f"正在分段抽帧 ({len(timestamps)} 帧)")
        with tempfile.TemporaryDirectory(prefix="mv_frames_", dir=str(cache_dirs["tmp"])) as tmpdir:
            raw_frames: list[Path] = []
            for idx, ts in enumerate(timestamps):
                out_f = Path(tmpdir) / f"f_{idx}.jpg"
                if extract_frame_at(fpath, ts, out_f, is_hdr=is_hdr):
                    raw_frames.append(out_f)

            if not raw_frames:
                raise RuntimeError("FFmpeg 未能抽取任何有效帧")

            thumb_paths = []
            if thumb_mode == "triple":
                picks = [raw_frames[0], raw_frames[len(raw_frames) // 2], raw_frames[-1]]
                for i, src_f in enumerate(picks):
                    t_rel = f"cache/thumbnails/{uid}_t{i}.jpg"
                    save_display_thumb(src_f, data_dir / t_rel, max_width=640)
                    thumb_paths.append(t_rel)
            else:
                mid_f = raw_frames[len(raw_frames) // 2]
                t_rel = f"cache/thumbnails/{uid}_t0.jpg"
                save_display_thumb(mid_f, data_dir / t_rel, max_width=640)
                thumb_paths.append(t_rel)

            if cat["enable_quality_check"]:
                if progress_cb:
                    progress_cb("quality", "正在进行画质初筛")
                quality = evaluate_video_quality(fpath, raw_frames, duration, cfg["scanner"]["quality"], cache_dirs["tmp"])
            else:
                quality = {"sharpness_score": None, "brightness_score": None, "motion_score": None, "quality_issues": [], "status": "approved"}

    ai_status = "pending" if (cat["enable_ai"] and quality["status"] != "rejected") else "skipped"
    latest_cfg = get_runtime_config(conn, cfg)
    dir_level1, dir_level2, semantic_path = extract_semantic_path(rel_path, source_abs, subfolder, cat["name"], cfg=latest_cfg)

    conn.execute(
        """
        INSERT INTO media_assets (
            asset_uid, category_id, mount_id, source_path, relative_path, subfolder, dir_level1, dir_level2, semantic_path, filename, ext, media_type,
            file_size, mtime, duration, width, height, fps, codec, has_audio, captured_at, start_tc, start_tc_rate,
            thumb_paths, contact_sheet_path,
            sharpness_score, motion_score, brightness_score, quality_issues, status,
            ai_status, needs_processing, is_missing, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?, ?, ?, ?, ?, 0, 0, ?, ?)
        ON CONFLICT(asset_uid) DO UPDATE SET
            category_id = excluded.category_id,
            mount_id = excluded.mount_id,
            source_path = excluded.source_path,
            relative_path = excluded.relative_path,
            subfolder = excluded.subfolder,
            dir_level1 = excluded.dir_level1,
            dir_level2 = excluded.dir_level2,
            semantic_path = excluded.semantic_path,
            filename = excluded.filename,
            ext = excluded.ext,
            media_type = excluded.media_type,
            file_size = excluded.file_size,
            mtime = excluded.mtime,
            duration = excluded.duration,
            width = excluded.width,
            height = excluded.height,
            fps = excluded.fps,
            codec = excluded.codec,
            has_audio = excluded.has_audio,
            captured_at = excluded.captured_at,
            start_tc = excluded.start_tc,
            start_tc_rate = excluded.start_tc_rate,
            thumb_paths = excluded.thumb_paths,
            sharpness_score = excluded.sharpness_score,
            motion_score = excluded.motion_score,
            brightness_score = excluded.brightness_score,
            quality_issues = excluded.quality_issues,
            status = excluded.status,
            ai_status = CASE WHEN media_assets.ai_status = 'done' THEN 'done' ELSE excluded.ai_status END,
            needs_processing = 0,
            is_missing = 0,
            updated_at = excluded.updated_at
        """,
        (
            uid,
            cat["id"],
            mount_id,
            source_abs,
            rel_path,
            subfolder,
            dir_level1,
            dir_level2,
            semantic_path,
            fpath.name,
            fpath.suffix.lower(),
            media_type,
            file_size,
            mtime,
            meta["duration"],
            meta["width"],
            meta["height"],
            meta["fps"],
            meta["codec"],
            meta["has_audio"],
            meta["captured_at"],
            str(meta.get("start_tc") or ""),
            str(meta.get("start_tc_rate") or ""),
            json.dumps(thumb_paths),
            quality["sharpness_score"],
            quality["motion_score"],
            quality["brightness_score"],
            json.dumps(quality["quality_issues"], ensure_ascii=False),
            quality["status"],
            ai_status,
            now,
            now,
        ),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM media_assets WHERE asset_uid = ?", (uid,)).fetchone()
    sync_asset_fts(conn, int(row["id"]))
    conn.commit()
    return dict(row)


def _prepare_ai_image(
    asset_row: dict[str, Any],
    orig_path: Path | None,
    tmp_dir: Path,
    is_batch: bool = False,
    data_dir: Path | None = None,
) -> Path | None:
    """Create temporary AI contact sheet or resized image strictly inside data/cache/tmp/ (falls back to cached thumbs without FFmpeg)."""
    uid = asset_row["asset_uid"]
    prefix = "batch_" if is_batch else ""

    raw_thumbs = asset_row.get("thumb_paths")
    if isinstance(raw_thumbs, str):
        try:
            thumb_rel_list = json.loads(raw_thumbs) or []
        except json.JSONDecodeError:
            thumb_rel_list = []
    elif isinstance(raw_thumbs, list):
        thumb_rel_list = raw_thumbs
    else:
        thumb_rel_list = []

    if asset_row["media_type"] == "image":
        out_img = tmp_dir / f"{prefix}{uid}_ai.jpg"
        if data_dir and thumb_rel_list:
            cand = data_dir / str(thumb_rel_list[0])
            if cand.exists():
                try:
                    build_scroll_ai_sheet(cand, out_img, max_width=1024)
                    return out_img
                except Exception:
                    pass
        if orig_path and orig_path.exists():
            try:
                build_scroll_ai_sheet(orig_path, out_img, max_width=1024)
                return out_img
            except Exception:
                pass
        return None

    meta_dur = float(asset_row.get("duration") or 0)
    out_sheet = tmp_dir / f"{prefix}{uid}_sheet.jpg"

    # Prefer extracting 4-6 evenly distributed frames when FFmpeg + orig file are available (Mac / full host)
    if orig_path and orig_path.exists() and has_media_bin("ffmpeg"):
        timestamps = compute_sample_timestamps(meta_dur)
        is_hdr = _is_hdr_bt2020(orig_path)
        with tempfile.TemporaryDirectory(prefix="mv_sheet_", dir=str(tmp_dir)) as frame_tmp:
            raw_frames: list[Path] = []
            for idx, ts in enumerate(timestamps):
                out_f = Path(frame_tmp) / f"f_{idx}.jpg"
                if extract_frame_at(orig_path, ts, out_f, is_hdr=is_hdr):
                    raw_frames.append(out_f)
            if raw_frames:
                build_contact_sheet(raw_frames, out_sheet, tile_width=384, gap=4)
                return out_sheet

    # Fallback on slim NAS container (no FFmpeg/OpenCV): stitch cached thumbnails via pure Pillow
    if data_dir and thumb_rel_list:
        cached_frames = [data_dir / str(tp) for tp in thumb_rel_list if (data_dir / str(tp)).exists()]
        if cached_frames:
            build_contact_sheet(cached_frames, out_sheet, tile_width=384, gap=4)
            return out_sheet
    return None


def run_ai_vision_for_existing_asset(
    conn: Any,
    runtime_cfg: dict[str, Any],
    asset_row: dict[str, Any],
    cat: dict[str, Any],
    data_dir: Path,
    tmp_dir: Path,
) -> bool:
    """Shared helper to prepare visual image (FFmpeg frames or cached Pillow contact sheet) and call sync AI tagging."""
    _require_pil()
    host_path = resolve_asset_host_path(runtime_cfg, asset_row)
    ai_img = _prepare_ai_image(asset_row, host_path, tmp_dir, is_batch=False, data_dir=data_dir)
    if not ai_img or not ai_img.exists():
        return False
    try:
        raw_vk = asset_row.get("voice_keywords")
        if isinstance(raw_vk, list):
            vk_list = raw_vk
        else:
            try:
                vk_list = json.loads(raw_vk or "[]")
            except json.JSONDecodeError:
                vk_list = []
        mtype = str(asset_row.get("media_type") or "video")
        prompt = build_vision_prompt(
            media_type=mtype,
            is_contact_sheet=(mtype == "video"),
            frame_count=6 if float(asset_row.get("duration") or 0) > 300 else 4,
            duration=float(asset_row.get("duration") or 0),
            category_hint=str(cat.get("ai_prompt_hint") or ""),
            voice_note=str(asset_row.get("voice_note") or ""),
            voice_keywords=vk_list,
            custom_prompts=runtime_cfg.get("ai", {}).get("prompts"),
        )
        return _run_sync_ai_for_asset(conn, runtime_cfg, asset_row, ai_img, prompt)
    finally:
        ai_img.unlink(missing_ok=True)


def _apply_vision_result(conn: Any, cfg: dict[str, Any], asset_id: int, res: VisionResult) -> None:
    row = conn.execute("SELECT * FROM media_assets WHERE id = ?", (asset_id,)).fetchone()
    if not row:
        return
    conf_thresh = float(cfg["scanner"]["quality"].get("ai_confidence_review_threshold", 0.70))
    cat_row = conn.execute("SELECT enable_quality_check FROM categories WHERE id = ?", (row["category_id"],)).fetchone()
    enable_qc = bool(cat_row and cat_row["enable_quality_check"])
    manually_approved = bool(row["manually_approved"])
    is_video = (str(row["media_type"] or "video") == "video")

    status = row["status"]
    try:
        issues = json.loads(row["quality_issues"] or "[]")
    except json.JSONDecodeError:
        issues = []

    ai_rejected = False
    if is_video and enable_qc and not manually_approved:
        qv = (res.quality_verdict or "pass").strip().lower()
        if qv == "reject":
            status = "rejected"
            ai_rejected = True
            reason = res.quality_reason or "画面无明确主体或构图极端异常"
            msg = f"AI初筛判废（{reason}）"
            if msg not in issues:
                issues.append(msg)
        elif qv == "review" and status == "approved":
            status = "pending_review"
            reason = res.quality_reason or "构图或画面疑似异常"
            msg = f"AI初筛待确认（{reason}）"
            if msg not in issues:
                issues.append(msg)

    if status == "approved" and not manually_approved and res.confidence < conf_thresh:
        status = "pending_review"
        msg = f"AI 识别置信度偏低 ({res.confidence:.2f})"
        if msg not in issues:
            issues.append(msg)

    try:
        v_kws = json.loads(row["voice_keywords"] or "[]")
    except json.JSONDecodeError:
        v_kws = []
    # Cap per-asset tags strictly to <= 6 clean tags to prevent tag cloud bloat
    merged_tags = list(dict.fromkeys([*res.tags, *v_kws]))[:6]

    conn.execute(
        """
        UPDATE media_assets SET
            is_broll = ?, summary = ?, tags = ?, ai_confidence = ?,
            ai_status = 'done', ai_provider = ?, ai_model = ?, ai_error = '',
            status = ?, quality_issues = ?, updated_at = ?
        WHERE id = ?
        """,
        (
            1 if res.is_broll else 0,
            res.summary,
            json.dumps(merged_tags, ensure_ascii=False),
            res.confidence,
            res.provider,
            res.model,
            status,
            json.dumps(issues, ensure_ascii=False),
            utc_now_iso(),
            asset_id,
        ),
    )
    sync_asset_fts(conn, asset_id)
    conn.commit()
    if ai_rejected:
        delete_asset_proxy(conn, cfg, asset_id)
    else:
        try:
            from semantic import refresh_asset_embedding_async

            refresh_asset_embedding_async(asset_id)
        except Exception:
            pass


def _persist_auto_fallback_switch(conn: Any, cfg: dict[str, Any], from_model: str, to_model: str) -> None:
    if not from_model or not to_model or from_model == to_model:
        return
    mode = str(cfg.get("ai", {}).get("mode") or "gemini")
    if mode != "gemini":
        return
    overrides = get_setting(conn, "runtime_overrides", {})
    if not isinstance(overrides, dict):
        overrides = {}
    patched = deep_merge(overrides, {"ai": {"gemini": {"model": to_model}}})
    set_setting(conn, "runtime_overrides", patched)
    save_config_updates({"ai": {"gemini": {"model": to_model}}})
    set_setting(
        conn,
        "ai_model_notice",
        {
            "from_model": from_model,
            "to_model": to_model,
            "reason": f"原模型 {from_model} 不可用/已下线，系统已自动切换至性价比最高的可用模型 {to_model}。",
            "created_at": utc_now_iso(),
        },
    )


def _run_sync_ai_for_asset(
    conn: Any,
    cfg: dict[str, Any],
    asset_row: dict[str, Any],
    ai_img_path: Path,
    prompt: str,
) -> bool:
    client = get_ai_client(cfg)
    aid = int(asset_row["id"])
    try:
        res = client.analyze_image(ai_img_path, prompt)
        _apply_vision_result(conn, cfg, aid, res)
        record_ai_usage(
            conn,
            purpose="vision",
            provider=res.provider,
            model=res.model,
            prompt_tokens=res.prompt_tokens,
            output_tokens=res.output_tokens,
            total_tokens=res.total_tokens,
            estimated_cost_usd=res.estimated_cost_usd,
            asset_id=aid,
            status="ok",
        )
        if res.switched_from:
            _persist_auto_fallback_switch(conn, cfg, res.switched_from, res.model)
        return True
    except Exception as exc:
        err_clean = redact_secrets(str(exc))[:400]
        conn.execute(
            "UPDATE media_assets SET ai_status = 'failed', ai_error = ?, updated_at = ? WHERE id = ?",
            (err_clean, utc_now_iso(), aid),
        )
        record_ai_usage(
            conn,
            purpose="vision",
            provider=getattr(client, "provider_name", "gemini"),
            model=getattr(client, "model", ""),
            asset_id=aid,
            status="error",
            error_message=err_clean,
        )
        conn.commit()
        return False


def _submit_batch_queue(conn: Any, cfg: dict[str, Any], queue: list[tuple[str, str, Path, str]]) -> int:
    client = get_ai_client(cfg)
    if not isinstance(client, GeminiClient):
        return 0
    total_submitted = 0
    chunk_size = 40
    for i in range(0, len(queue), chunk_size):
        chunk = queue[i : i + chunk_size]
        req_items = [(uid, img_p, prompt) for uid, _, img_p, prompt in chunk]
        resp = client.submit_batch(req_items, display_name=f"mediavault-batch-{utc_now_iso()}")
        job_name = resp.get("name") or ""
        if not job_name:
            continue
        uids = [uid for uid, _, _, _ in chunk]
        now = utc_now_iso()
        conn.execute(
            """
            INSERT INTO batch_jobs (job_name, model, state, asset_uids, total_count, completed_count, created_at, updated_at)
            VALUES (?, ?, 'JOB_STATE_PENDING', ?, ?, 0, ?, ?)
            """,
            (job_name, client.model, json.dumps(uids), len(uids), now, now),
        )
        for _, aid, _, _ in chunk:
            conn.execute("UPDATE media_assets SET ai_status = 'queued_batch', updated_at = ? WHERE id = ?", (now, int(aid)))
        conn.commit()
        total_submitted += len(chunk)
    return total_submitted


def poll_pending_batches(conn: Any, cfg: dict[str, Any]) -> dict[str, Any]:
    runtime_cfg = get_runtime_config(conn, cfg)
    gc = runtime_cfg.get("ai", {}).get("gemini", {})
    client = GeminiClient(
        api_key=gc.get("api_key", ""),
        model=gc.get("model", "gemini-3.5-flash-lite"),
        base_url=gc.get("base_url", "https://generativelanguage.googleapis.com/v1beta"),
    )
    tmp_dir = get_cache_dirs(runtime_cfg)["tmp"]
    jobs = conn.execute(
        "SELECT * FROM batch_jobs WHERE state NOT IN ('JOB_STATE_SUCCEEDED', 'JOB_STATE_FAILED', 'JOB_STATE_CANCELLED')"
    ).fetchall()

    summary = {"checked": len(jobs), "applied": 0, "failed": 0}
    for job in jobs:
        res_info = client.poll_batch(job["job_name"])
        state = res_info["state"]
        done_count = 0
        for uid, outcome in res_info["results"].items():
            row = conn.execute("SELECT id FROM media_assets WHERE asset_uid = ?", (uid,)).fetchone()
            if not row:
                continue
            if isinstance(outcome, VisionResult):
                _apply_vision_result(conn, runtime_cfg, int(row["id"]), outcome)
                record_ai_usage(
                    conn,
                    purpose="vision",
                    provider=outcome.provider,
                    model=outcome.model,
                    prompt_tokens=outcome.prompt_tokens,
                    output_tokens=outcome.output_tokens,
                    total_tokens=outcome.total_tokens,
                    estimated_cost_usd=outcome.estimated_cost_usd,
                    asset_id=int(row["id"]),
                    status="ok",
                )
                summary["applied"] += 1
                done_count += 1
            else:
                conn.execute(
                    "UPDATE media_assets SET ai_status = 'failed', ai_error = ?, updated_at = ? WHERE id = ?",
                    (redact_secrets(str(outcome))[:400], utc_now_iso(), row["id"]),
                )
                summary["failed"] += 1

            # Clean batch temp image once handled
            for suffix in ("_sheet.jpg", "_ai.jpg"):
                (tmp_dir / f"batch_{uid}{suffix}").unlink(missing_ok=True)

        conn.execute(
            "UPDATE batch_jobs SET state = ?, completed_count = ?, updated_at = ? WHERE id = ?",
            (state, done_count, utc_now_iso(), job["id"]),
        )
        conn.commit()
    checkpoint_wal(conn)
    return summary


def rebuild_category_thumbs(conn: Any, cfg: dict[str, Any], progress_cb: ProgressCallback | None = None) -> dict[str, Any]:
    """Regenerate thumbnails & 3x3 album grids per current category rules for all reachable assets."""
    _require_processing_libs()
    runtime_cfg = get_runtime_config(conn, cfg)
    data_dir = get_data_dir(runtime_cfg)
    cache_dirs = get_cache_dirs(runtime_cfg)
    cats = {c["id"]: c for c in list_categories(conn)}
    rows = conn.execute("SELECT * FROM media_assets WHERE is_missing = 0 ORDER BY id ASC").fetchall()
    total = len(rows)
    rebuilt = 0
    skipped_unmounted = 0

    clear_tmp_cache(runtime_cfg, preserve_active_batch=True, conn=conn)
    try:
        for idx, r in enumerate(rows, start=1):
            asset = dict(r)
            cat = cats.get(asset["category_id"])
            if not cat:
                continue
            host_path = resolve_asset_host_path(runtime_cfg, asset)
            if not host_path or not host_path.exists():
                skipped_unmounted += 1
                _emit_progress(
                    progress_cb,
                    {"type": "item", "index": idx, "total": total, "file": asset["filename"], "stage": "skipped", "stage_label": "原片路径暂未挂载，跳过"},
                )
                continue

            _emit_progress(
                progress_cb,
                {"type": "progress", "index": idx, "total": total, "file": asset["filename"], "stage": "extracting", "stage_label": "正在重建缩略图"},
            )
            uid = asset["asset_uid"]
            thumbs_dir = get_cache_dirs(runtime_cfg)["thumbnails"]
            thumb_paths: list[str] = []
            if asset["media_type"] == "image":
                t_rel = f"cache/thumbnails/{uid}_t0.jpg"
                for old_f in thumbs_dir.glob(f"{uid}_t*.jpg"):
                    old_f.unlink(missing_ok=True)
                save_display_thumb(host_path, data_dir / t_rel, max_width=960)
                thumb_paths = [t_rel]
            else:
                timestamps = compute_sample_timestamps(float(asset.get("duration") or 0))
                is_hdr = _is_hdr_bt2020(host_path)
                with tempfile.TemporaryDirectory(prefix="mv_rethumb_", dir=str(cache_dirs["tmp"])) as tmpdir:
                    raw_frames: list[Path] = []
                    for f_i, ts in enumerate(timestamps):
                        out_f = Path(tmpdir) / f"f_{f_i}.jpg"
                        if extract_frame_at(host_path, ts, out_f, is_hdr=is_hdr):
                            raw_frames.append(out_f)
                    if raw_frames:
                        for old_f in thumbs_dir.glob(f"{uid}_t*.jpg"):
                            old_f.unlink(missing_ok=True)
                        if cat["thumb_mode"] == "triple":
                            picks = [raw_frames[0], raw_frames[len(raw_frames) // 2], raw_frames[-1]]
                            for i, src_f in enumerate(picks):
                                t_rel = f"cache/thumbnails/{uid}_t{i}.jpg"
                                save_display_thumb(src_f, data_dir / t_rel, max_width=640)
                                thumb_paths.append(t_rel)
                        else:
                            t_rel = f"cache/thumbnails/{uid}_t0.jpg"
                            save_display_thumb(raw_frames[len(raw_frames) // 2], data_dir / t_rel, max_width=640)
                            thumb_paths.append(t_rel)

            if thumb_paths:
                conn.execute(
                    "UPDATE media_assets SET thumb_paths = ?, updated_at = ? WHERE id = ?",
                    (json.dumps(thumb_paths), utc_now_iso(), asset["id"]),
                )
                rebuilt += 1
            _emit_progress(
                progress_cb,
                {"type": "item", "index": idx, "total": total, "file": asset["filename"], "stage": "done", "stage_label": "缩略图已更新"},
            )

        conn.commit()
        return {"rebuilt": rebuilt, "skipped_unmounted": skipped_unmounted}
    finally:
        clear_tmp_cache(runtime_cfg, preserve_active_batch=True, conn=conn)
        checkpoint_wal(conn)


def batch_retry_ai(
    conn: Any,
    cfg: dict[str, Any],
    asset_ids: list[int] | None = None,
    force: bool = False,
    progress_cb: ProgressCallback | None = None,
) -> dict[str, Any]:
    """Re-run multimodal AI vision tagging on existing pending/failed (or specified) non-rejected assets."""
    _require_pil()
    runtime_cfg = get_runtime_config(conn, cfg)
    data_dir = get_data_dir(runtime_cfg)
    cache_dirs = get_cache_dirs(runtime_cfg)
    cats = {int(c["id"]): c for c in list_categories(conn)}

    if asset_ids:
        ph = ",".join("?" for _ in asset_ids)
        rows = conn.execute(
            f"SELECT * FROM media_assets WHERE id IN ({ph}) AND is_missing = 0 ORDER BY id ASC",
            asset_ids,
        ).fetchall()
    else:
        cond = "status != 'rejected' AND is_missing = 0"
        if not force:
            cond += " AND ai_status IN ('pending', 'failed')"
        rows = conn.execute(f"SELECT * FROM media_assets WHERE {cond} ORDER BY id ASC").fetchall()

    total = len(rows)
    stats = {"total": total, "tagged": 0, "skipped": 0, "errors": 0}
    _emit_progress(progress_cb, {"type": "start", "total": total, "message": f"共 {total} 条待补跑 AI 识图"})
    clear_tmp_cache(runtime_cfg, preserve_active_batch=True, conn=conn)

    try:
        for idx, r in enumerate(rows, start=1):
            asset_row = dict(r)
            cat = cats.get(int(asset_row["category_id"]), {})
            if not force and not cat.get("enable_ai", 1) and not asset_ids:
                stats["skipped"] += 1
                _emit_progress(
                    progress_cb,
                    {"type": "item", "index": idx, "total": total, "file": asset_row["filename"], "stage": "skipped", "stage_label": "分类未开 AI 跳过"},
                )
                continue

            host_path = resolve_asset_host_path(runtime_cfg, asset_row)
            has_orig = bool(host_path and host_path.exists())
            try:
                has_cached_thumbs = any((data_dir / str(tp)).exists() for tp in (json.loads(asset_row.get("thumb_paths") or "[]") or []))
            except json.JSONDecodeError:
                has_cached_thumbs = False
            if not has_orig and not has_cached_thumbs:
                stats["skipped"] += 1
                _emit_progress(
                    progress_cb,
                    {"type": "item", "index": idx, "total": total, "file": asset_row["filename"], "stage": "skipped", "stage_label": "缺少原片与缓存缩略图，跳过"},
                )
                continue

            _emit_progress(
                progress_cb,
                {"type": "progress", "index": idx, "total": total, "file": asset_row["filename"], "stage": "ai", "stage_label": "正在生成接触表并调用 AI 识图"},
            )
            # Refresh runtime_cfg in case auto-fallback switched models on an earlier clip
            runtime_cfg = get_runtime_config(conn, cfg)
            ok = run_ai_vision_for_existing_asset(conn, runtime_cfg, asset_row, cat, data_dir, cache_dirs["tmp"])
            if ok:
                stats["tagged"] += 1
                _emit_progress(
                    progress_cb,
                    {"type": "item", "index": idx, "total": total, "file": asset_row["filename"], "stage": "done", "stage_label": "AI 识图完成"},
                )
            else:
                stats["errors"] += 1
                err_row = conn.execute("SELECT ai_error FROM media_assets WHERE id = ?", (asset_row["id"],)).fetchone()
                err_short = (err_row["ai_error"] if err_row else "")[:48]
                _emit_progress(
                    progress_cb,
                    {"type": "item", "index": idx, "total": total, "file": asset_row["filename"], "stage": "error", "stage_label": f"识图失败: {err_short}"},
                )
        return stats
    finally:
        clear_tmp_cache(runtime_cfg, preserve_active_batch=True, conn=conn)
        checkpoint_wal(conn)


def batch_run_asr(
    conn: Any,
    cfg: dict[str, Any],
    asset_ids: list[int] | None = None,
    force: bool = False,
    progress_cb: ProgressCallback | None = None,
) -> dict[str, Any]:
    """Run bounded local Whisper ASR backfill on existing video assets without re-importing."""
    runtime_cfg = get_runtime_config(conn, cfg)
    cats = {int(c["id"]): c for c in list_categories(conn)}

    if asset_ids:
        ph = ",".join("?" for _ in asset_ids)
        rows = conn.execute(
            f"SELECT * FROM media_assets WHERE id IN ({ph}) AND media_type = 'video' AND is_missing = 0 ORDER BY id ASC",
            asset_ids,
        ).fetchall()
    else:
        cond = "media_type = 'video' AND is_missing = 0"
        if not force:
            cond += " AND voice_verdict IN ('', 'skipped')"
        rows = conn.execute(f"SELECT * FROM media_assets WHERE {cond} ORDER BY id ASC").fetchall()

    total = len(rows)
    stats = {"total": total, "transcribed": 0, "silent": 0, "skipped": 0, "errors": 0}
    _emit_progress(progress_cb, {"type": "start", "total": total, "message": f"共 {total} 条待执行本地语音转写"})

    try:
        for idx, r in enumerate(rows, start=1):
            asset_row = dict(r)
            host_path = resolve_asset_host_path(runtime_cfg, asset_row)
            if not host_path or not host_path.exists():
                stats["skipped"] += 1
                _emit_progress(
                    progress_cb,
                    {"type": "item", "index": idx, "total": total, "file": asset_row["filename"], "stage": "skipped", "stage_label": "原片路径未挂载，跳过"},
                )
                continue

            _emit_progress(
                progress_cb,
                {"type": "progress", "index": idx, "total": total, "file": asset_row["filename"], "stage": "asr", "stage_label": "正在提取首尾 ≤30s 语音并转写"},
            )
            asr_res = run_video_asr(host_path, float(asset_row.get("duration") or 0), int(asset_row.get("has_audio") or 0), runtime_cfg)
            verdict = asr_res["voice_verdict"]
            reason = str(asr_res.get("reason") or "")
            engine_used = str(asr_res.get("engine") or "none")
            v_kws = list(asr_res.get("voice_keywords") or [])

            try:
                cur_tags = json.loads(asset_row.get("tags") or "[]")
            except json.JSONDecodeError:
                cur_tags = []
            merged_tags = list(dict.fromkeys([*v_kws, *cur_tags]))

            try:
                issues = json.loads(asset_row.get("quality_issues") or "[]")
            except json.JSONDecodeError:
                issues = []

            cat = cats.get(int(asset_row["category_id"]), {})
            new_status = asset_row["status"]
            new_ai_status = asset_row.get("ai_status") or "pending"
            if verdict == "negative":
                new_status = "rejected"
                new_ai_status = "skipped"
                msg = f"口播结语判废（{asr_res.get('matched_word') or '重拍'}）"
                if msg not in issues:
                    issues.append(msg)
                delete_asset_proxy(conn, runtime_cfg, int(asset_row["id"]))
            elif verdict == "positive":
                new_status = "approved"
                issues = [iss for iss in issues if "AI" in iss]
                if new_ai_status == "skipped" and cat.get("enable_ai", 1):
                    new_ai_status = "pending"

            conn.execute(
                """
                UPDATE media_assets SET
                    voice_note = ?, voice_tail = ?, voice_verdict = ?, voice_keywords = ?,
                    tags = ?, status = ?, quality_issues = ?, ai_status = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    asr_res.get("voice_note") or "",
                    asr_res.get("voice_tail") or "",
                    verdict,
                    json.dumps(v_kws, ensure_ascii=False),
                    json.dumps(merged_tags, ensure_ascii=False),
                    new_status,
                    json.dumps(issues, ensure_ascii=False),
                    new_ai_status,
                    utc_now_iso(),
                    asset_row["id"],
                ),
            )
            sync_asset_fts(conn, int(asset_row["id"]))
            conn.commit()

            if reason == "engine_missing":
                stats["skipped"] += 1
                lbl, stg = "未安装 Whisper 引擎跳过", "skipped"
            elif reason in ("silence", "no_audio"):
                stats["silent"] += 1
                lbl, stg = "静音/无人声跳过", "skipped"
            elif reason.startswith("error:"):
                stats["errors"] += 1
                lbl, stg = f"转写异常: {reason[6:44]}", "error"
            elif asr_res.get("voice_note") or asr_res.get("voice_tail"):
                stats["transcribed"] += 1
                snippet = (asr_res.get("voice_note") or asr_res.get("voice_tail") or "")[:18]
                lbl, stg = f"{engine_used} 口播: {snippet}", "done"
            else:
                stats["transcribed"] += 1
                lbl, stg = f"{engine_used} 转写完成(无人声对白)", "done"

            _emit_progress(
                progress_cb,
                {"type": "item", "index": idx, "total": total, "file": asset_row["filename"], "stage": stg, "stage_label": lbl},
            )
        return stats
    finally:
        checkpoint_wal(conn)


def purge_assets_from_vault(
    conn: Any,
    cfg: dict[str, Any],
    asset_ids: list[int],
    delete_writable_source: bool = False,
) -> dict[str, Any]:
    """
    Permanently remove specified records from SQLite (media_assets + media_fts) and delete
    their generated thumbnails/proxies under data/cache/.
    Strictly read-only toward source media files on hard drives / NAS!
    """
    _ = delete_writable_source
    if not asset_ids:
        return {"deleted_count": 0, "freed_bytes": 0, "deleted_files_count": 0}
    cache_root = get_cache_dirs(cfg)["root"].resolve()
    ph = ",".join("?" for _ in asset_ids)
    rows = conn.execute(
        f"SELECT id, category_id, mount_id, source_path, relative_path, thumb_paths, proxy_path FROM media_assets WHERE id IN ({ph})",
        asset_ids,
    ).fetchall()
    if not rows:
        return {"deleted_count": 0, "freed_bytes": 0, "deleted_files_count": 0}

    freed = 0
    real_ids: list[int] = []
    for r in rows:
        real_ids.append(int(r["id"]))
        rels: list[str] = []
        if r["proxy_path"]:
            rels.append(str(r["proxy_path"]))
        try:
            tpaths = json.loads(r["thumb_paths"] or "[]")
            if isinstance(tpaths, list):
                rels.extend(str(p) for p in tpaths if p)
        except json.JSONDecodeError:
            pass
        for rel in rels:
            try:
                fp = safe_join_under(cache_root, rel.removeprefix("cache/"))
                if fp.exists() and fp.is_file():
                    freed += fp.stat().st_size
                    fp.unlink(missing_ok=True)
            except (PermissionError, OSError):
                pass

    ph2 = ",".join("?" for _ in real_ids)
    conn.execute(f"DELETE FROM media_fts WHERE asset_id IN ({ph2})", real_ids)
    conn.execute(f"DELETE FROM media_assets WHERE id IN ({ph2})", real_ids)
    conn.commit()

    checkpoint_wal(conn)
    return {
        "deleted_count": len(real_ids),
        "freed_bytes": freed,
        "deleted_files_count": 0,
    }


def purge_all_rejected(conn: Any, cfg: dict[str, Any], delete_writable_source: bool = False) -> dict[str, Any]:
    """Remove all status='rejected' records from vault.db + cache (never touches source files)."""
    _ = delete_writable_source
    rows = conn.execute("SELECT id FROM media_assets WHERE status = 'rejected'").fetchall()
    ids = [int(r["id"]) for r in rows]
    return purge_assets_from_vault(conn, cfg, ids, delete_writable_source=False)


def reconcile_missing_assets(
    conn: Any,
    cfg: dict[str, Any],
    *,
    allow_large_purge: bool = False,
) -> dict[str, Any]:
    """
    Verify registered assets on mounted online drives and automatically purge DB records + cache
    for files that were manually deleted in Finder / NAS.
    Strictly skips any mount whose root directory is missing or empty (prevents wipe on unmounted drives).
    """
    runtime_cfg = get_runtime_config(conn, cfg)
    data_dir = get_data_dir(runtime_cfg)
    mounts_by_id = {m["id"]: m for m in get_mounts(runtime_cfg)}
    in_docker = is_running_in_docker(runtime_cfg)

    rows = conn.execute(
        "SELECT id, mount_id, source_path, relative_path, filename FROM media_assets"
    ).fetchall()
    if not rows:
        return {
            "ok": True,
            "checked": 0,
            "purged_count": 0,
            "freed_bytes": 0,
            "skipped_mounts": [],
            "aborted_mounts": [],
        }

    grouped: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        d = dict(r)
        mid = str(d.get("mount_id") or "").strip()
        grouped.setdefault(mid, []).append(d)

    checked = 0
    relocated_count = 0
    missing_ids: list[int] = []
    skipped_mounts: list[str] = []
    aborted_mounts: list[dict[str, Any]] = []

    for mid, m_rows in grouped.items():
        if not mid:
            skipped_mounts.append("(empty)")
            continue

        m_info = mounts_by_id.get(mid)
        if not m_info:
            skipped_mounts.append(mid)
            continue
        root_raw = m_info["nas_prefix"] if in_docker else m_info["mac_prefix"]
        if not root_raw:
            skipped_mounts.append(mid)
            continue
        root = Path(root_raw).expanduser()
        try:
            if not root.exists() or not root.is_dir() or not any(root.iterdir()):
                skipped_mounts.append(mid)
                continue
        except OSError:
            skipped_mounts.append(mid)
            continue

        mount_missing: list[int] = []

        for item in m_rows:
            rel_path = str(item.get("relative_path") or "").strip().replace("\\", "/")
            if not rel_path:
                continue
            checked += 1
            exists = False
            try:
                cand = safe_join_under(root, rel_path)
                exists = cand.exists()
            except (PermissionError, OSError):
                exists = False

            if not exists:
                mount_missing.append(int(item["id"]))

        if mount_missing:
            if not allow_large_purge and len(mount_missing) > 20 and (len(mount_missing) / max(1, len(m_rows))) > 0.5:
                aborted_mounts.append(
                    {
                        "mount_id": mid,
                        "missing_count": len(mount_missing),
                        "total_count": len(m_rows),
                    }
                )
                continue
            missing_ids.extend(mount_missing)

    purged_res = {"deleted_count": 0, "freed_bytes": 0, "deleted_files_count": 0}
    if missing_ids:
        purged_res = purge_assets_from_vault(conn, runtime_cfg, missing_ids, delete_writable_source=False)

    return {
        "ok": True,
        "checked": checked,
        "relocated_count": relocated_count if rows else 0,
        "purged_count": int(purged_res.get("deleted_count") or 0),
        "freed_bytes": int(purged_res.get("freed_bytes") or 0),
        "skipped_mounts": skipped_mounts,
        "aborted_mounts": aborted_mounts,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="MediaVault · 手动导入与批处理 CLI")
    parser.add_argument("--import-paths", nargs="+", help="手动导入一个或多个文件/文件夹路径")
    parser.add_argument("--category", type=str, required=False, help="目标分类 slug")
    parser.add_argument("--subfolder", type=str, default="", help="可选子卷归档名")
    parser.add_argument("--proxy", action="store_true", help="生成 720p H.264 代理")
    parser.add_argument("--ai", action="store_true", help="调用多模态 AI 识图打标")
    parser.add_argument("--batch-poll", action="store_true", help="拉取已完成的 Gemini Batch 任务")
    parser.add_argument("--force", action="store_true", help="强制重新处理已有文件")
    args = parser.parse_args()

    cfg = load_config()
    conn = init_db(cfg)
    try:
        if args.batch_poll:
            b_res = poll_pending_batches(conn, cfg)
            print(f"[Batch 轮询] {json.dumps(b_res, ensure_ascii=False)}")

        if args.import_paths:
            if not args.category:
                raise SystemExit("请使用 --category <slug> 指定导入的目标分类")
            cats = {c["slug"]: c for c in list_categories(conn)}
            if args.category not in cats:
                raise SystemExit(f"未知分类 slug: {args.category}，可选: {list(cats.keys())}")
            res = import_selected_paths(
                conn=conn,
                cfg=cfg,
                paths=args.import_paths,
                category_id=cats[args.category]["id"],
                subfolder_override=args.subfolder,
                run_proxy=args.proxy if args.proxy else None,
                run_ai=args.ai if args.ai else None,
                force=args.force,
                progress_cb=lambda ev: print(f"[{ev.get('stage')}] {ev.get('file', '')} {ev.get('stage_label', '')}"),
            )
            print(f"[导入完成] {json.dumps(res, ensure_ascii=False)}")
        elif not args.batch_poll:
            parser.print_help()
    finally:
        checkpoint_wal(conn)
        conn.close()


if __name__ == "__main__":
    main()
