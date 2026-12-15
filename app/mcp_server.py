#!/usr/bin/env python3
"""
Standard MCP (Model Context Protocol) Stdio Server for MediaVault (虚空光影智能素材检索工具).

Exposes semantic + lexical search, visual thumbnail inspection, metadata lookup,
and zero-manual-effort asset staging into shot directories (e.g. HyperFrames assets/).
Uses only Python 3.11 stdlib + httpx. All logs go strictly to stderr.
"""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

SERVER_NAME = os.environ.get("MEDIAVAULT_SERVER_NAME", "").strip() or "mediavault"
SITE_LABEL = os.environ.get("MEDIAVAULT_SITE_LABEL", "").strip() or "空影 MediaVault"
SERVER_VERSION = "2.0.0"
_ENV_URL = os.environ.get("MEDIAVAULT_URL", "").strip()
DEFAULT_URLS = [_ENV_URL] if _ENV_URL else ["http://127.0.0.1:8000"]
_ACTIVE_BASE_URL: str | None = None
_ACTIVE_URL_TS: float = 0.0


def _log(msg: str) -> None:
    sys.stderr.write(f"[{SERVER_NAME}] {msg}\n")
    sys.stderr.flush()


def _resolve_base_url() -> str:
    global _ACTIVE_BASE_URL, _ACTIVE_URL_TS
    now = time.monotonic()
    if _ACTIVE_BASE_URL and (now - _ACTIVE_URL_TS) < 60.0:
        return _ACTIVE_BASE_URL

    seen: set[str] = set()
    candidates = []
    for u in DEFAULT_URLS:
        cu = u.rstrip("/")
        if cu and cu not in seen:
            seen.add(cu)
            candidates.append(cu)

    for cand in candidates:
        try:
            with httpx.Client(timeout=2.5) as client:
                r = client.get(f"{cand}/api/health")
                if r.status_code == 200:
                    _ACTIVE_BASE_URL = cand
                    _ACTIVE_URL_TS = now
                    return cand
        except Exception:
            continue
    return candidates[0]


def _api_get(path: str, params: dict[str, Any] | None = None, timeout: float = 15.0) -> tuple[int, Any]:
    base = _resolve_base_url()
    url = f"{base}{path}"
    with httpx.Client(timeout=timeout) as client:
        r = client.get(url, params=params)
        if r.headers.get("content-type", "").startswith("application/json"):
            return r.status_code, r.json()
        return r.status_code, r.content


def _api_post(path: str, json_body: dict[str, Any] | None = None, timeout: float = 20.0) -> tuple[int, Any]:
    base = _resolve_base_url()
    url = f"{base}{path}"
    with httpx.Client(timeout=timeout) as client:
        r = client.post(url, json=json_body or {})
        try:
            return r.status_code, r.json()
        except Exception:
            return r.status_code, r.text


def _is_safe_target_dir(raw_dir: str) -> Path:
    if not raw_dir or "\x00" in raw_dir:
        raise ValueError("目标目录路径不能为空")
    p = Path(raw_dir).expanduser()
    if not p.is_absolute():
        raise ValueError(f"target_dir 必须是绝对路径: {raw_dir}")
    real = Path(os.path.realpath(str(p)))
    blocked = ("/System", "/Library", "/bin", "/sbin", "/usr", "/etc", "/private/etc", "/var")
    real_s = str(real)
    for bp in blocked:
        if real_s == bp or real_s.startswith(bp + os.sep):
            raise PermissionError(f"禁止写入系统目录: {real_s}")
    allowed_roots = [
        "/Volumes",
        os.path.realpath(str(Path.home())),
        "/tmp",
        "/private/tmp",
    ]
    if not any(real_s == ar or real_s.startswith(ar + os.sep) for ar in allowed_roots):
        raise PermissionError(f"target_dir 超出允许的用户工作目录范围: {real_s}")
    return real


def _sanitize_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\x00]', "_", (name or "").strip())
    return cleaned or "asset"


def _resolve_local_source_path(asset: dict[str, Any]) -> Path | None:
    candidates: list[str] = []
    if asset.get("mac_path"):
        candidates.append(str(asset["mac_path"]))
    sp = str(asset.get("source_path") or "").strip()
    if sp and not sp.startswith("/media/"):
        candidates.append(sp)
    for c in candidates:
        p = Path(c)
        if p.exists() and p.is_file():
            return p
    return None


def _get_asset_detail(asset_id: int) -> dict[str, Any]:
    code, body = _api_get(f"/api/agent/assets/{asset_id}")
    if code == 200 and isinstance(body, dict) and body.get("item"):
        return body["item"]
    code2, body2 = _api_get(f"/api/assets/{asset_id}")
    if code2 == 200 and isinstance(body2, dict) and body2.get("item"):
        item = dict(body2["item"])
        thumbs = item.get("thumb_paths") or []
        item.setdefault(
            "thumb_urls",
            [f"/api/media/thumb/{str(tp).lstrip('/')}" for tp in thumbs if str(tp).strip()],
        )
        local_p = _resolve_local_source_path(item)
        item.setdefault("mac_path", str(local_p) if local_p else "")
        item.setdefault("download_url", f"/api/media/download/{asset_id}")
        return item
    raise RuntimeError(f"未找到素材 ID={asset_id} (HTTP {code}/{code2})")


