#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
OUT_DIR="${OUT_DIR:-$(cd "$REPO_ROOT/.." && pwd)}"

APP_DISPLAY_NAME="空影"
APP_BUNDLE_NAME="${APP_DISPLAY_NAME}.app"
DMG_NAME="${APP_DISPLAY_NAME}.dmg"
DMG_OUT="$OUT_DIR/$DMG_NAME"
VERSION="$(cat "$REPO_ROOT/VERSION" 2>/dev/null | tr -d '[:space:]' || true)"
VERSION="${VERSION:-1.0.0}"

BUILD_WORK="/tmp/cosmos_dmg_build_$$"
APP_DIR="$BUILD_WORK/$APP_BUNDLE_NAME"
STAGE_DIR="$BUILD_WORK/dmg_stage"
TMP_DMG="$BUILD_WORK/temp_rw.dmg"
MOUNT_POINT=""

cleanup() {
  set +e
  if [ -n "$MOUNT_POINT" ] && [ -d "$MOUNT_POINT" ]; then
    hdiutil detach "$MOUNT_POINT" -force >/dev/null 2>&1 || true
  fi
  rm -rf "$BUILD_WORK"
}
trap cleanup EXIT

rm -rf "$BUILD_WORK"
mkdir -p "$APP_DIR/Contents/MacOS" "$APP_DIR/Contents/Resources/payload" "$STAGE_DIR/.background"

# Pick Python binary that has Pillow available
ASSETS_PY="${ASSETS_PY:-}"
if [ -z "$ASSETS_PY" ]; then
  for cand in \
    "$REPO_ROOT/.venv/bin/python" \
    "$HOME/.cosmos-mediavault/.venv/bin/python" \
    "/opt/homebrew/bin/python3.11" \
    "/opt/homebrew/bin/python3.12" \
    "$(command -v python3 2>/dev/null || true)"; do
    if [ -n "$cand" ] && [ -x "$cand" ] && "$cand" -c "import PIL" >/dev/null 2>&1; then
      ASSETS_PY="$cand"
      break
    fi
  done
fi
if [ -z "$ASSETS_PY" ]; then
  echo "❌ 未找到带 Pillow 的 Python，请先在环境中安装 Pillow 后再打包。"
  exit 1
fi

LOGO_SRC="$REPO_ROOT/app/static/assets/icon-512.png"
if [ ! -f "$LOGO_SRC" ]; then
  LOGO_SRC="$REPO_ROOT/app/static/assets/default-logo.png"
fi

echo "==> [1/5] 生成 AppIcon.icns、DMG 视觉背景与中文安装教程..."
PREVIEW_DIR="/tmp/cosmos_dmg_preview"
mkdir -p "$PREVIEW_DIR"
WM_ARGS=()
if [ -f "$REPO_ROOT/app/static/assets/kongying-watermark.png" ]; then
  WM_ARGS=(--watermark "$REPO_ROOT/app/static/assets/kongying-watermark.png")
fi
"$ASSETS_PY" "$SCRIPT_DIR/build_dmg_assets.py" \
  --logo "$LOGO_SRC" \
  --version "$VERSION" \
  --icns-out "$APP_DIR/Contents/Resources/AppIcon.icns" \
  --icon-preview-out "$PREVIEW_DIR/icon_preview.png" \
  --bg-out "$STAGE_DIR/.background/dmg-bg.png" \
  --html-out "$STAGE_DIR/安装与使用教程.html" \
  "${WM_ARGS[@]}"

cp -f "$STAGE_DIR/.background/dmg-bg.png" "$PREVIEW_DIR/dmg-bg.png"

echo "==> [2/5] 组装干净的开源版应用 Payload（零私钥/零缓存/零品牌私有痕迹）..."
PAYLOAD_DIR="$APP_DIR/Contents/Resources/payload"
rsync -a \
  --exclude="__pycache__" \
  --exclude="*.pyc" \
  --exclude=".DS_Store" \
  --exclude="._*" \
  "$REPO_ROOT/app/" "$PAYLOAD_DIR/app/"
