#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
NOVNC_URL="http://localhost:6080/vnc.html"
HEALTH_URL="http://localhost:8000/health"

cd "${ROOT_DIR}"

echo "Starting browser-use worker..."
docker compose up -d

echo "Waiting for noVNC at ${NOVNC_URL} ..."
for _ in $(seq 1 120); do
  if curl -fsS "${NOVNC_URL}" >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

echo "Waiting for worker API at ${HEALTH_URL} ..."
for _ in $(seq 1 120); do
  if curl -fsS "${HEALTH_URL}" >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

echo "Opening browser view..."
open "${NOVNC_URL}"

echo
echo "noVNC: ${NOVNC_URL}"
echo "Worker API: http://localhost:8000"
echo "Logs: ${ROOT_DIR}/logs"
echo
echo "Example task:"
echo "curl -X POST http://localhost:8000/run-task -H 'Content-Type: application/json' -d '{\"task\":\"Go to wikipedia.org, search for Artificial Intelligence, open the article, and tell me the exact article title.\"}'"
