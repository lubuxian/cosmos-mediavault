#!/usr/bin/env python3
from __future__ import annotations

import argparse
import base64
import math
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps


def _find_cn_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [
            "/System/Library/Fonts/STHeiti Medium.ttc",
            "/System/Library/Fonts/Hiragino Sans GB.ttc",
            "/Library/Fonts/Arial Unicode.ttf",
        ]
        if bold
        else [
            "/System/Library/Fonts/Hiragino Sans GB.ttc",
            "/System/Library/Fonts/STHeiti Light.ttc",
            "/System/Library/Fonts/STHeiti Medium.ttc",
            "/Library/Fonts/Arial Unicode.ttf",
        ]
    )
    for fp in candidates:
        p = Path(fp)
        if p.exists():
            try:
                return ImageFont.truetype(str(p), size=size, index=0)
            except Exception:
                try:
                    return ImageFont.truetype(str(p), size=size)
                except Exception:
                    continue
    return ImageFont.load_default()


def build_app_icon_icns(logo_path: Path, icns_out: Path, preview_out: Path | None = None) -> None:
    size = 1024
    inner = 836
    pad = (size - inner) // 2
    radius = int(inner * 0.225)

    with Image.open(logo_path) as raw:
        rgba = ImageOps.exif_transpose(raw).convert("RGBA")
        w, h = rgba.size
        side = min(w, h)
        left = (w - side) // 2
        top = (h - side) // 2
        square = rgba.crop((left, top, left + side, top + side)).resize((inner, inner), Image.Resampling.LANCZOS)

    mask = Image.new("L", (inner, inner), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, inner - 1, inner - 1), radius=radius, fill=255)

    # Subtle outer drop shadow for macOS Dock / Finder depth
    shadow_layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    shadow_alpha = Image.new("L", (inner, inner), 0)
    ImageDraw.Draw(shadow_alpha).rounded_rectangle((0, 0, inner - 1, inner - 1), radius=radius, fill=140)
    shadow_solid = Image.new("RGBA", (inner, inner), (0, 0, 0, 150))
    shadow_layer.paste(shadow_solid, (pad, pad + 18), shadow_alpha)
    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=22))

    icon_layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    icon_layer.paste(square, (pad, pad), mask)

    # Subtle metallic/glass rim highlight
    rim_layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(rim_layer).rounded_rectangle(
        (pad, pad, pad + inner - 1, pad + inner - 1),
        radius=radius,
        outline=(255, 255, 255, 58),
        width=4,
    )

    final_img = Image.alpha_composite(shadow_layer, icon_layer)
    final_img = Image.alpha_composite(final_img, rim_layer)

    if preview_out is not None:
        preview_out.parent.mkdir(parents=True, exist_ok=True)
        final_img.resize((512, 512), Image.Resampling.LANCZOS).save(preview_out, "PNG")

    icns_out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="cosmos_icns_") as tmp_dir:
        iconset = Path(tmp_dir) / "AppIcon.iconset"
        iconset.mkdir(parents=True, exist_ok=True)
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
        for fname, px in specs:
            final_img.resize((px, px), Image.Resampling.LANCZOS).save(iconset / fname, "PNG")

        proc = subprocess.run(
            ["iconutil", "-c", "icns", str(iconset), "-o", str(icns_out)],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"iconutil failed: {proc.stderr or proc.stdout}")


