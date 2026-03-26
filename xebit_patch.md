# Xebit Patch Notes

This document explains the Xebit-specific changes made in this `browser-use` fork, why they were made, and how they are expected to be consumed from `xebit-api`.

The goal of this fork is not to redesign `browser-use` generally. The goal is to make it a better fit for Xebit's browser-automation tool path:

- lower latency
- less unnecessary LLM work
- better replay ergonomics
- safe consumption as a package dependency from `xebit-api`


## Context

Xebit uses browser automation as a backend tool behind a voice/realtime system.

In that architecture:

- OpenAI Realtime decides when to call a browser tool
- the backend executes the browser work
- the browser executor must be fast and predictable
- replayed browser histories should be cheap and mostly mechanical

The stock upstream defaults are optimized for broader browser-agent usage. Xebit needs a narrower execution policy.


## Branch And Commit

These changes were prepared on:

- branch: `patch_for_xebit`
- commit: `9fd13ada0d82644a82cc86ca6a56e6ebc5912115`

`xebit-api` is expected to pin this exact commit when using the fork as a dependency.


## Patch Summary

Three behavioral changes were made.

### 1. Judge Disabled By Default

Changed defaults:

- [`browser_use/agent/views.py`](./browser_use/agent/views.py)
- [`browser_use/agent/service.py`](./browser_use/agent/service.py)

Default changed from:

- `use_judge=True`

to:

- `use_judge=False`

### Why

Xebit does not need the final judge pass as part of normal tool execution.

The judge adds:

- an extra LLM call
- extra latency near task completion
- little value for the current Xebit browser tool workflow

This remains configurable. The wrapper can still explicitly set `use_judge=True` if a future flow needs it.


### 2. Screenshots Are No Longer Captured Unconditionally

Changed logic:

- [`browser_use/agent/service.py`](./browser_use/agent/service.py)

Previously, `_prepare_context()` always requested:

- `include_screenshot=True`

even when the agent was configured with `use_vision=False`.

This fork adds:

- `_should_capture_screenshot()`

and makes screenshot capture conditional.

Current behavior:

- if `use_vision is True`: capture screenshots
- if `use_vision == "auto"` and previous action metadata explicitly requested screenshot inclusion: capture screenshots
- otherwise: do not capture screenshots

### Why

For Xebit, screenshots are expensive unless they are actually needed.

The old upstream behavior was too eager for this use case. It still did screenshot work even when Xebit wanted a non-vision, low-latency browser agent loop.

This patch reduces:

- browser-state capture overhead
- image processing overhead
- prompt payload size
- end-to-end tool latency

The capability is preserved. It is now opt-in instead of always-on.


### 3. Rerun AI Summary Is Optional And Disabled By Default

Changed logic:

- [`browser_use/agent/views.py`](./browser_use/agent/views.py)
- [`browser_use/agent/service.py`](./browser_use/agent/service.py)

Added setting:

- `generate_rerun_summary: bool = False`

Added `rerun_history(...)` argument:

- `generate_summary: bool | None = None`

Behavior:

- if `generate_summary` is explicitly passed, it wins
- otherwise rerun behavior follows `self.settings.generate_rerun_summary`
- default is now `False`

### Why

Xebit replay is intended to be:

- mechanical
- cheap
- fast

Upstream `rerun_history()` always generated an AI summary at the end of replay. That adds another LLM call after replay finishes.

For Xebit, that is unnecessary by default.

If a future flow wants a post-rerun summary, it can explicitly opt in.


## Design Philosophy Of This Fork

This fork intentionally does **not** remove replay support or screenshot capability completely.

Instead, it changes defaults and policies:

- keep powerful features available
- avoid paying for them unless Xebit explicitly wants them

That is important because Xebit may later need:

- replay summaries for debugging
- screenshots for complex recovery flows
- judge for offline evaluation

The fork is optimized for runtime defaults, not for deleting useful primitives.


## Expected Use From `xebit-api`

The intended consumption model is:

