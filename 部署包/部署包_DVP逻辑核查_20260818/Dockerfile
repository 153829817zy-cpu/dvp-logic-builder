FROM python:3.12-slim

WORKDIR /app

# Build the Vue application in the image; local node_modules are never copied.
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl ca-certificates \
    && curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt backend/
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY frontend/package.json frontend/package-lock.json frontend/
RUN cd frontend && npm ci
COPY frontend/ frontend/
RUN cd frontend && npm run build && rm -rf node_modules

COPY backend/ backend/

ENV PYTHONPATH=/app/backend
ENV PYTHONUNBUFFERED=1

EXPOSE 59288
CMD ["sh", "-c", "gunicorn backend.app:app -b 0.0.0.0:${PORT:-59288} --timeout 120 --workers 2 --access-logfile - --error-logfile - --chdir /app"]
