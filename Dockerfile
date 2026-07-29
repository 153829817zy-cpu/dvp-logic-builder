FROM python:3.12-slim

WORKDIR /app

# 安装 Node.js（用于构建前端）
RUN apt-get update && apt-get install -y curl && \
    curl -fsSL https://deb.nodesource.com/setup_20.x | bash - && \
    apt-get install -y nodejs && \
    rm -rf /var/lib/apt/lists/*

# 安装后端依赖
COPY backend/requirements.txt backend/
RUN pip install --no-cache-dir -r backend/requirements.txt

# 安装前端依赖并构建
COPY frontend/package*.json frontend/
RUN cd frontend && npm install
COPY frontend/ frontend/
RUN cd frontend && npm run build

# 复制后端代码
COPY backend/ backend/
COPY nixpacks.toml .

# 设置 PYTHONPATH 以便 app.py 能 import config 等模块
ENV PYTHONPATH=/app/backend

# 启动
EXPOSE 59288
CMD gunicorn backend.app:app -b 0.0.0.0:${PORT:-59288} --timeout 120 --workers 2 --access-logfile - --error-logfile - --chdir /app
