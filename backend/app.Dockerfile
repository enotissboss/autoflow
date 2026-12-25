# Образ backend: один для API и executor, команда запуска задаётся в docker-compose.
FROM python:3.12-slim-bookworm

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# ffmpeg (и ffprobe): кадры из видео и кружков для «ИИ: данные с видео» (TZ-aurora, этап 12).
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# 1. Зависимости — отдельным слоем: пересобирается, только когда меняются pyproject.toml / uv.lock.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-install-project --no-group dev

# 2. Код приложения (.venv, .env и кэши исключены через .dockerignore).
COPY . .

EXPOSE 5003

# По умолчанию — API. Executor: python -m allautimize.executor (см. docker-compose.yaml).
CMD ["uvicorn", "allautimize.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "5003", "--log-config", "logging.yaml"]
