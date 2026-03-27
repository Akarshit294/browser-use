#!/usr/bin/env bash
set -euo pipefail

export DISPLAY="${DISPLAY:-:99}"

mkdir -p /tmp/.X11-unix /app/logs /app/data

Xvfb "${DISPLAY}" -screen 0 "${XEBIT_WORKER_WINDOW_WIDTH:-1920}x${XEBIT_WORKER_WINDOW_HEIGHT:-1080}x24" &
fluxbox >/tmp/fluxbox.log 2>&1 &
x11vnc -display "${DISPLAY}" -forever -shared -rfbport 5900 -nopw >/tmp/x11vnc.log 2>&1 &
/usr/share/novnc/utils/novnc_proxy --vnc localhost:5900 --listen 6080 >/tmp/novnc.log 2>&1 &

cd /workspace
exec python -m browser_use.xebit_worker
