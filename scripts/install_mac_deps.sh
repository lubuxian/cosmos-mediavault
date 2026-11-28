#!/usr/bin/env bash
set -euo pipefail

export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "==> [1/3] 检查 Python 3.11+ 环境..."
BASE_PY=""
for cand in \
  "/opt/homebrew/bin/python3.11" \
  "/opt/homebrew/bin/python3.12" \
  "/usr/local/bin/python3.11" \
  "$(command -v python3 2>/dev/null || true)"; do
  if [ -n "$cand" ] && [ -x "$cand" ]; then
    BASE_PY="$cand"
    break
  fi
done

if [ -z "$BASE_PY" ]; then
  echo "❌ 未检测到 Python3，请先访问 https://www.python.org/downloads/macos/ 或运行 brew install python@3.11"
  exit 1
fi

VENV_DIR="$ROOT_DIR/.venv"
if [ ! -x "$VENV_DIR/bin/python" ]; then
  "$BASE_PY" -m venv "$VENV_DIR"
fi
PY_BIN="$VENV_DIR/bin/python"

echo "==> [2/3] 安装核心依赖（优先使用原生官方源，超时自动切换国内镜像）..."
PKGS_ARGS=(-r "$ROOT_DIR/requirements.txt" -r "$ROOT_DIR/requirements.asr.txt")
if [ "$(uname -m)" = "arm64" ]; then
  PKGS_ARGS+=("mlx-whisper>=0.4.0")
fi

if ! "$PY_BIN" -m pip install --timeout 25 --retries 2 "${PKGS_ARGS[@]}"; then
  echo "    官方源连接受限，正在自动切换国内清华镜像源安装..."
  "$PY_BIN" -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple --timeout 30 "${PKGS_ARGS[@]}"
fi

echo "==> [3/3] 检查 FFmpeg..."
if ! command -v ffmpeg >/dev/null 2>&1; then
  if command -v brew >/dev/null 2>&1; then
    brew install ffmpeg
  else
    echo "⚠️ 未检测到 ffmpeg 与 Homebrew，请访问 https://brew.sh 安装 Homebrew 后执行 brew install ffmpeg"
  fi
else
  echo "FFmpeg 已就绪: $(command -v ffmpeg)"
fi

echo "==> 环境自检:"
"$PY_BIN" "$ROOT_DIR/app/client_helper.py" --check
