"""Per-session runtime helpers for the Xebit browser worker."""

from __future__ import annotations

import asyncio
import logging
from contextlib import suppress
from datetime import datetime

import httpx
from browser_use import Agent, BrowserSession, ChatOpenAI

from xebit.config import CDP_URL, JUDGE_MODEL, LOG_DIR, MAX_STEPS, MODEL, SAVE_LOGS, WINDOW_HEIGHT, WINDOW_WIDTH
from xebit.models import RunTaskResponse, SessionResponse, SessionState, TaskLogContext


logger = logging.getLogger("browser_use.xebit_worker")


class SessionRuntime:
	"""Encapsulate per-session browser-use and logging operations."""

	@staticmethod
	def build_session_placeholder_url(session_id: str) -> str:
		"""Create a deterministic data URL used to discover the new page target id."""
		return f"data:text/html,<html><head><title>{session_id}</title></head><body>{session_id}</body></html>"

	@staticmethod
	async def resolve_target_id_for_page(expected_url: str) -> str:
		"""Resolve the CDP target id for a page currently showing the given URL."""
		for _ in range(30):
			with suppress(Exception):
				async with httpx.AsyncClient(timeout=2.0) as client:
					response = await client.get(f"{CDP_URL}/json/list")
					response.raise_for_status()
					for target in response.json():
						if target.get("type") == "page" and target.get("url") == expected_url:
							target_id = target.get("id")
							if target_id:
								return str(target_id)
			await asyncio.sleep(0.1)

		raise RuntimeError("Failed to resolve CDP target id for session page")

	@staticmethod
	async def create_browser_use_session(session_id: str, target_id: str) -> BrowserSession:
		"""Create and start a browser-use BrowserSession pinned to one page target."""
		browser_session = BrowserSession(id=f"xebit-{session_id}", cdp_url=CDP_URL)
		browser_session.browser_profile.keep_alive = True
		browser_session.browser_profile.viewport = {"width": WINDOW_WIDTH, "height": WINDOW_HEIGHT}
		browser_session.browser_profile.device_scale_factor = 1
		await browser_session.start()
		await browser_session.get_or_create_cdp_session(target_id=target_id, focus=True)
		return browser_session

	@staticmethod
	async def build_session_response(state: SessionState, status: str) -> SessionResponse:
		"""Build a serialized response for one live session."""
		current_url = None
		current_title = None
		with suppress(Exception):
			current_url = await state.browser_session.get_current_page_url()
		with suppress(Exception):
			current_title = await state.browser_session.get_current_page_title()
		return SessionResponse(
			status=status,
			session_id=state.session_id,
			meeting_id=state.meeting_id,
			current_url=current_url,
			current_title=current_title,
		)

	@staticmethod
	def attach_task_log_handler() -> TaskLogContext | None:
		"""Attach a per-task file handler when local file logging is enabled."""
		if not SAVE_LOGS:
			return None

		timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
		log_file = LOG_DIR / f"agent_run_{timestamp}.log"
		handler = logging.FileHandler(log_file, encoding="utf-8")
		handler.setLevel(logging.DEBUG)
		handler.setFormatter(
			logging.Formatter("%(asctime)s %(levelname)-8s [%(name)s] %(message)s", datefmt="%H:%M:%S")
		)

		root_logger = logging.getLogger()
		root_logger.addHandler(handler)
		for logger_name in ("browser_use", "bubus", "cost", "browser_use.xebit_worker"):
			target_logger = logging.getLogger(logger_name)
			target_logger.setLevel(logging.DEBUG)
			target_logger.addHandler(handler)

		return TaskLogContext(log_file=log_file, handler=handler)

	@staticmethod
	def detach_task_log_handler(log_ctx: TaskLogContext | None) -> None:
		"""Detach the per-task file handler when file logging is enabled."""
		if log_ctx is None:
			return

		for logger_name in ("browser_use", "bubus", "cost", "browser_use.xebit_worker", ""):
			target_logger = logging.getLogger(logger_name)
			with suppress(Exception):
				target_logger.removeHandler(log_ctx.handler)
		with suppress(Exception):
			log_ctx.handler.close()

	@staticmethod
	def detach_running_task(state: SessionState) -> asyncio.Task | None:
		"""Detach the current running task so it can be cancelled outside the session lock."""
		if state.current_task is None or state.current_task.done():
			state.current_task = None
			return None
		task = state.current_task
		state.current_task = None
		return task

	@staticmethod
	async def run_task(state: SessionState, task: str) -> RunTaskResponse:
		"""Run one browser-use task inside the given session."""
		log_ctx = SessionRuntime.attach_task_log_handler()
		started = asyncio.get_running_loop().time()
		history = None

		try:
			logger.info("Starting task for session %s", state.session_id)
			agent = Agent(
				task=task,
				llm=ChatOpenAI(model=MODEL),
				judge_llm=ChatOpenAI(model=JUDGE_MODEL),
				browser_session=state.browser_session,
				flash_mode=True,
				use_judge=False,
				use_vision=False,
				use_thinking=False,
				enable_planning=False,
				enable_signal_handler=False,
				max_actions_per_step=3,
				loop_detection_window=5,
			)
			history = await agent.run(max_steps=MAX_STEPS)
			duration = asyncio.get_running_loop().time() - started
			final_result = history.final_result() if hasattr(history, "final_result") else None
			logger.info("Task finished for session %s", state.session_id)
			return RunTaskResponse(
				status="done",
				session_id=state.session_id,
				task=task,
				final_result=final_result,
				is_done=history.is_done() if hasattr(history, "is_done") else False,
				is_successful=history.is_successful() if hasattr(history, "is_successful") else None,
				duration_seconds=round(duration, 3),
				log_file=str(log_ctx.log_file) if log_ctx else None,
				errors=history.errors() if hasattr(history, "errors") else [],
			)
		except asyncio.CancelledError:
			raise
		except Exception:
			logger.exception("Task failed: session_id=%s", state.session_id)
			return RunTaskResponse(
				status="error",
				session_id=state.session_id,
				task=task,
				duration_seconds=round(asyncio.get_running_loop().time() - started, 3),
				log_file=str(log_ctx.log_file) if log_ctx else None,
				errors=(history.errors() if history and hasattr(history, "errors") else []) + ["Task execution raised an exception."],
			)
		finally:
			SessionRuntime.detach_task_log_handler(log_ctx)

	@staticmethod
	async def close_session(state: SessionState) -> None:
		"""Close all browser resources associated with one session."""
		with suppress(Exception):
			await state.browser_session.close()
		with suppress(Exception):
			await state.context.close()

