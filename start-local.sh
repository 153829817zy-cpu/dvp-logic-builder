#!/usr/bin/env bash
# 一键本地启动：后端 Flask（默认 59288）+ 前端 Vite（默认 59289）。
# 启动前会自动释放已占用端口。Python 使用 local.env 中的 PYTHON_BIN。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [[ -f "${ROOT}/local.env" ]]; then
  set -a
  # shellcheck disable=1091
  source "${ROOT}/local.env"
  set +a
fi

export API_PORT="${API_PORT:-59288}"
export FRONTEND_PORT="${FRONTEND_PORT:-59289}"
export PATH="${HOME}/.local/bin:${PATH}"

# 确保代理环境变量同时设置大小写两种形式（requests 库对大小写敏感）
if [[ -n "${HTTP_PROXY:-}" ]]; then
  export http_proxy="${HTTP_PROXY}"
fi
if [[ -n "${HTTPS_PROXY:-}" ]]; then
  export https_proxy="${HTTPS_PROXY}"
fi
if [[ -n "${NO_PROXY:-}" ]]; then
  export no_proxy="${NO_PROXY}"
fi

PYTHON_BIN="${PYTHON_BIN:-/Users/mark/bb/venv/p12/bin/python}"
PIP_BIN="${PIP_BIN:-$(dirname "${PYTHON_BIN}")/pip}"

die() { echo "错误: $*" >&2; exit 1; }

# 释放指定 TCP 端口（macOS / Linux）
kill_port() {
  local port="$1"
  local label="${2:-端口 ${port}}"
  local pids=""

  if command -v lsof >/dev/null 2>&1; then
    pids="$(lsof -ti "tcp:${port}" -sTCP:LISTEN 2>/dev/null || true)"
  fi

  if [[ -z "${pids}" ]]; then
    return 0
  fi

  echo "${label} (${port}) 已被占用，正在终止进程: ${pids}"
  # shellcheck disable=SC2086
  kill ${pids} 2>/dev/null || true
  sleep 0.3
  # shellcheck disable=SC2086
  if kill -0 ${pids} 2>/dev/null; then
    # shellcheck disable=SC2086
    kill -9 ${pids} 2>/dev/null || true
    sleep 0.2
  fi
}

[[ -x "${PYTHON_BIN}" ]] || die "未找到 Python：${PYTHON_BIN}（可在 local.env 中设置 PYTHON_BIN）"
command -v npm >/dev/null 2>&1 || die "未找到 npm"

BACKEND_PID=""
cleanup() {
  if [[ -n "${BACKEND_PID}" ]] && kill -0 "${BACKEND_PID}" 2>/dev/null; then
    echo ""
    echo "正在停止后端 (PID ${BACKEND_PID})…"
    kill "${BACKEND_PID}" 2>/dev/null || true
    wait "${BACKEND_PID}" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

if [[ -f "${ROOT}/backend/.env" ]]; then
  set -a
  # shellcheck disable=1091
  source "${ROOT}/backend/.env" || true
  set +a
fi

echo "== 释放端口 =="
kill_port "${API_PORT}" "后端 API"
kill_port "${FRONTEND_PORT}" "前端 Dev"

echo ""
echo "== 准备后端 =="
cd "${ROOT}/backend"
"${PIP_BIN}" install -q -r requirements.txt
if [[ ! -f .env ]] && [[ -f .env.example ]]; then
  cp .env.example .env
  echo "已从 .env.example 创建 backend/.env，可按需修改 MONGODB_URI。"
fi

export PYTHONPATH="${ROOT}/backend"
export API_PORT
"${PYTHON_BIN}" app.py &
BACKEND_PID=$!

echo "后端已在后台启动（PID ${BACKEND_PID}）"
echo "API: http://127.0.0.1:${API_PORT}"
sleep 1

echo ""
echo "== 准备前端 =="
cd "${ROOT}/frontend"
if [[ ! -d node_modules ]]; then
  npm install
fi

echo "前端开发服务器（Ctrl+C 会同时停止后端）"
echo "本机: http://127.0.0.1:${FRONTEND_PORT}"
echo "局域网: 启动后见 Vite 输出的 Network 地址（需 host 已开启）"
echo ""
API_PORT="${API_PORT}" FRONTEND_PORT="${FRONTEND_PORT}" npm run dev