rsync -a \
  --exclude="__pycache__" \
  --exclude="*.pyc" \
  --exclude=".DS_Store" \
  "$REPO_ROOT/scripts/" "$PAYLOAD_DIR/scripts/"
for f in requirements.txt requirements.web.txt requirements.asr.txt config.example.json VERSION README.md; do
  if [ -f "$REPO_ROOT/$f" ]; then
    cp -f "$REPO_ROOT/$f" "$PAYLOAD_DIR/$f"
  fi
done

echo "==> [3/5] 写入 Info.plist 与 macOS 自愈启动器 (Contents/MacOS/launch)..."
cat > "$APP_DIR/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleDevelopmentRegion</key>
  <string>zh_CN</string>
  <key>CFBundleDisplayName</key>
  <string>${APP_DISPLAY_NAME}</string>
  <key>CFBundleExecutable</key>
  <string>launch</string>
  <key>CFBundleIconFile</key>
  <string>AppIcon</string>
  <key>CFBundleIdentifier</key>
  <string>com.cosmosfilm.mediavault</string>
  <key>CFBundleInfoDictionaryVersion</key>
  <string>6.0</string>
  <key>CFBundleName</key>
  <string>${APP_DISPLAY_NAME}</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>CFBundleShortVersionString</key>
  <string>${VERSION}</string>
  <key>CFBundleVersion</key>
  <string>${VERSION}</string>
  <key>LSMinimumSystemVersion</key>
  <string>12.0</string>
  <key>LSUIElement</key>
  <true/>
  <key>NSHighResolutionCapable</key>
  <true/>
  <key>CFBundleURLTypes</key>
  <array>
    <dict>
      <key>CFBundleURLName</key>
      <string>Cosmos MediaVault URL</string>
      <key>CFBundleURLSchemes</key>
      <array>
        <string>cosmosvault</string>
      </array>
    </dict>
  </array>
</dict>
</plist>
EOF
plutil -lint "$APP_DIR/Contents/Info.plist" >/dev/null

cat > "$APP_DIR/Contents/MacOS/launch" <<'LAUNCHER_EOF'
#!/usr/bin/env bash
set -euo pipefail

MACOS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_BUNDLE_DIR="$(cd "$MACOS_DIR/../.." && pwd)"
PAYLOAD_DIR="$APP_BUNDLE_DIR/Contents/Resources/payload"

USER_HOME="$HOME/.cosmos-mediavault"
DATA_DIR="$USER_HOME/data"
CONFIG_PATH="$USER_HOME/config.json"
UPDATE_DIR="$USER_HOME/hot_update"
LOG_DIR="$USER_HOME/logs"
VENV_DIR="$USER_HOME/.venv"
BIN_DIR="$USER_HOME/bin"
LAST_PORT_FILE="$USER_HOME/last_port"

mkdir -p "$USER_HOME" "$DATA_DIR" "$UPDATE_DIR" "$LOG_DIR" "$BIN_DIR"
export PATH="$BIN_DIR:$USER_HOME/python/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:${PATH:-}"

if [ ! -f "$CONFIG_PATH" ] && [ -f "$PAYLOAD_DIR/config.example.json" ]; then
  cp "$PAYLOAD_DIR/config.example.json" "$CONFIG_PATH"
fi

semver_gt() {
  local v1="${1#v}" v2="${2#v}"
  v1="${v1%%-*}"
  v2="${v2%%-*}"
  local IFS='.'
  read -r a1 a2 a3 _ <<< "${v1}.0.0"
  read -r b1 b2 b3 _ <<< "${v2}.0.0"
  a1="${a1//[^0-9]/}"; a2="${a2//[^0-9]/}"; a3="${a3//[^0-9]/}"
  b1="${b1//[^0-9]/}"; b2="${b2//[^0-9]/}"; b3="${b3//[^0-9]/}"
  a1="${a1:-0}"; a2="${a2:-0}"; a3="${a3:-0}"
  b1="${b1:-0}"; b2="${b2:-0}"; b3="${b3:-0}"
  if (( a1 != b1 )); then (( a1 > b1 )); return $?; fi
  if (( a2 != b2 )); then (( a2 > b2 )); return $?; fi
  (( a3 > b3 ))
}

