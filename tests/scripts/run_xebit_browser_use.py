import argparse
import asyncio
import logging
import os
from datetime import datetime

from dotenv import load_dotenv
from playwright.async_api import async_playwright

from browser_use import Agent, BrowserSession, ChatOpenAI

load_dotenv()

"""
  Example run:

  cd /Users/Admin/Desktop/Ulai/browser-use
  python3 tests/scripts/run_xebit_browser_use.py --save-logs --keep-open

  Custom task:

  python3 tests/scripts/run_xebit_browser_use.py \
    --save-logs \
    --task "Go to youtube, search for thinkschool, open their channel, and tell me the exact channel title."
"""


DEFAULT_TASK = "Go to wikipedia.org, search for Artificial Intelligence, open the article, and tell me the exact article title."
DEFAULT_MODEL = os.environ.get("XEBIT_BROWSER_USE_MODEL", "gpt-5")
DEFAULT_CDP_URL = os.environ.get("XEBIT_TEST_CDP_URL", "http://localhost:9223")
DEFAULT_CHROMIUM_PATH = os.environ.get("XEBIT_TEST_CHROMIUM_PATH", "")
SCRIPT_LOGGER_NAME = "xebit.browser_use_test"


def _setup_logging(save_logs: bool, log_level: str, log_dir: str) -> str | None:
	"""Optionally save browser-use and script logs to a timestamped local file."""
	if not save_logs:
		return None

	os.makedirs(log_dir, exist_ok=True)
	current_time = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
	log_filename = os.path.join(log_dir, f"agent_run_{current_time}.log")
	level = getattr(logging, log_level.upper(), logging.DEBUG)

	root_logger = logging.getLogger()
	root_logger.setLevel(level)

	file_handler = logging.FileHandler(log_filename, encoding="utf-8")
	file_handler.setLevel(level)
	formatter = logging.Formatter(
		"%(asctime)s %(levelname)-8s [%(name)s] %(message)s",
		datefmt="%H:%M:%S",
	)
	file_handler.setFormatter(formatter)
	root_logger.addHandler(file_handler)

	logging.captureWarnings(True)

	# browser-use configures its own logger tree with propagate=False, so root handlers
	# do not receive Agent/BrowserSession records unless we attach the file handler here too.
	for logger_name in ("browser_use", "bubus"):
		target_logger = logging.getLogger(logger_name)
		target_logger.setLevel(level)
		target_logger.addHandler(file_handler)

	return log_filename


def _log_line(message: str) -> None:
	logger = logging.getLogger(SCRIPT_LOGGER_NAME)
	logger.info(message)
	print(message)


async def main() -> None:
	parser = argparse.ArgumentParser(description="Run a simple browser-use task with Xebit-style settings.")
	parser.add_argument("--task", default=DEFAULT_TASK, help="Task to give browser-use.")
	parser.add_argument("--model", default=DEFAULT_MODEL, help="LLM model name.")
	parser.add_argument("--cdp-url", default=DEFAULT_CDP_URL, help="CDP URL for the launched browser.")
	parser.add_argument(
		"--chromium-path",
		default=DEFAULT_CHROMIUM_PATH,
		help="Optional system Chromium executable path. Useful in containers.",
	)
	parser.add_argument("--max-steps", type=int, default=4, help="Maximum browser-use steps.")
	parser.add_argument("--headless", action="store_true", help="Launch Playwright browser headless.")
	parser.add_argument("--save-logs", action="store_true", help="Save logs to a timestamped file.")
	parser.add_argument("--log-level", default="DEBUG", help="Logging level for saved logs.")
	parser.add_argument("--log-dir", default="logs", help="Directory for saved log files.")
	parser.add_argument(
		"--keep-open",
		action="store_true",
		help="Keep the browser open after the task finishes for manual inspection.",
	)
	args = parser.parse_args()

	log_filename = _setup_logging(args.save_logs, args.log_level, args.log_dir)
	if log_filename:
		_log_line(f"Recording session logs to: {log_filename}")

	llm = ChatOpenAI(model=args.model)

	async with async_playwright() as p:
		_log_line(f"Launching Playwright Chromium on CDP {args.cdp_url}...")
		launch_kwargs = {
			"headless": args.headless,
			"args": [
				"--remote-debugging-port=9223",
				"--no-sandbox",
				"--disable-setuid-sandbox",
				"--disable-gpu",
				"--disable-blink-features=AutomationControlled",
			],
		}
		if args.chromium_path:
			launch_kwargs["executable_path"] = args.chromium_path
			_log_line(f"Using system Chromium binary at {args.chromium_path}")

		playwright_browser = await p.chromium.launch(
			**launch_kwargs,
		)

		browser_session = BrowserSession(cdp_url=args.cdp_url)
		browser_session.browser_profile.keep_alive = True
		await browser_session.start()
		_log_line("BrowserSession connected")

		agent = Agent(
			task=args.task,
			llm=llm,
			browser_session=browser_session,
			flash_mode=True,
			use_judge=False,
			use_vision=False,
			use_thinking=False,
			enable_planning=False,
			enable_signal_handler=False,
			max_actions_per_step=3,
			loop_detection_window=5,
		)

		_log_line(f"Starting Agent with model={args.model}")
		_log_line(f"Task: {args.task}")
		history = await agent.run(max_steps=args.max_steps)
		final_result = history.final_result() if hasattr(history, "final_result") else None
		_log_line(f"Final result: {final_result or 'Done'}")

		if args.keep_open:
			_log_line("Browser is still running. Press Ctrl+C to close.")
			try:
				while True:
					await asyncio.sleep(1)
			except KeyboardInterrupt:
				pass

		_log_line("Closing browser session...")
		await browser_session.close()
		await playwright_browser.close()
		_log_line("Browser session closed")


if __name__ == "__main__":
	try:
		asyncio.run(main())
	except Exception:
		logging.getLogger(SCRIPT_LOGGER_NAME).exception("Standalone browser-use run failed")
		raise
