from __future__ import annotations

import io
import os
import re
import shutil
import zipfile
from pathlib import Path
from typing import Any

import httpx

from edition_defaults import GITHUB_REPO


def _get_app_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _get_update_target_root() -> Path:
    """Writable directory for hot updates (uses VAULT_UPDATE_DIR inside read-only .app bundles)."""
    env_dir = os.environ.get("VAULT_UPDATE_DIR", "").strip()
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    return _get_app_root()


def get_running_version() -> str:
    """Read the version bundled alongside this running process's code root."""
    vf = _get_app_root() / "VERSION"
    if vf.exists():
        val = vf.read_text(encoding="utf-8", errors="ignore").strip()
        if val:
            return val
    return "1.0.0"


def get_staged_version() -> str:
    """Read the version in the writable hot-update directory if valid app code exists."""
    target_root = _get_update_target_root()
    vf = target_root / "VERSION"
    if vf.exists() and (target_root / "app" / "main.py").exists():
        val = vf.read_text(encoding="utf-8", errors="ignore").strip()
        if val:
            return val
    return ""


def get_active_app_dir_for_restart() -> Path:
    """Return the app/ directory that a restarted process should boot from."""
    target_root = _get_update_target_root()
    staged_ver = get_staged_version()
    running_ver = get_running_version()
    if staged_ver and (target_root / "app" / "main.py").exists() and _parse_semver(staged_ver) >= _parse_semver(running_ver):
        return (target_root / "app").resolve()
    return (_get_app_root() / "app").resolve()


def get_current_version() -> str:
    """Always return the actual running code version so stale processes cannot misreport."""
    return get_running_version()


def _parse_semver(ver: str) -> tuple[int, ...]:
    cleaned = re.sub(r"^v", "", (ver or "").strip(), flags=re.IGNORECASE)
    parts = re.findall(r"\d+", cleaned.split("-")[0])
    if not parts:
        return (0, 0, 0)
    nums = [int(p) for p in parts[:4]]
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums)


def is_newer_version(remote_ver: str, local_ver: str) -> bool:
    return _parse_semver(remote_ver) > _parse_semver(local_ver)


def _fetch_text(url: str, timeout: float = 4.5, headers: dict[str, str] | None = None) -> tuple[int, str]:
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            resp = client.get(url, headers=headers or {"User-Agent": "CosmosMediaVault/1.0"})
            return resp.status_code, resp.text
    except Exception:
        return 0, ""


def _fetch_json(url: str, timeout: float = 4.5) -> tuple[int, dict[str, Any] | None]:
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            resp = client.get(
                url,
                headers={
                    "User-Agent": "CosmosMediaVault/1.0",
                    "Accept": "application/vnd.github+json",
                },
            )
            if resp.status_code == 200:
                data = resp.json()
                return 200, data if isinstance(data, dict) else None
            return resp.status_code, None
    except Exception:
        return 0, None


