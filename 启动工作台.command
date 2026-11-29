#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
PORT="${PORT:-8000}"

echo "=================================================="
echo "  空影 (koshow) · 个人IP历史素材管理平台 · 正在启动工作台..."
echo "=================================================="

if [ ! -f "$ROOT_DIR/config.json" ] && [ -f "$ROOT_DIR/config.example.json" ]; then
  cp "$ROOT_DIR/config.example.json" "$ROOT_DIR/config.json"
fi

# 1. Ensure local Python venv exists
VENV_DIR="$ROOT_DIR/.venv"
if [ ! -x "$VENV_DIR/bin/python" ]; then
  echo "==> 首次运行，正在创建虚拟环境并安装核心依赖..."
  "$ROOT_DIR/scripts/install_mac_deps.sh"
fi

PY_BIN="$VENV_DIR/bin/python"
UVICORN_BIN="$VENV_DIR/bin/uvicorn"

# 2. Start Local Mac Helper (127.0.0.1:18923)
if curl -fsS http://127.0.0.1:18923/health >/dev/null 2>&1; then
  echo "[1/2] 本机联动助手已在运行"
else
  echo "[1/2] 正在后台启动本机联动助手..."
  nohup "$PY_BIN" "$ROOT_DIR/app/mac_helper.py" >/tmp/cosmos_mediavault_helper.out.log 2>/tmp/cosmos_mediavault_helper.err.log &
  sleep 1
fi

# 3. Start Local Web Server (127.0.0.1:$PORT)
if curl -fsS "http://127.0.0.1:${PORT}/api/health" >/dev/null 2>&1; then
  echo "[2/2] Web 服务已在运行"
else
  echo "[2/2] 正在后台启动 Web 服务 (http://127.0.0.1:${PORT})..."
  PYTHONPATH="$ROOT_DIR/app" nohup "$UVICORN_BIN" main:app --host 127.0.0.1 --port "$PORT" >/tmp/cosmos_mediavault_web.out.log 2>/tmp/cosmos_mediavault_web.err.log &
  for _ in {1..30}; do
    if curl -fsS "http://127.0.0.1:${PORT}/api/health" >/dev/null 2>&1; then
      break
    fi
    sleep 0.4
  done
fi

echo "正在打开浏览器 http://127.0.0.1:${PORT} ..."
open "http://127.0.0.1:${PORT}"
