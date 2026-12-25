from __future__ import annotations

import asyncio
import json
import logging
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from asr import detect_asr_engine
from audio_vault import (
    AUDIO_EXTENSIONS,
    analyze_audio_file_with_ai,
    archive_audio_into_vault,
    cancel_online_download_task,
    chat_generate_music,
    commit_ai_draft_to_vault,
    decode_audio_row,
    delete_audio_asset,
    delete_ai_draft,
    digest_script_for_music_studio,
    download_and_archive_online_audio,
    extract_script_document_text,
    fetch_openverse_waveform_peaks,
    generate_music_with_lyria,
    get_ai_draft_meta_path,
    get_ai_ephemeral_cache_stats,
    get_audio_bootstrap_data,
    get_online_download_task_status,
    get_online_preview_cache_paths,
    get_audio_vault_scan_status,
    import_local_audio_files,
    start_audio_vault_scan_task,
    init_audio_db,
    load_ai_draft,
    plan_music_from_script,
    prune_online_preview_cache,
    rebuild_audio_embeddings_batch,
    resolve_audio_host_path,
    search_audio_assets,
    search_online_opensource_audio,
    start_online_download_task,
    studio_compose_music_turn,
    sweep_ai_ephemeral_caches,
    update_audio_asset,
    validate_online_audio_url,
)
from packaging import (
    ai_auto_score_packaging,
    ai_spot_visual_sfx,
    ai_suggest_for_range,
    build_packaging_fcpxml,
    clear_packaging_projects,
    delete_packaging_project,
    get_packaging_ai_cache_dir,
    get_packaging_project,
    list_packaging_projects,
    save_packaging_project,
    stage_draft_to_packaging_cache,
)
from client_helper import (
    build_fcpxml_for_assets,
    build_mac_helper_install_sh,
    build_mac_helper_installer_zip,
    check_local_environment,
    get_install_status,
    import_media_into_fcp,
    load_helper_config,
    resolve_target_file,
    start_client_install,
)
from config import (
    DEFAULT_AI_PROMPTS,
    deep_merge,
    get_audio_vault_root,
    get_branding_dir,
    get_cache_dirs,
    get_data_dir,
    get_mounts,
    is_allowed_local_media_path,
    load_config,
    map_mac_to_mount,
    resolve_asset_host_path,
    safe_join_under,
    save_config_updates,
    translate_incoming_path_for_host,
)
from edition_defaults import APP_NAME, DEFAULT_SITE
from updater import (
    apply_hot_update,
    check_for_updates,
    get_active_app_dir_for_restart,
    get_current_version,
    get_running_version,
    get_staged_version,
)
from db import (
    checkpoint_wal,
    decode_asset_row,
    extract_semantic_path,
    get_ai_usage_summary,
    get_connection,
    get_runtime_config,
    get_setting,
    init_db,
    list_categories,
    record_ai_usage,
    reset_ai_usage,
    set_setting,
    sync_asset_fts,
    utc_now_iso,
)
from jobs import job_manager
from models_api import (
    get_ai_client,
    get_model_pricing,
    list_available_models,
    probe_callable_models,
    redact_secrets,
)
from semantic import (
    get_semantic_status,
    rebuild_embeddings,
    refresh_asset_embedding_async,
    semantic_rank_candidates,
    should_run_semantic_query,
)
from scanner import (
    HAS_PIL,
    HAS_PROCESSING_LIBS,
    _resolve_ext_type,
    batch_retry_ai,
    batch_run_asr,
    build_scroll_ai_sheet,
    clear_all_proxies,
    clear_tmp_cache,
    clear_whisper_cache,
    delete_asset_proxy,
    enforce_proxy_lru_limit,
    generate_proxy_video,
    get_cache_stats,
    import_selected_paths,
    make_asset_uid,
    purge_all_rejected,
    purge_assets_from_vault,
    rebuild_category_thumbs,
    reconcile_missing_assets,
    run_ai_vision_for_existing_asset,
    save_display_thumb,
)

APP_DIR = Path(__file__).resolve().parent
STATIC_DIR = APP_DIR / "static"
logger = logging.getLogger("mediavault")


def _run_reconcile_sync() -> dict[str, Any]:
    conn, cfg = _open_db()
    try:
        return reconcile_missing_assets(conn, cfg, allow_large_purge=False)
    finally:
        conn.close()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    cfg = load_config()
    conn = init_db(cfg)
    conn.close()

    async def _missing_sync_loop() -> None:
        try:
            await asyncio.sleep(30)
            while True:
                try:
                    res = await run_in_threadpool(_run_reconcile_sync)
                    if res.get("purged_count"):
                        logger.info(
                            "Auto-reconciled %s missing assets (freed %s bytes)",
                            res.get("purged_count"),
                            res.get("freed_bytes"),
                        )
                    if res.get("aborted_mounts"):
                        logger.warning("Auto-reconcile paused on mounts: %s", res.get("aborted_mounts"))
                except Exception as exc:
                    logger.warning("Auto-reconcile skipped due to error: %s", exc)
                await asyncio.sleep(300)
        except asyncio.CancelledError:
            return

    async def _cache_sweep_loop() -> None:
        try:
            await asyncio.sleep(20)
            while True:
                try:
                    c_cfg = load_config().get("packaging_plugin") or {}
                    sweep_res = await run_in_threadpool(
                        sweep_ai_ephemeral_caches,
                        False,
                        int(c_cfg.get("auto_cache_cleanup_hours") or 12),
                        int(c_cfg.get("max_cache_mb") or 400),
                    )
                    if sweep_res.get("removed_files"):
                        logger.info(
                            "Auto-swept %s ephemeral AI cache files (freed %s bytes)",
                            sweep_res.get("removed_files"),
                            sweep_res.get("freed_bytes"),
                        )
                except Exception as exc:
                    logger.warning("Ephemeral AI cache sweep skipped: %s", exc)
                await asyncio.sleep(1800)
        except asyncio.CancelledError:
            return

    sync_task = asyncio.create_task(_missing_sync_loop())
    sweep_task = asyncio.create_task(_cache_sweep_loop())
    try:
        yield
    finally:
        sync_task.cancel()
        sweep_task.cancel()
        for t in (sync_task, sweep_task):
            try:
                await t
            except asyncio.CancelledError:
                pass


