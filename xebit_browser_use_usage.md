# Xebit Browser-Use Worker

This repo now has a simple browser-use worker setup for isolated testing.

The goal is to test browser-use in its own container, with:
- a warm browser session
- a visible browser you can watch locally
- an HTTP endpoint to run tasks
- per-task log files for analysis

This is for testing inside the `browser-use` repo only.
It is not connected to `xebit-api`.

## What It Starts

When you start the worker, it:
- starts Chromium inside the container
- starts one warm `BrowserSession`
- exposes a small HTTP API
- exposes a browser view through noVNC

Ports:
- `8000`: worker API
- `6080`: browser view in your local browser

Logs:
- saved in [`logs`](./logs)

Browser/profile data:
- saved in [`data`](./data)

## Files

Main files:
- [`Dockerfile`](./Dockerfile): default worker image
- [`docker-compose.yml`](./docker-compose.yml): default compose setup
- [`browser_use/xebit_worker.py`](./browser_use/xebit_worker.py): worker service
- [`scripts/start_xebit_worker.sh`](./scripts/start_xebit_worker.sh): helper script

Old browser-use image:
- [`Dockerfile_old`](./Dockerfile_old)

## Start It

From the `browser-use` repo:

```bash
./scripts/start_xebit_worker.sh
```

This will:
- run `docker compose up -d`
- wait for the worker to be ready
- open `http://localhost:6080/vnc.html` in your local browser

For normal Python and prompt changes, you do not need to rebuild the image.
The repo is bind-mounted into `/workspace`, and `PYTHONPATH=/workspace` makes the live source take precedence.
So code changes apply after a container restart without hiding the image's entrypoint or virtualenv.

If you want to start it manually:

```bash
docker compose up -d
```

Rebuild only when you change:
- `Dockerfile`
- Python dependencies
- Playwright/browser installation
- system packages inside the image

Then use:

```bash
docker compose up --build -d
```

## Watch The Browser

Open:

```text
http://localhost:6080/vnc.html
```

This shows the Chromium running inside the container.

## Check Health

```bash
curl http://localhost:8000/health
```

Expected response looks like:

```json
{
  "status": "ok",
  "browser_session_ready": true,
  "uptime_seconds": 12.345
}
```

## Run A Task

Example:

```bash
curl -X POST http://localhost:8000/run-task \
  -H "Content-Type: application/json" \
  -d '{"task":"Go to wikipedia.org, search for Artificial Intelligence, open the article, and tell me the exact article title."}'
```

Optional max steps:

```bash
curl -X POST http://localhost:8000/run-task \
  -H "Content-Type: application/json" \
  -d '{"task":"Open youtube and search for thinkschool.","max_steps":4}'
```

## Reset The Session

If the browser state gets messy:

```bash
curl -X POST http://localhost:8000/reset
```

This restarts the warm browser/session inside the worker.

## Stop It

```bash
docker compose down
```

## Logs

Each task creates a timestamped log file in [`logs`](./logs), for example:

```text
logs/agent_run_2026-03-27_12-30-10.log
```

These logs are useful for checking:
- startup cost
- step timing
- DOM/AX-tree issues
- final result timing

## Notes

- This setup is meant to test whether a fuller browser-use container behaves better than the old thin Chrome container.
- `shm_size: "2g"` is enabled in compose because Chromium often needs more shared memory in Docker.
- This setup is closer to your older working environment than `xebit-chrome`, but it is still a test environment, not a final production design.