def check_for_updates(timeout: float = 4.5) -> dict[str, Any]:
    """
    Check latest version from GitHub directly first (overseas-friendly),
    then automatically fall back to China-accessible mirrors if direct GitHub is unreachable.
    """
    current_version = get_running_version()
    staged_version = get_staged_version()
    restart_required = bool(staged_version and is_newer_version(staged_version, current_version))
    repo = GITHUB_REPO
    dmg_filename = "koshow-macOS.dmg"
    dmg_direct = f"https://github.com/{repo}/releases/latest/download/{dmg_filename}"
    dmg_mirror = f"https://ghfast.top/{dmg_direct}"
    release_page = f"https://github.com/{repo}/releases/latest"

    latest_version = ""
    release_notes = ""
    published_at = ""
    source_used = ""
    source_label = ""
    saw_404 = False

    # 1. Direct GitHub Releases API (fastest & official for global users)
    code, rel_data = _fetch_json(f"https://api.github.com/repos/{repo}/releases/latest", timeout=timeout)
    if code == 200 and rel_data:
        tag = str(rel_data.get("tag_name") or "").strip().lstrip("vV")
        if tag:
            latest_version = tag
            release_notes = str(rel_data.get("body") or "").strip()
            published_at = str(rel_data.get("published_at") or "").strip()
            release_page = str(rel_data.get("html_url") or release_page)
            for asset in rel_data.get("assets") or []:
                if isinstance(asset, dict) and str(asset.get("name") or "").endswith(".dmg"):
                    dl = str(asset.get("browser_download_url") or "")
                    if dl:
                        dmg_direct = dl
                        dmg_mirror = f"https://ghfast.top/{dl}"
                    break
            source_used = "github_direct"
            source_label = "GitHub 官方源"
    elif code == 404:
        saw_404 = True

    # 2. Direct GitHub raw VERSION (when no Release exists yet, or API rate-limited)
    if not latest_version:
        code, raw_txt = _fetch_text(f"https://raw.githubusercontent.com/{repo}/main/VERSION", timeout=timeout)
        if code == 200 and re.match(r"^v?\d+\.\d+", raw_txt.strip(), re.I):
            latest_version = raw_txt.strip().lstrip("vV")
            source_used = "github_raw"
            source_label = "GitHub 官方源"
        elif code == 404:
            saw_404 = True

    # 3. China-friendly CDN / GitHub proxy mirror fallbacks
    if not latest_version:
        mirror_candidates = [
            ("jsdelivr_mirror", "jsDelivr 国内加速镜像", f"https://cdn.jsdelivr.net/gh/{repo}@main/VERSION"),
            ("ghfast_mirror", "ghfast 国内镜像", f"https://ghfast.top/https://raw.githubusercontent.com/{repo}/main/VERSION"),
            ("ghproxy_mirror", "gh-proxy 国内镜像", f"https://gh-proxy.com/https://raw.githubusercontent.com/{repo}/main/VERSION"),
        ]
        for key, label, murl in mirror_candidates:
            code, mtxt = _fetch_text(murl, timeout=timeout)
            if code == 200 and re.match(r"^v?\d+\.\d+", mtxt.strip(), re.I):
                latest_version = mtxt.strip().lstrip("vV")
                source_used = key
                source_label = label
                break
            elif code == 404:
                saw_404 = True

    if not latest_version:
        if saw_404:
            return {
                "ok": True,
                "reachable": True,
                "current_version": current_version,
                "running_version": current_version,
                "staged_version": staged_version,
                "restart_required": restart_required,
                "latest_version": current_version,
                "has_update": False,
                "source": "local_only",
                "source_label": "仓库尚未发布远程版本",
                "message": (
                    f"已下载新版本 v{staged_version}，点击「重启服务应用更新」即可生效（当前运行 v{current_version}）"
                    if restart_required
                    else f"当前版本 v{current_version}（GitHub 仓库暂无更高远程版本）"
                ),
                "release_notes": "",
                "release_url": f"https://github.com/{repo}",
                "dmg_url": dmg_direct,
                "dmg_mirror_url": dmg_mirror,
            }
        return {
            "ok": False,
            "reachable": False,
            "current_version": current_version,
            "running_version": current_version,
            "staged_version": staged_version,
            "restart_required": restart_required,
            "latest_version": current_version,
            "has_update": False,
            "source": "unreachable",
            "source_label": "网络未连通",
            "message": (
                f"已下载新版本 v{staged_version}，点击「重启服务应用更新」即可生效（当前运行 v{current_version}）"
                if restart_required
                else "暂时无法连接 GitHub 官方源及国内镜像，请检查网络后重试"
            ),
            "release_notes": "",
            "release_url": f"https://github.com/{repo}/releases",
            "dmg_url": dmg_direct,
            "dmg_mirror_url": dmg_mirror,
        }

    has_update = is_newer_version(latest_version, current_version)
    if has_update:
        status_msg = f"发现新版本 v{latest_version}（当前运行 v{current_version}，线路：{source_label}）"
    elif restart_required:
        status_msg = f"已下载新版本 v{staged_version}，点击「重启服务应用更新」即可生效（当前运行 v{current_version}）"
    else:
        status_msg = f"当前已是最新版本 v{current_version}（线路：{source_label}）"

    return {
        "ok": True,
        "reachable": True,
        "current_version": current_version,
        "running_version": current_version,
        "staged_version": staged_version,
        "restart_required": restart_required,
        "latest_version": latest_version,
        "has_update": has_update,
        "source": source_used,
        "source_label": source_label,
        "published_at": published_at,
        "release_notes": release_notes,
        "release_url": release_page,
        "dmg_url": dmg_direct,
        "dmg_mirror_url": dmg_mirror,
        "message": status_msg,
    }


