FROM node:24-slim AS ui
WORKDIR /ui
COPY frontend/package*.json ./
RUN npm ci --no-fund --no-audit
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev
COPY backend/ ./
COPY --from=ui /ui/out /app/frontend/out
RUN useradd -m qt && mkdir /app/data && chown qt /app/data
USER qt
ENV PYTHONPATH=/app/backend QT_HOST=0.0.0.0 QT_DATA_DIR=/app/data
EXPOSE 8000
HEALTHCHECK CMD ["/app/backend/.venv/bin/python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/auth/me')"]
CMD ["/app/backend/.venv/bin/python", "-m", "qt.serve"]
