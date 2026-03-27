"""Shared Chromium runtime for the Xebit browser worker."""

from __future__ import annotations

import logging
import time
from contextlib import suppress

from playwright.async_api import Browser as PlaywrightBrowser
from playwright.async_api import Playwright, async_playwright

from xebit.config import CDP_URL, CHROMIUM_PATH, WINDOW_HEIGHT, WINDOW_WIDTH


logger = logging.getLogger("browser_use.xebit_worker")


class BrowserRuntime:
	"""Own one shared Chromium process used by all Xebit browser sessions."""

	def __init__(self) -> None:
		self.playwright: Playwright | None = None
		self.browser: PlaywrightBrowser | None = None
		self.started_at: float | None = None

	async def start(self) -> None:
		"""Launch the shared Chromium process if it is not already running."""
		if self.browser is not None:
			return

		logger.info("Starting Playwright + Chromium...")
		self.playwright = await async_playwright().start()
		self.browser = await self.playwright.chromium.launch(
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
		self.started_at = time.time()
		logger.info("Shared Chromium ready on %s", CDP_URL)

	async def stop(self) -> None:
		"""Stop the shared Chromium process and release Playwright resources."""
		if self.browser is not None:
			with suppress(Exception):
				await self.browser.close()
			self.browser = None
		if self.playwright is not None:
			with suppress(Exception):
				await self.playwright.stop()
			self.playwright = None
		self.started_at = None

