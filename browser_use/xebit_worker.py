import asyncio
import logging
import os
import time
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from aiohttp import web
from playwright.async_api import Browser as PlaywrightBrowser
from playwright.async_api import Playwright, async_playwright
from pydantic import BaseModel, Field

from browser_use import Agent, BrowserSession, ChatOpenAI


logger = logging.getLogger("browser_use.xebit_worker")

HOST = os.environ.get("XEBIT_WORKER_HOST", "0.0.0.0")
PORT = int(os.environ.get("XEBIT_WORKER_PORT", "8000"))
LOG_DIR = Path(os.environ.get("XEBIT_WORKER_LOG_DIR", "/app/logs"))
DATA_DIR = Path(os.environ.get("XEBIT_WORKER_DATA_DIR", "/app/data"))
MODEL = os.environ.get("XEBIT_BROWSER_USE_MODEL", "gpt-4.1-mini")
JUDGE_MODEL = os.environ.get("XEBIT_BROWSER_USE_JUDGE_MODEL", "gpt-4.1-mini")
CDP_URL = os.environ.get("XEBIT_WORKER_CDP_URL", "http://127.0.0.1:9223")
CHROMIUM_PATH = os.environ.get("XEBIT_WORKER_CHROMIUM_PATH", "/usr/bin/chromium")
MAX_STEPS = int(os.environ.get("XEBIT_WORKER_MAX_STEPS", "4"))
WINDOW_WIDTH = int(os.environ.get("XEBIT_WORKER_WINDOW_WIDTH", "1920"))
WINDOW_HEIGHT = int(os.environ.get("XEBIT_WORKER_WINDOW_HEIGHT", "1080"))


class RunTaskRequest(BaseModel):
	task: str
	max_steps: int | None = None


class RunTaskResponse(BaseModel):
	status: str
	task: str
	final_result: str | None = None
	is_done: bool = False
	is_successful: bool | None = None
	duration_seconds: float
	log_file: str
	errors: list[str | None] = Field(default_factory=list)


@dataclass
class TaskLogContext:
	log_file: Path
	handler: logging.Handler


