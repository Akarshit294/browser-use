FROM python:3.12-slim

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_PYTHON_PREFERENCE=only-system \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    PATH="/app/.venv/bin:$PATH" \
    DISPLAY=:99 \
    XEBIT_WORKER_HOST=0.0.0.0 \
    XEBIT_WORKER_PORT=8000 \
    XEBIT_WORKER_LOG_DIR=/app/logs \
    XEBIT_WORKER_DATA_DIR=/app/data \
    XEBIT_WORKER_CHROMIUM_PATH= \
    XEBIT_WORKER_CDP_URL=http://127.0.0.1:9223 \
    XEBIT_WORKER_WINDOW_WIDTH=1920 \
    XEBIT_WORKER_WINDOW_HEIGHT=1080

WORKDIR /app

RUN apt-get update -qq && apt-get install -y --no-install-recommends \
    ca-certificates \
    fluxbox \
    novnc \
    websockify \
    x11vnc \
    xvfb \
    libnss3 \
    libnspr4 \
    libatk1.0-0 \
    libatk-bridge2.0-0 \
    libcups2 \
    libdrm2 \
    libxkbcommon0 \
    libxcomposite1 \
    libxdamage1 \
    libxfixes3 \
    libxrandr2 \
    libgbm1 \
    libpango-1.0-0 \
    libcairo2 \
    libasound2 \
    libatspi2.0-0 \
    libxshmfence1 \
    fonts-dejavu-core \
    fonts-liberation \
    fonts-noto-color-emoji \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

COPY pyproject.toml uv.lock* README.md /app/
RUN uv venv && uv sync --locked --no-dev --no-install-project

COPY browser_use /app/browser_use
COPY tests /app/tests
COPY docker/xebit-test/entrypoint.sh /app/entrypoint.sh

RUN chmod +x /app/entrypoint.sh \
    && uv sync --locked --no-dev \
    && python -m playwright install chromium \
    && python -c "import browser_use; import browser_use.xebit_worker; print('worker import OK')"

EXPOSE 8000 6080 5900

ENTRYPOINT ["/app/entrypoint.sh"]
