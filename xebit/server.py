"""HTTP server for the Xebit browser worker."""

from __future__ import annotations

import logging
import time

from aiohttp import web

from xebit.browser_runtime import BrowserRuntime
from xebit.config import HOST, LOG_DIR, PORT, SAVE_LOGS
from xebit.models import CreateSessionRequest, RunTaskRequest
from xebit.session_registry import SessionRegistry


logger = logging.getLogger("browser_use.xebit_worker")


browser_runtime = BrowserRuntime()
session_registry = SessionRegistry(browser_runtime)


async def health(_: web.Request) -> web.Response:
	"""Report worker health and the number of live browser sessions."""
	uptime_seconds = 0.0
	if browser_runtime.started_at:
		uptime_seconds = round(time.time() - browser_runtime.started_at, 3)
	session_ids = await session_registry.list_session_ids()
	return web.json_response(
		{
			"status": "ok",
			"browser_ready": browser_runtime.browser is not None,
			"session_count": len(session_ids),
			"uptime_seconds": uptime_seconds,
		}
	)


async def create_session(request: web.Request) -> web.Response:
	"""Create a new meeting-scoped browser session."""
	payload = await request.json()
	body = CreateSessionRequest.model_validate(payload)
	result = await session_registry.create_session(body.session_id, body.meeting_id)
	return web.json_response(result.model_dump())


async def delete_session(request: web.Request) -> web.Response:
	"""Delete one meeting-scoped browser session."""
	session_id = request.match_info["session_id"]
	result = await session_registry.delete_session(session_id)
	return web.json_response(result.model_dump())


async def get_session_state(request: web.Request) -> web.Response:
	"""Return lightweight metadata for one live browser session."""
	session_id = request.match_info["session_id"]
	result = await session_registry.get_session_state(session_id)
	return web.json_response(result.model_dump())


async def run_task(request: web.Request) -> web.Response:
	"""Run a browser-use task for one meeting-scoped browser session."""
	session_id = request.match_info["session_id"]
	payload = await request.json()
	body = RunTaskRequest.model_validate(payload)
	result = await session_registry.run_task(session_id, body.task)
	return web.json_response(result.model_dump())


async def reset(_: web.Request) -> web.Response:
	"""Reset the entire worker process and remove every browser session."""
	session_ids = await session_registry.list_session_ids()
	for session_id in session_ids:
		await session_registry.delete_session(session_id)
	await browser_runtime.stop()
	await browser_runtime.start()
	return web.json_response({"status": "reset"})


async def on_startup(_: web.Application) -> None:
	"""Start the browser runtime when the app boots."""
	if SAVE_LOGS:
		LOG_DIR.mkdir(parents=True, exist_ok=True)
	await browser_runtime.start()


async def on_cleanup(_: web.Application) -> None:
	"""Stop browser sessions and browser runtime when the app shuts down."""
	session_ids = await session_registry.list_session_ids()
	for session_id in session_ids:
		await session_registry.delete_session(session_id)
	await browser_runtime.stop()


def create_app() -> web.Application:
	"""Create the aiohttp application that exposes the Xebit worker API."""
	app = web.Application(client_max_size=1024**2)
	app.router.add_get("/health", health)
	app.router.add_post("/sessions", create_session)
	app.router.add_get("/sessions/{session_id}", get_session_state)
	app.router.add_delete("/sessions/{session_id}", delete_session)
	app.router.add_post("/sessions/{session_id}/task", run_task)
	app.router.add_post("/reset", reset)
	app.on_startup.append(on_startup)
	app.on_cleanup.append(on_cleanup)
	return app


def main() -> None:
	"""Run the Xebit worker HTTP server."""
	logging.basicConfig(
		level=logging.INFO,
		format="%(asctime)s %(levelname)-8s [%(name)s] %(message)s",
	)
	web.run_app(create_app(), host=HOST, port=PORT)


if __name__ == "__main__":
	main()