def _tool_vault_overview(_args: dict[str, Any]) -> dict[str, Any]:
    code, boot = _api_get("/api/bootstrap")
    if code != 200 or not isinstance(boot, dict):
        raise RuntimeError(f"无法连接 MediaVault 服务 ({_resolve_base_url()}) HTTP {code}")

    sem_status: dict[str, Any] = {}
    s_code, s_body = _api_get("/api/semantic/status")
    if s_code == 200 and isinstance(s_body, dict):
        sem_status = s_body

    tree_items: list[dict[str, Any]] = []
    t_code, t_body = _api_get("/api/tree", params={"status": "approved"})
    if t_code == 200 and isinstance(t_body, dict):
        tree_items = (t_body.get("tree") or [])[:25]

    out = {
        "site_label": SITE_LABEL,
        "server_url": _resolve_base_url(),
        "stats": boot.get("stats") or {},
        "categories": [
            {
                "id": c.get("id"),
                "slug": c.get("slug"),
                "name": c.get("name"),
                "active_count": c.get("active_count", 0),
                "description": c.get("description", ""),
            }
            for c in (boot.get("categories") or [])
        ],
        "semantic_index": sem_status,
        "top_directories": [
            {"name": d.get("name"), "count": d.get("count"), "children": (d.get("children") or [])[:8]}
            for d in tree_items
        ],
    }
    return {"content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False, indent=2)}]}


def _tool_vault_search(args: dict[str, Any]) -> dict[str, Any]:
    query = str(args.get("query") or "").strip()
    category_slug = str(args.get("category_slug") or "").strip()
    media_type = str(args.get("media_type") or "").strip()
    broll_only = bool(args.get("broll_only", False))
    favorite_only = bool(args.get("favorite_only", False))
    tag = str(args.get("tag") or "").strip()
    dir_level1 = str(args.get("dir_level1") or "").strip()
    aspect = str(args.get("aspect") or "").strip()
    semantic = bool(args.get("semantic", True))
    limit = max(1, min(50, int(args.get("limit") or 12)))

    params: dict[str, Any] = {
        "q": query,
        "status": "approved",
        "semantic": str(semantic).lower(),
        "limit": limit,
    }
    if category_slug:
        params["category_slug"] = category_slug
    if media_type in ("video", "image"):
        params["media_type"] = media_type
    if broll_only:
        params["broll_only"] = "true"
    if favorite_only:
        params["favorite_only"] = "true"
    if tag:
        params["tag"] = tag
    if dir_level1:
        params["dir_level1"] = dir_level1
    if aspect:
        params["aspect"] = aspect
    if args.get("min_duration") is not None:
        params["min_duration"] = float(args["min_duration"])
    if args.get("max_duration") is not None:
        params["max_duration"] = float(args["max_duration"])

    code, body = _api_get("/api/agent/search", params=params)
    if code == 404:
        # Graceful fallback if NAS container hasn't restarted with /api/agent/search yet
        fb_params: dict[str, Any] = {
            "q": query,
            "status": "approved",
            "page": 1,
            "page_size": limit,
        }
        if media_type in ("video", "image"):
            fb_params["media_type"] = media_type
        if tag:
            fb_params["tag"] = tag
        if dir_level1:
            fb_params["dir_level1"] = dir_level1
        if favorite_only:
            fb_params["favorite_only"] = "true"
        if category_slug:
            _, boot = _api_get("/api/bootstrap")
            if isinstance(boot, dict):
                for c in boot.get("categories") or []:
                    if c.get("slug") == category_slug:
                        fb_params["category_id"] = c["id"]
                        break
        fb_code, fb_body = _api_get("/api/assets", params=fb_params)
        if fb_code != 200 or not isinstance(fb_body, dict):
            raise RuntimeError(f"检索失败 HTTP {fb_code}")
        items = []
        for it in fb_body.get("items") or []:
            loc = _resolve_local_source_path(it)
            it["mac_path"] = str(loc) if loc else ""
            items.append(it)
        body = {
            "ok": True,
            "fallback_mode": "legacy_api_assets",
            "query": query,
            "semantic_used": False,
            "total": fb_body.get("total", len(items)),
            "items": items,
        }
    elif code != 200 or not isinstance(body, dict):
        raise RuntimeError(f"检索接口返回异常 HTTP {code}: {str(body)[:200]}")

    return {"content": [{"type": "text", "text": json.dumps(body, ensure_ascii=False, indent=2)}]}


def _resolve_local_audio_path(item: dict[str, Any]) -> Path | None:
    candidates: list[str] = []
    if item.get("mac_path"):
        candidates.append(str(item["mac_path"]))
    rel = str(item.get("relative_path") or "").strip()
    if rel:
        candidates.append(rel)
    for c in candidates:
        p = Path(c).expanduser()
        if p.exists() and p.is_file():
            return p
    return None


def _tool_vault_audio_overview(args: dict[str, Any]) -> dict[str, Any]:
    scope_mode = str(args.get("scope_mode") or "all").strip().lower()
    code, body = _api_get("/api/audio/bootstrap", params={"scope_mode": scope_mode})
    if code != 200 or not isinstance(body, dict):
        raise RuntimeError(f"获取智能音频库概览失败 ({_resolve_base_url()}) HTTP {code}")
    return {"content": [{"type": "text", "text": json.dumps(body, ensure_ascii=False, indent=2)}]}


def _tool_vault_audio_search(args: dict[str, Any]) -> dict[str, Any]:
    params: dict[str, Any] = {
        "q": str(args.get("query") or "").strip(),
        "scope_mode": str(args.get("scope_mode") or "all").strip().lower(),
        "semantic": str(bool(args.get("semantic", True))).lower(),
        "page": 1,
        "page_size": max(1, min(50, int(args.get("limit") or 12))),
    }
    if str(args.get("audio_kind") or "").strip() in ("music", "sfx"):
        params["audio_kind"] = str(args["audio_kind"]).strip()
    if str(args.get("category") or "").strip():
        params["category"] = str(args["category"]).strip()
    if str(args.get("bpm_feel") or "").strip():
        params["bpm_feel"] = str(args["bpm_feel"]).strip()
    if args.get("instrumental_only"):
        params["instrumental_only"] = "true"
    if args.get("min_duration") is not None:
        params["min_duration"] = float(args["min_duration"])
    if args.get("max_duration") is not None:
        params["max_duration"] = float(args["max_duration"])

    code, body = _api_get("/api/audio/assets", params=params)
    if code != 200 or not isinstance(body, dict):
        raise RuntimeError(f"音频检索失败 HTTP {code}: {body}")

    items_out = []
    for it in body.get("items") or []:
        items_out.append({
            "id": it.get("id"),
            "audio_kind": it.get("audio_kind"),
            "category": it.get("category"),
            "title_cn": it.get("title_cn"),
            "filename": it.get("filename"),
            "duration": it.get("duration"),
            "bpm_feel": it.get("bpm_feel"),
            "mood": it.get("mood"),
            "summary": it.get("summary"),
            "tags": it.get("tags") or [],
            "scopes": it.get("scopes") or [],
            "source_origin": it.get("source_origin"),
            "mac_path": it.get("mac_path") or "",
            "stream_url": it.get("stream_url") or "",
        })
    return {
        "content": [
            {
                "type": "text",
                "text": json.dumps(
                    {
                        "total": body.get("total", 0),
                        "semantic_hits": body.get("semantic_hits", 0),
                        "items": items_out,
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
            }
        ]
    }


def _tool_vault_stage_audio(args: dict[str, Any]) -> dict[str, Any]:
    raw_ids = args.get("audio_ids") or []
    audio_ids = [int(x) for x in raw_ids]
    if not audio_ids:
        raise ValueError("audio_ids 不能为空")
    target_dir = _is_safe_target_dir(str(args.get("target_dir") or ""))
    target_dir.mkdir(parents=True, exist_ok=True)
    mode = str(args.get("mode") or "copy").strip().lower()
    if mode not in ("copy", "symlink"):
        mode = "copy"
    trim_to_first_mark = bool(args.get("trim_to_first_mark", False))
    rename_map = args.get("rename_map") if isinstance(args.get("rename_map"), dict) else {}

    base = _resolve_base_url()
    staged: list[dict[str, Any]] = []
    used_names: set[str] = set()

    for aid in audio_ids:
        code, body = _api_get(f"/api/audio/assets/{aid}")
        if code != 200 or not isinstance(body, dict) or not body.get("item"):
            raise RuntimeError(f"未找到音频 ID={aid} (HTTP {code})")
        item = body["item"]
        orig_name = str(item.get("filename") or f"audio_{aid}.mp3")
        custom_name = str(rename_map.get(str(aid)) or rename_map.get(aid) or "").strip()
        dst_name = _sanitize_filename(custom_name or orig_name)
        if custom_name and Path(dst_name).suffix == "" and Path(orig_name).suffix:
            dst_name += Path(orig_name).suffix

        stem = Path(dst_name).stem
        suffix = Path(dst_name).suffix or Path(orig_name).suffix
        cand_name = dst_name
        idx = 2
        while cand_name in used_names:
            cand_name = f"{stem}_{idx}{suffix}"
            idx += 1
        used_names.add(cand_name)

        dst_path = target_dir / cand_name
        local_src = _resolve_local_audio_path(item)
        marks = item.get("marks") if isinstance(item.get("marks"), list) else []
        trimmed_range = None

        if trim_to_first_mark and marks:
            first_m = marks[0]
            t_in = float(first_m.get("in", 0.0))
            t_out = float(first_m.get("out", 0.0))
            ffmpeg_bin = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
            if t_out - t_in >= 0.1 and Path(ffmpeg_bin).exists():
                src_input: Path | None = local_src
                tmp_dl = target_dir / f".tmp_audio_{aid}{suffix}"
                try:
                    if src_input is None:
                        with httpx.stream("GET", f"{base}/api/audio/stream/{aid}", timeout=60.0) as resp:
                            if resp.status_code != 200:
                                raise RuntimeError(f"下载音频流失败 HTTP {resp.status_code}")
                            with tmp_dl.open("wb") as fh:
                                for chunk in resp.iter_bytes(65536):
                                    fh.write(chunk)
                        src_input = tmp_dl
                    cmd = [
                        ffmpeg_bin, "-y",
                        "-ss", f"{t_in:.3f}",
                        "-to", f"{t_out:.3f}",
                        "-i", str(src_input),
                        str(dst_path),
                    ]
                    r = subprocess.run(cmd, capture_output=True, text=True, check=False)
                    if r.returncode != 0:
                        raise RuntimeError(f"ffmpeg 裁剪音频失败: {r.stderr[-200:]}")
                    trimmed_range = {"in": t_in, "out": t_out}
                finally:
                    tmp_dl.unlink(missing_ok=True)

        if trimmed_range is None:
            if local_src is not None:
                if mode == "symlink":
                    if dst_path.exists() or dst_path.is_symlink():
                        dst_path.unlink()
                    dst_path.symlink_to(local_src)
                else:
                    shutil.copy2(local_src, dst_path)
            else:
                with httpx.stream("GET", f"{base}/api/audio/stream/{aid}", timeout=60.0) as resp:
                    if resp.status_code != 200:
                        raise RuntimeError(f"下载音频 ID={aid} 失败 HTTP {resp.status_code}")
                    with dst_path.open("wb") as fh:
                        for chunk in resp.iter_bytes(65536):
                            fh.write(chunk)

        staged.append({
            "audio_id": aid,
            "audio_kind": item.get("audio_kind"),
            "category": item.get("category"),
            "title_cn": item.get("title_cn"),
            "filename": cand_name,
            "staged_path": str(dst_path),
            "source_mac_path": str(local_src) if local_src else "",
            "duration": item.get("duration"),
            "trimmed_range": trimmed_range,
        })

    manifest_path = target_dir / "vault_audio_manifest.json"
    existing_entries: list[dict[str, Any]] = []
    if manifest_path.exists():
        try:
            old_data = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(old_data, dict) and isinstance(old_data.get("items"), list):
                existing_entries = old_data["items"]
        except Exception:
            existing_entries = []
    by_file = {e.get("filename"): e for e in existing_entries if isinstance(e, dict) and e.get("filename")}
    for s in staged:
        by_file[s["filename"]] = s
    manifest_path.write_text(json.dumps({"items": list(by_file.values())}, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "content": [
            {
                "type": "text",
                "text": json.dumps(
                    {
                        "ok": True,
                        "target_dir": str(target_dir),
                        "manifest_path": str(manifest_path),
                        "staged_count": len(staged),
                        "staged": staged,
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
            }
        ]
    }


def _tool_vault_get_asset(args: dict[str, Any]) -> dict[str, Any]:
    asset_id = int(args["asset_id"])
    item = _get_asset_detail(asset_id)
    return {"content": [{"type": "text", "text": json.dumps(item, ensure_ascii=False, indent=2)}]}


def _tool_vault_inspect_thumbs(args: dict[str, Any]) -> dict[str, Any]:
    raw_ids = args.get("asset_ids") or []
    asset_ids = [int(x) for x in raw_ids[:6]]
    if not asset_ids:
        raise ValueError("asset_ids 不能为空")
    max_per_asset = max(1, min(3, int(args.get("max_per_asset") or 1)))
    base = _resolve_base_url()

    content_blocks: list[dict[str, Any]] = []
    with httpx.Client(timeout=15.0) as client:
        for aid in asset_ids:
            item = _get_asset_detail(aid)
            caption = (
                f"[ID:{aid}] {item.get('filename', '')} | {item.get('media_type', '')} "
                f"{item.get('width', 0)}x{item.get('height', 0)} ({item.get('duration', 0)}s)\n"
                f"分类/目录: {item.get('category_name', '')} · {item.get('semantic_path', '')}\n"
                f"AI描述: {item.get('summary', '无')}\n"
                f"标签: {', '.join(str(t) for t in (item.get('tags') or []))}\n"
                f"口播: {item.get('voice_note', '') or '无'} | 本地路径: {item.get('mac_path', '') or '需HTTP下载'}"
            )
            content_blocks.append({"type": "text", "text": caption})

            thumb_urls = list(item.get("thumb_urls") or [])[:max_per_asset]
            for tu in thumb_urls:
                full_u = tu if tu.startswith("http") else f"{base}{tu}"
                r = client.get(full_u)
                if r.status_code == 200 and r.content:
                    b64 = base64.b64encode(r.content).decode("ascii")
                    mime = "image/png" if tu.lower().endswith(".png") else "image/jpeg"
                    content_blocks.append({"type": "image", "data": b64, "mimeType": mime})

    return {"content": content_blocks}


def _trim_video_clip(src: Path, dst: Path, t_in: float, t_out: float) -> None:
    ffmpeg_bin = shutil.which("ffmpeg") or ("/opt/homebrew/bin/ffmpeg" if Path("/opt/homebrew/bin/ffmpeg").exists() else "")
    if not ffmpeg_bin:
        raise RuntimeError("未找到 ffmpeg，无法按 marks 裁剪片段")
    dur = max(0.1, float(t_out) - float(t_in))
    cmd = [
        ffmpeg_bin,
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        f"{max(0.0, float(t_in)):.3f}",
        "-i",
        str(src),
        "-t",
        f"{dur:.3f}",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        "-y",
        str(dst),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0 or not dst.exists():
        raise RuntimeError(f"ffmpeg 裁剪失败: {proc.stderr[-240:]}")


def _tool_vault_stage_assets(args: dict[str, Any]) -> dict[str, Any]:
    raw_ids = args.get("asset_ids") or []
    asset_ids = [int(x) for x in raw_ids]
    if not asset_ids:
        raise ValueError("asset_ids 不能为空")

    target_dir = _is_safe_target_dir(str(args.get("target_dir") or ""))
    target_dir.mkdir(parents=True, exist_ok=True)
    mode = str(args.get("mode") or "copy").strip().lower()
    if mode not in ("copy", "symlink"):
        mode = "copy"
    trim_to_first_mark = bool(args.get("trim_to_first_mark", False))
    rename_map = args.get("rename_map") if isinstance(args.get("rename_map"), dict) else {}

    base = _resolve_base_url()
    staged: list[dict[str, Any]] = []
    used_names: set[str] = set()

    for aid in asset_ids:
        item = _get_asset_detail(aid)
        orig_name = str(item.get("filename") or f"asset_{aid}")
        custom_name = str(rename_map.get(str(aid)) or rename_map.get(aid) or "").strip()
        dst_name = _sanitize_filename(custom_name or orig_name)
        if custom_name and Path(dst_name).suffix == "" and Path(orig_name).suffix:
            dst_name += Path(orig_name).suffix

        stem = Path(dst_name).stem
        suffix = Path(dst_name).suffix or Path(orig_name).suffix
        cand_name = dst_name
        idx = 2
        while cand_name in used_names:
            cand_name = f"{stem}_{idx}{suffix}"
            idx += 1
        used_names.add(cand_name)

        dst_path = target_dir / cand_name
        local_src = _resolve_local_source_path(item)
        marks = item.get("marks") if isinstance(item.get("marks"), list) else []
        trimmed_range = None

        if trim_to_first_mark and item.get("media_type") == "video" and marks:
            first_m = marks[0]
            t_in = float(first_m.get("in", 0.0))
            t_out = float(first_m.get("out", 0.0))
            if t_out - t_in >= 0.1:
                if local_src is not None:
                    _trim_video_clip(local_src, dst_path, t_in, t_out)
                else:
                    tmp_dl = target_dir / f".tmp_dl_{aid}{suffix}"
                    try:
                        with httpx.stream("GET", f"{base}/api/media/download/{aid}", timeout=120.0) as resp:
                            if resp.status_code != 200:
                                raise RuntimeError(f"下载失败 HTTP {resp.status_code}")
                            with tmp_dl.open("wb") as fh:
                                for chunk in resp.iter_bytes(65536):
                                    fh.write(chunk)
                        _trim_video_clip(tmp_dl, dst_path, t_in, t_out)
                    finally:
                        tmp_dl.unlink(missing_ok=True)
                trimmed_range = {"in": t_in, "out": t_out}

        if trimmed_range is None:
            if local_src is not None:
                if mode == "symlink":
                    if dst_path.exists() or dst_path.is_symlink():
                        dst_path.unlink()
                    dst_path.symlink_to(local_src)
                else:
                    shutil.copy2(local_src, dst_path)
            else:
                with httpx.stream("GET", f"{base}/api/media/download/{aid}", timeout=120.0) as resp:
                    if resp.status_code != 200:
                        raise RuntimeError(f"下载素材 ID={aid} 失败 HTTP {resp.status_code}")
                    with dst_path.open("wb") as fh:
                        for chunk in resp.iter_bytes(65536):
                            fh.write(chunk)

        staged.append(
            {
                "asset_id": aid,
                "filename": cand_name,
                "staged_path": str(dst_path),
                "source_mac_path": str(local_src) if local_src else "",
                "media_type": item.get("media_type"),
                "width": item.get("width"),
                "height": item.get("height"),
                "duration": item.get("duration"),
                "summary": item.get("summary", ""),
                "tags": item.get("tags", []),
                "trimmed_range": trimmed_range,
            }
        )

    manifest_path = target_dir / "vault_manifest.json"
    existing_entries: list[dict[str, Any]] = []
    if manifest_path.exists():
        try:
            old_data = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(old_data, dict) and isinstance(old_data.get("items"), list):
                existing_entries = old_data["items"]
        except Exception:
            existing_entries = []
    by_file = {e.get("filename"): e for e in existing_entries if isinstance(e, dict) and e.get("filename")}
    for s in staged:
        by_file[s["filename"]] = s
    manifest_path.write_text(
        json.dumps({"items": list(by_file.values())}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    result = {
        "ok": True,
        "target_dir": str(target_dir),
        "manifest_path": str(manifest_path),
        "staged_count": len(staged),
        "staged": staged,
    }
    return {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False, indent=2)}]}


def _tool_vault_rebuild_semantic_index(args: dict[str, Any]) -> dict[str, Any]:
    action = str(args.get("action") or "status").strip().lower()
    force = bool(args.get("force", False))
    if action == "rebuild":
        code, body = _api_post("/api/jobs/rebuild-embeddings", {"force": force})
        if code != 200:
            raise RuntimeError(f"触发语义索引构建失败 HTTP {code}: {body}")
        return {"content": [{"type": "text", "text": json.dumps(body, ensure_ascii=False, indent=2)}]}


def _resolve_local_audio_path(item: dict[str, Any]) -> Path | None:
    candidates: list[str] = []
    if item.get("mac_path"):
        candidates.append(str(item["mac_path"]))
    rel = str(item.get("relative_path") or "").strip()
    if rel:
        candidates.append(rel)
    for c in candidates:
        p = Path(c).expanduser()
        if p.exists() and p.is_file():
            return p
    return None


def _tool_vault_audio_overview(args: dict[str, Any]) -> dict[str, Any]:
    scope_mode = str(args.get("scope_mode") or "all").strip().lower()
    code, body = _api_get("/api/audio/bootstrap", params={"scope_mode": scope_mode})
    if code != 200 or not isinstance(body, dict):
        raise RuntimeError(f"获取智能音频库概览失败 ({_resolve_base_url()}) HTTP {code}")
    return {"content": [{"type": "text", "text": json.dumps(body, ensure_ascii=False, indent=2)}]}


def _tool_vault_audio_search(args: dict[str, Any]) -> dict[str, Any]:
    params: dict[str, Any] = {
        "q": str(args.get("query") or "").strip(),
        "scope_mode": str(args.get("scope_mode") or "all").strip().lower(),
        "semantic": str(bool(args.get("semantic", True))).lower(),
        "page": 1,
        "page_size": max(1, min(50, int(args.get("limit") or 12))),
    }
    if str(args.get("audio_kind") or "").strip() in ("music", "sfx"):
        params["audio_kind"] = str(args["audio_kind"]).strip()
    if str(args.get("category") or "").strip():
        params["category"] = str(args["category"]).strip()
    if str(args.get("bpm_feel") or "").strip():
        params["bpm_feel"] = str(args["bpm_feel"]).strip()
    if args.get("instrumental_only"):
        params["instrumental_only"] = "true"
    if args.get("min_duration") is not None:
        params["min_duration"] = float(args["min_duration"])
    if args.get("max_duration") is not None:
        params["max_duration"] = float(args["max_duration"])

    code, body = _api_get("/api/audio/assets", params=params)
    if code != 200 or not isinstance(body, dict):
        raise RuntimeError(f"音频检索失败 HTTP {code}: {body}")

    items_out = []
    for it in body.get("items") or []:
        items_out.append({
            "id": it.get("id"),
            "audio_kind": it.get("audio_kind"),
            "category": it.get("category"),
            "title_cn": it.get("title_cn"),
            "filename": it.get("filename"),
            "duration": it.get("duration"),
            "bpm_feel": it.get("bpm_feel"),
            "mood": it.get("mood"),
            "summary": it.get("summary"),
            "tags": it.get("tags") or [],
            "scopes": it.get("scopes") or [],
            "source_origin": it.get("source_origin"),
            "mac_path": it.get("mac_path") or "",
            "stream_url": it.get("stream_url") or "",
        })
    return {
        "content": [
            {
                "type": "text",
                "text": json.dumps(
                    {
                        "total": body.get("total", 0),
                        "semantic_hits": body.get("semantic_hits", 0),
                        "items": items_out,
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
            }
        ]
    }


def _tool_vault_stage_audio(args: dict[str, Any]) -> dict[str, Any]:
    raw_ids = args.get("audio_ids") or []
    audio_ids = [int(x) for x in raw_ids]
    if not audio_ids:
        raise ValueError("audio_ids 不能为空")
    target_dir = _is_safe_target_dir(str(args.get("target_dir") or ""))
    target_dir.mkdir(parents=True, exist_ok=True)
    mode = str(args.get("mode") or "copy").strip().lower()
    if mode not in ("copy", "symlink"):
        mode = "copy"
    trim_to_first_mark = bool(args.get("trim_to_first_mark", False))
    rename_map = args.get("rename_map") if isinstance(args.get("rename_map"), dict) else {}

    base = _resolve_base_url()
    staged: list[dict[str, Any]] = []
    used_names: set[str] = set()

    for aid in audio_ids:
        code, body = _api_get(f"/api/audio/assets/{aid}")
        if code != 200 or not isinstance(body, dict) or not body.get("item"):
            raise RuntimeError(f"未找到音频 ID={aid} (HTTP {code})")
        item = body["item"]
        orig_name = str(item.get("filename") or f"audio_{aid}.mp3")
        custom_name = str(rename_map.get(str(aid)) or rename_map.get(aid) or "").strip()
        dst_name = _sanitize_filename(custom_name or orig_name)
        if custom_name and Path(dst_name).suffix == "" and Path(orig_name).suffix:
            dst_name += Path(orig_name).suffix

        stem = Path(dst_name).stem
        suffix = Path(dst_name).suffix or Path(orig_name).suffix
        cand_name = dst_name
        idx = 2
        while cand_name in used_names:
            cand_name = f"{stem}_{idx}{suffix}"
            idx += 1
        used_names.add(cand_name)

        dst_path = target_dir / cand_name
        local_src = _resolve_local_audio_path(item)
        marks = item.get("marks") if isinstance(item.get("marks"), list) else []
        trimmed_range = None

        if trim_to_first_mark and marks:
            first_m = marks[0]
            t_in = float(first_m.get("in", 0.0))
            t_out = float(first_m.get("out", 0.0))
            ffmpeg_bin = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
            if t_out - t_in >= 0.1 and Path(ffmpeg_bin).exists():
                src_input: Path | None = local_src
                tmp_dl = target_dir / f".tmp_audio_{aid}{suffix}"
                try:
                    if src_input is None:
                        with httpx.stream("GET", f"{base}/api/audio/stream/{aid}", timeout=60.0) as resp:
                            if resp.status_code != 200:
                                raise RuntimeError(f"下载音频流失败 HTTP {resp.status_code}")
                            with tmp_dl.open("wb") as fh:
                                for chunk in resp.iter_bytes(65536):
                                    fh.write(chunk)
                        src_input = tmp_dl
                    cmd = [
                        ffmpeg_bin, "-y",
                        "-ss", f"{t_in:.3f}",
                        "-to", f"{t_out:.3f}",
                        "-i", str(src_input),
                        str(dst_path),
                    ]
                    r = subprocess.run(cmd, capture_output=True, text=True, check=False)
                    if r.returncode != 0:
                        raise RuntimeError(f"ffmpeg 裁剪音频失败: {r.stderr[-200:]}")
                    trimmed_range = {"in": t_in, "out": t_out}
                finally:
                    tmp_dl.unlink(missing_ok=True)

        if trimmed_range is None:
            if local_src is not None:
                if mode == "symlink":
                    if dst_path.exists() or dst_path.is_symlink():
                        dst_path.unlink()
                    dst_path.symlink_to(local_src)
                else:
                    shutil.copy2(local_src, dst_path)
            else:
                with httpx.stream("GET", f"{base}/api/audio/stream/{aid}", timeout=60.0) as resp:
                    if resp.status_code != 200:
                        raise RuntimeError(f"下载音频 ID={aid} 失败 HTTP {resp.status_code}")
                    with dst_path.open("wb") as fh:
                        for chunk in resp.iter_bytes(65536):
                            fh.write(chunk)

        staged.append({
            "audio_id": aid,
            "audio_kind": item.get("audio_kind"),
            "category": item.get("category"),
            "title_cn": item.get("title_cn"),
            "filename": cand_name,
            "staged_path": str(dst_path),
            "source_mac_path": str(local_src) if local_src else "",
            "duration": item.get("duration"),
            "trimmed_range": trimmed_range,
        })

    manifest_path = target_dir / "vault_audio_manifest.json"
    existing_entries: list[dict[str, Any]] = []
    if manifest_path.exists():
        try:
            old_data = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(old_data, dict) and isinstance(old_data.get("items"), list):
                existing_entries = old_data["items"]
        except Exception:
            existing_entries = []
    by_file = {e.get("filename"): e for e in existing_entries if isinstance(e, dict) and e.get("filename")}
    for s in staged:
        by_file[s["filename"]] = s
    manifest_path.write_text(json.dumps({"items": list(by_file.values())}, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "content": [
            {
                "type": "text",
                "text": json.dumps(
                    {
                        "ok": True,
                        "target_dir": str(target_dir),
                        "manifest_path": str(manifest_path),
                        "staged_count": len(staged),
                        "staged": staged,
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
            }
        ]
    }
    code, body = _api_get("/api/semantic/status")
    if code != 200:
        raise RuntimeError(f"获取语义索引状态失败 HTTP {code}: {body}")
    return {"content": [{"type": "text", "text": json.dumps(body, ensure_ascii=False, indent=2)}]}


def _resolve_local_audio_path(item: dict[str, Any]) -> Path | None:
    candidates: list[str] = []
    if item.get("mac_path"):
        candidates.append(str(item["mac_path"]))
    rel = str(item.get("relative_path") or "").strip()
    if rel:
        candidates.append(rel)
    for c in candidates:
        p = Path(c).expanduser()
        if p.exists() and p.is_file():
            return p
    return None


def _tool_vault_audio_overview(args: dict[str, Any]) -> dict[str, Any]:
    scope_mode = str(args.get("scope_mode") or "all").strip().lower()
    code, body = _api_get("/api/audio/bootstrap", params={"scope_mode": scope_mode})
    if code != 200 or not isinstance(body, dict):
        raise RuntimeError(f"获取智能音频库概览失败 ({_resolve_base_url()}) HTTP {code}")
    return {"content": [{"type": "text", "text": json.dumps(body, ensure_ascii=False, indent=2)}]}


def _tool_vault_audio_search(args: dict[str, Any]) -> dict[str, Any]:
    params: dict[str, Any] = {
        "q": str(args.get("query") or "").strip(),
        "scope_mode": str(args.get("scope_mode") or "all").strip().lower(),
        "semantic": str(bool(args.get("semantic", True))).lower(),
        "page": 1,
        "page_size": max(1, min(50, int(args.get("limit") or 12))),
    }
    if str(args.get("audio_kind") or "").strip() in ("music", "sfx"):
        params["audio_kind"] = str(args["audio_kind"]).strip()
    if str(args.get("category") or "").strip():
        params["category"] = str(args["category"]).strip()
    if str(args.get("bpm_feel") or "").strip():
        params["bpm_feel"] = str(args["bpm_feel"]).strip()
    if args.get("instrumental_only"):
        params["instrumental_only"] = "true"
    if args.get("min_duration") is not None:
        params["min_duration"] = float(args["min_duration"])
    if args.get("max_duration") is not None:
        params["max_duration"] = float(args["max_duration"])

    code, body = _api_get("/api/audio/assets", params=params)
    if code != 200 or not isinstance(body, dict):
        raise RuntimeError(f"音频检索失败 HTTP {code}: {body}")

    items_out = []
    for it in body.get("items") or []:
        items_out.append({
            "id": it.get("id"),
            "audio_kind": it.get("audio_kind"),
            "category": it.get("category"),
            "title_cn": it.get("title_cn"),
            "filename": it.get("filename"),
            "duration": it.get("duration"),
            "bpm_feel": it.get("bpm_feel"),
            "mood": it.get("mood"),
            "summary": it.get("summary"),
            "tags": it.get("tags") or [],
            "scopes": it.get("scopes") or [],
            "source_origin": it.get("source_origin"),
            "mac_path": it.get("mac_path") or "",
            "stream_url": it.get("stream_url") or "",
        })
    return {
        "content": [
            {
                "type": "text",
                "text": json.dumps(
                    {
                        "total": body.get("total", 0),
                        "semantic_hits": body.get("semantic_hits", 0),
                        "items": items_out,
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
            }
        ]
    }


def _tool_vault_stage_audio(args: dict[str, Any]) -> dict[str, Any]:
    raw_ids = args.get("audio_ids") or []
    audio_ids = [int(x) for x in raw_ids]
    if not audio_ids:
        raise ValueError("audio_ids 不能为空")
    target_dir = _is_safe_target_dir(str(args.get("target_dir") or ""))
    target_dir.mkdir(parents=True, exist_ok=True)
    mode = str(args.get("mode") or "copy").strip().lower()
    if mode not in ("copy", "symlink"):
        mode = "copy"
    trim_to_first_mark = bool(args.get("trim_to_first_mark", False))
    rename_map = args.get("rename_map") if isinstance(args.get("rename_map"), dict) else {}

    base = _resolve_base_url()
    staged: list[dict[str, Any]] = []
    used_names: set[str] = set()

    for aid in audio_ids:
        code, body = _api_get(f"/api/audio/assets/{aid}")
        if code != 200 or not isinstance(body, dict) or not body.get("item"):
            raise RuntimeError(f"未找到音频 ID={aid} (HTTP {code})")
        item = body["item"]
        orig_name = str(item.get("filename") or f"audio_{aid}.mp3")
        custom_name = str(rename_map.get(str(aid)) or rename_map.get(aid) or "").strip()
        dst_name = _sanitize_filename(custom_name or orig_name)
        if custom_name and Path(dst_name).suffix == "" and Path(orig_name).suffix:
            dst_name += Path(orig_name).suffix

        stem = Path(dst_name).stem
        suffix = Path(dst_name).suffix or Path(orig_name).suffix
        cand_name = dst_name
        idx = 2
        while cand_name in used_names:
            cand_name = f"{stem}_{idx}{suffix}"
            idx += 1
        used_names.add(cand_name)

        dst_path = target_dir / cand_name
        local_src = _resolve_local_audio_path(item)
        marks = item.get("marks") if isinstance(item.get("marks"), list) else []
        trimmed_range = None

        if trim_to_first_mark and marks:
            first_m = marks[0]
            t_in = float(first_m.get("in", 0.0))
            t_out = float(first_m.get("out", 0.0))
            ffmpeg_bin = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
            if t_out - t_in >= 0.1 and Path(ffmpeg_bin).exists():
                src_input: Path | None = local_src
                tmp_dl = target_dir / f".tmp_audio_{aid}{suffix}"
                try:
                    if src_input is None:
                        with httpx.stream("GET", f"{base}/api/audio/stream/{aid}", timeout=60.0) as resp:
                            if resp.status_code != 200:
                                raise RuntimeError(f"下载音频流失败 HTTP {resp.status_code}")
                            with tmp_dl.open("wb") as fh:
                                for chunk in resp.iter_bytes(65536):
                                    fh.write(chunk)
                        src_input = tmp_dl
                    cmd = [
                        ffmpeg_bin, "-y",
                        "-ss", f"{t_in:.3f}",
                        "-to", f"{t_out:.3f}",
                        "-i", str(src_input),
                        str(dst_path),
                    ]
                    r = subprocess.run(cmd, capture_output=True, text=True, check=False)
                    if r.returncode != 0:
                        raise RuntimeError(f"ffmpeg 裁剪音频失败: {r.stderr[-200:]}")
                    trimmed_range = {"in": t_in, "out": t_out}
                finally:
                    tmp_dl.unlink(missing_ok=True)

        if trimmed_range is None:
            if local_src is not None:
                if mode == "symlink":
                    if dst_path.exists() or dst_path.is_symlink():
                        dst_path.unlink()
                    dst_path.symlink_to(local_src)
                else:
                    shutil.copy2(local_src, dst_path)
            else:
                with httpx.stream("GET", f"{base}/api/audio/stream/{aid}", timeout=60.0) as resp:
                    if resp.status_code != 200:
                        raise RuntimeError(f"下载音频 ID={aid} 失败 HTTP {resp.status_code}")
                    with dst_path.open("wb") as fh:
                        for chunk in resp.iter_bytes(65536):
                            fh.write(chunk)

        staged.append({
            "audio_id": aid,
            "audio_kind": item.get("audio_kind"),
            "category": item.get("category"),
            "title_cn": item.get("title_cn"),
            "filename": cand_name,
            "staged_path": str(dst_path),
            "source_mac_path": str(local_src) if local_src else "",
            "duration": item.get("duration"),
            "trimmed_range": trimmed_range,
        })

    manifest_path = target_dir / "vault_audio_manifest.json"
    existing_entries: list[dict[str, Any]] = []
    if manifest_path.exists():
        try:
            old_data = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(old_data, dict) and isinstance(old_data.get("items"), list):
                existing_entries = old_data["items"]
        except Exception:
            existing_entries = []
    by_file = {e.get("filename"): e for e in existing_entries if isinstance(e, dict) and e.get("filename")}
    for s in staged:
        by_file[s["filename"]] = s
    manifest_path.write_text(json.dumps({"items": list(by_file.values())}, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "content": [
            {
                "type": "text",
                "text": json.dumps(
                    {
                        "ok": True,
                        "target_dir": str(target_dir),
                        "manifest_path": str(manifest_path),
                        "staged_count": len(staged),
                        "staged": staged,
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
            }
        ]
    }


TOOLS: list[dict[str, Any]] = [
    {
        "name": "vault_overview",
        "description": f"Get an overview of {SITE_LABEL}: total counts, category slugs, semantic vector coverage, and top directories.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "vault_search",
        "description": f"Search {SITE_LABEL} using hybrid FTS5 lexical + semantic vector search across filenames, paths, AI visual summaries, tags, spoken voice notes, and user notes.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Natural language intent or keywords, e.g. '城市夜景航拍延时' or '极简风格海边空镜'"},
                "category_slug": {"type": "string", "description": "Optional category slug (call vault_overview first to see exact category_slug values for this vault)"},
                "media_type": {"type": "string", "enum": ["video", "image"], "description": "Filter by video or image"},
                "broll_only": {"type": "boolean", "description": "If true, exclude talking-head A-roll clips"},
                "favorite_only": {"type": "boolean", "description": "If true, only starred favorites"},
                "tag": {"type": "string", "description": "Optional exact tag filter"},
                "dir_level1": {"type": "string", "description": "Optional top-level semantic directory filter"},
                "aspect": {"type": "string", "enum": ["landscape", "portrait", "square", "long_scroll"], "description": "Optional aspect ratio filter"},
                "min_duration": {"type": "number", "description": "Minimum video duration in seconds"},
                "max_duration": {"type": "number", "description": "Maximum video duration in seconds"},
                "semantic": {"type": "boolean", "default": True, "description": "Enable semantic vector matching alongside lexical search"},
                "limit": {"type": "integer", "default": 12, "minimum": 1, "maximum": 50},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "vault_get_asset",
        "description": f"Fetch full metadata for a single {SITE_LABEL} asset ID, including marks (I/O ranges), voice_note, summary, tags, and Mac local path.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "asset_id": {"type": "integer", "description": "Numeric asset ID"},
            },
            "required": ["asset_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "vault_inspect_thumbs",
        "description": f"Fetch thumbnail images for 1 to 6 candidate {SITE_LABEL} asset IDs so the agent can visually inspect composition, clarity, and legibility before staging.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "asset_ids": {
                    "type": "array",
                    "items": {"type": "integer"},
                    "minItems": 1,
                    "maxItems": 6,
                    "description": "List of asset IDs to visually inspect",
                },
                "max_per_asset": {"type": "integer", "default": 1, "minimum": 1, "maximum": 3},
            },
            "required": ["asset_ids"],
            "additionalProperties": False,
        },
    },
    {
        "name": "vault_stage_assets",
        "description": f"Copy or symlink selected {SITE_LABEL} assets directly into a target shot directory (such as <shot_dir>/assets/) and record vault_manifest.json.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "asset_ids": {
                    "type": "array",
                    "items": {"type": "integer"},
                    "minItems": 1,
                    "description": "Asset IDs to stage into target_dir",
                },
                "target_dir": {"type": "string", "description": "Absolute target directory path (e.g. /Users/you/Movies/shot01/assets)"},
                "mode": {"type": "string", "enum": ["copy", "symlink"], "default": "copy"},
                "rename_map": {
                    "type": "object",
                    "additionalProperties": {"type": "string"},
                    "description": "Optional map of asset_id (string) -> desired filename",
                },
                "trim_to_first_mark": {
                    "type": "boolean",
                    "default": False,
                    "description": "If true and the video asset has saved I/O marks, trim to its first [in, out] range via ffmpeg",
                },
            },
            "required": ["asset_ids", "target_dir"],
            "additionalProperties": False,
        },
    },
    {
        "name": "vault_rebuild_semantic_index",
        "description": f"Check semantic embedding coverage or trigger incremental embedding index build on {SITE_LABEL}.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["status", "rebuild"], "default": "status"},
                "force": {"type": "boolean", "default": False},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "vault_audio_overview",
        "description": f"Get an overview of the Smart Audio Vault (music & SFX taxonomy counts, origins, and storage status) linked with {SITE_LABEL}.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "scope_mode": {"type": "string", "enum": ["all", "common"], "default": "all"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "vault_audio_search",
        "description": f"Search BGM music and SFX sound effects in {SITE_LABEL} Smart Audio Vault using hybrid lexical + semantic search.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Chinese/English description of mood, instrument, or SFX, e.g. '古琴空灵铺底' or '清脆转场嗖声'"},
                "audio_kind": {"type": "string", "enum": ["music", "sfx"], "description": "Filter by background music or sound effect"},
                "category": {"type": "string", "description": "Exact standard 10+10 taxonomy category name"},
                "scope_mode": {"type": "string", "enum": ["all", "common"], "default": "all"},
                "bpm_feel": {"type": "string", "enum": ["慢速", "中速", "快速"]},
                "instrumental_only": {"type": "boolean", "default": False},
                "min_duration": {"type": "number"},
                "max_duration": {"type": "number"},
                "semantic": {"type": "boolean", "default": True},
                "limit": {"type": "integer", "default": 12, "minimum": 1, "maximum": 50},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "vault_stage_audio",
        "description": f"Copy or symlink selected music/SFX audio files from {SITE_LABEL} Smart Audio Vault into a target shot or edit directory (e.g. <shot_dir>/assets/sfx/).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "audio_ids": {"type": "array", "items": {"type": "integer"}, "minItems": 1},
                "target_dir": {"type": "string", "description": "Absolute target directory path"},
                "mode": {"type": "string", "enum": ["copy", "symlink"], "default": "copy"},
                "rename_map": {"type": "object", "additionalProperties": {"type": "string"}},
                "trim_to_first_mark": {"type": "boolean", "default": False},
            },
            "required": ["audio_ids", "target_dir"],
            "additionalProperties": False,
        },
    },
]

TOOL_HANDLERS = {
    "vault_overview": _tool_vault_overview,
    "vault_search": _tool_vault_search,
    "vault_get_asset": _tool_vault_get_asset,
    "vault_inspect_thumbs": _tool_vault_inspect_thumbs,
    "vault_stage_assets": _tool_vault_stage_assets,
    "vault_rebuild_semantic_index": _tool_vault_rebuild_semantic_index,
    "vault_audio_overview": _tool_vault_audio_overview,
    "vault_audio_search": _tool_vault_audio_search,
    "vault_stage_audio": _tool_vault_stage_audio,
}


def _send_response(req_id: Any, result: Any = None, error: dict[str, Any] | None = None) -> None:
    msg: dict[str, Any] = {"jsonrpc": "2.0", "id": req_id}
    if error is not None:
        msg["error"] = error
    else:
        msg["result"] = result if result is not None else {}
    sys.stdout.write(json.dumps(msg, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def handle_message(msg: dict[str, Any]) -> None:
    req_id = msg.get("id")
    method = str(msg.get("method") or "")
    params = msg.get("params") if isinstance(msg.get("params"), dict) else {}

    # Notifications have no id and expect no reply
    if req_id is None:
        return

    if method == "initialize":
        client_ver = str(params.get("protocolVersion") or "2024-11-05")
        _send_response(
            req_id,
            result={
                "protocolVersion": client_ver,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
            },
        )
        return

    if method == "ping":
        _send_response(req_id, result={})
        return

    if method == "tools/list":
        _send_response(req_id, result={"tools": TOOLS})
        return

    if method == "tools/call":
        tname = str(params.get("name") or "")
        targs = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        handler = TOOL_HANDLERS.get(tname)
        if not handler:
            _send_response(req_id, error={"code": -32601, "message": f"Unknown tool: {tname}"})
            return
        try:
            res = handler(targs)
            _send_response(req_id, result=res)
        except Exception as exc:
            _log(f"tool {tname} failed: {exc}")
            _send_response(
                req_id,
                result={
                    "isError": True,
                    "content": [{"type": "text", "text": f"Error executing {tname}: {exc}"}],
                },
            )
        return

    _send_response(req_id, error={"code": -32601, "message": f"Method not found: {method}"})


def main() -> None:
    for line in sys.stdin:
        raw = line.strip()
        if not raw:
            continue
        try:
            msg = json.loads(raw)
        except json.JSONDecodeError as exc:
            _log(f"Invalid JSON input: {exc}")
            continue
        if isinstance(msg, dict):
            handle_message(msg)


if __name__ == "__main__":
    main()