ACTIVE_APP_DIR="$PAYLOAD_DIR/app"
BUNDLED_VER="$(cat "$PAYLOAD_DIR/VERSION" 2>/dev/null | tr -d '[:space:]' || echo "1.0.0")"
TARGET_VER="$BUNDLED_VER"
HOT_VER="$(cat "$UPDATE_DIR/VERSION" 2>/dev/null | tr -d '[:space:]' || echo "")"
if [ -n "$HOT_VER" ] && [ -f "$UPDATE_DIR/app/main.py" ] && semver_gt "$HOT_VER" "$BUNDLED_VER"; then
  ACTIVE_APP_DIR="$UPDATE_DIR/app"
  TARGET_VER="$HOT_VER"
fi

export VAULT_DATA_DIR="$DATA_DIR"
export VAULT_CONFIG_PATH="$CONFIG_PATH"
export VAULT_UPDATE_DIR="$UPDATE_DIR"
export VAULT_APP_BUNDLE_PATH="$APP_BUNDLE_DIR"

start_helper_if_needed() {
  local py_exe="$1"
  if curl -fsS http://127.0.0.1:18923/health >/dev/null 2>&1; then
    return 0
  fi
  nohup "$py_exe" "$ACTIVE_APP_DIR/mac_helper.py" >"$LOG_DIR/helper.out.log" 2>"$LOG_DIR/helper.err.log" </dev/null &
  disown 2>/dev/null || true
  sleep 0.5
}

# Reuse existing running instance if already healthy (unless a newer disk version is ready)
if [ -f "$LAST_PORT_FILE" ]; then
  EXISTING_PORT="$(tr -d '[:space:]' < "$LAST_PORT_FILE" || true)"
else
  EXISTING_PORT=""
fi
for cand_port in $EXISTING_PORT 8000; do
  [ -n "$cand_port" ] || continue
  HEALTH_JSON="$(curl -fsS --max-time 2 "http://127.0.0.1:${cand_port}/api/health" 2>/dev/null || true)"
  if [ -n "$HEALTH_JSON" ]; then
    RUNNING_VER="$(printf '%s' "$HEALTH_JSON" | sed -n 's/.*"version"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p')"
    if [ -n "$RUNNING_VER" ] && semver_gt "$TARGET_VER" "$RUNNING_VER"; then
      curl -fsS -X POST --max-time 2 "http://127.0.0.1:${cand_port}/api/system/shutdown" >/dev/null 2>&1 || true
      for _ in {1..24}; do
        if ! lsof -iTCP:"$cand_port" -sTCP:LISTEN -t >/dev/null 2>&1; then
          break
        fi
        sleep 0.25
      done
      break
    fi
    if [ -x "$VENV_DIR/bin/python" ]; then
      start_helper_if_needed "$VENV_DIR/bin/python"
    fi
    open "http://127.0.0.1:${cand_port}"
    exit 0
  fi
done

deps_ready() {
  local py_exe="$1"
  [ -x "$py_exe" ] || return 1
  "$py_exe" -c "import fastapi, uvicorn, cv2, PIL, httpx" >/dev/null 2>&1
}

if ! deps_ready "$VENV_DIR/bin/python"; then
  CHOICE="$(osascript -e 'button returned of (display dialog "欢迎使用「空影 · 个人IP历史素材管理平台」！\n\n检测到本机尚未初始化独立 Python 运行环境或核心音视频组件。点击「一键安装并启动」将在个人目录 (~/.cosmos-mediavault) 自动配置所有依赖并启动工作台。\n\n• 海外网络优先使用官方源；国内网络超时自动切换国内加速镜像。\n• 不会影响系统其他软件，约需 1～3 分钟。" with title "空影 (koshow) · 首次初始化" buttons {"取消", "一键安装并启动"} default button "一键安装并启动" with icon note)' 2>/dev/null || true)"
  if [ "$CHOICE" != "一键安装并启动" ]; then
    exit 0
  fi

  SETUP_SCRIPT="$LOG_DIR/first_time_setup.command"
  cat > "$SETUP_SCRIPT" <<SETUP_EOF
