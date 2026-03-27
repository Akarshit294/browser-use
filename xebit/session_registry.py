"""In-memory session registry for the Xebit browser worker."""

from __future__ import annotations

import asyncio
import logging
import time
from contextlib import suppress

from aiohttp import web

from xebit.browser_runtime import BrowserRuntime
from xebit.models import RunTaskResponse, SessionState, SessionResponse
from xebit.session_runtime import SessionRuntime


logger = logging.getLogger("browser_use.xebit_worker")


class SessionRegistry:
	"""Manage all live meeting-scoped browser sessions in memory."""

	def __init__(self, browser_runtime: BrowserRuntime) -> None:
		self.browser_runtime = browser_runtime
		self.registry_lock = asyncio.Lock()
		self.sessions: dict[str, SessionState] = {}

	async def create_session(self, session_id: str, meeting_id: str | None) -> SessionResponse:
		"""Create a new isolated browser session or return the existing one."""
		async with self.registry_lock:
			existing = self.sessions.get(session_id)
		if existing is not None:
			return await SessionRuntime.build_session_response(existing, status="exists")

		if not self.browser_runtime.browser:
			raise RuntimeError("Chromium process is not initialized")

		context = await self.browser_runtime.browser.new_context()
		page = await context.new_page()
		placeholder_url = SessionRuntime.build_session_placeholder_url(session_id)
		await page.goto(placeholder_url, wait_until="domcontentloaded")
		target_id = await SessionRuntime.resolve_target_id_for_page(placeholder_url)
		browser_session = await SessionRuntime.create_browser_use_session(session_id, target_id)

		state = SessionState(
			session_id=session_id,
			meeting_id=meeting_id,
			context=context,
			page=page,
			browser_session=browser_session,
			target_id=target_id,
			created_at=time.time(),
		)

		async with self.registry_lock:
			raced = self.sessions.get(session_id)
			if raced is not None:
				with suppress(Exception):
					await browser_session.close()
				with suppress(Exception):
					await context.close()
				return await SessionRuntime.build_session_response(raced, status="exists")
			self.sessions[session_id] = state

		logger.info("Created browser session: session_id=%s target_id=%s", session_id, target_id)
		return await SessionRuntime.build_session_response(state, status="created")

	async def get_session_state(self, session_id: str) -> SessionResponse:
		"""Return lightweight metadata for one live browser session."""
		async with self.registry_lock:
			state = self.sessions.get(session_id)
		if state is None:
			return SessionResponse(status="not_found", session_id=session_id)
		return await SessionRuntime.build_session_response(state, status="ok")

	async def delete_session(self, session_id: str) -> SessionResponse:
		"""Delete one live browser session and clean up its resources."""
		async with self.registry_lock:
			state = self.sessions.get(session_id)
		if state is None:
			return SessionResponse(status="not_found", session_id=session_id)

		response = await SessionRuntime.build_session_response(state, status="deleted")

		task_to_cancel = None
		async with state.lock:
			task_to_cancel = SessionRuntime.detach_running_task(state)

		if task_to_cancel is not None:
			task_to_cancel.cancel()
			with suppress(asyncio.CancelledError, web.HTTPException, Exception):
				await task_to_cancel

		async with state.lock:
			await SessionRuntime.close_session(state)

		async with self.registry_lock:
			current = self.sessions.get(session_id)
			if current is state:
				self.sessions.pop(session_id, None)

		logger.info("Deleted browser session: session_id=%s", session_id)
		return response

	async def run_task(self, session_id: str, task: str) -> RunTaskResponse:
		"""Run one browser-use task inside a single session.

		If a task is already running for that same session, cancel it and replace it.
		"""
		async with self.registry_lock:
			state = self.sessions.get(session_id)
		if state is None:
			raise web.HTTPNotFound(text=f"Unknown session_id: {session_id}")

		task_to_cancel = None
		async with state.lock:
			task_to_cancel = SessionRuntime.detach_running_task(state)

		if task_to_cancel is not None:
			task_to_cancel.cancel()
			with suppress(asyncio.CancelledError, web.HTTPException, Exception):
				await task_to_cancel

		async with state.lock:
			async def _runner() -> RunTaskResponse:
				try:
					return await SessionRuntime.run_task(state, task)
				finally:
					async with state.lock:
						if state.current_task is task_handle:
							state.current_task = None

			task_handle = asyncio.create_task(_runner(), name=f"xebit-task:{session_id}")
			state.current_task = task_handle

		return await task_handle

	async def list_session_ids(self) -> list[str]:
		"""Return the current set of live session ids."""
		async with self.registry_lock:
			return list(self.sessions.keys())