def _draw_dashed_rounded_rect(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    radius: int,
    color: tuple[int, int, int, int],
    width: int = 3,
    dash_len: int = 18,
    gap_len: int = 12,
) -> None:
    x0, y0, x1, y1 = box
    # Build polyline perimeter approximation for clean dashed border
    pts: list[tuple[float, float]] = []
    steps = 12
    # Top edge -> top-right arc -> right edge -> bottom-right -> bottom -> bottom-left -> left -> top-left
    corners = [
        (x1 - radius, y0 + radius, -math.pi / 2, 0.0),
        (x1 - radius, y1 - radius, 0.0, math.pi / 2),
        (x0 + radius, y1 - radius, math.pi / 2, math.pi),
        (x0 + radius, y0 + radius, math.pi, 1.5 * math.pi),
    ]
    for cx, cy, a0, a1 in corners:
        for s in range(steps + 1):
            ang = a0 + (a1 - a0) * (s / steps)
            pts.append((cx + radius * math.cos(ang), cy + radius * math.sin(ang)))
    pts.append(pts[0])

    cum = 0.0
    for i in range(len(pts) - 1):
        p0, p1 = pts[i], pts[i + 1]
        seg_len = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        if seg_len <= 1e-6:
            continue
        pos = 0.0
        while pos < seg_len:
            cycle = (cum + pos) % (dash_len + gap_len)
            if cycle < dash_len:
                step = min(dash_len - cycle, seg_len - pos)
                t0 = pos / seg_len
                t1 = (pos + step) / seg_len
                sx0 = p0[0] + (p1[0] - p0[0]) * t0
                sy0 = p0[1] + (p1[1] - p0[1]) * t0
                sx1 = p0[0] + (p1[0] - p0[0]) * t1
                sy1 = p0[1] + (p1[1] - p0[1]) * t1
                draw.line([(sx0, sy0), (sx1, sy1)], fill=color, width=width)
                pos += step
            else:
                step = min((dash_len + gap_len) - cycle, seg_len - pos)
                pos += step
        cum += seg_len