#!/usr/bin/env bash
set -euo pipefail

export PATH="$BIN_DIR:$USER_HOME/python/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:\${PATH:-}"
export VAULT_DATA_DIR="$DATA_DIR"
export VAULT_CONFIG_PATH="$CONFIG_PATH"
export VAULT_UPDATE_DIR="$UPDATE_DIR"
export VAULT_APP_BUNDLE_PATH="$APP_BUNDLE_DIR"

USER_HOME="$USER_HOME"
VENV_DIR="$VENV_DIR"
BIN_DIR="$BIN_DIR"
LOG_DIR="$LOG_DIR"
ACTIVE_APP_DIR="$ACTIVE_APP_DIR"
PAYLOAD_DIR="$PAYLOAD_DIR"
LAST_PORT_FILE="$LAST_PORT_FILE"

echo "============================================================"
echo "  空影 (koshow) · 个人IP历史素材管理平台 · 一键环境初始化"
echo "  安装位置: \$USER_HOME"
echo "============================================================"

find_python310_plus() {
  local cand
  for cand in \
    "\$USER_HOME/python/bin/python3" \
    "/opt/homebrew/bin/python3.11" \
    "/opt/homebrew/bin/python3.12" \
    "/opt/homebrew/bin/python3.13" \
    "/usr/local/bin/python3.11" \
    "/usr/local/bin/python3.12" \
    "/Library/Frameworks/Python.framework/Versions/3.11/bin/python3" \
    "/Library/Frameworks/Python.framework/Versions/3.12/bin/python3" \
    "\$(command -v python3 2>/dev/null || true)"; do
    if [ -n "\$cand" ] && [ -x "\$cand" ]; then
      if "\$cand" -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >/dev/null 2>&1; then
        echo "\$cand"
        return 0
      fi
    fi
  done
  return 1
}

BASE_PY="\$(find_python310_plus || true)"
if [ -z "\$BASE_PY" ]; then
  echo ""
  echo "==> [1/4] 本机未发现 Python 3.10+，正在自动下载独立便携 Python 3.11..."
  ARCH="\$(uname -m)"
  if [ "\$ARCH" = "arm64" ]; then
    PBS_URL="https://github.com/astral-sh/python-build-standalone/releases/download/20250212/cpython-3.11.11+20250212-aarch64-apple-darwin-install_only_stripped.tar.gz"
  else
    PBS_URL="https://github.com/astral-sh/python-build-standalone/releases/download/20250212/cpython-3.11.11+20250212-x86_64-apple-darwin-install_only_stripped.tar.gz"
  fi
  PBS_TAR="/tmp/cosmos_py311_\$\$.tar.gz"
  if ! curl -fL --connect-timeout 15 --max-time 240 -o "\$PBS_TAR" "\$PBS_URL"; then
    echo "    官方源连接受限，正在切换国内镜像源下载 Python 3.11..."
    curl -fL --connect-timeout 15 --max-time 300 -o "\$PBS_TAR" "https://ghfast.top/\$PBS_URL"
  fi
  rm -rf "\$USER_HOME/python"
  tar -xzf "\$PBS_TAR" -C "\$USER_HOME"
  rm -f "\$PBS_TAR"
  BASE_PY="\$USER_HOME/python/bin/python3"
fi
echo "    使用 Python: \$BASE_PY (\$("\$BASE_PY" --version 2>&1))"

echo ""
echo "==> [2/4] 创建隔离虚拟环境并安装核心依赖（官方 PyPI 优先，超时切换清华镜像）..."
if [ ! -x "\$VENV_DIR/bin/python" ]; then
  "\$BASE_PY" -m venv "\$VENV_DIR"
fi
PY_BIN="\$VENV_DIR/bin/python"
"\$PY_BIN" -m pip install --upgrade pip --timeout 20 --retries 1 >/dev/null 2>&1 || true

REQ_CORE="\$PAYLOAD_DIR/requirements.txt"
if ! "\$PY_BIN" -m pip install --timeout 25 --retries 1 -r "\$REQ_CORE"; then
  echo "    官方 PyPI 连接较慢或受限，正在自动切换清华镜像源..."
  "\$PY_BIN" -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple --timeout 45 -r "\$REQ_CORE"
