from unittest.mock import AsyncMock

import pytest


def _make_mock_llm():
	class MockLLM:
		provider = 'mock'
		model = 'mock-llm'

		async def ainvoke(self, *args, **kwargs):
			raise AssertionError('LLM should not be invoked in this Xebit default test')

	return MockLLM()


def _make_history_step(agent):
	from browser_use.agent.views import ActionResult, AgentHistory, StepMetadata
	from browser_use.browser.views import BrowserStateHistory

	agent_output = agent.AgentOutput(
		evaluation_previous_goal=None,
		memory='Navigate to page',
		next_goal='Open example page',
		action=[{'navigate': {'url': 'https://example.com'}}],  # type: ignore[arg-type]
	)

	return AgentHistory(
		model_output=agent_output,
		result=[ActionResult()],
		state=BrowserStateHistory(
			url='https://example.com',
			title='Example',
			tabs=[],
			interacted_element=[None],
			screenshot_path=None,
		),
		metadata=StepMetadata(
			step_number=1,
			step_start_time=0.0,
			step_end_time=0.0,
			step_interval=None,
		),
	)


def test_xebit_defaults_are_applied():
	from browser_use import Agent

	agent = Agent(task='Test Xebit defaults', llm=_make_mock_llm())

	assert agent.settings.use_judge is False
	assert agent.settings.generate_rerun_summary is False


def test_xebit_screenshot_capture_policy():
	from browser_use import Agent
	from browser_use.agent.views import ActionResult

	agent = Agent(task='Test screenshot policy', llm=_make_mock_llm(), use_vision=False)

	assert agent._should_capture_screenshot() is False

	agent.settings.use_vision = True
	assert agent._should_capture_screenshot() is True

	agent.settings.use_vision = 'auto'
	agent.state.last_result = [ActionResult(metadata={'include_screenshot': True})]
	assert agent._should_capture_screenshot() is True

	agent.state.last_result = [ActionResult(metadata={'include_screenshot': False})]
	assert agent._should_capture_screenshot() is False


@pytest.mark.asyncio
async def test_xebit_rerun_history_skips_summary_by_default():
	from browser_use import Agent
	from browser_use.agent.views import ActionResult, AgentHistoryList

	agent = Agent(task='Test rerun defaults', llm=_make_mock_llm())
	agent._execute_history_step = AsyncMock(return_value=[ActionResult(long_term_memory='ok')])  # type: ignore[method-assign]
	agent._generate_rerun_summary = AsyncMock(return_value=ActionResult(is_done=True))  # type: ignore[method-assign]

	history = AgentHistoryList(history=[_make_history_step(agent)], usage=None)

	from browser_use.browser.session import BrowserSession

	BrowserSession.start = AsyncMock()  # type: ignore[method-assign]
	agent.close = AsyncMock()  # type: ignore[method-assign]

	results = await agent.rerun_history(history)

	assert len(results) == 1
	assert agent._generate_rerun_summary.await_count == 0


@pytest.mark.asyncio
async def test_xebit_rerun_history_can_enable_summary():
	from browser_use import Agent
	from browser_use.agent.views import ActionResult, AgentHistoryList

	agent = Agent(task='Test rerun summary override', llm=_make_mock_llm())
	agent._execute_history_step = AsyncMock(return_value=[ActionResult(long_term_memory='ok')])  # type: ignore[method-assign]
	agent._generate_rerun_summary = AsyncMock(  # type: ignore[method-assign]
		return_value=ActionResult(is_done=True, extracted_content='summary')
	)

	history = AgentHistoryList(history=[_make_history_step(agent)], usage=None)

	from browser_use.browser.session import BrowserSession

	BrowserSession.start = AsyncMock()  # type: ignore[method-assign]
	agent.close = AsyncMock()  # type: ignore[method-assign]

	results = await agent.rerun_history(history, generate_summary=True)

	assert len(results) == 2
	assert results[-1].extracted_content == 'summary'
	assert agent._generate_rerun_summary.await_count == 1
