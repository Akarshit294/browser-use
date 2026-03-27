"""Shared models for the Xebit browser worker."""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path

from playwright.async_api import BrowserContext as PlaywrightBrowserContext
from playwright.async_api import Page as PlaywrightPage
from pydantic import BaseModel, Field

from browser_use import BrowserSession


class CreateSessionRequest(BaseModel):
	"""Request payload for creating a new meeting-scoped browser session."""

	session_id: str
	meeting_id: str | None = None


class SessionResponse(BaseModel):
	"""Response payload for browser session create/delete/state operations."""

	status: str
	session_id: str
	meeting_id: str | None = None
	current_url: str | None = None
	current_title: str | None = None


class RunTaskRequest(BaseModel):
	"""Request payload for executing one browser-use task inside a session."""

	task: str


class RunTaskResponse(BaseModel):
	"""Structured result returned after one session-scoped browser-use task run."""

	status: str
	session_id: str
	task: str
	final_result: str | None = None
	is_done: bool = False
	is_successful: bool | None = None
	duration_seconds: float
	log_file: str | None = None
	errors: list[str | None] = Field(default_factory=list)


@dataclass(slots=True)
class TaskLogContext:
	"""Per-task file logging context, enabled only when file logging is configured."""

	log_file: Path
	handler: logging.Handler


@dataclass(slots=True)
class SessionState:
	"""Live in-memory state for one meeting-scoped browser session."""

	session_id: str
	meeting_id: str | None
	context: PlaywrightBrowserContext
	page: PlaywrightPage
	browser_session: BrowserSession
	target_id: str
	created_at: float = field(default_factory=time.time)
	current_task: asyncio.Task | None = None
	lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)