def build_dmg_background(bg_out: Path, version: str, watermark_path: Path | None = None) -> None:
    # Bright Apple Frosted-Light aesthetic so Finder's dark icon labels are 100% sharp and legible.
    # Canvas is 1080x680 (2x supersampled 2160x1360) with the main install UI centered in the 720x460
    # top-left Finder viewport and the clean light backdrop seamlessly continuing beyond 720x460.
    S = 2
    W, H = 1080 * S, 680 * S
    VW = 720 * S
    CX = 360 * S
    img = Image.new("RGBA", (W, H), (242, 245, 250, 255))
    draw = ImageDraw.Draw(img)

    # Smooth Apple pearl-light gradient
    for y in range(H):
        t = min(1.0, y / float(460 * S))
        r = int(248 - t * 14)
        g = int(250 - t * 11)
        b = int(254 - t * 6)
        draw.line([(0, y), (W, y)], fill=(r, g, b, 255))

    # Soft sky-blue ambient glow behind the icon row & top header
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow)
    gdraw.ellipse((55 * S, 85 * S, 325 * S, 315 * S), fill=(59, 130, 246, 22))
    gdraw.ellipse((395 * S, 85 * S, 665 * S, 315 * S), fill=(14, 165, 233, 24))
    gdraw.ellipse((150 * S, -40 * S, 570 * S, 135 * S), fill=(59, 130, 246, 18))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=42 * S))
    img = Image.alpha_composite(img, glow)

    # Subtle blurred calligraphy watermark in the lower-right backdrop of the Finder window
    if watermark_path is not None and watermark_path.exists():
        try:
            with Image.open(watermark_path) as wm_raw:
                wm = ImageOps.exif_transpose(wm_raw).convert("RGBA")
                target_w = 290 * S
                target_h = max(1, round(wm.height * (target_w / float(wm.width))))
                wm = wm.resize((target_w, target_h), Image.Resampling.LANCZOS)
                _, _, _, alpha = wm.split()
                tinted_alpha = alpha.point(lambda p: int(p * 0.075))
                ink_layer = Image.new("RGBA", wm.size, (15, 23, 42, 0))
                ink_layer.putalpha(tinted_alpha)
                ink_layer = ink_layer.filter(ImageFilter.GaussianBlur(radius=3.2))
                wm_canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                wm_canvas.paste(ink_layer, (VW - target_w - 28 * S, 460 * S - target_h - 14 * S), ink_layer)
                img = Image.alpha_composite(img, wm_canvas)
        except Exception:
            pass

    # Translucent cards, grid dots, drop-zone ring, arrow & divider drawn on RGBA overlay
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)

    for gx in range(28 * S, W, 32 * S):
        for gy in range(28 * S, H, 32 * S):
            odraw.ellipse((gx - 1, gy - 1, gx + 1, gy + 1), fill=(15, 23, 42, 18))

    # Left App slot at (190, 190) and Right Applications slot at (530, 190)
    cy = 190 * S
    half_box = 56 * S
    left_box = (190 * S - half_box, cy - half_box, 190 * S + half_box, cy + half_box)
    right_box = (530 * S - half_box, cy - half_box, 530 * S + half_box, cy + half_box)

    odraw.rounded_rectangle(left_box, radius=20 * S, fill=(255, 255, 255, 225), outline=(15, 23, 42, 32), width=2)
    odraw.rounded_rectangle(right_box, radius=20 * S, fill=(37, 99, 235, 16))
    _draw_dashed_rounded_rect(odraw, right_box, radius=20 * S, color=(37, 99, 235, 145), width=2 * S, dash_len=10 * S, gap_len=7 * S)

    # Center vibrant Apple-blue arrow between x=295*S and x=425*S at cy
    ax0, ax1 = 295 * S, 425 * S
    odraw.rounded_rectangle((ax0, cy - 3 * S, ax1 - 14 * S, cy + 3 * S), radius=3 * S, fill=(37, 99, 235, 230))
    odraw.polygon(
        [
            (ax1, cy),
            (ax1 - 20 * S, cy - 13 * S),
            (ax1 - 14 * S, cy),
            (ax1 - 20 * S, cy + 13 * S),
        ],
        fill=(59, 130, 246, 255),
    )

    # Hairline divider above tutorial row
    odraw.line([(115 * S, 304 * S), (VW - 115 * S, 304 * S)], fill=(15, 23, 42, 30), width=2)

    img = Image.alpha_composite(img, overlay)

    text_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    tdraw = ImageDraw.Draw(text_layer)

    title_font = _find_cn_font(23 * S, bold=True)
    sub_font = _find_cn_font(11 * S, bold=False)
    hint_font = _find_cn_font(12 * S, bold=True)
    small_font = _find_cn_font(10 * S, bold=False)

    title = "空影"
    tw = tdraw.textlength(title, font=title_font)
    tdraw.text((CX - tw / 2, 26 * S), title, font=title_font, fill=(15, 23, 42, 255))

    sub = f"KOSHOW · 个人IP历史素材管理平台 · v{version} · macOS 本地开源版"
    sw = tdraw.textlength(sub, font=sub_font)
    tdraw.text((CX - sw / 2, 60 * S), sub, font=sub_font, fill=(71, 85, 105, 245))

    drag_txt = "将左侧应用拖入右侧「应用程序」即可完成安装"
    dw = tdraw.textlength(drag_txt, font=hint_font)
    tdraw.text((CX - dw / 2, 276 * S), drag_txt, font=hint_font, fill=(30, 41, 59, 245))

    tut_hint = "初次打开权限放行与使用说明，请双击下方「安装与使用教程.html」"
    uhw = tdraw.textlength(tut_hint, font=small_font)
    tdraw.text((CX - uhw / 2, 313 * S), tut_hint, font=small_font, fill=(71, 85, 105, 240))

    img = Image.alpha_composite(img, text_layer)
    final_bg = img.resize((1080, 680), Image.Resampling.LANCZOS).convert("RGB")
    bg_out.parent.mkdir(parents=True, exist_ok=True)
    final_bg.save(bg_out, "PNG", dpi=(72, 72))