fi

echo ""
echo "==> [3/4] 配置本地语音转写组件（可选加速组件，不影响基础运行）..."
ASR_PKGS=("faster-whisper>=1.1.0")
if [ "\$(uname -m)" = "arm64" ]; then
  ASR_PKGS+=("mlx-whisper>=0.4.0")
fi
if ! "\$PY_BIN" -m pip install --timeout 25 --retries 1 "\${ASR_PKGS[@]}"; then
  echo "    尝试国内清华镜像安装语音引擎..."
  "\$PY_BIN" -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple --timeout 45 "\${ASR_PKGS[@]}" || echo "    ⚠️ 语音转写引擎暂未安装成功，不影响其他全部功能，可后续在网页端「系统设置」重试安装。"
fi

echo ""
echo "==> [4/4] 检查 FFmpeg / FFprobe（免 Homebrew · 三源冗余）..."
FF_ARCH="amd64"
GH_ARCH="x64"
if [ "\$(uname -m)" = "arm64" ]; then
  FF_ARCH="arm64"
  GH_ARCH="arm64"
fi

find_valid_media_tool() {
  local tool="\$1"
  local dir
  for dir in "\$BIN_DIR" "/opt/homebrew/bin" "/usr/local/bin" "/usr/bin" "/bin"; do
    if [ -x "\$dir/\$tool" ] && "\$dir/\$tool" -version >/dev/null 2>&1; then
      echo "\$dir/\$tool"
      return 0
    fi
  done
  return 1
}

if ! find_valid_media_tool ffmpeg >/dev/null 2>&1 || ! find_valid_media_tool ffprobe >/dev/null 2>&1; then
  if command -v brew >/dev/null 2>&1; then
    echo "    检测到 Homebrew，正在执行 brew install ffmpeg..."
    brew install ffmpeg || true
  fi
fi

for tool in ffmpeg ffprobe; do
  if find_valid_media_tool "\$tool" >/dev/null 2>&1; then
    continue
  fi
  TOOL_OK=0
  FF_ZIP="/tmp/cosmos_\${tool}_\$\$.zip"
  FF_UNPACK="/tmp/cosmos_\${tool}_unpack_\$\$"
  echo "    [1/3] 尝试从 martin-riedl.de 下载静态原生 \${tool} (\${FF_ARCH}) 至 \$BIN_DIR..."
  rm -rf "\$FF_UNPACK" "\$FF_ZIP"
  mkdir -p "\$FF_UNPACK"
  if curl -fL --connect-timeout 15 --max-time 180 -o "\$FF_ZIP" "https://ffmpeg.martin-riedl.de/redirect/latest/macos/\${FF_ARCH}/snapshot/\${tool}.zip"; then
    unzip -o -q "\$FF_ZIP" -d "\$FF_UNPACK" || true
    FOUND_BIN="\$(find "\$FF_UNPACK" -type f -name "\$tool" | head -n 1 || true)"
    if [ -n "\$FOUND_BIN" ]; then
      mv -f "\$FOUND_BIN" "\$BIN_DIR/\$tool"
      chmod +x "\$BIN_DIR/\$tool"
      xattr -dr com.apple.quarantine "\$BIN_DIR/\$tool" >/dev/null 2>&1 || true
      codesign --force --sign - "\$BIN_DIR/\$tool" >/dev/null 2>&1 || true
      if "\$BIN_DIR/\$tool" -version >/dev/null 2>&1; then
        TOOL_OK=1
      fi
    fi
  fi
  rm -rf "\$FF_ZIP" "\$FF_UNPACK"

  if [ "\$TOOL_OK" -eq 0 ]; then
    echo "    [2/3] 尝试从 GitHub ffmpeg-static 下载 \${tool} (\${GH_ARCH})..."
    if curl -fL --connect-timeout 15 --max-time 180 -o "\$BIN_DIR/\$tool" "https://github.com/eugeneware/ffmpeg-static/releases/download/b6.1.1/\${tool}-darwin-\${GH_ARCH}"; then
      chmod +x "\$BIN_DIR/\$tool"
      xattr -dr com.apple.quarantine "\$BIN_DIR/\$tool" >/dev/null 2>&1 || true
      codesign --force --sign - "\$BIN_DIR/\$tool" >/dev/null 2>&1 || true
      if "\$BIN_DIR/\$tool" -version >/dev/null 2>&1; then
        TOOL_OK=1
      fi
    fi
  fi

  if [ "\$TOOL_OK" -eq 0 ]; then
    echo "    [3/3] 尝试从国内 gh-proxy 镜像下载 \${tool} (\${GH_ARCH})..."
    if curl -fL --connect-timeout 15 --max-time 240 -o "\$BIN_DIR/\$tool" "https://gh-proxy.com/https://github.com/eugeneware/ffmpeg-static/releases/download/b6.1.1/\${tool}-darwin-\${GH_ARCH}"; then
      chmod +x "\$BIN_DIR/\$tool"
      xattr -dr com.apple.quarantine "\$BIN_DIR/\$tool" >/dev/null 2>&1 || true
      codesign --force --sign - "\$BIN_DIR/\$tool" >/dev/null 2>&1 || true
      if "\$BIN_DIR/\$tool" -version >/dev/null 2>&1; then
        TOOL_OK=1
      fi
    fi
  fi

  if [ "\$TOOL_OK" -eq 0 ]; then
    rm -f "\$BIN_DIR/\$tool"
  fi
