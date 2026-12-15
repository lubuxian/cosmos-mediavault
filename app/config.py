from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from typing import Any

from edition_defaults import DEFAULT_AI_PROMPTS, get_default_config

DEFAULT_CONFIG: dict[str, Any] = get_default_config()


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge override dictionary into a copy of base."""
    result = copy.deepcopy(base)
    for key, val in override.items():
        if isinstance(val, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], val)
        else:
            result[key] = copy.deepcopy(val)
    return result


def get_project_root() -> Path:
    """Return repository/project root (parent of app/)."""
    return Path(__file__).resolve().parent.parent


def find_config_path() -> Path:
    """Locate config file by priority: VAULT_CONFIG_PATH -> /config/config.json -> project config.json -> config.example.json."""
    env_path = os.environ.get("VAULT_CONFIG_PATH", "").strip()
    if env_path:
        p = Path(env_path)
        if p.exists():
            return p

    docker_cfg = Path("/config/config.json")
    if docker_cfg.exists():
        return docker_cfg

    root = get_project_root()
    local_cfg = root / "config.json"
    if local_cfg.exists():
        return local_cfg

    return root / "config.example.json"


def _load_json_resilient(path: Path) -> dict[str, Any]:
    raw = path.read_text(encoding="utf-8", errors="replace").replace("\x00", "").strip()
    if not raw:
        return {}
    obj, _ = json.JSONDecoder().raw_decode(raw)
    return obj if isinstance(obj, dict) else {}


def load_config() -> dict[str, Any]:
    """Load configuration merged with defaults and environment overrides."""
    cfg_path = find_config_path()
    loaded: dict[str, Any] = {}
    if cfg_path.exists():
        loaded = _load_json_resilient(cfg_path)

    cfg = deep_merge(DEFAULT_CONFIG, loaded)
    cfg["_config_path"] = str(cfg_path)
    cfg["_config_base_dir"] = str(cfg_path.parent)

    env_data_dir = os.environ.get("VAULT_DATA_DIR", "").strip()
    if env_data_dir:
        cfg["storage"]["data_dir"] = env_data_dir

    env_root_mode = os.environ.get("VAULT_ROOT_MODE", "").strip()
    if env_root_mode in ("mac", "nas"):
        cfg["paths"]["active_root_mode"] = env_root_mode

    if not cfg["ai"]["gemini"].get("api_key"):
        env_key = os.environ.get("VAULT_GEMINI_API_KEY", "").strip()
        if env_key:
            cfg["ai"]["gemini"]["api_key"] = env_key
            cfg["ai"]["gemini"]["_from_env"] = True

    return cfg


def save_config_updates(updates: dict[str, Any]) -> bool:
    """Persist config overrides back to local config.json if writable."""
    cfg_path = find_config_path()
    if cfg_path.name == "config.example.json":
        cfg_path = cfg_path.parent / "config.json"
    try:
        current: dict[str, Any] = {}
        if cfg_path.exists():
            current = _load_json_resilient(cfg_path)
        merged = deep_merge(current, updates)
        with cfg_path.open("w", encoding="utf-8") as fh:
            json.dump(merged, fh, ensure_ascii=False, indent=2)
        return True
    except OSError:
        return False


def get_data_dir(cfg: dict[str, Any] | None = None) -> Path:
    """Resolve and ensure the data directory and consolidated cache subdirectories exist."""
    if cfg is None:
        cfg = load_config()
    raw = str(cfg["storage"]["data_dir"])
    p = Path(raw).expanduser()
    if not p.is_absolute():
        base = Path(cfg.get("_config_base_dir") or get_project_root())
        if str(base) == "/config":
            base = get_project_root()
        p = (base / p).resolve()
    for sub in (
        "cache/thumbnails",
        "cache/proxies",
        "cache/whisper",
        "cache/tmp",
        "branding",
    ):
        (p / sub).mkdir(parents=True, exist_ok=True)
    return p


def get_branding_dir(cfg: dict[str, Any] | None = None) -> Path:
    """Return user-customizable branding asset directory under data/branding/."""
    d = get_data_dir(cfg) / "branding"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_cache_dirs(cfg: dict[str, Any] | None = None) -> dict[str, Path]:
    """Return dictionary of consolidated cache directories under data/cache/."""
    data_dir = get_data_dir(cfg)
    cache_root = data_dir / "cache"
    return {
        "root": cache_root,
        "thumbnails": cache_root / "thumbnails",
        "proxies": cache_root / "proxies",
        "whisper": cache_root / "whisper",
        "tmp": cache_root / "tmp",
    }


def get_db_path(cfg: dict[str, Any] | None = None) -> Path:
    """Return path to SQLite vault.db directly inside data/ (physically separated from data/cache/)."""
    return get_data_dir(cfg) / "vault.db"


def safe_join_under(root: Path, relative_path: str) -> Path:
    """Safely join relative_path under root, preventing path traversal escapes."""
    clean_rel = relative_path.lstrip("/").replace("\\", "/")
    root_real = os.path.realpath(str(root))
    target_real = os.path.realpath(os.path.join(root_real, clean_rel))
    if target_real != root_real and not target_real.startswith(root_real + os.sep):
        raise PermissionError(f"Path escapes allowed root: {relative_path}")
    return Path(target_real)


def get_mounts(cfg: dict[str, Any]) -> list[dict[str, str]]:
    """Return normalized list of multi-mount prefix mappings."""
    mounts = cfg.get("paths", {}).get("mounts") or []
    result: list[dict[str, str]] = []
    for m in mounts:
        if isinstance(m, dict) and (m.get("mac_prefix") or m.get("nas_prefix")):
            result.append(
                {
                    "id": str(m.get("id") or "default").strip(),
                    "name": str(m.get("name") or m.get("id") or "默认卷").strip(),
                    "mac_prefix": str(m.get("mac_prefix") or "").rstrip("/"),
                    "nas_prefix": str(m.get("nas_prefix") or "").rstrip("/"),
                }
            )
    return result


def map_mac_to_mount(cfg: dict[str, Any], abs_path: str) -> tuple[str, str]:
    """
    Map an absolute Mac or NAS container path against configured mounts.
    Returns (mount_id, relative_path) if matched, else ("", normalized_abs_path).
    """
    norm = os.path.realpath(abs_path)
    raw_norm = abs_path.rstrip("/")
    candidates: list[tuple[str, str]] = []
    for m in get_mounts(cfg):
        if m["mac_prefix"]:
            candidates.append((m["id"], m["mac_prefix"]))
        if m["nas_prefix"]:
            candidates.append((m["id"], m["nas_prefix"]))
    candidates.sort(key=lambda item: len(item[1]), reverse=True)
    for mount_id, prefix in candidates:
        pref_clean = prefix.rstrip("/")
        pref_real = os.path.realpath(pref_clean)
        for cand, base in ((norm, pref_real), (raw_norm, pref_clean)):
            if cand == base or cand.startswith(base + os.sep):
                rel = os.path.relpath(cand, base).replace("\\", "/")
                return mount_id, rel
    return "", norm.replace("\\", "/")


def translate_incoming_path_for_host(cfg: dict[str, Any], raw_path: str) -> str:
    """When running inside NAS Docker, translate incoming Mac Finder '/Volumes/...' paths to container nas_prefix."""
    p = (raw_path or "").strip()
    if not p or not is_running_in_docker(cfg):
        return p
    mounts = sorted(get_mounts(cfg), key=lambda x: len(x["mac_prefix"]), reverse=True)
    for m in mounts:
        mac_p = m["mac_prefix"]
        nas_p = m["nas_prefix"]
        if not mac_p or not nas_p:
            continue
        if p == mac_p or p.startswith(mac_p + "/"):
            rel = p[len(mac_p):].lstrip("/")
            return f"{nas_p}/{rel}" if rel else nas_p
    return p


def is_running_in_docker(cfg: dict[str, Any]) -> bool:
    if Path("/.dockerenv").exists() and os.environ.get("VAULT_ROOT_MODE", "") != "mac":
        return True
    return cfg.get("paths", {}).get("active_root_mode") == "nas"


def resolve_asset_host_path(cfg: dict[str, Any], asset_row: dict[str, Any]) -> Path | None:
    """Resolve the actual media file path on the current host (Mac or NAS Docker)."""
    data_dir = get_data_dir(cfg)
    mount_id = str(asset_row.get("mount_id") or "").strip()
    rel_path = str(asset_row.get("relative_path") or "").strip()
    source_path = str(asset_row.get("source_path") or "").strip()

    # Special upload mount stored directly under data/uploads/
    if mount_id == "__uploads__" and rel_path:
        try:
            p = safe_join_under(data_dir / "uploads", rel_path)
            if p.exists():
                return p
        except PermissionError:
            pass

    in_docker = is_running_in_docker(cfg)
    mounts_by_id = {m["id"]: m for m in get_mounts(cfg)}

    if in_docker:
        if mount_id and mount_id in mounts_by_id and rel_path:
            nas_pref = mounts_by_id[mount_id]["nas_prefix"]
            if nas_pref:
                try:
                    p = safe_join_under(Path(nas_pref), rel_path)
                    if p.exists():
                        return p
                except PermissionError:
                    pass
    else:
        if source_path and Path(source_path).exists():
            return Path(source_path)
        if mount_id and mount_id in mounts_by_id and rel_path:
            mac_pref = mounts_by_id[mount_id]["mac_prefix"]
            if mac_pref:
                try:
                    p = safe_join_under(Path(mac_pref), rel_path)
                    if p.exists():
                        return p
                except PermissionError:
                    pass

    return Path(source_path) if source_path and Path(source_path).exists() else None


def is_allowed_local_media_path(abs_path: str, cfg: dict[str, Any] | None = None) -> bool:
    """Allow local paths inside /Volumes/, user HOME, or configured mount prefixes (blocking system dirs)."""
    if not abs_path or "\x00" in abs_path:
        return False
    real = os.path.realpath(abs_path)
    blocked_prefixes = ("/System", "/Library", "/bin", "/sbin", "/usr", "/etc", "/private/etc", "/var")
    for bp in blocked_prefixes:
        if real == bp or real.startswith(bp + os.sep):
            return False

    allowed_roots = [
        "/Volumes",
        os.path.realpath(str(Path.home())),
        "/tmp",
        "/private/tmp",
    ]
    if cfg is not None:
        for m in get_mounts(cfg):
            if m["mac_prefix"]:
                allowed_roots.append(os.path.realpath(m["mac_prefix"]))
            if m["nas_prefix"]:
                allowed_roots.append(os.path.realpath(m["nas_prefix"]))

    return any(real == ar or real.startswith(ar + os.sep) for ar in allowed_roots)


def get_audio_vault_root(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """
    Resolve local writable Smart Audio Vault root for open-source standalone mode.
    Priority: VAULT_AUDIO_ROOT env -> audio_plugin.local_root -> <data_dir>/audio_vault.
    """
    if cfg is None:
        cfg = load_config()
    ap = cfg.get("audio_plugin") or {}
    env_root = os.environ.get("VAULT_AUDIO_ROOT", "").strip()
    custom_root = str(ap.get("local_root") or "").strip()

    chosen: Path | None = None
    for cand_raw in (env_root, custom_root):
        if cand_raw:
            cand = Path(cand_raw).expanduser()
            try:
                cand.mkdir(parents=True, exist_ok=True)
                chosen = cand.resolve()
                break
            except OSError:
                continue

    if chosen is None:
        chosen = (get_data_dir(cfg) / "audio_vault").resolve()
        chosen.mkdir(parents=True, exist_ok=True)

    writable = bool(chosen.exists() and chosen.is_dir() and os.access(chosen, os.W_OK))
    return {
        "path": chosen,
        "mount_id": "local",
        "rel_prefix": chosen.name or "audio_vault",
        "root_label": chosen.name or "智能音频库",
        "mac_prefix": str(chosen.parent),
        "default_scope": "all",
        "multi_channel_enabled": False,
        "writable": writable,
    }
