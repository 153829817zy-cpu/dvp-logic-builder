#!/usr/bin/env bash
# Railway 生产环境：用 gunicorn 启动后端
# 前端已由 nixpacks.toml 构建，Flask 自动托管
cd "$(dirname "$0")" || exit 1
exec gunicorn backend.app:app -b 0.0.0.0:"${PORT:-59288}" --timeout 120 --workers 2 --access-logfile - --error-logfile -