done

echo ""
echo "==> 依赖配置完成！正在启动空影 (koshow) 工作台..."
if ! curl -fsS http://127.0.0.1:18923/health >/dev/null 2>&1; then
  nohup "\$PY_BIN" "\$ACTIVE_APP_DIR/mac_helper.py" >"\$LOG_DIR/helper.out.log" 2>"\$LOG_DIR/helper.err.log" </dev/null &
  disown 2>/dev/null || true
  sleep 0.6
fi

PORT=8000
for p in 8000 8001 8008 8018 8080; do
  if ! lsof -iTCP:\$p -sTCP:LISTEN -t >/dev/null 2>&1; then
    PORT=\$p
    break
  fi
done
echo "\$PORT" > "\$LAST_PORT_FILE"

nohup "\$PY_BIN" -m uvicorn main:app --app-dir "\$ACTIVE_APP_DIR" --host 127.0.0.1 --port "\$PORT" >"\$LOG_DIR/web.out.log" 2>"\$LOG_DIR/web.err.log" </dev/null &
disown 2>/dev/null || true
for _ in {1..30}; do
  if curl -fsS "http://127.0.0.1:\${PORT}/api/health" >/dev/null 2>&1; then
    break
  fi
  sleep 0.5
done

echo "✅ 服务已就绪: http://127.0.0.1:\${PORT}"
open "http://127.0.0.1:\${PORT}"
echo "您可以关闭此终端窗口，工具将在后台持续运行。"
SETUP_EOF
  chmod +x "$SETUP_SCRIPT"
  open -a Terminal "$SETUP_SCRIPT"
  exit 0
fi

# Normal fast launch path
PY_BIN="$VENV_DIR/bin/python"
start_helper_if_needed "$PY_BIN"

PORT=8000
for p in 8000 8001 8008 8018 8080; do
  if ! lsof -iTCP:"$p" -sTCP:LISTEN -t >/dev/null 2>&1; then
    PORT="$p"
    break
  fi
done
echo "$PORT" > "$LAST_PORT_FILE"

nohup "$PY_BIN" -m uvicorn main:app --app-dir "$ACTIVE_APP_DIR" --host 127.0.0.1 --port "$PORT" >"$LOG_DIR/web.out.log" 2>"$LOG_DIR/web.err.log" </dev/null &
disown 2>/dev/null || true

STARTED=0
for _ in {1..30}; do
  if curl -fsS "http://127.0.0.1:${PORT}/api/health" >/dev/null 2>&1; then
    STARTED=1
    break
  fi
  sleep 0.5
done