def build_tutorial_html(logo_path: Path, html_out: Path, version: str) -> None:
    logo_b64 = base64.b64encode(logo_path.read_bytes()).decode("ascii")
    mime = "image/png" if logo_path.suffix.lower() == ".png" else "image/jpeg"
    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>空影 · 个人IP历史素材管理平台 · 安装与使用教程 (v{version})</title>
  <style>
    :root {{
      --bg: #0b0e14;
      --card: #131823;
      --muted: #1b2232;
      --border: rgba(255, 255, 255, 0.1);
      --text: #f1f5f9;
      --sub: #94a3b8;
      --accent: #38bdf8;
      --warn: #f59e0b;
      --ok: #10b981;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      padding: 36px 18px 64px;
      font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
      background: radial-gradient(circle at top center, rgba(56, 189, 248, 0.14), transparent 45%), var(--bg);
      color: var(--text);
      line-height: 1.72;
    }}
    .wrap {{
      max-width: 880px;
      margin: 0 auto;
      display: flex;
      flex-direction: column;
      gap: 20px;
    }}
    .hero {{
      background: linear-gradient(135deg, rgba(56, 189, 248, 0.14), rgba(99, 102, 241, 0.12));
      border: 1px solid var(--border);
      border-radius: 20px;
      padding: 28px;
      display: flex;
      align-items: center;
      gap: 22px;
      flex-wrap: wrap;
    }}
    .hero img {{
      width: 82px;
      height: 82px;
      border-radius: 20px;
      border: 1px solid rgba(255, 255, 255, 0.18);
      box-shadow: 0 12px 30px rgba(0, 0, 0, 0.45);
      flex-shrink: 0;
    }}
    h1 {{
      margin: 0 0 6px;
      font-size: 24px;
      letter-spacing: 0.04em;
    }}
    .tagline {{
      margin: 0;
      color: var(--sub);
      font-size: 14px;
    }}
    .badge {{
      display: inline-block;
      margin-top: 10px;
      padding: 3px 10px;
      border-radius: 999px;
      background: rgba(56, 189, 248, 0.16);
      border: 1px solid rgba(56, 189, 248, 0.35);
      color: #7dd3fc;
      font-size: 12px;
      font-weight: 600;
    }}
    .card {{
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 18px;
      padding: 22px 24px;
    }}
    .card.warn-card {{
      border-color: rgba(245, 158, 11, 0.45);
      background: linear-gradient(180deg, rgba(245, 158, 11, 0.08), var(--card));
    }}
    h2 {{
      margin: 0 0 12px;
      font-size: 18px;
      letter-spacing: 0.03em;
      display: flex;
      align-items: center;
      gap: 8px;
    }}
    p, li {{
      font-size: 14px;
      color: #dbe4ef;
    }}
    ol, ul {{
      margin: 8px 0 0;
      padding-left: 20px;
    }}
    li + li {{ margin-top: 8px; }}
    .cmd-box {{
      margin-top: 10px;
      background: #070a0f;
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 12px 14px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      flex-wrap: wrap;
    }}
    code {{
      font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
      font-size: 13px;
      color: #7dd3fc;
      word-break: break-all;
    }}
    button.copy-btn {{
      border: 1px solid rgba(56, 189, 248, 0.45);
      background: rgba(56, 189, 248, 0.14);
      color: #e0f2fe;
      padding: 6px 12px;
      border-radius: 8px;
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
      white-space: nowrap;
    }}
    button.copy-btn:hover {{
      background: rgba(56, 189, 248, 0.25);
    }}
    .grid-2 {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
      gap: 14px;
      margin-top: 10px;
    }}
    .mini {{
      background: var(--muted);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 14px 16px;
    }}
    .mini h3 {{
      margin: 0 0 6px;
      font-size: 14px;
      color: #fff;
    }}
    .mini p {{
      margin: 0;
      font-size: 13px;
      color: var(--sub);
    }}
    a {{ color: var(--accent); text-decoration: none; }}
    a:hover {{ text-decoration: underline; }}
    .footer {{
      text-align: center;
      color: var(--sub);
      font-size: 12px;
      margin-top: 8px;
    }}
  </style>