class WorkerService:
	def __init__(self) -> None:
		self.lock = asyncio.Lock()
		self.playwright: Playwright | None = None
		self.playwright_browser: PlaywrightBrowser | None = None
		self.browser_session: BrowserSession | None = None
		self.started_at: float | None = None

	async def start(self) -> None:
		LOG_DIR.mkdir(parents=True, exist_ok=True)
		DATA_DIR.mkdir(parents=True, exist_ok=True)
		await self._start_browser_stack()

	async def stop(self) -> None:
		await self._stop_browser_stack()

	async def reset(self) -> None:
		async with self.lock:
			await self._stop_browser_stack()
			await self._start_browser_stack()

	async def run_task(self, task: str, max_steps: int | None) -> RunTaskResponse:
		async with self.lock:
			if not self.browser_session:
				raise RuntimeError("Browser session is not initialized")

			log_ctx = self._attach_task_log_handler()
			started = time.perf_counter()
			history = None
			try:
				self._log_task_line(f"Starting task: {task}", log_ctx)
				agent = Agent(
					task=task,
					llm=ChatOpenAI(model=MODEL),
					judge_llm=ChatOpenAI(model=JUDGE_MODEL),
					browser_session=self.browser_session,
					flash_mode=True,
					use_judge=False,
					use_vision=False,
					use_thinking=False,
					enable_planning=False,
					enable_signal_handler=False,
					max_actions_per_step=3,
					loop_detection_window=5,
				)
				history = await agent.run(max_steps=max_steps or MAX_STEPS)
				duration = time.perf_counter() - started
				final_result = history.final_result() if hasattr(history, "final_result") else None
				self._log_task_line(f"Final result: {final_result or 'Done'}", log_ctx)
				return RunTaskResponse(
					status="done",
					task=task,
					final_result=final_result,
					is_done=history.is_done() if hasattr(history, "is_done") else False,
					is_successful=history.is_successful() if hasattr(history, "is_successful") else None,
					duration_seconds=round(duration, 3),
					log_file=str(log_ctx.log_file),
					errors=history.errors() if hasattr(history, "errors") else [],
				)
			except Exception:
				duration = time.perf_counter() - started
				logger.exception("Task failed")
				return RunTaskResponse(
					status="error",
					task=task,
					duration_seconds=round(duration, 3),
					log_file=str(log_ctx.log_file),
					errors=(history.errors() if history and hasattr(history, "errors") else []) + ["Task execution raised an exception."],
				)
			finally:
				self._detach_task_log_handler(log_ctx)

	async def _start_browser_stack(self) -> None:
		logger.info("Starting Playwright + Chromium...")
		self.playwright = await async_playwright().start()
		self.playwright_browser = await self.playwright.chromium.launch(
			headless=False,
			executable_path=CHROMIUM_PATH if CHROMIUM_PATH else None,
			args=[
				"--remote-debugging-port=9223",
				"--no-sandbox",
				"--disable-setuid-sandbox",
				"--disable-gpu",
				"--disable-webgl",
				"--disable-webgl2",
				"--disable-background-networking",
				"--disable-extensions",
				"--disable-web-security",
				"--allow-insecure-localhost",
				"--no-user-gesture-required",
				"--disable-features=IsolateOrigins,site-per-process",
				"--disable-background-timer-throttling",
				"--disable-backgrounding-occluded-windows",
				"--disable-renderer-backgrounding",
				f"--window-size={WINDOW_WIDTH},{WINDOW_HEIGHT}",
				"--disable-blink-features=AutomationControlled",
			],
		)
		self.browser_session = BrowserSession(cdp_url=CDP_URL)
		self.browser_session.browser_profile.keep_alive = True
		self.browser_session.browser_profile.viewport = {"width": WINDOW_WIDTH, "height": WINDOW_HEIGHT}
		self.browser_session.browser_profile.device_scale_factor = 1
		await self.browser_session.start()
		self.started_at = time.time()
		logger.info("Browser session connected to %s", CDP_URL)

	async def _stop_browser_stack(self) -> None:
		if self.browser_session is not None:
			with suppress(Exception):
				await self.browser_session.close()
			self.browser_session = None
		if self.playwright_browser is not None:
			with suppress(Exception):
				await self.playwright_browser.close()
			self.playwright_browser = None
		if self.playwright is not None:
			with suppress(Exception):
				await self.playwright.stop()
			self.playwright = None
		self.started_at = None

	def _attach_task_log_handler(self) -> TaskLogContext:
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

	def _detach_task_log_handler(self, log_ctx: TaskLogContext) -> None:
		for logger_name in ("browser_use", "bubus", "cost", "browser_use.xebit_worker", ""):
			target_logger = logging.getLogger(logger_name)
			with suppress(Exception):
				target_logger.removeHandler(log_ctx.handler)
		with suppress(Exception):
			log_ctx.handler.close()

	def _log_task_line(self, message: str, log_ctx: TaskLogContext) -> None:
		logger.info("%s [log=%s]", message, log_ctx.log_file.name)


service = WorkerService()


async def health(_: web.Request) -> web.Response:
	uptime_seconds = 0.0
	if service.started_at:
		uptime_seconds = round(time.time() - service.started_at, 3)
	return web.json_response(
		{
			"status": "ok",
			"browser_session_ready": service.browser_session is not None,
			"uptime_seconds": uptime_seconds,
		}
	)


async def run_task(request: web.Request) -> web.Response:
	payload = await request.json()
	body = RunTaskRequest.model_validate(payload)
	result = await service.run_task(body.task, body.max_steps)
	return web.json_response(result.model_dump())


async def reset(_: web.Request) -> web.Response:
	await service.reset()
	return web.json_response({"status": "reset"})


async def on_startup(_: web.Application) -> None:
	await service.start()


async def on_cleanup(_: web.Application) -> None:
	await service.stop()


def create_app() -> web.Application:
	app = web.Application(client_max_size=1024**2)
	app.router.add_get("/health", health)
	app.router.add_post("/run-task", run_task)
	app.router.add_post("/reset", reset)
	app.on_startup.append(on_startup)
	app.on_cleanup.append(on_cleanup)
	return app


def main() -> None:
	logging.basicConfig(
		level=logging.INFO,
		format="%(asctime)s %(levelname)-8s [%(name)s] %(message)s",
	)
	web.run_app(create_app(), host=HOST, port=PORT)


if __name__ == "__main__":
	main()