if [ "$STARTED" -eq 1 ]; then
  open "http://127.0.0.1:${PORT}"
  exit 0
else
  ERR_TAIL="$(tail -n 12 "$LOG_DIR/web.err.log" 2>/dev/null | tr '\n' ' ' | sed 's/"/'\''/g' || true)"
  osascript -e "display alert \"空影 (koshow) 启动失败\" message \"请检查日志 ~/.cosmos-mediavault/logs/web.err.log\n\n${ERR_TAIL}\" as critical" >/dev/null 2>&1 || true
  exit 1
fi
LAUNCHER_EOF
chmod +x "$APP_DIR/Contents/MacOS/launch"
bash -n "$APP_DIR/Contents/MacOS/launch"

echo "==> [4/5] 对 .app 进行本地结构签名并构建可视化 DMG..."
codesign --force --deep --sign - "$APP_DIR"

cp -R "$APP_DIR" "$STAGE_DIR/"
ln -s /Applications "$STAGE_DIR/Applications"

rm -f "$TMP_DMG" "$DMG_OUT"
hdiutil create \
  -volname "$APP_DISPLAY_NAME" \
  -srcfolder "$STAGE_DIR" \
  -fs HFS+ \
  -fsargs "-c c=64,a=16,e=16" \
  -format UDRW \
  -size 260m \
  "$TMP_DMG" >/dev/null

ATTACH_OUT="$(hdiutil attach -readwrite -noverify -noautoopen "$TMP_DMG")"
MOUNT_POINT="$(echo "$ATTACH_OUT" | awk '/\/Volumes\// { idx=index($0, "/Volumes/"); print substr($0, idx); exit }')"
VOL_NAME="$(basename "$MOUNT_POINT")"
echo "    已挂载临时镜像: $MOUNT_POINT (Volume: $VOL_NAME)"

# Set custom DMG volume icon
cp -f "$APP_DIR/Contents/Resources/AppIcon.icns" "$MOUNT_POINT/.VolumeIcon.icns"
SetFile -a C "$MOUNT_POINT" 2>/dev/null || true
if [ -d "$MOUNT_POINT/.background" ]; then
  SetFile -a V "$MOUNT_POINT/.background" 2>/dev/null || true
fi

# Configure Finder visual DMG layout via AppleScript
set +e
osascript <<APPLESCRIPT_EOF
tell application "Finder"
  tell disk "${VOL_NAME}"
    open
    set current view of container window to icon view
    set toolbar visible of container window to false
    set statusbar visible of container window to false
    try
      set sidebar width of container window to 0
    end try
    set the bounds of container window to {180, 120, 900, 600}
    set viewOptions to the icon view options of container window
    set arrangement of viewOptions to not arranged
    set icon size of viewOptions to 84
    set text size of viewOptions to 13
    try
      set background picture of viewOptions to file ".background:dmg-bg.png"
    end try
    try
      set position of item "${APP_BUNDLE_NAME}" of container window to {190, 190}
    end try
    try
      set position of item "Applications" of container window to {530, 190}
    end try
    try
      set position of item "安装与使用教程.html" of container window to {360, 382}
    end try
    close
    open
    set the bounds of container window to {180, 120, 900, 600}
    update without registering applications
    delay 2
  end tell
end tell
APPLESCRIPT_EOF
OSASCRIPT_RC=$?
set -e
if [ "$OSASCRIPT_RC" -ne 0 ]; then
  echo "    ⚠️ AppleScript Finder 布局调整返回 $OSASCRIPT_RC（将保留默认图标布局继续打包）"
fi

sync
sleep 2
hdiutil detach "$MOUNT_POINT" -quiet || hdiutil detach "$MOUNT_POINT" -force
MOUNT_POINT=""

echo "==> [5/5] 压缩生成最终发布 DMG: $DMG_OUT"
hdiutil convert "$TMP_DMG" -format UDZO -imagekey zlib-level=9 -o "$DMG_OUT" >/dev/null
rm -f "$TMP_DMG"

echo "✅ DMG 打包完成: $DMG_OUT ($(du -h "$DMG_OUT" | awk '{print $1}'))"
