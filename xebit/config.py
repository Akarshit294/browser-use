"""Configuration for the Xebit browser worker."""

from __future__ import annotations

import os
from pathlib import Path


HOST = os.environ.get("XEBIT_WORKER_HOST", "0.0.0.0")
PORT = int(os.environ.get("XEBIT_WORKER_PORT", "8000"))

SAVE_LOGS = os.environ.get("XEBIT_SAVE_LOGS", "false").strip().lower() == "true"
LOG_DIR = Path(os.environ.get("XEBIT_LOG_FILE_PATH", "/app/logs"))

MODEL = os.environ.get("XEBIT_BROWSER_USE_MODEL", "gpt-4.1-mini")
JUDGE_MODEL = os.environ.get("XEBIT_BROWSER_USE_JUDGE_MODEL", "gpt-4.1-mini")

CDP_URL = os.environ.get("XEBIT_WORKER_CDP_URL", "http://127.0.0.1:9223")
CHROMIUM_PATH = os.environ.get("XEBIT_WORKER_CHROMIUM_PATH", "")

MAX_STEPS = int(os.environ.get("XEBIT_WORKER_MAX_STEPS", "4"))
WINDOW_WIDTH = int(os.environ.get("XEBIT_WORKER_WINDOW_WIDTH", "1920"))
WINDOW_HEIGHT = int(os.environ.get("XEBIT_WORKER_WINDOW_HEIGHT", "1080"))

