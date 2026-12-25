# Образ процесса browser: Chromium для блока «Действия на сайте».
# База — тот же python:3.12-slim, что у backend. Chromium (только headless shell) ставит сам playwright:
# браузер качается с CDN Playwright/Google, системные библиотеки — из apt Debian. Официальный образ
# mcr.microsoft.com/playwright/python не берём: он в 2–3 раза больше (в нём ещё Firefox и WebKit),
# а реестр Microsoft отдаёт его очень медленно.
FROM python:3.12-slim-bookworm

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# 1. Зависимости backend + группа browser (playwright) — отдельным слоем.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-install-project --no-group dev --group browser

# 2. Chromium той же версии, что playwright в uv.lock, и библиотеки для него; шрифты с кириллицей и emoji.
RUN playwright install --with-deps --only-shell chromium \
    && apt-get install -y --no-install-recommends fonts-noto-color-emoji fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 1001 browser

# 3. Код приложения.
COPY . .

# Chromium без root.
USER browser

CMD ["python", "-m", "allautimize.browser"]