</head>
<body>
  <main class="wrap">
    <section class="hero">
      <img src="data:{mime};base64,{logo_b64}" alt="空影 Logo" />
      <div>
        <h1>空影 · 个人IP历史素材管理平台</h1>
        <p class="tagline">零拷贝管理本地与 NAS 原片 · 720p HDR 色彩映射代理 · 首尾 ≤60s Whisper 口播场记 · 多模态 AI 自动打标与 FCP 无缝联动</p>
        <span class="badge">koshow · macOS 纯本地开源版 v{version}</span>
      </div>
    </section>

    <section class="card">
      <h2>📦 第一步：安装与依赖初始化</h2>
      <ol>
        <li>将压缩包窗口中的 <strong>「空影.app」</strong> 拖入右侧 <strong>Applications（应用程序）</strong> 文件夹。</li>
        <li><strong>首次运行自动配置依赖</strong>：双击打开后，若检测到本机尚未配备 Python 运行库或 FFmpeg，应用会自动弹出引导窗口。点击 <strong>「一键安装并启动」</strong>，程序会在独立目录 <code>~/.cosmos-mediavault/</code> 自动完成 Python 环境、核心视觉库、FFmpeg 与本地语音引擎的安装。</li>
        <li><strong>海内外双线路安装策略</strong>：安装器优先连接 GitHub / PyPI 官方原生源；若在国内网络下连接超时，会自动切换清华 PyPI 与国内加速镜像，无需手动折腾环境变量。</li>
        <li>安装完成后自动打开浏览器访问 <code>http://127.0.0.1:8000</code>；之后每次启动仅需约 1～2 秒即可直接进入工作台。</li>
      </ol>
    </section>

    <section class="card warn-card">
      <h2>⚠️ 重要：macOS 首次打开「无法验证开发者 / 已损坏」放行方法</h2>
      <p>由于本工具为免费开源个人发布，未购买 Apple 付费开发者公证签名，首次从磁盘镜像拖入「应用程序」后直接双击可能会被系统拦截。请使用以下任意一种方法放行（仅首次需要）：</p>
      <ol>
        <li><strong>方法 A（最快，推荐）</strong>：打开「应用程序」文件夹，找到 <strong>空影</strong>，按住键盘 <code>Control</code> 键同时点击图标（或双指右键点击）→ 选择 <strong>「打开」</strong> → 在弹出的确认窗口中再次点击 <strong>「打开」</strong>。</li>
        <li><strong>方法 B</strong>：若系统已弹出拦截框，先点击「完成/取消」，打开苹果左上角 <strong>「系统设置 → 隐私与安全性」</strong>，向下滚动找到被阻止的应用提示，点击 <strong>「仍要打开」</strong> 并输入 Mac 开机密码。</li>
        <li><strong>方法 C（终极终端一行放行）</strong>：若 macOS 版本拦截较严（提示“已损坏”），打开系统「终端」，粘贴下方命令后回车即可彻底解除隔离标记：</li>
      </ol>
      <div class="cmd-box">
        <code id="xattrCmd">xattr -cr "/Applications/空影.app"</code>
        <button type="button" class="copy-btn" onclick="copyCmd()">复制命令</button>
      </div>
    </section>

    <section class="card">
      <h2>✨ 第二步：快速上手与核心特性</h2>
      <div class="grid-2">
        <div class="mini">
          <h3>🎬 零拷贝登记素材（支持挂载 NAS）</h3>
          <p>点击右上角「＋ 导入素材」，通过访达挑选本机硬盘、外接 SSD 或已挂载群晖 NAS（<code>/Volumes/...</code>）中的素材目录，原片原地不动、绝不占用双倍磁盘空间。</p>
        </div>
        <div class="mini">
          <h3>🎨 品牌 UI 与 App 图标一键自定义</h3>
          <p>在「系统设置 → 个性化与空间外观」可随时更换头像、顶部 Banner、应用 Logo（更换 Logo 会自动同步更新 macOS App 图标）、网站标题与 Slogan，打造专属工作室。</p>
        </div>
        <div class="mini">
          <h3>✂️ Final Cut Pro 式掠过打点时间轴</h3>
          <p>点开素材详情弹窗后，鼠标悬停或按住拖动底部时间轴即可丝滑掠过/擦洗预览帧；随时按 <code>I</code> / <code>O</code> / <code>X</code> 标记入出点区间并一键导入 Final Cut Pro。</p>
        </div>
        <div class="mini">
          <h3>🧠 多模态 AI 识图与双线路在线更新</h3>
          <p>在「系统设置」填入自己的 Gemini 或国产 OpenAI 兼容（通义千问 / 智谱 / Ollama）Key 即可自动打标；支持海外直连 / 国内镜像一键检查并热更新版本。</p>
        </div>
      </div>
    </section>

    <section class="card">
      <h2>🖥️ 关于纯本地版与 NAS 服务端部署说明</h2>
      <ul>
        <li><strong>当前安装包为纯本地运行版</strong>：Web 服务、SQLite 数据库（<code>~/.cosmos-mediavault/data/</code>）、代理缓存与 AI 请求全部运行在您自己的 Mac 上。只要您在访达挂载了 NAS 共享盘，同样可以直接索引 NAS 中的素材。</li>
        <li><strong>如需部署为群晖 / Linux NAS 常驻 Docker 服务</strong>：请前往 GitHub 仓库下载完整源码，将其交给您常用的 AI 编程助手（如 Antigravity / Cursor / Claude Code 等），让智能体结合您的 NAS 目录结构自动完成容器部署，本教程不再赘述。</li>
      </ul>
    </section>

    <section class="card">
      <h2>🌱 开源声明、持续迭代与免责提示</h2>
      <ul>
        <li>本软件完全<strong>免费开源</strong>，官方仓库托管于 <a href="https://github.com/lubuxian/cosmos-mediavault" target="_blank" rel="noopener noreferrer">GitHub · cosmos-mediavault</a>。如您是从第三方付费购买得来，说明遭遇了倒卖。</li>
        <li>作者炮长是一名视频创作者而非专业测试工程师，缺少系统性工程测试覆盖，实际运行中<strong>难免会遇到各种意料之外的 Bug</strong>，欢迎在 GitHub 提交反馈；也欢迎大家不吝赞赏，只要炮长一直坚持创作，就会持续为大家迭代更新功能。</li>
        <li><strong>数据安全与免责声明</strong>：本程序基于个人剪辑创作经验开发。尽管代码层面对源素材设置了严格只读隔离锁（清空记录或删除缓存仅操作数据库与再生缓存，不删除原始媒体文件），但本地软件运行仍存在极端环境下的未知风险。<strong>一旦下载、安装或使用本程序，即视为您已充分知晓并同意自行承担一切潜在数据与设备风险，重要原始素材请务必做好独立多份备份。</strong></li>
      </ul>
    </section>

    <div class="footer">
      Copyright © 2027 虚空光影 · 空影 (koshow) · 个人IP历史素材管理平台 · Open Source Local Edition
    </div>
  </main>

  <script>
    function copyCmd() {{
      const text = document.getElementById("xattrCmd").textContent;
      navigator.clipboard?.writeText(text).then(() => {{
        const btn = document.querySelector(".copy-btn");
        btn.textContent = "已复制 ✓";
        setTimeout(() => btn.textContent = "复制命令", 1800);
      }});
    }}
  </script>
</body>
</html>
"""
    html_out.parent.mkdir(parents=True, exist_ok=True)
    html_out.write_text(html, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build macOS AppIcon.icns, DMG background, and HTML guide.")
    parser.add_argument("--logo", required=True, type=Path)
    parser.add_argument("--version", default="1.1.0")
    parser.add_argument("--icns-out", required=True, type=Path)
    parser.add_argument("--icon-preview-out", type=Path, default=None)
    parser.add_argument("--bg-out", required=True, type=Path)
    parser.add_argument("--html-out", required=True, type=Path)
    parser.add_argument("--watermark", type=Path, default=None)
    args = parser.parse_args()

    build_app_icon_icns(args.logo, args.icns_out, args.icon_preview_out)
    build_dmg_background(args.bg_out, args.version, watermark_path=args.watermark)
    build_tutorial_html(args.logo, args.html_out, args.version)
    print(f"ASSETS_BUILT: icns={args.icns_out} bg={args.bg_out} html={args.html_out}")


if __name__ == "__main__":
    main()