def apply_hot_update(timeout: float = 35.0) -> dict[str, Any]:
    """
    Download latest main branch archive (GitHub direct first, then China mirrors)
    and overlay app/ + VERSION into the writable runtime directory without touching user data/config.
    """
    check = check_for_updates(timeout=6.0)
    if not check.get("reachable"):
        return {"ok": False, "message": check.get("message") or "无法连接更新源"}

    repo = GITHUB_REPO
    direct_zip = f"https://github.com/{repo}/archive/refs/heads/main.zip"
    zip_candidates = [
        ("GitHub 官方源", direct_zip),
        ("ghfast 国内镜像", f"https://ghfast.top/{direct_zip}"),
        ("gh-proxy 国内镜像", f"https://gh-proxy.com/{direct_zip}"),
    ]

    zip_bytes: bytes | None = None
    used_label = ""
    for label, zurl in zip_candidates:
        try:
            with httpx.Client(timeout=timeout, follow_redirects=True) as client:
                resp = client.get(zurl, headers={"User-Agent": "CosmosMediaVault/1.0"})
                if resp.status_code == 200 and len(resp.content) > 4096:
                    zip_bytes = resp.content
                    used_label = label
                    break
        except Exception:
            continue

    if not zip_bytes:
        return {
            "ok": False,
            "message": "下载更新包失败，请前往 GitHub Releases 手动下载新版安装包",
            "release_url": check.get("release_url"),
        }

    target_root = _get_update_target_root()
    target_root.mkdir(parents=True, exist_ok=True)
    updated_files = 0

    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
            members = zf.infolist()
            if not members:
                return {"ok": False, "message": "更新压缩包为空"}
            top_prefix = members[0].filename.split("/")[0].rstrip("/") + "/"
            stage_dir = target_root / ".update_stage_tmp"
            if stage_dir.exists():
                shutil.rmtree(stage_dir, ignore_errors=True)
            stage_dir.mkdir(parents=True, exist_ok=True)

            for info in members:
                if info.is_dir():
                    continue
                rel = info.filename[len(top_prefix) :] if info.filename.startswith(top_prefix) else info.filename
                rel = rel.lstrip("/")
                if not rel or ".." in Path(rel).parts:
                    continue
                # Strictly only update application code & VERSION; never touch data/, config.json, or branding
                if rel != "VERSION" and not rel.startswith("app/"):
                    continue
                dest = stage_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as src_fh, dest.open("wb") as dst_fh:
                    shutil.copyfileobj(src_fh, dst_fh)
                updated_files += 1

            if updated_files == 0 or not (stage_dir / "app" / "main.py").exists():
                shutil.rmtree(stage_dir, ignore_errors=True)
                return {"ok": False, "message": "更新包校验失败：缺少核心应用文件"}

            # Overlay staged files into writable target_root
            for src_file in stage_dir.rglob("*"):
                if not src_file.is_file():
                    continue
                rel = src_file.relative_to(stage_dir)
                final_dst = target_root / rel
                final_dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_file, final_dst)

            shutil.rmtree(stage_dir, ignore_errors=True)
    except Exception as exc:
        return {"ok": False, "message": f"解压应用更新失败: {exc}"}

    vf = target_root / "VERSION"
    new_ver = vf.read_text(encoding="utf-8", errors="ignore").strip() if vf.exists() else ""
    new_ver = new_ver or get_staged_version() or get_running_version()
    return {
        "ok": True,
        "version": new_ver,
        "target_app_dir": str((target_root / "app").resolve()),
        "source_label": used_label,
        "updated_files": updated_files,
        "message": f"已完成端内更新至 v{new_ver}（共更新 {updated_files} 个文件，线路：{used_label}），正在自动重启服务...",
    }