app = FastAPI(title="虚空光影智能素材检索工具 · MediaVault", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def _no_cache_static_code(request: Request, call_next):
    resp = await call_next(request)
    p = request.url.path
    if p == "/" or (p.startswith("/static/") and p.endswith((".js", ".css", ".html"))):
        resp.headers["Cache-Control"] = "no-cache, must-revalidate"
    return resp


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def _open_db():
    cfg = load_config()
    conn = get_connection(cfg)
    runtime_cfg = get_runtime_config(conn, cfg)
    return conn, runtime_cfg


def _slugify(name: str, fallback: str = "cat") -> str:
    ascii_part = re.sub(r"[^a-zA-Z0-9]+", "_", name).strip("_").lower()
    if ascii_part:
        return ascii_part[:32]
    import hashlib

    return f"{fallback}_{hashlib.sha1(name.encode('utf-8')).hexdigest()[:8]}"


def _mask_key(key: str) -> str:
    k = (key or "").strip()
    if not k:
        return ""
    if len(k) <= 8:
        return "*" * len(k)
    return f"{k[:4]}...{k[-4:]}"


class CategoryPayload(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)
    slug: str | None = None
    description: str = ""
    folder_match: str = ""
    scan_videos: bool = True
    scan_images: bool = False
    scan_mode: str = "deep"
    thumb_mode: str = "single"
    thumb_count: int = 1
    enable_proxy: bool = True
    enable_ai: bool = True
    ai_prompt_hint: str = ""
    enable_quality_check: bool = False
    sort_order: int = 100


class CategoryReorderPayload(BaseModel):
    category_ids: list[int]


class AssetPatchPayload(BaseModel):
    category_id: int | None = None
    status: str | None = None
    is_broll: bool | None = None
    is_favorite: bool | None = None
    rating: int | None = Field(default=None, ge=0, le=5)
    user_notes: str | None = None
    tags: list[str] | None = None
    summary: str | None = None
    marks: list[dict[str, Any]] | None = None


def _clean_marks(raw: list[dict[str, Any]] | None, duration: float) -> list[dict[str, float]]:
    """Sanitize browser I/O range marks: sorted, non-overlapping-safe, clamped to clip duration."""
    out: list[dict[str, float]] = []
    for m in raw or []:
        try:
            a = round(max(0.0, float(m.get("in"))), 3)
            b = round(float(m.get("out")), 3)
        except (TypeError, ValueError):
            continue
        if duration > 0:
            b = min(b, round(duration, 3))
        if b - a >= 0.04:
            out.append({"in": a, "out": b})
    out.sort(key=lambda x: x["in"])
    return out[:50]


class BatchStatusPayload(BaseModel):
    asset_ids: list[int]
    status: str


class BatchActionPayload(BaseModel):
    asset_ids: list[int]
    action: str
    category_id: int | None = None


class ProxyActionPayload(BaseModel):
    asset_ids: list[int]
    force: bool = True


class ThumbCandidatesPayload(BaseModel):
    asset_ids: list[int] | None = None


def _cleanup_asset_thumb_files(
    cfg: dict[str, Any],
    uid: str,
    old_thumb_paths_json: str = "[]",
    keep_rel_paths: set[str] | None = None,
) -> int:
    """Remove old thumbnail cache files for an asset (both DB-listed and {uid}_t*.jpg globs)."""
    data_dir = get_data_dir(cfg)
    cache_root = get_cache_dirs(cfg)["root"].resolve()
    thumbs_dir = get_cache_dirs(cfg)["thumbnails"]
    keep_set = {p.lstrip("/") for p in (keep_rel_paths or set()) if p}
    removed = 0

    try:
        old_list = json.loads(old_thumb_paths_json or "[]")
    except Exception:
        old_list = []

    for rel in old_list:
        srel = str(rel or "").strip().lstrip("/")
        if not srel or srel in keep_set:
            continue
        try:
            fp = safe_join_under(cache_root, srel.removeprefix("cache/"))
            if fp.exists() and fp.is_file():
                fp.unlink(missing_ok=True)
                removed += 1
        except (PermissionError, OSError):
            pass

    if uid and thumbs_dir.exists():
        for cand in thumbs_dir.glob(f"{uid}_t*.jpg"):
            rel_cand = f"cache/thumbnails/{cand.name}"
            if rel_cand in keep_set:
                continue
            try:
                cand.unlink(missing_ok=True)
                removed += 1
            except OSError:
                pass
    return removed


class SettingsPayload(BaseModel):
    ai: dict[str, Any] | None = None
    asr: dict[str, Any] | None = None
    scanner: dict[str, Any] | None = None
    paths: dict[str, Any] | None = None
    storage: dict[str, Any] | None = None
    mac_helper: dict[str, Any] | None = None
    site: dict[str, Any] | None = None
    audio_plugin: dict[str, Any] | None = None
    packaging_plugin: dict[str, Any] | None = None


class RetryAiPayload(BaseModel):
    asset_ids: list[int] | None = None
    force: bool = False


class RunAsrPayload(BaseModel):
    asset_ids: list[int] | None = None
    force: bool = False


class RebuildEmbeddingsPayload(BaseModel):
    asset_ids: list[int] | None = None
    force: bool = False


class AiChatPayload(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    history: list[dict[str, str]] = Field(default_factory=list)


class HelperRegisterPayload(BaseModel):
    helper_id: str
    hostname: str = ""
    os_name: str = ""
    arch: str = ""
    env: dict[str, Any] = Field(default_factory=dict)


class ImportPathsPayload(BaseModel):
    category_id: int
    paths: list[str]
    subfolder: str = ""
    enable_proxy: bool | None = None
    enable_ai: bool | None = None
    force: bool = False


class ModelsProbePayload(BaseModel):
    ai: dict[str, Any] | None = None


def _apply_status_filter(where: list[str], params: list[Any], status: str, alias: str = "") -> None:
    """Apply asset workflow status filter."""
    p = f"{alias}." if alias else ""
    st = (status or "").strip()
    if st in ("approved", "pending_review", "rejected"):
        where.append(f"{p}status = ?")
        params.append(st)
    elif st and st != "all":
        where.append(f"{p}status = ?")
        params.append(st)


@app.get("/")
def serve_index() -> HTMLResponse:
    index_path = STATIC_DIR / "index.html"
    html = index_path.read_text(encoding="utf-8")
    js_ver = int((STATIC_DIR / "app.js").stat().st_mtime)
    css_ver = int((STATIC_DIR / "styles.css").stat().st_mtime)
    html = html.replace('href="/static/styles.css"', f'href="/static/styles.css?v={css_ver}"')
    html = html.replace('src="/static/app.js"', f'src="/static/app.js?v={js_ver}"')
    return HTMLResponse(
        content=html,
        headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
    )


@app.get("/audio")
def serve_audio_page() -> HTMLResponse:
    audio_html = STATIC_DIR / "audio.html"
    if not audio_html.exists():
        raise HTTPException(status_code=404, detail="智能音频库前端页面尚未部署")
    html = audio_html.read_text(encoding="utf-8")
    css_ver = int((STATIC_DIR / "styles.css").stat().st_mtime)
    js_path = STATIC_DIR / "audio.js"
    js_ver = int(js_path.stat().st_mtime) if js_path.exists() else css_ver
    html = html.replace('href="/static/styles.css"', f'href="/static/styles.css?v={css_ver}"')
    html = html.replace('src="/static/audio.js"', f'src="/static/audio.js?v={js_ver}"')
    return HTMLResponse(
        content=html,
        headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
    )


@app.get("/packaging")
def serve_packaging_page() -> HTMLResponse:
    pkg_html = STATIC_DIR / "packaging.html"
    if not pkg_html.exists():
        raise HTTPException(status_code=404, detail="AI 智能包装工作台页面尚未部署")
    html = pkg_html.read_text(encoding="utf-8")
    css_ver = int((STATIC_DIR / "styles.css").stat().st_mtime)
    js_path = STATIC_DIR / "packaging.js"
    js_ver = int(js_path.stat().st_mtime) if js_path.exists() else css_ver
    html = html.replace('href="/static/styles.css"', f'href="/static/styles.css?v={css_ver}"')
    html = html.replace('src="/static/packaging.js"', f'src="/static/packaging.js?v={js_ver}"')
    return HTMLResponse(
        content=html,
        headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
    )


@app.get("/favicon.ico")
def serve_favicon() -> FileResponse:
    return FileResponse(str(STATIC_DIR / "assets/favicon.png"), media_type="image/png")


@app.get("/health")
@app.get("/api/health")
def api_health() -> dict[str, Any]:
    conn, cfg = _open_db()
    try:
        conn.execute("SELECT 1").fetchone()
        return {
            "status": "ok",
            "db_ok": True,
            "pid": os.getpid(),
            "site": cfg.get("site", {}).get("name", DEFAULT_SITE["name"]),
            "version": get_running_version(),
            "staged_version": get_staged_version(),
            "root_mode": cfg.get("paths", {}).get("active_root_mode", "mac"),
        }
    finally:
        conn.close()


def _compute_sync_pulse(conn: Any) -> dict[str, Any]:
    """Compute a lightweight deterministic signature for cross-client live sync."""
    row = conn.execute(
        """
        SELECT
            COUNT(*) AS total_count,
            COALESCE(SUM(CASE WHEN needs_processing = 1 AND status != 'rejected' THEN 1 ELSE 0 END), 0) AS relay_pending_count,
            COALESCE(MAX(id), 0) AS max_id,
            COALESCE(MAX(updated_at), '') AS last_updated_at
        FROM media_assets
        WHERE is_missing = 0
        """
    ).fetchone()
    total_count = int(row["total_count"] or 0) if row else 0
    relay_cnt = int(row["relay_pending_count"] or 0) if row else 0
    max_id = int(row["max_id"] or 0) if row else 0
    last_upd = str(row["last_updated_at"] or "") if row else ""
    return {
        "total_count": total_count,
        "relay_pending_count": relay_cnt,
        "max_id": max_id,
        "last_updated_at": last_upd,
        "signature": f"{total_count}:{relay_cnt}:{max_id}:{last_upd}",
    }


@app.get("/api/bootstrap")
def api_bootstrap() -> dict[str, Any]:
    conn, cfg = _open_db()
    try:
        categories = list_categories(conn, with_counts=True)
        row = conn.execute(
            """
            SELECT
                COUNT(*) AS total_assets,
                COALESCE(SUM(CASE WHEN media_type = 'video' AND status != 'rejected' THEN 1 ELSE 0 END), 0) AS video_count,
                COALESCE(SUM(CASE WHEN media_type = 'image' AND status != 'rejected' THEN 1 ELSE 0 END), 0) AS image_count,
                COALESCE(SUM(CASE WHEN status = 'approved' AND needs_processing = 0 THEN 1 ELSE 0 END), 0) AS approved_count,
                COALESCE(SUM(CASE WHEN status = 'pending_review' AND needs_processing = 0 THEN 1 ELSE 0 END), 0) AS pending_count,
                COALESCE(SUM(CASE WHEN status = 'rejected' THEN 1 ELSE 0 END), 0) AS rejected_count,
                COALESCE(SUM(CASE WHEN status != 'rejected' AND is_favorite = 1 THEN 1 ELSE 0 END), 0) AS favorite_count,
                COALESCE(SUM(CASE WHEN status != 'rejected' AND TRIM(user_notes) != '' THEN 1 ELSE 0 END), 0) AS notes_count,
                COALESCE(SUM(CASE WHEN proxy_path != '' THEN 1 ELSE 0 END), 0) AS proxy_count,
                COALESCE(SUM(CASE WHEN needs_processing = 1 AND status != 'rejected' THEN 1 ELSE 0 END), 0) AS relay_pending_count,
                COALESCE(SUM(CASE WHEN status != 'rejected' AND ai_status = 'failed' THEN 1 ELSE 0 END), 0) AS ai_failed_count,
                COALESCE(SUM(CASE WHEN status != 'rejected' AND ai_status = 'pending' THEN 1 ELSE 0 END), 0) AS ai_pending_count,
                COALESCE(SUM(CASE WHEN media_type = 'video' AND status != 'rejected' AND voice_verdict IN ('', 'skipped') THEN 1 ELSE 0 END), 0) AS asr_pending_count
            FROM media_assets
            WHERE is_missing = 0
            """
        ).fetchone()
        cache_stats = get_cache_stats(conn, cfg)
        stats = dict(row) if row else {}
        stats["proxy_bytes"] = cache_stats["proxies"]["bytes"]
        pulse = _compute_sync_pulse(conn)

        mh = cfg.get("mac_helper", {})
        ai = cfg.get("ai", {})
        mode = ai.get("mode", "gemini")
        active_model = ai.get("gemini", {}).get("model") if mode == "gemini" else ai.get("openai_compat", {}).get("model")
        ai_usage = get_ai_usage_summary(conn)
        ai_notice = get_setting(conn, "ai_model_notice", None)
        asr_engine = detect_asr_engine(str(cfg.get("asr", {}).get("engine") or "auto"))
        sem_cnt_row = conn.execute("SELECT COUNT(*) AS cnt FROM asset_embeddings").fetchone()
        stats["semantic_indexed_count"] = int(sem_cnt_row["cnt"] or 0) if sem_cnt_row else 0
        ap = cfg.get("audio_plugin") or {}
        pp = cfg.get("packaging_plugin") or {}
        return {
            "site": cfg.get("site", {}),
            "version": get_current_version(),
            "categories": categories,
            "stats": stats,
            "sync_signature": pulse["signature"],
            "ai_usage": ai_usage,
            "ai_model_notice": ai_notice,
            "model_pricing": get_model_pricing(active_model or ""),
            "audio_plugin": {
                "enabled": bool(ap.get("enabled", True)),
                "default_scope": str(ap.get("default_scope") or "all"),
                "multi_channel_enabled": bool(ap.get("multi_channel_enabled", False)),
            },
            "packaging_plugin": {
                "enabled": bool(pp.get("enabled", True)),
            },
            "client": {
                "mac_helper_url": f"http://{mh.get('host', '127.0.0.1')}:{mh.get('port', 18923)}",
                "ai_mode": mode,
                "ai_model": active_model,
                "is_mac_server": sys.platform == "darwin",
                "has_processing_libs": HAS_PROCESSING_LIBS,
                "asr_engine": asr_engine,
            },
        }
    finally:
        conn.close()


@app.get("/api/categories")
def api_list_categories() -> dict[str, Any]:
    conn, _ = _open_db()
    try:
        return {"items": list_categories(conn, with_counts=True)}
    finally:
        conn.close()


@app.post("/api/categories")
def api_create_category(payload: CategoryPayload) -> dict[str, Any]:
    conn, _ = _open_db()
    try:
        slug = _slugify(payload.slug or payload.name)
        existing = conn.execute("SELECT id FROM categories WHERE slug = ?", (slug,)).fetchone()
        if existing:
            slug = f"{slug}_{utc_now_iso()[-5:].replace(':', '')}"
        thumb_mode = "triple" if payload.thumb_mode == "grid9" else payload.thumb_mode
        thumb_count = 3 if thumb_mode == "triple" else 1
        now = utc_now_iso()
        cur = conn.execute(
            """
            INSERT INTO categories (
                slug, name, description, folder_match,
                scan_videos, scan_images, scan_mode, thumb_mode, thumb_count,
                enable_proxy, enable_ai, ai_prompt_hint, enable_quality_check,
                sort_order, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                slug,
                payload.name.strip(),
                payload.description.strip(),
                payload.folder_match.strip(),
                1 if payload.scan_videos else 0,
                1 if payload.scan_images else 0,
                payload.scan_mode,
                thumb_mode,
                thumb_count,
                1 if payload.enable_proxy else 0,
                1 if payload.enable_ai else 0,
                payload.ai_prompt_hint.strip(),
                1 if payload.enable_quality_check else 0,
                payload.sort_order,
                now,
                now,
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM categories WHERE id = ?", (cur.lastrowid,)).fetchone()
        return {"item": dict(row)}
    finally:
        conn.close()


@app.post("/api/categories/reorder")
def api_reorder_categories(payload: CategoryReorderPayload) -> dict[str, Any]:
    clean_ids = list(dict.fromkeys(int(i) for i in payload.category_ids if int(i) > 0))
    if not clean_ids:
        raise HTTPException(status_code=400, detail="分类排序列表不能为空")
    conn, _ = _open_db()
    try:
        now = utc_now_iso()
        existing_rows = conn.execute("SELECT id FROM categories ORDER BY sort_order ASC, id ASC").fetchall()
        existing_ids = [int(r["id"]) for r in existing_rows]
        existing_set = set(existing_ids)
        ordered = [cid for cid in clean_ids if cid in existing_set]
        for cid in existing_ids:
            if cid not in ordered:
                ordered.append(cid)
        for idx, cid in enumerate(ordered):
            conn.execute(
                "UPDATE categories SET sort_order = ?, updated_at = ? WHERE id = ?",
                ((idx + 1) * 10, now, cid),
            )
        conn.commit()
        checkpoint_wal(conn)
        return {"ok": True, "items": list_categories(conn, with_counts=True)}
    finally:
        conn.close()


@app.put("/api/categories/{cat_id}")
def api_update_category(cat_id: int, payload: CategoryPayload) -> dict[str, Any]:
    conn, _ = _open_db()
    try:
        existing = conn.execute("SELECT * FROM categories WHERE id = ?", (cat_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="分类不存在")
        thumb_mode = "triple" if payload.thumb_mode == "grid9" else payload.thumb_mode
        thumb_count = 3 if thumb_mode == "triple" else 1
        conn.execute(
            """
            UPDATE categories SET
                name = ?, description = ?, folder_match = ?,
                scan_videos = ?, scan_images = ?, scan_mode = ?,
                thumb_mode = ?, thumb_count = ?, enable_proxy = ?,
                enable_ai = ?, ai_prompt_hint = ?, enable_quality_check = ?,
                sort_order = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                payload.name.strip(),
                payload.description.strip(),
                payload.folder_match.strip(),
                1 if payload.scan_videos else 0,
                1 if payload.scan_images else 0,
                payload.scan_mode,
                thumb_mode,
                thumb_count,
                1 if payload.enable_proxy else 0,
                1 if payload.enable_ai else 0,
                payload.ai_prompt_hint.strip(),
                1 if payload.enable_quality_check else 0,
                payload.sort_order,
                utc_now_iso(),
                cat_id,
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM categories WHERE id = ?", (cat_id,)).fetchone()
        return {"item": dict(row)}
    finally:
        conn.close()


@app.delete("/api/categories/{cat_id}")
def api_delete_category(cat_id: int) -> dict[str, Any]:
    conn, _ = _open_db()
    try:
        cnt = conn.execute("SELECT COUNT(*) FROM media_assets WHERE category_id = ?", (cat_id,)).fetchone()[0]
        if cnt > 0:
            raise HTTPException(status_code=400, detail=f"该分类下仍有 {cnt} 条已入库资产，请先迁移或清理后再删除")
        conn.execute("DELETE FROM categories WHERE id = ?", (cat_id,))
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


@app.get("/api/tree")
def api_directory_tree(status: str = "approved", category_id: int | None = None) -> dict[str, Any]:
    """Return 2-level directory tree (dir_level1 -> dir_level2) with counts."""
    conn, _ = _open_db()
    try:
        where = ["is_missing = 0"]
        params: list[Any] = []
        if category_id is not None:
            where.append("category_id = ?")
            params.append(category_id)
        _apply_status_filter(where, params, status)

        rows = conn.execute(
            f"""
            SELECT dir_level1, dir_level2, COUNT(*) AS cnt
            FROM media_assets
            WHERE {' AND '.join(where)}
            GROUP BY dir_level1, dir_level2
            ORDER BY dir_level1 ASC, dir_level2 ASC
            """,
            params,
        ).fetchall()

        tree_map: dict[str, dict[str, Any]] = {}
        for r in rows:
            l1 = (r["dir_level1"] or "").strip() or "未归档目录"
            l2 = (r["dir_level2"] or "").strip() or "默认目录"
            cnt = int(r["cnt"])
            if l1 not in tree_map:
                tree_map[l1] = {"name": l1, "count": 0, "children": []}
            tree_map[l1]["count"] += cnt
            tree_map[l1]["children"].append({"name": l2, "count": cnt})
        return {"tree": list(tree_map.values())}
    finally:
        conn.close()


@app.get("/api/collections")
def api_list_collections(
    category_id: int | None = None,
    status: str = "approved",
    q: str = "",
    favorite_only: bool = False,
    has_notes_only: bool = False,
) -> dict[str, Any]:
    """Aggregate assets into top-level collections (dir_level1) with cover thumbs, sub-albums & scroll flags."""
    conn, _ = _open_db()
    try:
        where: list[str] = ["a.is_missing = 0"]
        params: list[Any] = []
        if category_id is not None:
            where.append("a.category_id = ?")
            params.append(category_id)
        _apply_status_filter(where, params, status, alias="a")
        if favorite_only:
            where.append("a.is_favorite = 1")
        if has_notes_only:
            where.append("TRIM(a.user_notes) != ''")
        if q.strip():
            like_pat = f"%{q.strip()}%"
            where.append(
                "(a.dir_level1 LIKE ? OR a.dir_level2 LIKE ? OR a.filename LIKE ? OR a.summary LIKE ? OR a.tags LIKE ?)"
            )
            params.extend([like_pat] * 5)

        rows = conn.execute(
            f"""
            SELECT a.id, a.dir_level1, a.dir_level2, a.filename, a.media_type,
                   a.width, a.height, a.thumb_paths, a.source_path, a.mount_id, a.relative_path,
                   c.name AS category_name
            FROM media_assets a
            JOIN categories c ON c.id = a.category_id
            WHERE {' AND '.join(where)}
            ORDER BY a.dir_level1 ASC, LENGTH(a.filename) ASC, a.filename COLLATE NOCASE ASC, a.id ASC
            """,
            params,
        ).fetchall()

        col_map: dict[str, dict[str, Any]] = {}
        for r in rows:
            l1 = (r["dir_level1"] or "").strip() or "未归档卷册"
            l2 = (r["dir_level2"] or "").strip() or "默认目录"
            if l1 not in col_map:
                col_map[l1] = {
                    "name": l1,
                    "category_name": r["category_name"] or "",
                    "count": 0,
                    "cover_thumbs": [],
                    "sub_map": {},
                    "long_scroll_count": 0,
                    "has_long_scroll": False,
                    "sample_asset": {
                        "id": int(r["id"]),
                        "source_path": r["source_path"] or "",
                        "mount_id": r["mount_id"] or "",
                        "relative_path": r["relative_path"] or "",
                    },
                }
            entry = col_map[l1]
            entry["count"] += 1
            entry["sub_map"][l2] = entry["sub_map"].get(l2, 0) + 1

            w = int(r["width"] or 0)
            h = int(r["height"] or 0)
            if r["media_type"] == "image" and w > 0 and h > 0 and (w / h) >= 4.0:
                entry["long_scroll_count"] += 1
                entry["has_long_scroll"] = True

            if len(entry["cover_thumbs"]) < 4:
                try:
                    tpaths = json.loads(r["thumb_paths"] or "[]")
                except json.JSONDecodeError:
                    tpaths = []
                if tpaths and str(tpaths[0]).strip():
                    tp = str(tpaths[0]).strip()
                    if tp not in entry["cover_thumbs"]:
                        entry["cover_thumbs"].append(tp)

        collections_out: list[dict[str, Any]] = []
        for entry in col_map.values():
            sub_map = entry.pop("sub_map")
            sub_albums = [{"name": k, "count": v} for k, v in sorted(sub_map.items(), key=lambda x: x[0])]
            entry["sub_albums"] = sub_albums
            entry["has_sub_albums"] = any(s["name"] != "默认目录" for s in sub_albums)
            collections_out.append(entry)

        return {"collections": collections_out, "total_collections": len(collections_out)}
    finally:
        conn.close()


def _resolve_mac_display_path(cfg: dict[str, Any], asset: dict[str, Any]) -> str:
    """Resolve the Mac-side absolute file path for an asset (even when running inside NAS Docker)."""
    mount_id = str(asset.get("mount_id") or "").strip()
    rel_path = str(asset.get("relative_path") or "").strip().lstrip("/")
    source_path = str(asset.get("source_path") or "").strip()

    if mount_id and rel_path:
        mounts_by_id = {m["id"]: m for m in get_mounts(cfg)}
        m = mounts_by_id.get(mount_id)
        if m and m.get("mac_prefix"):
            return f"{m['mac_prefix'].rstrip('/')}/{rel_path}"

    if source_path and not source_path.startswith("/media/"):
        return source_path
    return ""


def _compute_lexical_tier(row_dict: dict[str, Any], tokens: list[str]) -> float:
    """Assign lexical relevance weight (filename/path > tags/keywords > summary/voice/notes)."""
    fn_path = " ".join(
        str(row_dict.get(k) or "").lower()
        for k in ("filename", "relative_path", "source_path", "semantic_path", "dir_level1", "dir_level2", "subfolder")
    )
    tags_kw = " ".join(
        str(row_dict.get(k) or "").lower()
        for k in ("tags", "voice_keywords")
    )
    if all(tok.lower() in fn_path for tok in tokens):
        return 1.15
    if any(tok.lower() in fn_path for tok in tokens):
        return 0.95
    if all(tok.lower() in tags_kw for tok in tokens):
        return 0.88
    if any(tok.lower() in tags_kw for tok in tokens):
        return 0.78
    return 0.68


def _format_agent_asset(cfg: dict[str, Any], row: Any) -> dict[str, Any]:
    """Build clean structured asset payload for MCP & external coding agents."""
    d = decode_asset_row(row) if not isinstance(row, dict) else dict(row)
    thumbs = d.get("thumb_paths") or []
    thumb_urls = [f"/api/media/thumb/{str(tp).lstrip('/')}" for tp in thumbs if str(tp).strip()]
    proxy_p = str(d.get("proxy_path") or "").strip()
    proxy_url = f"/api/media/proxy/{proxy_p.lstrip('/')}" if proxy_p else ""
    return {
        "id": int(d["id"]),
        "asset_uid": d.get("asset_uid") or "",
        "filename": d.get("filename") or "",
        "media_type": d.get("media_type") or "video",
        "category_id": int(d.get("category_id") or 0),
        "category_name": d.get("category_name") or "",
        "category_slug": d.get("category_slug") or "",
        "semantic_path": d.get("semantic_path") or "",
        "dir_level1": d.get("dir_level1") or "",
        "dir_level2": d.get("dir_level2") or "",
        "duration": round(float(d.get("duration") or 0), 2),
        "width": int(d.get("width") or 0),
        "height": int(d.get("height") or 0),
        "fps": round(float(d.get("fps") or 0), 3),
        "has_audio": bool(d.get("has_audio", False)),
        "is_broll": bool(d.get("is_broll", True)),
        "is_favorite": bool(d.get("is_favorite", False)),
        "rating": int(d.get("rating") or 0),
        "status": d.get("status") or "approved",
        "summary": d.get("summary") or "",
        "tags": d.get("tags") or [],
        "voice_note": d.get("voice_note") or "",
        "voice_keywords": d.get("voice_keywords") or [],
        "user_notes": d.get("user_notes") or "",
        "marks": d.get("marks") or [],
        "mac_path": _resolve_mac_display_path(cfg, d),
        "thumb_urls": thumb_urls,
        "proxy_url": proxy_url,
        "download_url": f"/api/media/download/{int(d['id'])}",
        "match_source": d.get("match_source", ""),
        "semantic_score": float(d.get("semantic_score") or 0.0),
    }


def _hybrid_query_assets(
    conn: Any,
    cfg: dict[str, Any],
    *,
    base_where: list[str],
    base_params: list[Any],
    q: str,
    sort: str = "newest",
    semantic: bool = True,
) -> tuple[list[dict[str, Any]], bool, int]:
    """Run hybrid FTS5/LIKE + vector cosine search within base_where scope."""
    q_clean = (q or "").strip()
    base_sql = " AND ".join(base_where)
    base_rows = conn.execute(f"SELECT a.id FROM media_assets a WHERE {base_sql}", base_params).fetchall()
    allowed_ids = {int(r["id"]) for r in base_rows}
    if not allowed_ids:
        return [], False, 0

    tokens = [t for t in re.split(r"\s+", q_clean) if t][:6]
    lex_where = list(base_where)
    lex_params = list(base_params)
    for tok in tokens:
        like_pat = f"%{tok}%"
        field_cond = (
            "a.filename LIKE ? OR a.source_path LIKE ? OR a.relative_path LIKE ? "
            "OR a.subfolder LIKE ? OR a.dir_level1 LIKE ? OR a.dir_level2 LIKE ? OR a.semantic_path LIKE ? "
            "OR a.summary LIKE ? OR a.voice_note LIKE ? OR a.voice_tail LIKE ? "
            "OR a.voice_keywords LIKE ? OR a.tags LIKE ? OR a.user_notes LIKE ? "
            "OR (a.manually_approved = 1 AND '人工确认' LIKE ?)"
        )
        tok_params = [like_pat] * 14
        if len(tok) >= 3:
            fts_q = '"' + tok.replace('"', '""') + '"'
            lex_where.append(f"(a.id IN (SELECT asset_id FROM media_fts WHERE media_fts MATCH ?) OR {field_cond})")
            lex_params.append(fts_q)
            lex_params.extend(tok_params)
        else:
            lex_where.append(f"({field_cond})")
            lex_params.extend(tok_params)

    lex_rows = conn.execute(
        f"""
        SELECT a.id, a.filename, a.relative_path, a.source_path, a.semantic_path,
               a.dir_level1, a.dir_level2, a.subfolder, a.tags, a.voice_keywords
        FROM media_assets a
        WHERE {' AND '.join(lex_where)}
        """,
        lex_params,
    ).fetchall()
    lex_tiers: dict[int, float] = {int(r["id"]): _compute_lexical_tier(dict(r), tokens) for r in lex_rows}

    sem_scores: dict[int, float] = {}
    semantic_used = False
    if semantic and should_run_semantic_query(q_clean):
        sem_scores = semantic_rank_candidates(conn, cfg, q_clean, allowed_ids=allowed_ids, top_k=80)
        semantic_used = bool(sem_scores)

    union_ids = set(lex_tiers.keys()) | set(sem_scores.keys())
    if not union_ids:
        return [], semantic_used, 0

    ph = ",".join("?" for _ in union_ids)
    full_rows = conn.execute(
        f"""
        SELECT a.*, c.name AS category_name, c.slug AS category_slug, c.thumb_mode AS category_thumb_mode
        FROM media_assets a
        JOIN categories c ON c.id = a.category_id
        WHERE a.id IN ({ph})
        """,
        list(union_ids),
    ).fetchall()

    items: list[dict[str, Any]] = []
    for r in full_rows:
        d = decode_asset_row(r)
        aid = int(d["id"])
        lex_s = lex_tiers.get(aid, 0.0)
        sem_s = sem_scores.get(aid, 0.0)
        if lex_s > 0 and sem_s > 0:
            msrc = "both"
        elif lex_s > 0:
            msrc = "lexical"
        else:
            msrc = "semantic"
        d["semantic_score"] = round(sem_s, 4)
        d["match_source"] = msrc
        d["_hybrid_score"] = round(lex_s + sem_s, 4)
        items.append(d)

    if sort in ("newest", "relevance"):
        items.sort(key=lambda x: (-x["_hybrid_score"], -(1 if x.get("is_favorite") else 0), -int(x["id"])))
    elif sort == "oldest":
        items.sort(key=lambda x: int(x["id"]))
    elif sort == "duration_desc":
        items.sort(key=lambda x: (-float(x.get("duration") or 0), -int(x["id"])))
    elif sort == "sharpness_desc":
        items.sort(key=lambda x: (-float(x.get("sharpness_score") or 0), -int(x["id"])))
    elif sort == "filename_asc":
        items.sort(key=lambda x: (len(str(x.get("filename") or "")), str(x.get("filename") or "").lower(), int(x["id"])))

    for it in items:
        it.pop("_hybrid_score", None)
    return items, semantic_used, len(sem_scores)


@app.get("/api/assets")
def api_list_assets(
    category_id: int | None = None,
    status: str = "approved",
    q: str = "",
    media_type: str = "",
    tag: str = "",
    favorite_only: bool = False,
    has_notes_only: bool = False,
    subfolder: str = "",
    dir_level1: str = "",
    dir_level2: str = "",
    sort: str = "newest",
    semantic: bool = True,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=36, ge=1, le=120),
) -> dict[str, Any]:
    conn, cfg = _open_db()
    try:
        where: list[str] = ["a.is_missing = 0"]
        params: list[Any] = []

        if category_id is not None:
            where.append("a.category_id = ?")
            params.append(category_id)

        _apply_status_filter(where, params, status, alias="a")

        if media_type in ("video", "image"):
            where.append("a.media_type = ?")
            params.append(media_type)

        if favorite_only:
            where.append("a.is_favorite = 1")

        if has_notes_only:
            where.append("TRIM(a.user_notes) != ''")

        if subfolder.strip():
            where.append("a.subfolder = ?")
            params.append(subfolder.strip())

        if dir_level1.strip():
            where.append("a.dir_level1 = ?")
            params.append(dir_level1.strip())

        if dir_level2.strip():
            where.append("a.dir_level2 = ?")
            params.append(dir_level2.strip())

        if tag.strip():
            where.append("a.tags LIKE ?")
            params.append(f'%"{tag.strip()}"%')

        q_clean = q.strip()
        if q_clean:
            all_items, semantic_used, semantic_hits = _hybrid_query_assets(
                conn,
                cfg,
                base_where=where,
                base_params=params,
                q=q_clean,
                sort=sort,
                semantic=semantic,
            )
            total = len(all_items)
            offset = (page - 1) * page_size
            return {
                "items": all_items[offset : offset + page_size],
                "total": total,
                "page": page,
                "page_size": page_size,
                "semantic_used": semantic_used,
                "semantic_hits": semantic_hits,
            }

        where_sql = " AND ".join(where)
        order_map = {
            "newest": "a.id DESC",
            "oldest": "a.id ASC",
            "duration_desc": "a.duration DESC, a.id DESC",
            "sharpness_desc": "COALESCE(a.sharpness_score, 0) DESC, a.id DESC",
            "filename_asc": "LENGTH(a.filename) ASC, a.filename COLLATE NOCASE ASC, a.id ASC",
        }
        order_sql = order_map.get(sort, "a.id DESC")

        total = conn.execute(
            f"SELECT COUNT(*) FROM media_assets a WHERE {where_sql}",
            params,
        ).fetchone()[0]

        offset = (page - 1) * page_size
        rows = conn.execute(
            f"""
            SELECT a.*, c.name AS category_name, c.slug AS category_slug, c.thumb_mode AS category_thumb_mode
            FROM media_assets a
            JOIN categories c ON c.id = a.category_id
            WHERE {where_sql}
            ORDER BY {order_sql}
            LIMIT ? OFFSET ?
            """,
            [*params, page_size, offset],
        ).fetchall()

        return {
            "items": [decode_asset_row(r) for r in rows],
            "total": total,
            "page": page,
            "page_size": page_size,
            "semantic_used": False,
            "semantic_hits": 0,
        }
    finally:
        conn.close()


@app.delete("/api/assets/rejected")
def api_purge_rejected_assets() -> dict[str, Any]:
    """Permanently purge all status='rejected' records from DB & cache (and writable NAS uploads; never touches :ro archives)."""
    conn, cfg = _open_db()
    try:
        res = purge_all_rejected(conn, cfg)
        return {"ok": True, **res}
    finally:
        conn.close()


@app.get("/api/assets/{asset_id}")
def api_get_asset(asset_id: int) -> dict[str, Any]:
    conn, _ = _open_db()
    try:
        row = conn.execute(
            """
            SELECT a.*, c.name AS category_name, c.slug AS category_slug, c.thumb_mode AS category_thumb_mode
            FROM media_assets a
            JOIN categories c ON c.id = a.category_id
            WHERE a.id = ?
            """,
            (asset_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="资产不存在")
        return {"item": decode_asset_row(row)}
    finally:
        conn.close()


@app.patch("/api/assets/{asset_id}")
def api_patch_asset(asset_id: int, payload: AssetPatchPayload) -> dict[str, Any]:
    conn, cfg = _open_db()
    try:
        existing = conn.execute("SELECT * FROM media_assets WHERE id = ?", (asset_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="资产不存在")

        updates: list[str] = []
        params: list[Any] = []
        if payload.category_id is not None:
            cat_exists = conn.execute("SELECT id FROM categories WHERE id = ?", (payload.category_id,)).fetchone()
            if not cat_exists:
                raise HTTPException(status_code=404, detail="目标大分类不存在")
            updates.append("category_id = ?")
            params.append(payload.category_id)
        if payload.status is not None:
            if payload.status not in ("approved", "pending_review", "rejected"):
                raise HTTPException(status_code=400, detail="无效状态值")
            updates.append("status = ?")
            params.append(payload.status)
            if payload.status == "approved":
                prev_issues = (existing["quality_issues"] or "").strip()
                had_negative = (
                    existing["status"] in ("pending_review", "rejected")
                    or existing["voice_verdict"] == "negative"
                    or (prev_issues not in ("", "[]"))
                )
                if had_negative:
                    updates.append("quality_issues = ?")
                    params.append("[]")
                    updates.append("manually_approved = ?")
                    params.append(1)
                    if existing["voice_verdict"] == "negative":
                        updates.append("voice_verdict = ?")
                        params.append("neutral")
            elif payload.status in ("pending_review", "rejected"):
                updates.append("manually_approved = ?")
                params.append(0)
        if payload.is_broll is not None:
            updates.append("is_broll = ?")
            params.append(1 if payload.is_broll else 0)
        if payload.is_favorite is not None:
            updates.append("is_favorite = ?")
            params.append(1 if payload.is_favorite else 0)
        if payload.rating is not None:
            updates.append("rating = ?")
            params.append(payload.rating)
        if payload.user_notes is not None:
            updates.append("user_notes = ?")
            params.append(payload.user_notes)
        if payload.tags is not None:
            updates.append("tags = ?")
            params.append(json.dumps([t.strip() for t in payload.tags if t.strip()], ensure_ascii=False))
        if payload.summary is not None:
            updates.append("summary = ?")
            params.append(payload.summary.strip())
        if payload.marks is not None:
            updates.append("marks = ?")
            params.append(json.dumps(_clean_marks(payload.marks, float(existing["duration"] or 0)), ensure_ascii=False))

        if updates:
            updates.append("updated_at = ?")
            params.append(utc_now_iso())
            params.append(asset_id)
            conn.execute(f"UPDATE media_assets SET {', '.join(updates)} WHERE id = ?", params)
            sync_asset_fts(conn, asset_id)
            conn.commit()
            if any(x is not None for x in (payload.summary, payload.tags, payload.user_notes, payload.category_id)):
                refresh_asset_embedding_async(asset_id)

        # Automatically delete proxy file when marked rejected to free disk space
        if payload.status == "rejected":
            delete_asset_proxy(conn, cfg, asset_id)

        row = conn.execute(
            """
            SELECT a.*, c.name AS category_name, c.slug AS category_slug, c.thumb_mode AS category_thumb_mode
            FROM media_assets a
            JOIN categories c ON c.id = a.category_id
            WHERE a.id = ?
            """,
            (asset_id,),
        ).fetchone()
        return {"item": decode_asset_row(row)}
    finally:
        conn.close()


@app.delete("/api/assets/{asset_id}")
def api_delete_single_asset(asset_id: int) -> dict[str, Any]:
    """Remove single record from DB & cache (and writable NAS uploads; strictly never touches :ro filming archives)."""
    conn, cfg = _open_db()
    try:
        res = purge_assets_from_vault(conn, cfg, [asset_id])
        return {"ok": True, **res}
    finally:
        conn.close()


@app.post("/api/assets/batch-status")
def api_batch_status(payload: BatchStatusPayload) -> dict[str, Any]:
    if payload.status not in ("approved", "pending_review", "rejected"):
        raise HTTPException(status_code=400, detail="无效状态值")
    if not payload.asset_ids:
        return {"updated": 0}
    conn, cfg = _open_db()
    try:
        placeholders = ",".join("?" for _ in payload.asset_ids)
        now = utc_now_iso()
        if payload.status == "approved":
            cur = conn.execute(
                f"""
                UPDATE media_assets
                SET status = 'approved',
                    manually_approved = CASE
                        WHEN status IN ('pending_review', 'rejected')
                          OR voice_verdict = 'negative'
                          OR (quality_issues IS NOT NULL AND quality_issues != '' AND quality_issues != '[]')
                        THEN 1
                        ELSE manually_approved
                    END,
                    quality_issues = '[]',
                    voice_verdict = CASE WHEN voice_verdict = 'negative' THEN 'neutral' ELSE voice_verdict END,
                    updated_at = ?
                WHERE id IN ({placeholders})
                """,
                [now, *payload.asset_ids],
            )
        else:
            cur = conn.execute(
                f"UPDATE media_assets SET status = ?, manually_approved = 0, updated_at = ? WHERE id IN ({placeholders})",
                [payload.status, now, *payload.asset_ids],
            )
        conn.commit()
        if payload.status == "rejected":
            for aid in payload.asset_ids:
                delete_asset_proxy(conn, cfg, aid)
        return {"updated": cur.rowcount}
    finally:
        conn.close()


@app.post("/api/assets/batch-action")
def api_batch_action(payload: BatchActionPayload) -> dict[str, Any]:
    """Perform multi-select batch actions: move_category, favorite, unfavorite, reject, approve, or permanent purge."""
    clean_ids = list(dict.fromkeys(int(i) for i in payload.asset_ids if int(i) > 0))
    if not clean_ids:
        raise HTTPException(status_code=400, detail="请先选择至少一条素材")
    action = (payload.action or "").strip()
    if action not in ("move_category", "favorite", "unfavorite", "reject", "approve", "purge"):
        raise HTTPException(status_code=400, detail=f"不支持的批量操作: {action}")

    conn, cfg = _open_db()
    try:
        ph = ",".join("?" for _ in clean_ids)
        now = utc_now_iso()
        if action == "move_category":
            if payload.category_id is None:
                raise HTTPException(status_code=400, detail="请指定目标大类")
            cat = conn.execute("SELECT id, name FROM categories WHERE id = ?", (payload.category_id,)).fetchone()
            if not cat:
                raise HTTPException(status_code=404, detail="目标大分类不存在")
            cur = conn.execute(
                f"UPDATE media_assets SET category_id = ?, updated_at = ? WHERE id IN ({ph})",
                [payload.category_id, now, *clean_ids],
            )
            conn.commit()
            checkpoint_wal(conn)
            return {"ok": True, "updated": cur.rowcount, "category_name": cat["name"]}

        if action in ("favorite", "unfavorite"):
            fav_val = 1 if action == "favorite" else 0
            cur = conn.execute(
                f"UPDATE media_assets SET is_favorite = ?, updated_at = ? WHERE id IN ({ph})",
                [fav_val, now, *clean_ids],
            )
            conn.commit()
            checkpoint_wal(conn)
            return {"ok": True, "updated": cur.rowcount}

        if action == "reject":
            cur = conn.execute(
                f"UPDATE media_assets SET status = 'rejected', manually_approved = 0, updated_at = ? WHERE id IN ({ph})",
                [now, *clean_ids],
            )
            conn.commit()
            for aid in clean_ids:
                delete_asset_proxy(conn, cfg, aid)
            checkpoint_wal(conn)
            return {"ok": True, "updated": cur.rowcount}

        if action == "approve":
            cur = conn.execute(
                f"""
                UPDATE media_assets
                SET status = 'approved',
                    manually_approved = 1,
                    quality_issues = '[]',
                    voice_verdict = CASE WHEN voice_verdict = 'negative' THEN 'neutral' ELSE voice_verdict END,
                    updated_at = ?
                WHERE id IN ({ph})
                """,
                [now, *clean_ids],
            )
            conn.commit()
            checkpoint_wal(conn)
            return {"ok": True, "updated": cur.rowcount}

        # purge: remove DB records + thumbnails/proxies (never touches original source files)
        res = purge_assets_from_vault(conn, cfg, clean_ids)
        return {"ok": True, **res}
    finally:
        conn.close()


@app.post("/api/worker/proxy-candidates")
def api_worker_proxy_candidates(payload: ProxyActionPayload) -> dict[str, Any]:
    """Return video asset metadata & proxy config so Mac browser can generate Rec.709 720p proxies."""
    clean_ids = list(dict.fromkeys(int(i) for i in payload.asset_ids if int(i) > 0))
    if not clean_ids:
        return {"ok": True, "items": [], "proxy_config": {}, "mounts": []}
    conn, cfg = _open_db()
    try:
        ph = ",".join("?" for _ in clean_ids)
        rows = conn.execute(
            f"SELECT a.*, c.name AS category_name, c.slug AS category_slug, c.thumb_mode AS category_thumb_mode "
            f"FROM media_assets a JOIN categories c ON c.id = a.category_id "
            f"WHERE a.id IN ({ph}) AND a.media_type = 'video' AND a.is_missing = 0 ORDER BY a.id ASC",
            clean_ids,
        ).fetchall()
        items = [decode_asset_row(r) for r in rows]
        if not payload.force:
            items = [it for it in items if not it.get("proxy_path")]
        return {
            "ok": True,
            "items": items,
            "proxy_config": cfg.get("scanner", {}).get("proxy", {}),
            "mounts": get_mounts(cfg),
        }
    finally:
        conn.close()


@app.post("/api/worker/upload-proxy/{asset_id}")
async def api_worker_upload_proxy(asset_id: int, proxy: UploadFile = File(...)) -> dict[str, Any]:
    """Receive generated 720p Rec.709 proxy MP4 from Mac helper and attach to existing asset."""
    proxy_bytes = await proxy.read()
    if not proxy_bytes:
        raise HTTPException(status_code=400, detail="未收到有效代理视频数据")

    def _save_proxy() -> dict[str, Any]:
        conn, cfg = _open_db()
        try:
            row = conn.execute("SELECT * FROM media_assets WHERE id = ?", (asset_id,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="资产不存在")
            data_dir = get_data_dir(cfg)
            uid = row["asset_uid"]
            proxy_rel = f"cache/proxies/{uid}_720p.mp4"
            p_abs = data_dir / proxy_rel
            p_abs.parent.mkdir(parents=True, exist_ok=True)
            p_abs.write_bytes(proxy_bytes)
            now = utc_now_iso()
            conn.execute(
                "UPDATE media_assets SET proxy_path = ?, last_accessed_at = ?, updated_at = ? WHERE id = ?",
                (proxy_rel, now, now, asset_id),
            )
            conn.commit()
            enforce_proxy_lru_limit(conn, cfg)
            checkpoint_wal(conn, mode="PASSIVE")
            updated = conn.execute(
                "SELECT a.*, c.name AS category_name, c.slug AS category_slug, c.thumb_mode AS category_thumb_mode "
                "FROM media_assets a JOIN categories c ON c.id = a.category_id WHERE a.id = ?",
                (asset_id,),
            ).fetchone()
            return {"ok": True, "item": decode_asset_row(updated)}
        finally:
            conn.close()

    return await run_in_threadpool(_save_proxy)


@app.post("/api/worker/thumb-candidates")
def api_worker_thumb_candidates(payload: ThumbCandidatesPayload | None = None) -> dict[str, Any]:
    """Return assets needing thumbnail rebuild so Mac browser can extract HDR->Rec.709 frames via loopback."""
    body = payload or ThumbCandidatesPayload()
    conn, _ = _open_db()
    try:
        if body.asset_ids:
            clean_ids = list(dict.fromkeys(int(i) for i in body.asset_ids if int(i) > 0))
            if not clean_ids:
                return {"ok": True, "items": []}
            ph = ",".join("?" for _ in clean_ids)
            rows = conn.execute(
                f"SELECT a.*, c.name AS category_name, c.slug AS category_slug, c.thumb_mode AS category_thumb_mode "
                f"FROM media_assets a JOIN categories c ON c.id = a.category_id "
                f"WHERE a.id IN ({ph}) AND a.is_missing = 0 ORDER BY a.id ASC",
                clean_ids,
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT a.*, c.name AS category_name, c.slug AS category_slug, c.thumb_mode AS category_thumb_mode "
                "FROM media_assets a JOIN categories c ON c.id = a.category_id "
                "WHERE a.is_missing = 0 AND a.status != 'rejected' AND a.needs_processing = 0 ORDER BY a.id ASC"
            ).fetchall()
        return {"ok": True, "items": [decode_asset_row(r) for r in rows]}
    finally:
        conn.close()


@app.post("/api/worker/upload-thumbs/{asset_id}")
async def api_worker_upload_thumbs(asset_id: int, thumbs: list[UploadFile] = File(...)) -> dict[str, Any]:
    """Delete old thumbnail cache files for asset_id, write newly rebuilt thumbs, and bump updated_at."""
    blobs: list[bytes] = []
    for tf in thumbs:
        data = await tf.read()
        if data:
            blobs.append(data)
    if not blobs:
        raise HTTPException(status_code=400, detail="未收到有效缩略图数据")

    def _save_thumbs() -> dict[str, Any]:
        conn, cfg = _open_db()
        try:
            row = conn.execute("SELECT * FROM media_assets WHERE id = ?", (asset_id,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="资产不存在")
            data_dir = get_data_dir(cfg)
            uid = row["asset_uid"]

            removed_old = _cleanup_asset_thumb_files(cfg, uid, row["thumb_paths"] or "[]", keep_rel_paths=None)

            saved_thumbs: list[str] = []
            for idx, blob in enumerate(blobs):
                t_rel = f"cache/thumbnails/{uid}_t{idx}.jpg"
                t_abs = data_dir / t_rel
                t_abs.parent.mkdir(parents=True, exist_ok=True)
                t_abs.write_bytes(blob)
                saved_thumbs.append(t_rel)

            now = utc_now_iso()
            conn.execute(
                "UPDATE media_assets SET thumb_paths = ?, updated_at = ? WHERE id = ?",
                (json.dumps(saved_thumbs), now, asset_id),
            )
            conn.commit()
            checkpoint_wal(conn, mode="PASSIVE")
            updated = conn.execute(
                "SELECT a.*, c.name AS category_name, c.slug AS category_slug, c.thumb_mode AS category_thumb_mode "
                "FROM media_assets a JOIN categories c ON c.id = a.category_id WHERE a.id = ?",
                (asset_id,),
            ).fetchone()
            return {"ok": True, "item": decode_asset_row(updated), "removed_old": removed_old}
        finally:
            conn.close()

    return await run_in_threadpool(_save_thumbs)


@app.post("/api/assets/generate-proxy")
def api_generate_proxy(payload: ProxyActionPayload) -> dict[str, Any]:
    """Generate 720p Rec.709 proxies locally when running on Mac/full host."""
    if not HAS_PROCESSING_LIBS:
        raise HTTPException(status_code=400, detail="当前运行环境缺少 FFmpeg / OpenCV，请先安装本机依赖后生成 720p 代理")
    clean_ids = list(dict.fromkeys(int(i) for i in payload.asset_ids if int(i) > 0))
    if not clean_ids:
        raise HTTPException(status_code=400, detail="请先选择视频素材")

    def run_job(progress_cb):
        j_conn, j_cfg = _open_db()
        try:
            data_dir = get_data_dir(j_cfg)
            proxy_cfg = j_cfg.get("scanner", {}).get("proxy", {})
            ph = ",".join("?" for _ in clean_ids)
            rows = j_conn.execute(
                f"SELECT * FROM media_assets WHERE id IN ({ph}) AND media_type = 'video' AND is_missing = 0 ORDER BY id ASC",
                clean_ids,
            ).fetchall()
            total = len(rows)
            progress_cb({"type": "start", "total": total, "message": f"准备为 {total} 条视频生成 720p Rec.709 代理"})
            done = 0
            errors = 0
            for idx, r in enumerate(rows, start=1):
                asset = dict(r)
                if not payload.force and asset.get("proxy_path") and (data_dir / asset["proxy_path"]).exists():
                    progress_cb({"type": "item", "index": idx, "total": total, "file": asset["filename"], "stage": "skipped", "stage_label": "已有代理跳过"})
                    continue
                host_p = resolve_asset_host_path(j_cfg, asset)
                if not host_p or not host_p.exists():
                    errors += 1
                    progress_cb({"type": "item", "index": idx, "total": total, "file": asset["filename"], "stage": "error", "stage_label": "原片路径未挂载"})
                    continue
                progress_cb({"type": "progress", "index": idx, "total": total, "file": asset["filename"], "stage": "proxy", "stage_label": "正在转码 720p Rec.709 代理"})
                proxy_rel = f"cache/proxies/{asset['asset_uid']}_720p.mp4"
                if generate_proxy_video(host_p, data_dir / proxy_rel, proxy_cfg, int(asset.get("has_audio") or 0)):
                    now = utc_now_iso()
                    j_conn.execute(
                        "UPDATE media_assets SET proxy_path = ?, last_accessed_at = ?, updated_at = ? WHERE id = ?",
                        (proxy_rel, now, now, asset["id"]),
                    )
                    j_conn.commit()
                    done += 1
                    progress_cb({"type": "item", "index": idx, "total": total, "file": asset["filename"], "stage": "done", "stage_label": "720p 代理完成"})
                else:
                    errors += 1
                    progress_cb({"type": "item", "index": idx, "total": total, "file": asset["filename"], "stage": "error", "stage_label": "转码失败"})
            enforce_proxy_lru_limit(j_conn, j_cfg)
            checkpoint_wal(j_conn)
            return {"total": total, "processed": done, "errors": errors}
        finally:
            j_conn.close()

    job_id = job_manager.submit("生成 720p 流畅预览代理", run_job)
    return {"ok": True, "job_id": job_id}


@app.get("/api/albums")
def api_list_albums(category_id: int | None = None, q: str = "") -> dict[str, Any]:
    conn, _ = _open_db()
    try:
        where = ["1=1"]
        params: list[Any] = []
        if category_id is not None:
            where.append("g.category_id = ?")
            params.append(category_id)
        if q.strip():
            where.append("g.subfolder LIKE ?")
            params.append(f"%{q.strip()}%")

        rows = conn.execute(
            f"""
            SELECT g.*, c.name AS category_name
            FROM album_grids g
            JOIN categories c ON c.id = g.category_id
            WHERE {' AND '.join(where)}
            ORDER BY g.subfolder ASC, g.grid_index ASC
            """,
            params,
        ).fetchall()

        all_ids: set[int] = set()
        parsed_rows: list[dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            try:
                ids = [int(x) for x in json.loads(d.get("asset_ids") or "[]")]
            except Exception:
                ids = []
            d["asset_ids"] = ids
            all_ids.update(ids)
            parsed_rows.append(d)

        asset_map: dict[int, dict[str, Any]] = {}
        if all_ids:
            ph = ",".join("?" for _ in all_ids)
            arows = conn.execute(
                f"""
                SELECT a.*, c.name AS category_name, c.slug AS category_slug, c.thumb_mode AS category_thumb_mode
                FROM media_assets a
                JOIN categories c ON c.id = a.category_id
                WHERE a.id IN ({ph})
                """,
                list(all_ids),
            ).fetchall()
            for ar in arows:
                asset_map[int(ar["id"])] = decode_asset_row(ar)

        subfolders: dict[str, dict[str, Any]] = {}
        for g in parsed_rows:
            sf = g["subfolder"]
            if sf not in subfolders:
                subfolders[sf] = {
                    "subfolder": sf,
                    "category_id": g["category_id"],
                    "category_name": g["category_name"],
                    "total_clips": 0,
                    "grids": [],
                }
            cells = [asset_map.get(aid) for aid in g["asset_ids"]]
            g["cells"] = cells
            subfolders[sf]["total_clips"] += len([c for c in cells if c])
            subfolders[sf]["grids"].append(g)

        return {"albums": list(subfolders.values())}
    finally:
        conn.close()


@app.get("/api/tags")
def api_list_tags(category_id: int | None = None, status: str = "approved", limit: int = 20) -> dict[str, Any]:
    conn, _ = _open_db()
    try:
        where = ["is_missing = 0"]
        params: list[Any] = []
        if category_id is not None:
            where.append("category_id = ?")
            params.append(category_id)
        _apply_status_filter(where, params, status)
        rows = conn.execute(f"SELECT tags FROM media_assets WHERE {' AND '.join(where)}", params).fetchall()
        counts: dict[str, int] = {}
        for r in rows:
            try:
                tlist = json.loads(r["tags"] or "[]")
            except json.JSONDecodeError:
                tlist = []
            for t in tlist:
                s = str(t).strip()
                if s:
                    counts[s] = counts.get(s, 0) + 1
        top = sorted(counts.items(), key=lambda x: (-x[1], x[0]))[:limit]
        return {"items": [{"tag": k, "count": v} for k, v in top]}
    finally:
        conn.close()


# ======================================================================
# Manual Curated Import, Native Finder Picker & Live Job Progress
# ======================================================================


@app.post("/api/picker/files")
def api_pick_files() -> dict[str, Any]:
    if sys.platform != "darwin":
        raise HTTPException(status_code=501, detail="非 Mac 服务端，请由本机助手弹窗选片")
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
        return {"cancelled": True, "paths": []}
    paths = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    return {"cancelled": False, "paths": paths}


@app.post("/api/picker/folder")
def api_pick_folder() -> dict[str, Any]:
    if sys.platform != "darwin":
        raise HTTPException(status_code=501, detail="非 Mac 服务端，请由本机助手弹窗选目录")
    script = 'POSIX path of (choose folder with prompt "请选择要导入的素材文件夹")'
    proc = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        return {"cancelled": True, "paths": []}
    p = proc.stdout.strip()
    return {"cancelled": False, "paths": [p] if p else []}


@app.post("/api/import/paths")
def api_import_paths(payload: ImportPathsPayload) -> dict[str, Any]:
    conn, cfg = _open_db()
    try:
        cat = conn.execute("SELECT id, name FROM categories WHERE id = ?", (payload.category_id,)).fetchone()
        if not cat:
            raise HTTPException(status_code=404, detail="目标分类不存在")
        clean_paths = [translate_incoming_path_for_host(cfg, p.strip()) for p in payload.paths if p and p.strip()]
        if not clean_paths:
            raise HTTPException(status_code=400, detail="请至少选择一个文件或文件夹")
        for p in clean_paths:
            if not is_allowed_local_media_path(p, cfg):
                raise HTTPException(status_code=403, detail=f"路径不在允许的媒体范围内: {p}")
            if not Path(p).expanduser().exists():
                raise HTTPException(status_code=404, detail=f"路径不存在或磁盘未挂载: {p}")
        cat_name = cat["name"]
    finally:
        conn.close()

    def run_job(progress_cb):
        j_conn, j_cfg = _open_db()
        try:
            return import_selected_paths(
                conn=j_conn,
                cfg=j_cfg,
                paths=clean_paths,
                category_id=payload.category_id,
                subfolder_override=payload.subfolder,
                run_proxy=payload.enable_proxy,
                run_ai=payload.enable_ai,
                force=payload.force,
                upload_mode=False,
                progress_cb=progress_cb,
            )
        finally:
            j_conn.close()

    job_id = job_manager.submit(f"导入至「{cat_name}」", run_job)
    return {"ok": True, "job_id": job_id}


@app.get("/api/sync/pulse")
def api_sync_pulse() -> JSONResponse:
    """Ultra-lightweight poll endpoint for real-time library updates."""
    conn, _ = _open_db()
    try:
        return JSONResponse(_compute_sync_pulse(conn), headers={"Cache-Control": "no-store"})
    finally:
        conn.close()


@app.get("/api/jobs/current")
def api_get_current_job() -> dict[str, Any]:
    return {"job": job_manager.get_current(), "history": job_manager.get_history()}


class RollbackImportedPayload(BaseModel):
    asset_ids: list[int] = Field(default_factory=list)


class CancelJobsPayload(BaseModel):
    rollback_imported: bool = False


@app.post("/api/jobs/rollback-imported")
def api_rollback_imported_assets(payload: RollbackImportedPayload) -> dict[str, Any]:
    clean_ids = list(dict.fromkeys(int(i) for i in (payload.asset_ids or []) if int(i) > 0))
    if not clean_ids:
        return {"ok": True, "removed_count": 0}
    conn, cfg = _open_db()
    try:
        res = purge_assets_from_vault(conn, cfg, clean_ids, delete_writable_source=False)
        return {"ok": True, "removed_count": int(res.get("deleted_count") or 0), **res}
    finally:
        conn.close()


@app.post("/api/jobs/cancel")
def api_cancel_jobs(payload: CancelJobsPayload | None = None) -> dict[str, Any]:
    body = payload or CancelJobsPayload()
    res = job_manager.cancel_all()
    removed_count = 0
    created_ids = [int(i) for i in (res.get("created_asset_ids") or []) if int(i) > 0]
    if body.rollback_imported and created_ids:
        conn, cfg = _open_db()
        try:
            purge_res = purge_assets_from_vault(conn, cfg, created_ids, delete_writable_source=False)
            removed_count = int(purge_res.get("deleted_count") or 0)
        finally:
            conn.close()
    return {
        "ok": True,
        "cancelled": True,
        "created_asset_ids": created_ids,
        "removed_count": removed_count,
    }


# ======================================================================
# Settings, Live Model Listing & Cache Governance
# ======================================================================


@app.get("/api/settings")
def api_get_settings() -> dict[str, Any]:
    conn, cfg = _open_db()
    try:
        ai = cfg.get("ai", {})
        gc = ai.get("gemini", {})
        oc = ai.get("openai_compat", {})
        return {
            "site": cfg.get("site", {}),
            "paths": cfg.get("paths", {}),
            "storage": {"proxy_max_gb": float(cfg.get("storage", {}).get("proxy_max_gb", 50.0))},
            "mac_helper": cfg.get("mac_helper", {}),
            "asr": cfg.get("asr", {}),
            "scanner": {"path_stopwords": cfg.get("scanner", {}).get("path_stopwords", [])},
            "audio_plugin": {
                "enabled": bool((cfg.get("audio_plugin") or {}).get("enabled", True)),
                "default_scope": str((cfg.get("audio_plugin") or {}).get("default_scope") or "all"),
                "multi_channel_enabled": bool((cfg.get("audio_plugin") or {}).get("multi_channel_enabled", False)),
                "local_root": str((cfg.get("audio_plugin") or {}).get("local_root") or ""),
                "ai_mode": str((cfg.get("audio_plugin") or {}).get("ai_mode") or "global"),
                "custom_ai": {
                    "provider": str((((cfg.get("audio_plugin") or {}).get("custom_ai") or {}).get("provider")) or "gemini"),
                    "base_url": str((((cfg.get("audio_plugin") or {}).get("custom_ai") or {}).get("base_url")) or "https://generativelanguage.googleapis.com/v1beta"),
                    "model": str((((cfg.get("audio_plugin") or {}).get("custom_ai") or {}).get("model")) or "gemini-3.5-flash-lite"),
                    "has_api_key": bool((((cfg.get("audio_plugin") or {}).get("custom_ai") or {}).get("api_key"))),
                    "api_key_masked": _mask_key(str((((cfg.get("audio_plugin") or {}).get("custom_ai") or {}).get("api_key")) or "")),
                },
                "music_model_clip": str((cfg.get("audio_plugin") or {}).get("music_model_clip") or "lyria-3-clip-preview"),
                "music_model_full": str((cfg.get("audio_plugin") or {}).get("music_model_full") or "lyria-3.5"),
                "has_freesound_key": bool((cfg.get("audio_plugin") or {}).get("freesound_api_key")),
                "freesound_api_key_masked": _mask_key(str((cfg.get("audio_plugin") or {}).get("freesound_api_key") or "")),
                "has_jamendo_id": bool((cfg.get("audio_plugin") or {}).get("jamendo_client_id")),
                "jamendo_client_id_masked": _mask_key(str((cfg.get("audio_plugin") or {}).get("jamendo_client_id") or "")),
                "vault_root": {
                    "writable": bool(get_audio_vault_root(cfg).get("writable")),
                    "rel_prefix": str(get_audio_vault_root(cfg).get("path") or ""),
                },
            },
            "packaging_plugin": {
                "enabled": bool((cfg.get("packaging_plugin") or {}).get("enabled", True)),
                "auto_cache_cleanup_hours": int((cfg.get("packaging_plugin") or {}).get("auto_cache_cleanup_hours") or 12),
                "max_cache_mb": int((cfg.get("packaging_plugin") or {}).get("max_cache_mb") or 400),
            },
            "ai": {
                "mode": ai.get("mode", "gemini"),
                "auto_fallback_model": bool(ai.get("auto_fallback_model", True)),
                "gemini": {
                    "model": gc.get("model", "gemini-3.5-flash-lite"),
                    "base_url": gc.get("base_url", "https://generativelanguage.googleapis.com/v1beta"),
                    "use_batch_api": bool(gc.get("use_batch_api", False)),
                    "has_api_key": bool(gc.get("api_key")),
                    "api_key_masked": _mask_key(gc.get("api_key", "")),
                    "from_env": bool(gc.get("_from_env", False)),
                },
                "openai_compat": {
                    "base_url": oc.get("base_url", "https://dashscope.aliyuncs.com/compatible-mode/v1"),
                    "model": oc.get("model", "qwen-vl-plus"),
                    "has_api_key": bool(oc.get("api_key")),
                    "api_key_masked": _mask_key(oc.get("api_key", "")),
                },
                "prompts": {
                    "image_vision": str((ai.get("prompts") or {}).get("image_vision") or DEFAULT_AI_PROMPTS["image_vision"]),
                    "video_vision": str((ai.get("prompts") or {}).get("video_vision") or DEFAULT_AI_PROMPTS["video_vision"]),
                    "chat_assistant": str((ai.get("prompts") or {}).get("chat_assistant") or DEFAULT_AI_PROMPTS["chat_assistant"]),
                    "include_voice_in_vision": bool((ai.get("prompts") or {}).get("include_voice_in_vision", False)),
                },
                "default_prompts": DEFAULT_AI_PROMPTS,
            },
        }
    finally:
        conn.close()


@app.put("/api/settings")
def api_update_settings(payload: SettingsPayload) -> dict[str, Any]:
    conn, base_cfg = _open_db()
    try:
        existing_overrides = get_setting(conn, "runtime_overrides", {})
        if not isinstance(existing_overrides, dict):
            existing_overrides = {}

        new_patch: dict[str, Any] = {}
        if payload.site is not None:
            new_patch["site"] = payload.site
        if payload.paths is not None:
            new_patch["paths"] = payload.paths
        if payload.storage is not None:
            new_patch["storage"] = payload.storage
        if payload.asr is not None:
            new_patch["asr"] = payload.asr
        if payload.scanner is not None:
            new_patch["scanner"] = payload.scanner
        if payload.mac_helper is not None:
            new_patch["mac_helper"] = payload.mac_helper
        if payload.audio_plugin is not None:
            ap_patch = json.loads(json.dumps(payload.audio_plugin))
            for kfield in ("freesound_api_key", "jamendo_client_id"):
                if not str(ap_patch.get(kfield) or "").strip():
                    ap_patch.pop(kfield, None)
            if isinstance(ap_patch.get("custom_ai"), dict):
                if not str(ap_patch["custom_ai"].get("api_key") or "").strip():
                    ap_patch["custom_ai"].pop("api_key", None)
            new_patch["audio_plugin"] = ap_patch
        if payload.packaging_plugin is not None:
            new_patch["packaging_plugin"] = payload.packaging_plugin
        if payload.ai is not None:
            ai_patch = json.loads(json.dumps(payload.ai))
            for section in ("gemini", "openai_compat"):
                if isinstance(ai_patch.get(section), dict):
                    raw_key = str(ai_patch[section].get("api_key") or "").strip()
                    if not raw_key:
                        ai_patch[section].pop("api_key", None)
            new_patch["ai"] = ai_patch

        prev_vault_path = str(get_audio_vault_root(base_cfg).get("path") or "")
        merged_overrides = deep_merge(existing_overrides, new_patch)
        set_setting(conn, "runtime_overrides", merged_overrides)
        save_config_updates(new_patch)
        eff_cfg_after = get_runtime_config(conn, load_config())
        new_vault_info = get_audio_vault_root(eff_cfg_after)
        audio_vault_scan_started = False
        if payload.audio_plugin is not None and "local_root" in payload.audio_plugin:
            new_vault_path = str(new_vault_info.get("path") or "")
            if new_vault_path and new_vault_path != prev_vault_path:
                start_audio_vault_scan_task(eff_cfg_after)
                audio_vault_scan_started = True

        # Recompute semantic paths only for rows whose computed path actually changed
        paths_changed = 0
        if payload.scanner is not None and "path_stopwords" in payload.scanner:
            eff_cfg = get_runtime_config(conn, load_config())
            cats = {int(c["id"]): c["name"] for c in list_categories(conn)}
            rows = conn.execute(
                "SELECT id, category_id, relative_path, source_path, subfolder, dir_level1, dir_level2, semantic_path FROM media_assets"
            ).fetchall()
            for r in rows:
                dl1, dl2, spath = extract_semantic_path(
                    r["relative_path"] or "",
                    r["source_path"] or "",
                    r["subfolder"] or "",
                    cats.get(int(r["category_id"]), "默认分类"),
                    cfg=eff_cfg,
                )
                if (dl1, dl2, spath) != (
                    r["dir_level1"] or "",
                    r["dir_level2"] or "",
                    r["semantic_path"] or "",
                ):
                    conn.execute(
                        "UPDATE media_assets SET dir_level1 = ?, dir_level2 = ?, semantic_path = ? WHERE id = ?",
                        (dl1, dl2, spath, r["id"]),
                    )
                    sync_asset_fts(conn, int(r["id"]))
                    paths_changed += 1
                    if paths_changed % 200 == 0:
                        conn.commit()
            if paths_changed:
                conn.commit()
            return {"ok": True, "paths_changed": paths_changed, "audio_vault_scan_started": audio_vault_scan_started}
        return {"ok": True, "audio_vault_scan_started": audio_vault_scan_started}
    finally:
        conn.close()


@app.post("/api/settings/test-ai")
def api_test_ai(payload: ModelsProbePayload | None = None) -> dict[str, Any]:
    conn, cfg = _open_db()
    try:
        test_cfg = cfg
        if payload and payload.ai:
            ai_patch = json.loads(json.dumps(payload.ai))
            for section in ("gemini", "openai_compat"):
                if isinstance(ai_patch.get(section), dict) and not str(ai_patch[section].get("api_key") or "").strip():
                    ai_patch[section].pop("api_key", None)
            test_cfg = deep_merge(cfg, {"ai": ai_patch})
        client = get_ai_client(test_cfg)
        ok, message = client.test_connection()
        return {"ok": ok, "message": message}
    finally:
        conn.close()


@app.post("/api/settings/models")
def api_list_models(payload: ModelsProbePayload | None = None) -> dict[str, Any]:
    conn, cfg = _open_db()
    try:
        probe_cfg = cfg
        if payload and payload.ai:
            ai_patch = json.loads(json.dumps(payload.ai))
            for section in ("gemini", "openai_compat"):
                if isinstance(ai_patch.get(section), dict) and not str(ai_patch[section].get("api_key") or "").strip():
                    ai_patch[section].pop("api_key", None)
            probe_cfg = deep_merge(cfg, {"ai": ai_patch})
        ok, models, message = list_available_models(probe_cfg)
        return {"ok": ok, "models": models, "message": message}
    finally:
        conn.close()


@app.post("/api/settings/probe-models")
def api_probe_models(payload: ModelsProbePayload | None = None) -> dict[str, Any]:
    conn, cfg = _open_db()
    try:
        probe_cfg = cfg
        if payload and payload.ai:
            ai_patch = json.loads(json.dumps(payload.ai))
            for section in ("gemini", "openai_compat"):
                if isinstance(ai_patch.get(section), dict) and not str(ai_patch[section].get("api_key") or "").strip():
                    ai_patch[section].pop("api_key", None)
            probe_cfg = deep_merge(cfg, {"ai": ai_patch})
        return probe_callable_models(probe_cfg)
    finally:
        conn.close()


@app.post("/api/settings/dismiss-model-notice")
def api_dismiss_model_notice() -> dict[str, Any]:
    conn, _ = _open_db()
    try:
        conn.execute("DELETE FROM app_settings WHERE key = 'ai_model_notice'")
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


# ======================================================================
# Local Compute Environment Check & One-Click Installer Fallback
# ======================================================================


@app.get("/api/system/env-check")
def api_system_env_check() -> dict[str, Any]:
    return check_local_environment()


@app.post("/api/system/env-install")
def api_system_env_install() -> dict[str, Any]:
    if sys.platform not in ("darwin", "win32"):
        raise HTTPException(status_code=400, detail="轻量展示容器不支持直接安装桌面算力依赖，请在本地电脑端执行")
    ok, msg = start_client_install()
    if not ok:
        raise HTTPException(status_code=409, detail=msg)
    return {"ok": True, "message": msg}


@app.get("/api/system/env-install-status")
def api_system_env_install_status() -> dict[str, Any]:
    return get_install_status()


@app.get("/api/helper/installer.zip")
def api_helper_installer_zip() -> Response:
    cfg = load_config()
    zip_bytes = build_mac_helper_installer_zip(
        cfg,
        local_home_name=".cosmos-mediavault",
        launch_label="com.cosmos.mediavault.helper",
        url_scheme="cosmosvault",
        app_display_name="空影本机助手",
    )
    encoded_name = quote("安装本机算力助手.zip")
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": f"attachment; filename=\"mediavault-mac-helper-installer.zip\"; filename*=UTF-8''{encoded_name}",
            "Cache-Control": "no-store",
        },
    )


@app.get("/api/helper/install.sh")
def api_helper_install_sh(request: Request) -> Response:
    origin = str(request.base_url).rstrip("/")
    script_text = build_mac_helper_install_sh(origin)
    return Response(
        content=script_text.encode("utf-8"),
        media_type="text/plain; charset=utf-8",
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/export/fcpxml")
def api_export_fcpxml(ids: str = Query(...)) -> Response:
    """Export FCPXML 1.11 for given asset ids; I/O range marks become keyword ranges in FCP."""
    clean_ids = [int(x) for x in ids.split(",") if x.strip().isdigit()][:200]
    if not clean_ids:
        raise HTTPException(status_code=400, detail="未指定素材")
    conn, _cfg = _open_db()
    try:
        ph = ",".join("?" for _ in clean_ids)
        rows = conn.execute(
            f"SELECT a.*, c.name AS category_name FROM media_assets a JOIN categories c ON c.id = a.category_id WHERE a.id IN ({ph})",
            clean_ids,
        ).fetchall()
        by_id = {int(r["id"]): decode_asset_row(r) for r in rows}
        items: list[tuple[Path, dict[str, Any]]] = []
        for i in clean_ids:
            a = by_id.get(i)
            if a and a.get("source_path"):
                items.append((Path(a["source_path"]), a))
        if not items:
            raise HTTPException(status_code=404, detail="素材不存在")
        xml = build_fcpxml_for_assets(items, None)
    finally:
        conn.close()
    fname = "mediavault_marks.fcpxml" if len(items) > 1 else f"{Path(items[0][1]['filename']).stem}.fcpxml"
    return Response(
        content=xml.encode("utf-8"),
        media_type="application/xml",
        headers={"Content-Disposition": f"attachment; filename=\"export.fcpxml\"; filename*=UTF-8''{quote(fname)}"},
    )


@app.post("/api/system/import-fcp")
def api_system_import_fcp(payload: dict[str, Any]) -> dict[str, Any]:
    if sys.platform != "darwin":
        raise HTTPException(status_code=501, detail="仅 macOS 支持导入 Final Cut Pro")
    helper_cfg = load_helper_config()
    try:
        target = resolve_target_file(payload, helper_cfg)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not target.exists():
        raise HTTPException(status_code=404, detail=f"未找到原片文件: {target}")
    try:
        return import_media_into_fcp(target, payload, helper_cfg)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except subprocess.CalledProcessError as exc:
        raise HTTPException(status_code=500, detail=f"FCP 导入执行失败: {exc}")


@app.post("/api/system/activate-fcp")
def api_system_activate_fcp() -> dict[str, Any]:
    if sys.platform != "darwin":
        raise HTTPException(status_code=501, detail="仅 macOS 支持")
    subprocess.run(["open", "-a", "Final Cut Pro"], check=False, timeout=5)
    return {"ok": True}


@app.post("/api/ai/reset-usage")
def api_ai_reset_usage() -> dict[str, Any]:
    conn, _ = _open_db()
    try:
        reset_ai_usage(conn)
        return {"ok": True, "usage": get_ai_usage_summary(conn)}
    finally:
        conn.close()


# ======================================================================
# AI & Local ASR Backfill Jobs, Status Dashboard & Agent Chat
# ======================================================================


@app.post("/api/jobs/retry-ai")
def api_job_retry_ai(payload: RetryAiPayload | None = None) -> dict[str, Any]:
    if not HAS_PIL:
        raise HTTPException(status_code=400, detail="当前容器缺少 Pillow 图像库，无法拼接联系表执行 AI 识图补跑")
    body = payload or RetryAiPayload()

    def run_job(progress_cb):
        j_conn, j_cfg = _open_db()
        try:
            return batch_retry_ai(
                j_conn,
                j_cfg,
                asset_ids=body.asset_ids,
                force=body.force,
                progress_cb=progress_cb,
            )
        finally:
            j_conn.close()

    job_id = job_manager.submit("补跑 AI 画面识别与打标", run_job)
    return {"ok": True, "job_id": job_id}


@app.post("/api/jobs/run-asr")
def api_job_run_asr(payload: RunAsrPayload | None = None) -> dict[str, Any]:
    body = payload or RunAsrPayload()

    def run_job(progress_cb):
        j_conn, j_cfg = _open_db()
        try:
            return batch_run_asr(
                j_conn,
                j_cfg,
                asset_ids=body.asset_ids,
                force=body.force,
                progress_cb=progress_cb,
            )
        finally:
            j_conn.close()

    job_id = job_manager.submit("补跑本地 Whisper 口播转写", run_job)
    return {"ok": True, "job_id": job_id}


@app.get("/api/semantic/status")
def api_semantic_status() -> dict[str, Any]:
    conn, cfg = _open_db()
    try:
        return get_semantic_status(conn, cfg)
    finally:
        conn.close()


@app.post("/api/jobs/rebuild-embeddings")
def api_job_rebuild_embeddings(payload: RebuildEmbeddingsPayload | None = None) -> dict[str, Any]:
    body = payload or RebuildEmbeddingsPayload()

    def run_job(progress_cb):
        j_conn, j_cfg = _open_db()
        try:
            return rebuild_embeddings(
                j_conn,
                j_cfg,
                asset_ids=body.asset_ids,
                force=body.force,
                progress_cb=progress_cb,
            )
        finally:
            j_conn.close()

    job_id = job_manager.submit("构建语义检索向量索引", run_job)
    return {"ok": True, "job_id": job_id}


@app.get("/api/agent/search")
def api_agent_search(
    q: str = "",
    category_slug: str = "",
    category_id: int | None = None,
    media_type: str = "",
    status: str = "approved",
    broll_only: bool = False,
    favorite_only: bool = False,
    tag: str = "",
    dir_level1: str = "",
    aspect: str = "",
    min_duration: float | None = None,
    max_duration: float | None = None,
    semantic: bool = True,
    limit: int = Query(default=12, ge=1, le=50),
) -> dict[str, Any]:
    """Structured hybrid search endpoint tailored for MCP & coding agents."""
    conn, cfg = _open_db()
    try:
        where: list[str] = ["a.is_missing = 0"]
        params: list[Any] = []

        if category_slug.strip():
            cat_row = conn.execute("SELECT id FROM categories WHERE slug = ?", (category_slug.strip(),)).fetchone()
            if not cat_row:
                return {"ok": True, "query": q, "semantic_used": False, "total": 0, "items": []}
            where.append("a.category_id = ?")
            params.append(int(cat_row["id"]))
        elif category_id is not None:
            where.append("a.category_id = ?")
            params.append(category_id)

        _apply_status_filter(where, params, status, alias="a")

        if media_type in ("video", "image"):
            where.append("a.media_type = ?")
            params.append(media_type)
        if broll_only:
            where.append("a.is_broll = 1")
        if favorite_only:
            where.append("a.is_favorite = 1")
        if dir_level1.strip():
            where.append("a.dir_level1 = ?")
            params.append(dir_level1.strip())
        if tag.strip():
            where.append("a.tags LIKE ?")
            params.append(f'%"{tag.strip()}"%')
        if min_duration is not None:
            where.append("a.duration >= ?")
            params.append(float(min_duration))
        if max_duration is not None:
            where.append("a.duration <= ?")
            params.append(float(max_duration))
        if aspect == "landscape":
            where.append("a.width > a.height AND a.height > 0 AND (CAST(a.width AS REAL) / a.height) < 4.0")
        elif aspect == "portrait":
            where.append("a.height > a.width AND a.width > 0")
        elif aspect == "square":
            where.append("a.width > 0 AND a.height > 0 AND ABS(CAST(a.width AS REAL) / a.height - 1.0) <= 0.15")
        elif aspect == "long_scroll":
            where.append("a.height > 0 AND (CAST(a.width AS REAL) / a.height) >= 4.0")

        q_clean = q.strip()
        if q_clean:
            all_items, semantic_used, _sem_hits = _hybrid_query_assets(
                conn,
                cfg,
                base_where=where,
                base_params=params,
                q=q_clean,
                sort="relevance",
                semantic=semantic,
            )
            sliced = all_items[:limit]
            return {
                "ok": True,
                "query": q_clean,
                "semantic_used": semantic_used,
                "total": len(all_items),
                "items": [_format_agent_asset(cfg, it) for it in sliced],
            }

        where_sql = " AND ".join(where)
        total = int(conn.execute(f"SELECT COUNT(*) FROM media_assets a WHERE {where_sql}", params).fetchone()[0] or 0)
        rows = conn.execute(
            f"""
            SELECT a.*, c.name AS category_name, c.slug AS category_slug, c.thumb_mode AS category_thumb_mode
            FROM media_assets a
            JOIN categories c ON c.id = a.category_id
            WHERE {where_sql}
            ORDER BY a.is_favorite DESC, a.id DESC
            LIMIT ?
            """,
            [*params, limit],
        ).fetchall()
        return {
            "ok": True,
            "query": "",
            "semantic_used": False,
            "total": total,
            "items": [_format_agent_asset(cfg, r) for r in rows],
        }
    finally:
        conn.close()


@app.get("/api/agent/assets/{asset_id}")
def api_agent_get_asset(asset_id: int) -> dict[str, Any]:
    conn, cfg = _open_db()
    try:
        row = conn.execute(
            """
            SELECT a.*, c.name AS category_name, c.slug AS category_slug, c.thumb_mode AS category_thumb_mode
            FROM media_assets a
            JOIN categories c ON c.id = a.category_id
            WHERE a.id = ?
            """,
            (asset_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="资产不存在")
        return {"ok": True, "item": _format_agent_asset(cfg, row)}
    finally:
        conn.close()


@app.get("/api/ai/status")
def api_ai_status() -> dict[str, Any]:
    conn, cfg = _open_db()
    try:
        ai_cfg = cfg.get("ai", {})
        mode = ai_cfg.get("mode", "gemini")
        model = ai_cfg.get("gemini", {}).get("model") if mode == "gemini" else ai_cfg.get("openai_compat", {}).get("model")
        row = conn.execute(
            """
            SELECT
                COUNT(*) AS total_active,
                COALESCE(SUM(CASE WHEN ai_status = 'done' THEN 1 ELSE 0 END), 0) AS ai_done_count,
                COALESCE(SUM(CASE WHEN ai_status = 'failed' THEN 1 ELSE 0 END), 0) AS ai_failed_count,
                COALESCE(SUM(CASE WHEN ai_status = 'pending' THEN 1 ELSE 0 END), 0) AS ai_pending_count,
                COALESCE(SUM(CASE WHEN media_type = 'video' AND voice_verdict IN ('', 'skipped') THEN 1 ELSE 0 END), 0) AS asr_pending_count,
                COALESCE(SUM(CASE WHEN media_type = 'video' AND voice_note != '' THEN 1 ELSE 0 END), 0) AS asr_voiced_count
            FROM media_assets
            WHERE is_missing = 0 AND status != 'rejected'
            """
        ).fetchone()
        return {
            "mode": mode,
            "model": model or "",
            "pricing": get_model_pricing(model or ""),
            "usage": get_ai_usage_summary(conn),
            "notice": get_setting(conn, "ai_model_notice", None),
            "counts": dict(row) if row else {},
            "semantic": get_semantic_status(conn, cfg),
            "asr_engine": detect_asr_engine(str(cfg.get("asr", {}).get("engine") or "auto")),
            "job": job_manager.get_current(),
        }
    finally:
        conn.close()


@app.post("/api/ai/chat")
def api_ai_chat(payload: AiChatPayload) -> dict[str, Any]:
    conn, cfg = _open_db()
    try:
        query = payload.message.strip()
        # 1. Build catalog overview
        overview_row = conn.execute(
            """
            SELECT
                COUNT(*) AS total_active,
                COALESCE(SUM(CASE WHEN media_type = 'video' THEN 1 ELSE 0 END), 0) AS videos,
                COALESCE(SUM(CASE WHEN media_type = 'image' THEN 1 ELSE 0 END), 0) AS images,
                COALESCE(SUM(CASE WHEN ai_status = 'done' THEN 1 ELSE 0 END), 0) AS ai_done,
                COALESCE(SUM(CASE WHEN voice_note != '' THEN 1 ELSE 0 END), 0) AS has_voice
            FROM media_assets WHERE is_missing = 0 AND status != 'rejected'
            """
        ).fetchone()
        dir_rows = conn.execute(
            """
            SELECT dir_level1, dir_level2, COUNT(*) AS cnt
            FROM media_assets
            WHERE is_missing = 0 AND status != 'rejected'
            GROUP BY dir_level1, dir_level2
            ORDER BY cnt DESC LIMIT 12
            """
        ).fetchall()
        dir_summary = "；".join(f"{r['dir_level1']}/{r['dir_level2']}({r['cnt']}条)" for r in dir_rows)

        # 2. Retrieve candidate assets relevant to query words (or representative sample)
        filler_re = re.compile(
            r"(请问|请你|请|帮我|帮忙|给我|麻烦|我想要|我想|我要|想要|找一下|找找|找张|找个|找条|找出|查一下|查找|搜一下|搜索|检索|看看|有没有|有哪些|哪些|一张|一个|一条|一下|推荐|建议|素材|视频|图片|照片|文件|名字|叫做|就叫|叫|的)"
        )
        raw_terms: list[str] = []
        for seg in re.split(r"[\s,，。？！?!、/；;：:]+", query):
            seg = filler_re.sub(" ", seg)
            for t in seg.split():
                t = t.strip()
                if len(t) >= 2 and t not in raw_terms:
                    raw_terms.append(t)
        # 帖/贴 and 帖/帖 variants are used interchangeably in calligraphy names
        expanded: list[str] = []
        for t in raw_terms:
            for v in (t, t.replace("贴", "帖"), t.replace("帖", "贴")):
                if v not in expanded:
                    expanded.append(v)
        raw_terms = expanded
        matched_rows: list[Any] = []
        seen_ids: set[int] = set()
        for term in raw_terms[:10]:
            pat = f"%{term}%"
            rows = conn.execute(
                """
                SELECT a.*, c.name AS category_name
                FROM media_assets a
                JOIN categories c ON c.id = a.category_id
                WHERE a.is_missing = 0 AND a.status != 'rejected'
                  AND (a.filename LIKE ? OR a.relative_path LIKE ? OR a.source_path LIKE ?
                       OR a.semantic_path LIKE ? OR a.dir_level1 LIKE ? OR a.dir_level2 LIKE ? OR a.subfolder LIKE ?
                       OR a.summary LIKE ? OR a.voice_note LIKE ? OR a.voice_tail LIKE ? OR a.tags LIKE ? OR a.user_notes LIKE ?)
                ORDER BY (CASE WHEN a.filename LIKE ? THEN 0 WHEN a.relative_path LIKE ? THEN 1 ELSE 2 END) ASC,
                         a.is_favorite DESC, a.id DESC
                LIMIT 16
                """,
                [pat] * 14,
            ).fetchall()
            for r in rows:
                aid = int(r["id"])
                if aid not in seen_ids:
                    seen_ids.add(aid)
                    matched_rows.append(r)

        # Merge semantic vector candidates for vague / conceptual queries
        sem_chat_scores = semantic_rank_candidates(conn, cfg, query, top_k=16)
        if sem_chat_scores:
            missing_sem_ids = [aid for aid in sem_chat_scores if aid not in seen_ids]
            if missing_sem_ids:
                ph_sem = ",".join("?" for _ in missing_sem_ids)
                sem_rows = conn.execute(
                    f"""
                    SELECT a.*, c.name AS category_name
                    FROM media_assets a
                    JOIN categories c ON c.id = a.category_id
                    WHERE a.id IN ({ph_sem}) AND a.is_missing = 0 AND a.status != 'rejected'
                    """,
                    missing_sem_ids,
                ).fetchall()
                sem_by_id = {int(r["id"]): r for r in sem_rows}
                for aid in missing_sem_ids:
                    if aid in sem_by_id:
                        seen_ids.add(aid)
                        matched_rows.append(sem_by_id[aid])
                        if len(matched_rows) >= 28:
                            break

        if len(matched_rows) < 20:
            fill_rows = conn.execute(
                """
                SELECT a.*, c.name AS category_name
                FROM media_assets a
                JOIN categories c ON c.id = a.category_id
                WHERE a.is_missing = 0 AND a.status != 'rejected'
                ORDER BY a.is_favorite DESC, (CASE WHEN a.summary != '' THEN 0 ELSE 1 END) ASC, a.id DESC
                LIMIT 24
                """
            ).fetchall()
            for r in fill_rows:
                aid = int(r["id"])
                if aid not in seen_ids:
                    seen_ids.add(aid)
                    matched_rows.append(r)
                if len(matched_rows) >= 24:
                    break

        catalog_lines: list[str] = []
        for r in matched_rows[:24]:
            try:
                tlist = json.loads(r["tags"] or "[]")
            except Exception:
                tlist = []
            catalog_lines.append(
                f"[ID:{r['id']}] 文件名:{r['filename']} | 分类:{r['category_name']} | 路径:{r['relative_path'] or r['semantic_path'] or r['dir_level1']} "
                f"| 时长:{round(float(r['duration'] or 0), 1)}s | 状态:{r['status']} "
                f"| 口播:{(r['voice_note'] or '无')[:60]} | AI描述:{(r['summary'] or '待识图')[:80]} | 标签:{','.join(str(x) for x in tlist[:6])}"
            )

        ov = dict(overview_row) if overview_row else {}
        ai_prompts = cfg.get("ai", {}).get("prompts") or {}
        chat_role = str(ai_prompts.get("chat_assistant") or "").strip() or str(DEFAULT_AI_PROMPTS["chat_assistant"])
        system_prompt = (
            f"{chat_role}\n"
            f"当前馆藏总览：有效素材 {ov.get('total_active', 0)} 条（视频 {ov.get('videos', 0)}、图片 {ov.get('images', 0)}），"
            f"已完成 AI 识图 {ov.get('ai_done', 0)} 条，含口播场记 {ov.get('has_voice', 0)} 条。\n"
            f"主要目录分布：{dir_summary or '暂无'}\n"
            "以下是系统已按文件名/路径/描述/标签/口播预先检索到的相关素材清单（请只引用清单中真实存在的 ID，切勿编造不存在的 ID）：\n"
            + "\n".join(catalog_lines)
            + "\n\n请用简明专业的中文回答用户关于馆藏统计、剪辑选片建议或素材查找的问题。"
            "必须严格输出合法 JSON 对象（不要使用 markdown 代码块）：\n"
            '{"reply": "你的回答与剪辑建议", "recommended_asset_ids": [相关素材整数ID数组，最多6个；若无需推荐具体片段则为空数组[]]}'
        )

        msgs = [*payload.history[-8:], {"role": "user", "content": query}]
        client = get_ai_client(cfg)
        chat_res = client.chat(system_prompt, msgs)

        record_ai_usage(
            conn,
            purpose="chat",
            provider=chat_res.provider,
            model=chat_res.model,
            prompt_tokens=chat_res.prompt_tokens,
            output_tokens=chat_res.output_tokens,
            total_tokens=chat_res.total_tokens,
            estimated_cost_usd=chat_res.estimated_cost_usd,
            status="ok",
        )
        if chat_res.switched_from:
            overrides = get_setting(conn, "runtime_overrides", {})
            if not isinstance(overrides, dict):
                overrides = {}
            set_setting(conn, "runtime_overrides", deep_merge(overrides, {"ai": {"gemini": {"model": chat_res.model}}}))
            save_config_updates({"ai": {"gemini": {"model": chat_res.model}}})
            set_setting(
                conn,
                "ai_model_notice",
                {
                    "from_model": chat_res.switched_from,
                    "to_model": chat_res.model,
                    "reason": f"原模型 {chat_res.switched_from} 已下线，对话时已自动切换至 {chat_res.model}。",
                    "created_at": utc_now_iso(),
                },
            )

        assets_out: list[dict[str, Any]] = []
        if chat_res.recommended_asset_ids:
            ph = ",".join("?" for _ in chat_res.recommended_asset_ids)
            arows = conn.execute(
                f"""
                SELECT a.*, c.name AS category_name, c.slug AS category_slug, c.thumb_mode AS category_thumb_mode
                FROM media_assets a
                JOIN categories c ON c.id = a.category_id
                WHERE a.id IN ({ph}) AND a.is_missing = 0
                """,
                chat_res.recommended_asset_ids,
            ).fetchall()
            by_id = {int(ar["id"]): decode_asset_row(ar) for ar in arows}
            for aid in chat_res.recommended_asset_ids:
                if aid in by_id:
                    assets_out.append(by_id[aid])

        return {
            "ok": True,
            "reply": chat_res.reply,
            "assets": assets_out,
            "model": chat_res.model,
            "switched_from": chat_res.switched_from,
            "usage": {
                "prompt_tokens": chat_res.prompt_tokens,
                "output_tokens": chat_res.output_tokens,
                "total_tokens": chat_res.total_tokens,
                "estimated_cost_usd": chat_res.estimated_cost_usd,
            },
            "ai_usage": get_ai_usage_summary(conn),
        }
    except Exception as exc:
        err_clean = redact_secrets(str(exc))
        record_ai_usage(
            conn,
            purpose="chat",
            provider=str(cfg.get("ai", {}).get("mode", "gemini")),
            model="",
            status="error",
            error_message=err_clean,
        )
        raise HTTPException(status_code=500, detail=err_clean)
    finally:
        conn.close()


@app.get("/api/cache/stats")
def api_cache_stats() -> dict[str, Any]:
    conn, cfg = _open_db()
    try:
        return get_cache_stats(conn, cfg)
    finally:
        conn.close()


@app.post("/api/cache/clear-tmp")
def api_cache_clear_tmp() -> dict[str, Any]:
    conn, cfg = _open_db()
    try:
        res = clear_tmp_cache(cfg, preserve_active_batch=False, conn=conn)
        return {"ok": True, **res, "stats": get_cache_stats(conn, cfg)}
    finally:
        conn.close()


@app.post("/api/cache/clear-whisper")
def api_cache_clear_whisper() -> dict[str, Any]:
    conn, cfg = _open_db()
    try:
        res = clear_whisper_cache(cfg)
        return {"ok": True, **res, "stats": get_cache_stats(conn, cfg)}
    finally:
        conn.close()


@app.post("/api/helpers/register")
def api_register_helper(payload: HelperRegisterPayload) -> dict[str, Any]:
    conn, _ = _open_db()
    try:
        conn.execute(
            """
            INSERT INTO client_helpers (helper_id, hostname, os_name, arch, env_json, last_seen)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(helper_id) DO UPDATE SET
                hostname = excluded.hostname,
                os_name = excluded.os_name,
                arch = excluded.arch,
                env_json = excluded.env_json,
                last_seen = excluded.last_seen
            """,
            (
                payload.helper_id,
                payload.hostname,
                payload.os_name,
                payload.arch,
                json.dumps(payload.env, ensure_ascii=False),
                utc_now_iso(),
            ),
        )
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


@app.get("/api/helpers")
def api_list_helpers() -> dict[str, Any]:
    conn, _ = _open_db()
    try:
        rows = conn.execute("SELECT * FROM client_helpers ORDER BY last_seen DESC LIMIT 20").fetchall()
        items = []
        for r in rows:
            d = dict(r)
            try:
                d["env"] = json.loads(d.pop("env_json", "{}") or "{}")
            except Exception:
                d["env"] = {}
            items.append(d)
        return {"items": items}
    finally:
        conn.close()


@app.post("/api/cache/clear-proxies")
def api_cache_clear_proxies() -> dict[str, Any]:
    conn, cfg = _open_db()
    try:
        res = clear_all_proxies(conn, cfg)
        return {"ok": True, **res, "stats": get_cache_stats(conn, cfg)}
    finally:
        conn.close()


@app.post("/api/maintenance/sync-missing")
async def api_sync_missing_assets() -> dict[str, Any]:
    """Scan online mounts and purge DB records + cache for files deleted externally in Finder/NAS."""
    def _run() -> dict[str, Any]:
        conn, cfg = _open_db()
        try:
            res = reconcile_missing_assets(conn, cfg, allow_large_purge=False)
            res["stats"] = get_cache_stats(conn, cfg)
            return res
        finally:
            conn.close()

    return await run_in_threadpool(_run)


@app.post("/api/cache/rebuild-thumbs")
def api_cache_rebuild_thumbs() -> dict[str, Any]:
    if not HAS_PROCESSING_LIBS:
        raise HTTPException(status_code=400, detail="当前运行环境缺少 FFmpeg / OpenCV，请先安装本机依赖后重建缩略图")

    def run_job(progress_cb):
        j_conn, j_cfg = _open_db()
        try:
            return rebuild_category_thumbs(j_conn, j_cfg, progress_cb=progress_cb)
        finally:
            j_conn.close()

    job_id = job_manager.submit("按分类规则重建缩略图", run_job)
    return {"ok": True, "job_id": job_id}


@app.get("/api/batch-jobs")
def api_list_batch_jobs() -> dict[str, Any]:
    conn, _ = _open_db()
    try:
        rows = conn.execute("SELECT * FROM batch_jobs ORDER BY id DESC LIMIT 20").fetchall()
        return {"items": [dict(r) for r in rows]}
    finally:
        conn.close()


# ======================================================================
# Media & Thumbnail Streaming (with LRU touch & Range 206)
# ======================================================================


@app.get("/api/media/thumb/{subpath:path}")
def api_serve_thumb(subpath: str) -> FileResponse:
    cfg = load_config()
    data_dir = get_data_dir(cfg)
    try:
        target = safe_join_under(data_dir, subpath)
    except PermissionError:
        raise HTTPException(status_code=403, detail="非法路径")
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="缩略图不存在")
    media_type, _ = mimetypes.guess_type(str(target))
    return FileResponse(
        str(target),
        media_type=media_type or "image/jpeg",
        headers={"Cache-Control": "public, max-age=86400"},
    )


def _stream_file_range(request: Request, file_path: Path, media_type: str | None = None) -> Response:
    if not file_path.exists() or not file_path.is_file():
        raise HTTPException(status_code=404, detail="媒体文件不存在")

    file_size = file_path.stat().st_size
    guessed, _ = mimetypes.guess_type(str(file_path))
    ctype = media_type or guessed or "video/mp4"
    range_header = request.headers.get("range")

    if not range_header:
        def iter_full():
            with file_path.open("rb") as fh:
                while chunk := fh.read(256 * 1024):
                    yield chunk

        return StreamingResponse(
            iter_full(),
            status_code=200,
            media_type=ctype,
            headers={"Accept-Ranges": "bytes", "Content-Length": str(file_size), "Cache-Control": "public, max-age=3600"},
        )

    match = re.match(r"bytes=(\d*)-(\d*)", range_header.strip())
    if not match:
        raise HTTPException(status_code=416, detail="无效的 Range 请求头")

    start_str, end_str = match.groups()
    if start_str == "" and end_str == "":
        raise HTTPException(status_code=416, detail="无效的 Range 范围")

    if start_str == "":
        suffix_len = int(end_str)
        start = max(0, file_size - suffix_len)
        end = file_size - 1
    else:
        start = int(start_str)
        end = int(end_str) if end_str else file_size - 1

    if start >= file_size or end < start:
        return Response(status_code=416, headers={"Content-Range": f"bytes */{file_size}"})
    end = min(end, file_size - 1)
    content_length = end - start + 1

    def iter_range():
        remaining = content_length
        with file_path.open("rb") as fh:
            fh.seek(start)
            while remaining > 0:
                chunk = fh.read(min(256 * 1024, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)
                yield chunk

    return StreamingResponse(
        iter_range(),
        status_code=206,
        media_type=ctype,
        headers={
            "Accept-Ranges": "bytes",
            "Content-Range": f"bytes {start}-{end}/{file_size}",
            "Content-Length": str(content_length),
            "Cache-Control": "public, max-age=3600",
        },
    )


@app.get("/api/media/proxy/{subpath:path}")
def api_serve_proxy(request: Request, subpath: str) -> Response:
    conn, cfg = _open_db()
    try:
        data_dir = get_data_dir(cfg)
        try:
            target = safe_join_under(data_dir, subpath)
        except PermissionError:
            raise HTTPException(status_code=403, detail="非法路径")
        if target.exists():
            try:
                os.utime(target, None)
                conn.execute("UPDATE media_assets SET last_accessed_at = ? WHERE proxy_path = ?", (utc_now_iso(), subpath))
                conn.commit()
            except Exception:
                pass
        return _stream_file_range(request, target, "video/mp4")
    finally:
        conn.close()


@app.get("/api/media/original/{asset_id}")
def api_serve_original(request: Request, asset_id: int) -> Response:
    conn, cfg = _open_db()
    try:
        row = conn.execute("SELECT * FROM media_assets WHERE id = ?", (asset_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="资产不存在")
        target = resolve_asset_host_path(cfg, dict(row))
        if not target or not target.exists():
            raise HTTPException(status_code=404, detail="原片磁盘未挂载或文件已移动")
        return _stream_file_range(request, target)
    finally:
        conn.close()


@app.get("/api/media/download/{asset_id}")
def api_download_media(asset_id: int, variant: str = Query(default="original")) -> FileResponse:
    """Serve original or 720p proxy with Content-Disposition attachment for mobile/tablet saving."""
    conn, cfg = _open_db()
    try:
        row = conn.execute("SELECT * FROM media_assets WHERE id = ?", (asset_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="资产不存在")
        data_dir = get_data_dir(cfg)
        target: Path | None = None
        dl_name = str(row["filename"] or f"asset_{asset_id}")
        ctype: str | None = None

        if variant == "proxy" and row["proxy_path"]:
            try:
                cand = safe_join_under(data_dir, str(row["proxy_path"]))
                if cand.exists() and cand.is_file():
                    target = cand
                    dl_name = f"{Path(dl_name).stem}_720p.mp4"
                    ctype = "video/mp4"
            except PermissionError:
                pass

        if target is None:
            target = resolve_asset_host_path(cfg, dict(row))
            if not target or not target.exists() or not target.is_file():
                raise HTTPException(status_code=404, detail="原片磁盘未挂载或文件已移动")
            guessed, _ = mimetypes.guess_type(str(target))
            ctype = guessed or "application/octet-stream"

        encoded_name = quote(dl_name)
        return FileResponse(
            str(target),
            media_type=ctype or "application/octet-stream",
            headers={
                "Content-Disposition": f"attachment; filename=\"media\"; filename*=UTF-8''{encoded_name}",
                "Cache-Control": "no-store",
            },
        )
    finally:
        conn.close()


class WorkerAsrCandidatesPayload(BaseModel):
    asset_ids: list[int] | None = None
    force: bool = False


class WorkerAsrResultPayload(BaseModel):
    asset_id: int
    voice_note: str = ""
    voice_tail: str = ""
    voice_verdict: str = "silent"
    voice_keywords: list[str] = Field(default_factory=list)
    matched_word: str = ""


@app.get("/api/worker/config")
def api_worker_config() -> dict[str, Any]:
    """Expose sanitized categories & scanner/ASR config so Mac local compute worker runs in lockstep with NAS."""
    conn, cfg = _open_db()
    try:
        runtime_cfg = get_runtime_config(conn, cfg)
        safe_cfg = {
            "storage": runtime_cfg.get("storage", {}),
            "paths": runtime_cfg.get("paths", {}),
            "scanner": runtime_cfg.get("scanner", {}),
            "asr": runtime_cfg.get("asr", {}),
            "ai": {
                "mode": runtime_cfg.get("ai", {}).get("mode", "gemini"),
            },
        }
        return {
            "ok": True,
            "categories": list_categories(conn, with_counts=False),
            "config": safe_cfg,
        }
    finally:
        conn.close()


@app.post("/api/worker/asr-candidates")
def api_worker_asr_candidates(payload: WorkerAsrCandidatesPayload | None = None) -> dict[str, Any]:
    """Return video assets awaiting bounded Whisper ASR so Mac worker can transcribe without loading NAS CPU."""
    body = payload or WorkerAsrCandidatesPayload()
    conn, cfg = _open_db()
    try:
        runtime_cfg = get_runtime_config(conn, cfg)
        if body.asset_ids:
            ph = ",".join("?" for _ in body.asset_ids)
            rows = conn.execute(
                f"SELECT a.*, c.name AS category_name FROM media_assets a JOIN categories c ON c.id = a.category_id "
                f"WHERE a.id IN ({ph}) AND a.media_type = 'video' AND a.is_missing = 0 ORDER BY a.id ASC",
                body.asset_ids,
            ).fetchall()
        else:
            cond = "a.media_type = 'video' AND a.is_missing = 0 AND a.status != 'rejected'"
            if not body.force:
                cond += " AND a.voice_verdict IN ('', 'skipped')"
            rows = conn.execute(
                f"SELECT a.*, c.name AS category_name FROM media_assets a JOIN categories c ON c.id = a.category_id "
                f"WHERE {cond} ORDER BY a.id ASC"
            ).fetchall()
        return {
            "ok": True,
            "items": [decode_asset_row(r) for r in rows],
            "asr": runtime_cfg.get("asr", {}),
        }
    finally:
        conn.close()


@app.post("/api/worker/asr-result")
def api_worker_asr_result(payload: WorkerAsrResultPayload) -> dict[str, Any]:
    """Receive bounded ASR transcription from Mac local worker and apply triage cleanly inside single NAS SQLite writer."""
    conn, cfg = _open_db()
    try:
        runtime_cfg = get_runtime_config(conn, cfg)
        row = conn.execute("SELECT * FROM media_assets WHERE id = ?", (payload.asset_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="资产不存在")
        asset_row = dict(row)
        cat = conn.execute("SELECT * FROM categories WHERE id = ?", (asset_row["category_id"],)).fetchone()
        cat_enable_ai = bool(cat["enable_ai"]) if cat else True

        try:
            cur_tags = json.loads(asset_row.get("tags") or "[]")
        except json.JSONDecodeError:
            cur_tags = []
        v_kws = [str(k).strip() for k in payload.voice_keywords if str(k).strip()]
        merged_tags = list(dict.fromkeys([*v_kws, *cur_tags]))[:6]

        try:
            issues = json.loads(asset_row.get("quality_issues") or "[]")
        except json.JSONDecodeError:
            issues = []

        new_status = asset_row["status"]
        new_ai_status = asset_row.get("ai_status") or "pending"
        verdict = (payload.voice_verdict or "silent").strip()

        if verdict == "negative":
            new_status = "rejected"
            new_ai_status = "skipped"
            msg = f"口播结语判废（{payload.matched_word or '重拍'}）"
            if msg not in issues:
                issues.append(msg)
            delete_asset_proxy(conn, runtime_cfg, payload.asset_id)
        elif verdict == "positive":
            new_status = "approved"
            issues = [iss for iss in issues if "AI" in iss]
            if new_ai_status == "skipped" and cat_enable_ai:
                new_ai_status = "pending"

        conn.execute(
            """
            UPDATE media_assets SET
                voice_note = ?, voice_tail = ?, voice_verdict = ?, voice_keywords = ?,
                tags = ?, status = ?, quality_issues = ?, ai_status = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                payload.voice_note.strip(),
                payload.voice_tail.strip(),
                verdict,
                json.dumps(v_kws, ensure_ascii=False),
                json.dumps(merged_tags, ensure_ascii=False),
                new_status,
                json.dumps(issues, ensure_ascii=False),
                new_ai_status,
                utc_now_iso(),
                payload.asset_id,
            ),
        )
        sync_asset_fts(conn, payload.asset_id)
        conn.commit()
        checkpoint_wal(conn)
        refresh_asset_embedding_async(payload.asset_id)

        updated = conn.execute(
            """
            SELECT a.*, c.name AS category_name, c.slug AS category_slug, c.thumb_mode AS category_thumb_mode
            FROM media_assets a JOIN categories c ON c.id = a.category_id WHERE a.id = ?
            """,
            (payload.asset_id,),
        ).fetchone()
        return {"ok": True, "item": decode_asset_row(updated)}
    finally:
        conn.close()


@app.post("/api/worker/ingest-asset")
async def api_worker_ingest_asset(
    meta_json: str = Form(...),
    thumbs: list[UploadFile] = File(default=[]),
    proxy: UploadFile | None = File(default=None),
) -> dict[str, Any]:
    """Receive computed metadata + thumbnails + 720p VideoToolbox proxy from Mac helper and run NAS cloud Gemini AI."""
    try:
        meta = json.loads(meta_json)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="meta_json 格式错误")

    uid = str(meta.get("asset_uid") or "").strip()
    if not uid or not re.fullmatch(r"[a-zA-Z0-9_-]{8,40}", uid):
        raise HTTPException(status_code=400, detail="无效 asset_uid")

    thumb_blobs: list[bytes] = []
    for tf in thumbs:
        data = await tf.read()
        if data:
            thumb_blobs.append(data)

    proxy_bytes = b""
    if proxy is not None and meta.get("status") != "rejected":
        proxy_bytes = await proxy.read()

    def _ingest_sync() -> dict[str, Any]:
        conn, cfg = _open_db()
        try:
            runtime_cfg = get_runtime_config(conn, cfg)
            data_dir = get_data_dir(runtime_cfg)
            cache_dirs = get_cache_dirs(runtime_cfg)

            cat_id = int(meta["category_id"])
            cat_row = conn.execute("SELECT * FROM categories WHERE id = ?", (cat_id,)).fetchone()
            if not cat_row:
                raise HTTPException(status_code=404, detail="目标分类不存在")
            cat = dict(cat_row)

            # Save uploaded thumbnails into data/cache/thumbnails/ (remove stale extras first)
            saved_thumbs: list[str] = []
            if thumb_blobs:
                existing_row = conn.execute("SELECT thumb_paths FROM media_assets WHERE asset_uid = ?", (uid,)).fetchone()
                _cleanup_asset_thumb_files(
                    runtime_cfg,
                    uid,
                    (existing_row["thumb_paths"] if existing_row else "[]") or "[]",
                    keep_rel_paths=None,
                )
            for idx, blob in enumerate(thumb_blobs):
                t_rel = f"cache/thumbnails/{uid}_t{idx}.jpg"
                t_abs = data_dir / t_rel
                t_abs.parent.mkdir(parents=True, exist_ok=True)
                t_abs.write_bytes(blob)
                saved_thumbs.append(t_rel)
            if not saved_thumbs and isinstance(meta.get("thumb_paths"), list):
                saved_thumbs = [str(p) for p in meta["thumb_paths"] if str(p)]

            # Save optional 720p proxy into data/cache/proxies/
            proxy_rel = ""
            if proxy_bytes and meta.get("status") != "rejected":
                proxy_rel = f"cache/proxies/{uid}_720p.mp4"
                p_abs = data_dir / proxy_rel
                p_abs.parent.mkdir(parents=True, exist_ok=True)
                p_abs.write_bytes(proxy_bytes)

            now = utc_now_iso()
            status = str(meta.get("status") or "approved")
            ai_status = str(meta.get("ai_status") or ("pending" if (cat["enable_ai"] and status != "rejected") else "skipped"))
            if status == "rejected":
                proxy_rel = ""

            quality_json = json.dumps(meta.get("quality_issues") or [], ensure_ascii=False)
            v_kws_json = json.dumps(meta.get("voice_keywords") or [], ensure_ascii=False)
            tags_json = json.dumps(meta.get("tags") or [], ensure_ascii=False)
            thumbs_json = json.dumps(saved_thumbs, ensure_ascii=False)
            pre_existing = conn.execute("SELECT id FROM media_assets WHERE asset_uid = ?", (uid,)).fetchone()
            is_new_asset = pre_existing is None

            mount_id_val = str(meta.get("mount_id") or "")
            source_path_val = str(meta.get("source_path") or "")
            rel_path_val = str(meta.get("relative_path") or "")
            subfolder_val = str(meta.get("subfolder") or "")
            if mount_id_val == "__uploads__":
                dir_level1_val = str(meta.get("dir_level1") or "") or str(cat.get("name") or "")
                dir_level2_val = str(meta.get("dir_level2") or "") or "默认目录"
                semantic_path_val = str(meta.get("semantic_path") or "") or dir_level1_val
            else:
                dir_level1_val, dir_level2_val, semantic_path_val = extract_semantic_path(
                    rel_path_val,
                    source_path_val,
                    subfolder_val,
                    str(cat.get("name") or "默认分类"),
                    cfg=runtime_cfg,
                )

            conn.execute(
                """
                INSERT INTO media_assets (
                    asset_uid, category_id, mount_id, source_path, relative_path, subfolder,
                    dir_level1, dir_level2, semantic_path, filename, ext, media_type,
                    file_size, mtime, duration, width, height, fps, codec, has_audio, captured_at, start_tc, start_tc_rate,
                    thumb_paths, contact_sheet_path, proxy_path, last_accessed_at,
                    sharpness_score, motion_score, brightness_score, quality_issues, status,
                    voice_note, voice_tail, voice_verdict, voice_keywords, tags,
                    ai_status, needs_processing, is_missing, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?)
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
                    proxy_path = CASE WHEN excluded.proxy_path != '' THEN excluded.proxy_path ELSE media_assets.proxy_path END,
                    last_accessed_at = CASE WHEN excluded.proxy_path != '' THEN excluded.last_accessed_at ELSE media_assets.last_accessed_at END,
                    sharpness_score = excluded.sharpness_score,
                    motion_score = excluded.motion_score,
                    brightness_score = excluded.brightness_score,
                    quality_issues = excluded.quality_issues,
                    status = excluded.status,
                    voice_note = excluded.voice_note,
                    voice_tail = excluded.voice_tail,
                    voice_verdict = excluded.voice_verdict,
                    voice_keywords = excluded.voice_keywords,
                    tags = CASE WHEN media_assets.ai_status = 'done' AND media_assets.tags != '[]' THEN media_assets.tags ELSE excluded.tags END,
                    ai_status = CASE WHEN media_assets.ai_status = 'done' AND ? = 0 THEN 'done' ELSE excluded.ai_status END,
                    needs_processing = 0,
                    is_missing = 0,
                    updated_at = excluded.updated_at
                """,
                (
                    uid,
                    cat_id,
                    mount_id_val,
                    source_path_val,
                    rel_path_val,
                    subfolder_val,
                    dir_level1_val,
                    dir_level2_val,
                    semantic_path_val,
                    str(meta.get("filename") or ""),
                    str(meta.get("ext") or ""),
                    str(meta.get("media_type") or "video"),
                    int(meta.get("file_size") or 0),
                    float(meta.get("mtime") or 0.0),
                    float(meta.get("duration") or 0.0),
                    int(meta.get("width") or 0),
                    int(meta.get("height") or 0),
                    float(meta.get("fps") or 0.0),
                    str(meta.get("codec") or ""),
                    int(bool(meta.get("has_audio", 0))),
                    str(meta.get("captured_at") or ""),
                    str(meta.get("start_tc") or ""),
                    str(meta.get("start_tc_rate") or ""),
                    thumbs_json,
                    proxy_rel,
                    now if proxy_rel else "",
                    meta.get("sharpness_score"),
                    meta.get("motion_score"),
                    meta.get("brightness_score"),
                    quality_json,
                    status,
                    str(meta.get("voice_note") or ""),
                    str(meta.get("voice_tail") or ""),
                    str(meta.get("voice_verdict") or ""),
                    v_kws_json,
                    tags_json,
                    ai_status,
                    now,
                    now,
                    1 if bool(meta.get("force_ai", False)) else 0,
                ),
            )
            row = conn.execute("SELECT * FROM media_assets WHERE asset_uid = ?", (uid,)).fetchone()
            asset_id = int(row["id"])
            sync_asset_fts(conn, asset_id)
            conn.commit()

            ai_tagged = False
            run_ai = bool(meta.get("run_ai", True))
            if run_ai and row["status"] != "rejected" and (bool(meta.get("force_ai", False)) or row["ai_status"] in ("pending", "failed")):
                ai_tagged = run_ai_vision_for_existing_asset(conn, runtime_cfg, dict(row), cat, data_dir, cache_dirs["tmp"])

            enforce_proxy_lru_limit(conn, runtime_cfg)
            checkpoint_wal(conn, mode="PASSIVE")
            if row["status"] != "rejected":
                refresh_asset_embedding_async(asset_id)

            final_row = conn.execute(
                """
                SELECT a.*, c.name AS category_name, c.slug AS category_slug, c.thumb_mode AS category_thumb_mode
                FROM media_assets a JOIN categories c ON c.id = a.category_id WHERE a.id = ?
                """,
                (asset_id,),
            ).fetchone()
            return {
                "ok": True,
                "asset_id": asset_id,
                "is_new": is_new_asset,
                "item": decode_asset_row(final_row),
                "ai_tagged": ai_tagged,
            }
        finally:
            conn.close()

    return await run_in_threadpool(_ingest_sync)


# ======================================================================
# Custom Branding (Avatar / Banner / Logo) & Dual-Source Updater
# ======================================================================

_BRANDING_SLOTS: dict[str, dict[str, Any]] = {
    "avatar": {"default": "default-avatar.jpg", "media_type": "image/jpeg", "max_size": (512, 512), "fmt": "JPEG", "ext": "jpg"},
    "logo": {"default": "default-logo.png", "media_type": "image/png", "max_size": (1024, 1024), "fmt": "PNG", "ext": "png"},
    "banner": {"default": "default-banner.jpg", "media_type": "image/jpeg", "max_size": (1920, 800), "fmt": "JPEG", "ext": "jpg"},
}


def _sync_macos_app_bundle_icon(src_img_path: Path) -> bool:
    """When running from a writable macOS .app bundle, sync AppIcon.icns with the user's logo."""
    if sys.platform != "darwin":
        return False
    bundle_raw = os.environ.get("VAULT_APP_BUNDLE_PATH", "").strip()
    if not bundle_raw:
        return False
    bundle_path = Path(bundle_raw).expanduser()
    res_dir = bundle_path / "Contents" / "Resources"
    if not bundle_path.is_dir() or not res_dir.is_dir() or not src_img_path.exists():
        return False

    import tempfile
    from PIL import Image, ImageDraw, ImageOps

    try:
        with tempfile.TemporaryDirectory(prefix="cosmos_icon_") as tmp_str:
            iconset = Path(tmp_str) / "AppIcon.iconset"
            iconset.mkdir(parents=True, exist_ok=True)
            size = 1024
            inner = 840
            pad = (size - inner) // 2

            with Image.open(src_img_path) as raw:
                rgb = ImageOps.exif_transpose(raw).convert("RGBA")
                w, h = rgb.size
                side = min(w, h)
                left = (w - side) // 2
                top = (h - side) // 2
                square = rgb.crop((left, top, left + side, top + side)).resize((inner, inner), Image.Resampling.LANCZOS)

            mask = Image.new("L", (inner, inner), 0)
            draw = ImageDraw.Draw(mask)
            draw.rounded_rectangle((0, 0, inner - 1, inner - 1), radius=int(inner * 0.225), fill=255)

            canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
            canvas.paste(square, (pad, pad), mask)

            rim = Image.new("RGBA", (size, size), (0, 0, 0, 0))
            rdraw = ImageDraw.Draw(rim)
            rdraw.rounded_rectangle(
                (pad, pad, pad + inner - 1, pad + inner - 1),
                radius=int(inner * 0.225),
                outline=(255, 255, 255, 42),
                width=3,
            )
            canvas = Image.alpha_composite(canvas, rim)

            specs = [
                ("icon_16x16.png", 16),
                ("icon_16x16@2x.png", 32),
                ("icon_32x32.png", 32),
                ("icon_32x32@2x.png", 64),
                ("icon_128x128.png", 128),
                ("icon_128x128@2x.png", 256),
                ("icon_256x256.png", 256),
                ("icon_256x256@2x.png", 512),
                ("icon_512x512.png", 512),
                ("icon_512x512@2x.png", 1024),
            ]
            for fn, px in specs:
                resized = canvas.resize((px, px), Image.Resampling.LANCZOS)
                resized.save(iconset / fn, "PNG")

            out_icns = res_dir / "AppIcon.icns"
            proc = subprocess.run(
                ["iconutil", "-c", "icns", str(iconset), "-o", str(out_icns)],
                capture_output=True,
                text=True,
                check=False,
            )
            if proc.returncode != 0:
                return False
            os.utime(bundle_path, None)
            return True
    except Exception:
        return False


@app.get("/api/branding/{slot}")
def api_get_branding_asset(slot: str) -> FileResponse:
    if slot not in _BRANDING_SLOTS:
        raise HTTPException(status_code=404, detail="未知的品牌视觉槽位")
    cfg = load_config()
    bdir = get_branding_dir(cfg)
    for ext, mtype in (("png", "image/png"), ("jpg", "image/jpeg"), ("jpeg", "image/jpeg"), ("webp", "image/webp")):
        cand = bdir / f"{slot}.{ext}"
        if cand.exists() and cand.is_file():
            return FileResponse(str(cand), media_type=mtype, headers={"Cache-Control": "no-cache, must-revalidate"})
    spec = _BRANDING_SLOTS[slot]
    fallback = STATIC_DIR / "assets" / spec["default"]
    return FileResponse(str(fallback), media_type=spec["media_type"], headers={"Cache-Control": "no-cache, must-revalidate"})


@app.post("/api/settings/branding/{slot}")
async def api_upload_branding_asset(slot: str, file: UploadFile = File(...)) -> dict[str, Any]:
    if slot not in _BRANDING_SLOTS:
        raise HTTPException(status_code=404, detail="未知的品牌视觉槽位")
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="上传文件为空")
    if len(raw) > 10 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="图片大小不能超过 10 MB")
    ext_in = Path(file.filename or "").suffix.lower().lstrip(".")
    if ext_in not in ("jpg", "jpeg", "png", "webp"):
        raise HTTPException(status_code=400, detail="仅支持 JPG / PNG / WebP 格式图片")

    from io import BytesIO
    try:
        from PIL import Image, ImageOps
    except ImportError:
        raise HTTPException(status_code=500, detail="缺少 Pillow 图像处理库，无法处理上传图片")

    spec = _BRANDING_SLOTS[slot]
    conn, cfg = _open_db()
    try:
        bdir = get_branding_dir(cfg)
        for old in bdir.glob(f"{slot}.*"):
            old.unlink(missing_ok=True)
        try:
            with Image.open(BytesIO(raw)) as im_raw:
                im = ImageOps.exif_transpose(im_raw)
                im.thumbnail(spec["max_size"], Image.Resampling.LANCZOS)
                out_path = bdir / f"{slot}.{spec['ext']}"
                if spec["fmt"] == "PNG":
                    im.convert("RGBA").save(out_path, "PNG", optimize=True)
                else:
                    im.convert("RGB").save(out_path, "JPEG", quality=90, optimize=True)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"图片解析失败: {exc}")

        ver = int(datetime.now(timezone.utc).timestamp())
        if slot == "logo":
            try:
                _sync_macos_app_bundle_icon(out_path)
            except Exception:
                pass
        existing_overrides = get_setting(conn, "runtime_overrides", {})
        if not isinstance(existing_overrides, dict):
            existing_overrides = {}
        patch = {"site": {"branding_versions": {slot: ver}}}
        set_setting(conn, "runtime_overrides", deep_merge(existing_overrides, patch))
        save_config_updates(patch)
        return {"ok": True, "slot": slot, "version": ver, "url": f"/api/branding/{slot}?v={ver}"}
    finally:
        conn.close()


@app.delete("/api/settings/branding/{slot}")
def api_reset_branding_asset(slot: str) -> dict[str, Any]:
    if slot not in _BRANDING_SLOTS:
        raise HTTPException(status_code=404, detail="未知的品牌视觉槽位")
    conn, cfg = _open_db()
    try:
        bdir = get_branding_dir(cfg)
        for old in bdir.glob(f"{slot}.*"):
            old.unlink(missing_ok=True)
        if slot == "logo":
            try:
                default_logo = STATIC_DIR / "assets" / _BRANDING_SLOTS["logo"]["default"]
                _sync_macos_app_bundle_icon(default_logo)
            except Exception:
                pass
        ver = int(datetime.now(timezone.utc).timestamp())
        existing_overrides = get_setting(conn, "runtime_overrides", {})
        if not isinstance(existing_overrides, dict):
            existing_overrides = {}
        patch = {"site": {"branding_versions": {slot: ver}}}
        set_setting(conn, "runtime_overrides", deep_merge(existing_overrides, patch))
        save_config_updates(patch)
        return {"ok": True, "slot": slot, "version": ver, "url": f"/api/branding/{slot}?v={ver}"}
    finally:
        conn.close()


def _resolve_bind_host_port(request: Request) -> tuple[str, int]:
    """Resolve active uvicorn bind host/port from CLI argv, request URL, or PORT env."""
    host = "127.0.0.1"
    port_val: int | None = None
    argv = sys.argv or []
    for idx, arg in enumerate(argv):
        if arg == "--host" and idx + 1 < len(argv):
            cand_host = str(argv[idx + 1]).strip()
            if cand_host:
                host = cand_host
        elif arg.startswith("--host="):
            cand_host = arg.split("=", 1)[1].strip()
            if cand_host:
                host = cand_host
        elif arg == "--port" and idx + 1 < len(argv):
            try:
                port_val = int(argv[idx + 1])
            except ValueError:
                pass
        elif arg.startswith("--port="):
            try:
                port_val = int(arg.split("=", 1)[1].strip())
            except ValueError:
                pass

    if port_val is None and request.url and request.url.port:
        try:
            port_val = int(request.url.port)
        except (TypeError, ValueError):
            port_val = None
    if port_val is None:
        try:
            port_val = int(os.environ.get("PORT", "8000"))
        except ValueError:
            port_val = 8000
    return host, port_val


def _spawn_self_restart(target_app_dir: Path, host: str, port: int) -> None:
    """Spawn a detached helper process to stop old uvicorn, wait for port release, and exec new uvicorn."""
    out_log = os.devnull
    err_log = os.devnull
    data_dir_env = os.environ.get("VAULT_DATA_DIR", "").strip()
    if data_dir_env:
        logs_dir = Path(data_dir_env).expanduser().resolve().parent / "logs"
        if logs_dir.is_dir():
            out_log = str(logs_dir / "web.out.log")
            err_log = str(logs_dir / "web.err.log")

    helper_script = """
import os, signal, socket, sys, time

old_pid = int(sys.argv[1])
target_app_dir = sys.argv[2]
host = sys.argv[3]
port = int(sys.argv[4])
out_log = sys.argv[5]
err_log = sys.argv[6]

time.sleep(0.45)

try:
    os.kill(old_pid, signal.SIGTERM)
except ProcessLookupError:
    pass

probe_host = "127.0.0.1" if host in ("0.0.0.0", "::", "") else host
deadline = time.monotonic() + 10.0
killed_force = False
while time.monotonic() < deadline:
    pid_alive = True
    try:
        os.kill(old_pid, 0)
    except ProcessLookupError:
        pid_alive = False
    except PermissionError:
        pid_alive = True

    if pid_alive and not killed_force and deadline - time.monotonic() < 2.0:
        try:
            os.kill(old_pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        killed_force = True

    port_busy = False
    try:
        with socket.create_connection((probe_host, port), timeout=0.25):
            port_busy = True
    except OSError:
        port_busy = False

    if not pid_alive and not port_busy:
        break
    time.sleep(0.15)

out_fd = os.open(out_log, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
err_fd = os.open(err_log, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
os.dup2(out_fd, 1)
os.dup2(err_fd, 2)
if out_fd > 2:
    os.close(out_fd)
if err_fd > 2:
    os.close(err_fd)

os.execv(
    sys.executable,
    [
        sys.executable,
        "-m",
        "uvicorn",
        "main:app",
        "--app-dir",
        target_app_dir,
        "--host",
        host,
        "--port",
        str(port),
    ],
)
"""

    subprocess.Popen(
        [
            sys.executable,
            "-c",
            helper_script,
            str(os.getpid()),
            str(target_app_dir.resolve()),
            host,
            str(port),
            out_log,
            err_log,
        ],
        start_new_session=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=os.environ.copy(),
    )


@app.get("/api/system/version")
def api_system_version() -> dict[str, Any]:
    return {
        "ok": True,
        "version": get_running_version(),
        "staged_version": get_staged_version(),
        "pid": os.getpid(),
        "app_name": APP_NAME,
    }


@app.get("/api/system/check-update")
async def api_system_check_update() -> dict[str, Any]:
    return await run_in_threadpool(check_for_updates)


@app.post("/api/system/apply-update")
async def api_system_apply_update(request: Request) -> dict[str, Any]:
    host = request.client.host if request.client else ""
    if host not in ("127.0.0.1", "::1", "localhost"):
        raise HTTPException(status_code=403, detail="仅限本机访问执行端内更新")
    res = await run_in_threadpool(apply_hot_update)
    if res.get("ok"):
        target_app_dir = Path(str(res.get("target_app_dir") or get_active_app_dir_for_restart()))
        bind_host, bind_port = _resolve_bind_host_port(request)
        _spawn_self_restart(target_app_dir, bind_host, bind_port)
        res["restarting"] = True
        res["previous_pid"] = os.getpid()
    return res


@app.post("/api/system/restart")
async def api_system_restart(request: Request) -> dict[str, Any]:
    host = request.client.host if request.client else ""
    if host not in ("127.0.0.1", "::1", "localhost"):
        raise HTTPException(status_code=403, detail="仅限本机重启本地服务")
    target_app_dir = get_active_app_dir_for_restart()
    bind_host, bind_port = _resolve_bind_host_port(request)
    prev_pid = os.getpid()
    _spawn_self_restart(target_app_dir, bind_host, bind_port)
    return {
        "ok": True,
        "restarting": True,
        "previous_pid": prev_pid,
        "version": get_staged_version() or get_running_version(),
        "message": "正在重启本地服务并加载最新版本...",
    }


@app.post("/api/system/shutdown")
async def api_system_shutdown(request: Request) -> dict[str, Any]:
    host = request.client.host if request.client else ""
    if host not in ("127.0.0.1", "::1", "localhost"):
        raise HTTPException(status_code=403, detail="仅限本机关闭本地服务")

    async def _exit_soon() -> None:
        await asyncio.sleep(0.35)
        os.kill(os.getpid(), 15)

    asyncio.create_task(_exit_soon())
    return {"ok": True, "message": "本地服务正在安全关闭"}


# ======================================================================
# Smart Audio Vault Plugin Routes (/api/audio/*)
# ======================================================================


def _open_audio_db() -> tuple[Any, Any, dict[str, Any]]:
    main_conn, cfg = _open_db()
    audio_conn = init_audio_db(cfg)
    return main_conn, audio_conn, cfg


@app.get("/api/audio/bootstrap")
def api_audio_bootstrap(scope_mode: str = Query(default="all")) -> dict[str, Any]:
    main_conn, audio_conn, cfg = _open_audio_db()
    try:
        return get_audio_bootstrap_data(audio_conn, cfg, scope_mode=scope_mode)
    finally:
        audio_conn.close()
        main_conn.close()


@app.get("/api/audio/assets")
def api_audio_list_assets(
    q: str = Query(default=""),
    audio_kind: str = Query(default=""),
    category: str = Query(default=""),
    source_origin: str = Query(default=""),
    scope_mode: str = Query(default="all"),
    bpm_feel: str = Query(default=""),
    instrumental_only: bool = Query(default=False),
    favorite_only: bool = Query(default=False),
    min_duration: float | None = Query(default=None),
    max_duration: float | None = Query(default=None),
    semantic: bool = Query(default=True),
    sort: str = Query(default="newest"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=36, ge=1, le=200),
) -> dict[str, Any]:
    main_conn, audio_conn, cfg = _open_audio_db()
    try:
        return search_audio_assets(
            audio_conn,
            cfg,
            q=q,
            audio_kind=audio_kind,
            category=category,
            source_origin=source_origin,
            scope_mode=scope_mode,
            bpm_feel=bpm_feel,
            instrumental_only=instrumental_only,
            favorite_only=favorite_only,
            min_duration=min_duration,
            max_duration=max_duration,
            semantic=semantic,
            sort=sort,
            page=page,
            page_size=page_size,
        )
    finally:
        audio_conn.close()
        main_conn.close()


@app.get("/api/audio/assets/{audio_id}")
def api_audio_get_asset(audio_id: int) -> dict[str, Any]:
    main_conn, audio_conn, cfg = _open_audio_db()
    try:
        row = audio_conn.execute("SELECT * FROM audio_assets WHERE id = ?", (audio_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="音频素材不存在")
        return {"item": decode_audio_row(row, cfg)}
    finally:
        audio_conn.close()
        main_conn.close()


@app.patch("/api/audio/assets/{audio_id}")
def api_audio_patch_asset(audio_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    main_conn, audio_conn, cfg = _open_audio_db()
    try:
        item = update_audio_asset(audio_conn, cfg, audio_id, payload or {})
        return {"ok": True, "item": item}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        audio_conn.close()
        main_conn.close()


@app.delete("/api/audio/assets/{audio_id}")
def api_audio_delete_asset(audio_id: int) -> dict[str, Any]:
    main_conn, audio_conn, cfg = _open_audio_db()
    try:
        res = delete_audio_asset(audio_conn, cfg, audio_id)
        return {"ok": True, **res}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        audio_conn.close()
        main_conn.close()


@app.get("/api/audio/stream/{audio_id}")
def api_audio_stream(request: Request, audio_id: int) -> Response:
    main_conn, audio_conn, cfg = _open_audio_db()
    try:
        row = audio_conn.execute("SELECT * FROM audio_assets WHERE id = ?", (audio_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="音频素材不存在")
        target = resolve_audio_host_path(cfg, dict(row))
        if not target or not target.exists():
            raise HTTPException(status_code=404, detail="音频总库磁盘未挂载或文件缺失")
        return _stream_file_range(request, target)
    finally:
        audio_conn.close()
        main_conn.close()


@app.post("/api/audio/import-upload")
async def api_audio_import_upload(
    files: list[UploadFile] = File(...),
    default_scope: str = Form(default=""),
) -> dict[str, Any]:
    if not files:
        raise HTTPException(status_code=400, detail="请至少选择一个音频文件")

    def _run_upload(saved: list[tuple[Path, str]]) -> dict[str, Any]:
        main_conn, audio_conn, cfg = _open_audio_db()
        try:
            root_info = get_audio_vault_root(cfg)
            scope = default_scope or str(root_info.get("default_scope") or "all")
            imported: list[dict[str, Any]] = []
            errors: list[dict[str, str]] = []
            for fp, orig_name in saved:
                try:
                    meta = analyze_audio_file_with_ai(
                        fp,
                        cfg,
                        main_conn,
                        hint_title=Path(orig_name).stem,
                        default_scope=scope,
                    )
                    item = archive_audio_into_vault(
                        audio_conn,
                        cfg,
                        fp,
                        meta,
                        transfer_mode="move",
                        original_filename=orig_name,
                        source_origin="local",
                    )
                    imported.append(item)
                except Exception as exc:
                    errors.append({"filename": orig_name, "error": str(exc)})
            return {"ok": True, "imported": imported, "errors": errors}
        finally:
            audio_conn.close()
            main_conn.close()

    import tempfile

    with tempfile.TemporaryDirectory() as td:
        saved_files: list[tuple[Path, str]] = []
        for idx, up in enumerate(files[:30]):
            orig = str(up.filename or f"audio_{idx}.mp3")
            ext = Path(orig).suffix.lower()
            if ext not in AUDIO_EXTENSIONS:
                continue
            dst = Path(td) / f"up_{idx}{ext}"
            dst.write_bytes(await up.read())
            saved_files.append((dst, orig))
        if not saved_files:
            raise HTTPException(status_code=400, detail="未检测到支持的音频格式（支持 mp3/wav/flac/m4a/ogg/aac/caf）")
        return await run_in_threadpool(_run_upload, saved_files)


@app.post("/api/audio/import-paths")
async def api_audio_import_paths(payload: dict[str, Any]) -> dict[str, Any]:
    raw_paths = [str(x).strip() for x in (payload.get("paths") or []) if str(x).strip()]
    if not raw_paths:
        raise HTTPException(status_code=400, detail="请提供至少一个音频路径")

    def _run_paths() -> dict[str, Any]:
        main_conn, audio_conn, cfg = _open_audio_db()
        try:
            expanded: list[str] = []
            for rp in raw_paths:
                host_p = translate_incoming_path_for_host(rp, cfg)
                p = Path(host_p)
                if p.is_dir():
                    for f in sorted(p.rglob("*")):
                        if f.is_file() and not f.name.startswith((".", "._")) and f.suffix.lower() in AUDIO_EXTENSIONS:
                            expanded.append(str(f))
                            if len(expanded) >= 60:
                                break
                else:
                    expanded.append(str(p))
            res = import_local_audio_files(
                audio_conn,
                cfg,
                expanded[:60],
                main_conn=main_conn,
                default_scope=str(payload.get("default_scope") or ""),
            )
            return {"ok": True, **res}
        finally:
            audio_conn.close()
            main_conn.close()

    return await run_in_threadpool(_run_paths)


@app.post("/api/audio/scan-vault")
async def api_audio_scan_vault(max_files: int = Query(default=300, ge=1, le=2000)) -> dict[str, Any]:
    conn, cfg = _open_db()
    try:
        return start_audio_vault_scan_task(cfg, max_files=max_files)
    finally:
        conn.close()


@app.get("/api/audio/scan-status")
def api_audio_scan_status() -> dict[str, Any]:
    return get_audio_vault_scan_status()


@app.get("/api/audio/online/search")
async def api_audio_online_search(
    q: str = Query(..., min_length=1),
    audio_kind: str = Query(default=""),
) -> dict[str, Any]:
    def _run() -> dict[str, Any]:
        main_conn, audio_conn, cfg = _open_audio_db()
        try:
            return search_online_opensource_audio(audio_conn, cfg, q, audio_kind=audio_kind, main_conn=main_conn)
        finally:
            audio_conn.close()
            main_conn.close()

    return await run_in_threadpool(_run)


@app.get("/api/audio/online/preview")
async def api_audio_online_preview(request: Request, url: str = Query(..., min_length=8)) -> Response:
    try:
        safe_url = validate_online_audio_url(url)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    bin_path, meta_path = get_online_preview_cache_paths(safe_url)
    if bin_path.exists() and bin_path.stat().st_size > 0:
        cached_ctype = "audio/mpeg"
        if meta_path.exists():
            try:
                cached_ctype = str(json.loads(meta_path.read_text(encoding="utf-8")).get("content_type") or "audio/mpeg")
            except Exception:
                pass
        return _stream_file_range(request, bin_path, media_type=cached_ctype)

    import httpx as _httpx

    fwd_headers = {"User-Agent": "KoshowMediaVault/2.0"}
    range_hdr = request.headers.get("range")
    if range_hdr:
        fwd_headers["Range"] = range_hdr

    client = _httpx.AsyncClient(
        timeout=_httpx.Timeout(connect=10.0, read=25.0, write=10.0, pool=10.0),
        follow_redirects=True,
    )
    try:
        req = client.build_request("GET", safe_url, headers=fwd_headers)
        upstream = await client.send(req, stream=True)
    except Exception as exc:
        await client.aclose()
        raise HTTPException(status_code=502, detail=f"连接开源试听源超时或失败: {exc}")

    if upstream.status_code >= 400:
        status_code = upstream.status_code
        await upstream.aclose()
        await client.aclose()
        raise HTTPException(status_code=502, detail=f"开源试听源返回 HTTP {status_code}")

    ctype = str(upstream.headers.get("content-type") or "audio/mpeg").split(";")[0].strip()
    resp_headers: dict[str, str] = {"Cache-Control": "public, max-age=300"}
    for hkey in ("content-length", "content-range", "accept-ranges"):
        val = upstream.headers.get(hkey)
        if val:
            resp_headers[hkey.title()] = val
    if "Accept-Ranges" not in resp_headers:
        resp_headers["Accept-Ranges"] = "bytes"

    max_cache_bytes = 18 * 1024 * 1024
    expected_len = int(upstream.headers.get("content-length") or 0)
    content_range = str(upstream.headers.get("content-range") or "")
    covers_full = upstream.status_code == 200
    if upstream.status_code == 206 and content_range.startswith("bytes 0-"):
        m_cr = re.match(r"bytes\s+0-(\d+)/(\d+)", content_range)
        if m_cr and int(m_cr.group(1)) + 1 == int(m_cr.group(2)):
            covers_full = True
    should_cache = covers_full and (expected_len == 0 or expected_len <= max_cache_bytes)

    async def stream_gen():
        tmp_cache = bin_path.with_suffix(f".{uuid.uuid4().hex[:6]}.part") if should_cache else None
        fh = None
        written = 0
        completed = False
        try:
            if tmp_cache is not None:
                tmp_cache.parent.mkdir(parents=True, exist_ok=True)
                fh = tmp_cache.open("wb")
            async for chunk in upstream.aiter_bytes(chunk_size=32768):
                if not chunk:
                    continue
                if fh is not None:
                    if written + len(chunk) <= max_cache_bytes:
                        fh.write(chunk)
                        written += len(chunk)
                    else:
                        fh.close()
                        fh = None
                        tmp_cache.unlink(missing_ok=True)
                        tmp_cache = None
                yield chunk
            completed = True
        finally:
            if fh is not None:
                fh.close()
            if completed and tmp_cache is not None and tmp_cache.exists() and written > 0:
                if expected_len == 0 or written == expected_len:
                    try:
                        os.replace(str(tmp_cache), str(bin_path))
                        meta_path.write_text(json.dumps({"content_type": ctype}), encoding="utf-8")
                        prune_online_preview_cache(25)
                    except OSError:
                        tmp_cache.unlink(missing_ok=True)
                else:
                    tmp_cache.unlink(missing_ok=True)
            elif tmp_cache is not None and tmp_cache.exists():
                tmp_cache.unlink(missing_ok=True)
            await upstream.aclose()
            await client.aclose()

    return StreamingResponse(
        stream_gen(),
        status_code=upstream.status_code,
        media_type=ctype,
        headers=resp_headers,
    )


@app.get("/api/audio/online/waveform")
async def api_audio_online_waveform(url: str = Query(..., min_length=8)) -> dict[str, Any]:
    def _run() -> dict[str, Any]:
        peaks = fetch_openverse_waveform_peaks(url, bins=96)
        return {"ok": True, "peaks": peaks}

    try:
        return await run_in_threadpool(_run)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/audio/online/download/start")
async def api_audio_online_download_start(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        _, cfg = _open_db()
        res = start_online_download_task(cfg, payload or {})
        return {"ok": True, **res}
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/audio/online/download/status/{task_id}")
def api_audio_online_download_status(task_id: str) -> dict[str, Any]:
    try:
        return {"ok": True, **get_online_download_task_status(task_id)}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post("/api/audio/online/download/cancel/{task_id}")
def api_audio_online_download_cancel(task_id: str) -> dict[str, Any]:
    try:
        return {"ok": True, **cancel_online_download_task(task_id)}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post("/api/audio/online/download")
async def api_audio_online_download(payload: dict[str, Any]) -> dict[str, Any]:
    def _run() -> dict[str, Any]:
        main_conn, audio_conn, cfg = _open_audio_db()
        try:
            res = download_and_archive_online_audio(audio_conn, cfg, payload or {}, main_conn=main_conn)
            return {"ok": True, **res}
        finally:
            audio_conn.close()
            main_conn.close()

    try:
        return await run_in_threadpool(_run)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/audio/extract-script")
async def api_audio_extract_script(file: UploadFile = File(...)) -> dict[str, Any]:
    filename = Path(str(file.filename or "script.txt")).name
    raw_bytes = await file.read()
    try:
        text = await run_in_threadpool(extract_script_document_text, raw_bytes, filename)
        return {
            "ok": True,
            "filename": filename,
            "text": text,
            "char_count": len(text),
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"解析文稿失败：{exc}")


@app.post("/api/audio/ai/digest-script")
async def api_audio_ai_digest_script(payload: dict[str, Any]) -> dict[str, Any]:
    def _run() -> dict[str, Any]:
        main_conn, cfg = _open_db()
        try:
            res = digest_script_for_music_studio(
                str(payload.get("script_text") or ""),
                cfg,
                main_conn=main_conn,
            )
            return {"ok": True, **res}
        finally:
            main_conn.close()

    try:
        return await run_in_threadpool(_run)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/audio/ai/studio-compose")
async def api_audio_ai_studio_compose(payload: dict[str, Any]) -> dict[str, Any]:
    def _run() -> dict[str, Any]:
        main_conn, cfg = _open_db()
        try:
            res = studio_compose_music_turn(
                cfg,
                message=str(payload.get("message") or ""),
                history=payload.get("history") if isinstance(payload.get("history"), list) else [],
                script_text=str(payload.get("script_text") or ""),
                global_tone=str(payload.get("global_tone") or ""),
                duration_mode=str(payload.get("duration_mode") or "clip_30s"),
                instrumental=bool(payload.get("instrumental", True)),
                main_conn=main_conn,
            )
            return {"ok": True, **res}
        finally:
            main_conn.close()

    try:
        return await run_in_threadpool(_run)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/audio/ai/draft/{draft_id}/stream")
def api_audio_ai_draft_stream(request: Request, draft_id: str) -> Response:
    try:
        _, cfg = _open_db()
        _, audio_path = load_ai_draft(draft_id, cfg=cfg)
        return _stream_file_range(request, audio_path)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get("/api/audio/ai/draft/{draft_id}/download")
def api_audio_ai_draft_download(draft_id: str) -> Response:
    try:
        _, cfg = _open_db()
        meta, audio_path = load_ai_draft(draft_id, cfg=cfg)
        dl_name = f"{meta.get('title_cn') or 'AI配乐'}{audio_path.suffix}"
        encoded_name = quote(dl_name)
        return FileResponse(
            path=str(audio_path),
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": f"attachment; filename=\"ai_music{audio_path.suffix}\"; filename*=UTF-8''{encoded_name}",
            },
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post("/api/audio/ai/draft/{draft_id}/commit")
async def api_audio_ai_draft_commit(draft_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    def _run() -> dict[str, Any]:
        main_conn, audio_conn, cfg = _open_audio_db()
        try:
            res = commit_ai_draft_to_vault(audio_conn, cfg, draft_id, overrides=payload or {})
            return {"ok": True, **res}
        finally:
            audio_conn.close()
            main_conn.close()

    try:
        return await run_in_threadpool(_run)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.delete("/api/audio/ai/draft/{draft_id}")
def api_audio_ai_draft_delete(draft_id: str) -> dict[str, Any]:
    try:
        res = delete_ai_draft(draft_id)
        return {"ok": True, **res}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/audio/ai/plan-script")
async def api_audio_ai_plan_script(payload: dict[str, Any]) -> dict[str, Any]:
    def _run() -> dict[str, Any]:
        main_conn, _audio_conn, cfg = _open_audio_db()
        try:
            _audio_conn.close()
            plan = plan_music_from_script(
                str(payload.get("script_text") or ""),
                cfg,
                main_conn=main_conn,
                channel_style=str(payload.get("channel_style") or ""),
            )
            return {"ok": True, **plan}
        finally:
            main_conn.close()

    try:
        return await run_in_threadpool(_run)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/audio/ai/generate")
async def api_audio_ai_generate(payload: dict[str, Any]) -> dict[str, Any]:
    def _run() -> dict[str, Any]:
        main_conn, audio_conn, cfg = _open_audio_db()
        try:
            res = generate_music_with_lyria(
                audio_conn,
                cfg,
                prompt=str(payload.get("prompt") or ""),
                title_cn=str(payload.get("title_cn") or ""),
                category=str(payload.get("category") or "国风雅韵"),
                mood=str(payload.get("mood") or ""),
                bpm_feel=str(payload.get("bpm_feel") or "中速"),
                duration_mode=str(payload.get("duration_mode") or "clip_30s"),
                instrumental=bool(payload.get("instrumental", True)),
                scope=str(payload.get("scope") or ""),
                main_conn=main_conn,
            )
            return {"ok": True, **res}
        finally:
            audio_conn.close()
            main_conn.close()

    try:
        return await run_in_threadpool(_run)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/audio/ai/chat")
async def api_audio_ai_chat(payload: dict[str, Any]) -> dict[str, Any]:
    def _run() -> dict[str, Any]:
        main_conn, audio_conn, cfg = _open_audio_db()
        try:
            res = chat_generate_music(
                audio_conn,
                cfg,
                message=str(payload.get("message") or ""),
                history=payload.get("history") if isinstance(payload.get("history"), list) else [],
                duration_mode=str(payload.get("duration_mode") or "clip_30s"),
                instrumental=bool(payload.get("instrumental", True)),
                script_context=str(payload.get("script_context") or ""),
                scope_mode=str(payload.get("scope_mode") or "all"),
                main_conn=main_conn,
            )
            return {"ok": True, **res}
        finally:
            audio_conn.close()
            main_conn.close()

    try:
        return await run_in_threadpool(_run)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/audio/semantic/rebuild")
async def api_audio_semantic_rebuild(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    force = bool((payload or {}).get("force", False))

    def _run() -> dict[str, Any]:
        main_conn, audio_conn, cfg = _open_audio_db()
        try:
            return rebuild_audio_embeddings_batch(audio_conn, cfg, force=force)
        finally:
            audio_conn.close()
            main_conn.close()

    return await run_in_threadpool(_run)


# ======================================================================
# Ephemeral AI Audio & Packaging Cache Routes + /api/packaging/*
# ======================================================================


@app.get("/api/audio/cache/stats")
def api_audio_cache_stats() -> dict[str, Any]:
    conn, cfg = _open_db()
    try:
        return {"ok": True, **get_ai_ephemeral_cache_stats(cfg)}
    finally:
        conn.close()


@app.post("/api/audio/cache/clear")
def api_audio_cache_clear(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    conn, cfg = _open_db()
    try:
        force_all = bool((payload or {}).get("force_all", True))
        res = sweep_ai_ephemeral_caches(force_all=force_all, cfg=cfg)
        return {"ok": True, **res}
    finally:
        conn.close()


@app.post("/api/packaging/ai/quick-generate")
async def api_packaging_ai_quick_generate(payload: dict[str, Any]) -> dict[str, Any]:
    def _run() -> dict[str, Any]:
        main_conn, cfg = _open_db()
        try:
            res = studio_compose_music_turn(
                cfg,
                message=str((payload or {}).get("prompt") or ""),
                script_text=str((payload or {}).get("script_text") or ""),
                global_tone=str((payload or {}).get("global_tone") or ""),
                duration_mode=str((payload or {}).get("duration_mode") or "clip_30s"),
                instrumental=bool((payload or {}).get("instrumental", True)),
                main_conn=main_conn,
            )
            return {"ok": True, **res}
        finally:
            main_conn.close()

    try:
        return await run_in_threadpool(_run)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/packaging/ai/draft/{draft_id}/stage-cache")
def api_packaging_stage_draft_cache(draft_id: str) -> dict[str, Any]:
    conn, cfg = _open_db()
    try:
        item = stage_draft_to_packaging_cache(cfg, draft_id)
        return {"ok": True, "item": item}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    finally:
        conn.close()


@app.get("/api/packaging/cache-audio/{filename}")
def api_packaging_stream_cache_audio(filename: str) -> FileResponse:
    clean = str(filename or "").strip()
    if not re.fullmatch(r"[a-zA-Z0-9_.-]+\.(mp3|wav|m4a|ogg|flac)", clean):
        raise HTTPException(status_code=400, detail="无效的包装缓存音频文件名")
    conn, cfg = _open_db()
    try:
        fp = (get_packaging_ai_cache_dir(cfg) / clean).resolve()
        root_dir = get_packaging_ai_cache_dir(cfg).resolve()
        if not str(fp).startswith(str(root_dir) + os.sep) or not fp.is_file():
            raise HTTPException(status_code=404, detail="缓存音频不存在或已超 30 天过期清理")
        ctype, _ = mimetypes.guess_type(str(fp))
        return FileResponse(path=str(fp), media_type=ctype or "audio/mpeg", headers={"Accept-Ranges": "bytes"})
    finally:
        conn.close()


@app.post("/api/packaging/ai/auto-score")
async def api_packaging_ai_auto_score(payload: dict[str, Any]) -> dict[str, Any]:
    def _run() -> dict[str, Any]:
        main_conn, audio_conn, cfg = _open_audio_db()
        try:
            res = ai_auto_score_packaging(audio_conn, cfg, payload or {}, main_conn=main_conn)
            return {"ok": True, **res}
        finally:
            audio_conn.close()
            main_conn.close()

    try:
        return await run_in_threadpool(_run)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/packaging/ai/visual-sfx")
async def api_packaging_ai_visual_sfx(payload: dict[str, Any]) -> dict[str, Any]:
    def _run() -> dict[str, Any]:
        main_conn, audio_conn, cfg = _open_audio_db()
        try:
            res = ai_spot_visual_sfx(audio_conn, cfg, payload or {}, main_conn=main_conn)
            return {"ok": True, **res}
        finally:
            audio_conn.close()
            main_conn.close()

    try:
        return await run_in_threadpool(_run)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/packaging/ai/range-suggest")
async def api_packaging_ai_range_suggest(payload: dict[str, Any]) -> dict[str, Any]:
    def _run() -> dict[str, Any]:
        main_conn, audio_conn, cfg = _open_audio_db()
        try:
            res = ai_suggest_for_range(audio_conn, cfg, payload or {}, main_conn=main_conn)
            return {"ok": True, **res}
        finally:
            audio_conn.close()
            main_conn.close()

    try:
        return await run_in_threadpool(_run)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/packaging/export-fcpxml")
def api_packaging_export_fcpxml(payload: dict[str, Any]) -> dict[str, Any]:
    _, cfg = _open_db()
    try:
        res = build_packaging_fcpxml(cfg, payload or {})
        return {"ok": True, **res}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/packaging/download-fcpxml")
def api_packaging_download_fcpxml(payload: dict[str, Any]) -> Response:
    _, cfg = _open_db()
    try:
        res = build_packaging_fcpxml(cfg, payload or {})
        encoded_name = quote(res["filename"])
        return Response(
            content=res["fcpxml"].encode("utf-8"),
            media_type="application/xml",
            headers={
                "Content-Disposition": f"attachment; filename=\"packaging.fcpxml\"; filename*=UTF-8''{encoded_name}",
            },
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/packaging/projects")
def api_packaging_list_projects() -> dict[str, Any]:
    _, cfg = _open_db()
    return {"ok": True, **list_packaging_projects(cfg)}


@app.get("/api/packaging/projects/{project_id}")
def api_packaging_get_project(project_id: str) -> dict[str, Any]:
    _, cfg = _open_db()
    try:
        return {"ok": True, "project": get_packaging_project(cfg, project_id)}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.put("/api/packaging/projects/{project_id}")
def api_packaging_save_project(project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    _, cfg = _open_db()
    try:
        meta = save_packaging_project(cfg, project_id, payload or {})
        return {"ok": True, "project": meta}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.delete("/api/packaging/projects/{project_id}")
def api_packaging_delete_project(project_id: str) -> dict[str, Any]:
    _, cfg = _open_db()
    try:
        return {"ok": True, **delete_packaging_project(cfg, project_id)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/packaging/projects/clear")
def api_packaging_clear_projects() -> dict[str, Any]:
    _, cfg = _open_db()
    return {"ok": True, **clear_packaging_projects(cfg)}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="127.0.0.1", port=int(os.environ.get("PORT", "8000")), reload=False)