1. `browser-use` runs as a package dependency inside `xebit-api`
2. Xebit provides its own wrapper/orchestrator
3. the wrapper attaches `browser-use` to an existing browser over CDP
4. the wrapper controls execution policy

This fork is not intended to be run as a separate hosted service for Xebit.

Expected wrapper behavior in `xebit-api`:

- pass a session-specific `cdp_url`
- use a persistent browser runtime owned by Xebit
- create fresh `browser-use` sessions/agents per task as needed
- use replay first where appropriate
- use LLM-driven task execution as fallback


## Replay Expectations

This fork preserves the replay-related APIs that Xebit needs:

- `AgentHistoryList.load_from_dict(...)`
- `Agent.rerun_history(...)`
- `Agent.load_and_rerun(...)`

The expected Xebit flow is:

1. save raw steps from `agent.run()` using `step.model_dump()`
2. restore those raw steps later
3. rebuild `AgentHistoryList`
4. call `rerun_history(...)`

Because rerun summary is now optional, replay can stay cheap by default.


## Tests Added For Xebit

Two testing layers were created.

### A. Fork-Side Regression Tests

File:

- [`tests/ci/test_xebit_defaults.py`](./tests/ci/test_xebit_defaults.py)

Purpose:

- verify the fork defaults match Xebit expectations
- verify screenshot-capture policy logic
- verify rerun summary is skipped by default
- verify rerun summary can still be explicitly enabled

These are fork-level regression tests. They protect the behavior of the fork itself.


### B. `xebit-api` Dependency Contract Test

File in consuming repo:

- `xebit-api/tests/test_browser_use_dependency.py`

Purpose:

- verify `xebit-api` can import the fork correctly
- verify patched defaults are visible from the installed dependency
- verify replay-related API surface is available from `xebit-api`
- verify `rerun_history()` behavior matches the patched defaults

This test is important because it validates the integration boundary, not just the fork in isolation.


## Why Both Test Layers Matter

Fork-side tests answer:

- "Did the fork keep the intended behavior?"

`xebit-api` contract tests answer:

- "Did the consuming app actually install and see the right forked behavior?"

Both are useful because it is possible for:

- the fork to be correct
- but `xebit-api` to accidentally install the wrong dependency or wrong commit


## Package Dependency Model

For Xebit, this fork is meant to be consumed as a git dependency pinned to a commit.

Example pattern in `xebit-api`:

```toml
"browser-use @ git+ssh://git@github.com/Akarshit294/browser-use.git@9fd13ada0d82644a82cc86ca6a56e6ebc5912115"
```

This means:

- no separate Browser Use service is required
- no second process is required just for Browser Use
- `xebit-api` imports this fork like a normal Python package


## Non-Goals Of This Patch

This patch does not yet:

- implement the Xebit wrapper
- implement multi-session browser orchestration
- implement Xebit-specific CDP/session management
- replace Xebit's current browser service layer

Those belong in `xebit-api`, not inside the `browser-use` fork.


## Recommended Runtime Policy For Xebit

When creating agents from `xebit-api`, the wrapper should likely prefer settings close to:

- `use_judge=False`
- `use_vision=False` for the fast path
- `flash_mode=True` where appropriate
- `message_compaction=False` unless needed
- `generate_rerun_summary=False`

The exact settings should remain wrapper-controlled, not hardcoded further inside the fork.


## Future Patch Candidates

These were discussed but are not included yet:

- additional stop/cancellation checks during long replay loops
- disabling version-check behavior by default if it causes unwanted noise
- additional latency tuning for Xebit's specific browser-task mix

They can be added later if profiling shows they matter.


## Practical Conclusion

This fork exists so Xebit can use `browser-use` as a dependency with Xebit-friendly defaults.

The fork now behaves better for:

- low-latency backend tool execution
- replay-heavy workflows
- package-based integration into `xebit-api`

The next implementation step after this patch is in `xebit-api`:

- build the wrapper/orchestrator around this fork
- attach it to the correct browser/CDP session
- replace the current CUA-backed execution path behind the browser service boundary
