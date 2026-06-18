# Changelog

All notable changes to `cocosdkagent` are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## Deprecation policy

- **Minor versions** may add hooks, methods, kwargs, or modules. These are always `additive`.
- **Breaking changes** (renamed/removed public symbols, signature changes that aren't backward-compatible, semantic changes to existing methods) bump the **major** version.
- **Deprecations** get at least one **minor** version of warning (`DeprecationWarning` raised when the deprecated path is used) before removal in the next major version.
- Per-phase entries below are tagged `additive` or `BREAKING:` so consumers can tell at a glance what (if anything) needs migrating.

---

## [Unreleased]

### Phase 0.5 - types + hook errors + tool validation

- `additive` Top-level type re-exports: `from cocosdkagent import AssistantMessage, ToolResultBlock, ...` works without ever reaching into `cocosdkagent.core` or `cortex_code_agent_sdk`. Full list: `AssistantMessage`, `UserMessage`, `SystemMessage`, `ResultMessage`, `StreamEvent`, `TextBlock`, `ThinkingBlock`, `ToolUseBlock`, `ToolResultBlock`, `CortexCodeAgentOptions`, `HookMatcher`, `AgentDefinition`, `SnowflakeSandboxOptions`, `SdkMcpTool`.
- `additive` `cocosdkagent.hooks` namespace alias for `cocosdkagent.cortex` -- so `from cocosdkagent.hooks import audit_log, block_tools, HookError` reads naturally.
- `additive` `HookError` class -- when a user hook raises, the original exception is now wrapped in `HookError(event=..., hook_name=..., input_data=..., original=...)` and chained via `__cause__`. The full traceback is also logged via `logging.getLogger('cocosdkagent').exception(...)`. This replaces the SDK's previous opaque "hook timed out" failure mode for in-hook exceptions.
- `additive` `DEFAULT_HOOK_TIMEOUT = 10.0` -- `chat.on(event, ...)` now defaults `timeout=10.0` seconds when not specified. (Previously: SDK default, which was effectively no timeout.) Pass `timeout=None`/`timeout=0` to opt out per-hook.
- `additive` `tool_from_fn` now validates at decorate-time. Functions with un-typed parameters or `*args`/`**kwargs` raise `ValueError` with a clear pointer to the offending parameter. Catches the "typo'd arg name only fails at first call" footgun.

#### Migration notes

None. This phase is purely additive. Existing imports keep working.

### Phase 1 - streaming, lifecycle, observability

- `additive` `chat.stream(prompt)` (sync) and `await for m in chat.stream(prompt)` (async) -- yield typed messages (`Message`, `ToolUseBlock`, `UserMessage`, `ResultMessage`) while still routing through `_accumulate`. Replaces the underscore-access workaround `chat._client.receive_response()`.
- `additive` `Chat(on_message=fn)` and `chat.on_message(fn)` decorator -- callback fires after every accumulated message. Use this for live UI counters; `chat.use` is already current at callback time.
- `additive` `with Chat(...) as c:` and `async with AsyncChat(...) as c:` context managers. Auto-`close()` / `aclose()` on exit (including exception paths).
- `additive` `Chat(verbose=True)` -- sugar over `logging.getLogger("cocosdkagent").setLevel(DEBUG)`. NOT a parallel logger; consumer's existing handlers receive records normally.
- `additive` `add_dirs` and `system_prompt` paths get a `_log.warning` at construct time when `verbose=True` and the path doesn't resolve. Silent in non-verbose mode.
- `BREAKING:` (internal) the previous `Chat._stream()` / `AsyncChat._stream()` methods are renamed `_stream_deltas()`. The public surface (`chat(prompt, stream=True)`) is unchanged. Direct callers of the underscore-prefixed name should update.

#### Migration notes

- If you were calling `chat._stream()` or `chat._client.receive_response()` directly: switch to `chat.stream(prompt)` -- it yields typed messages and updates `chat.use` for you.
- `chat(prompt, stream=True)` still yields content deltas (no change).
- Consumers using their own logging config: `verbose=True` will not override your handlers; it only raises the level on the `cocosdkagent` logger.

### Phase 2 - tool I/O ergonomics

- `additive` `cocosdkagent.ToolResult` wrapper class. Use `.text`, `.as_text()` (strips `"N row(s) returned."` preamble), `.as_dataframe()` (lazy pandas), `.as_records()` (list of dict), `.metadata` (heuristic flags `is_describe`, `is_show`, `is_error`, `row_count`, `tool_name`). The wrapped block stays on `.block` for advanced use.
- `additive` `chat.tool_stats: dict[tool_name -> dict]` rolls up per-tool `calls`, `total_ms`, `last_ms`, `cache_hits`, `cache_misses` (last two reserved for the v2 `experimental_cache_tools=` ship). Populated automatically from PostToolUse-equivalent timing.
- `additive` `@chat.on_tool_result(matcher=...)` decorator. Locked firing order (verified by an explicit ordering test in `nbs/00_core.ipynb`):
  1. SDK `PostToolUse` hooks fire (server side)
  2. User transformers run in registration order
  3. Built-in transformers (reserved for P5 `sql_format=`) run last
  4. Transformed `ToolResultBlock` is appended to `chat.h`
  Transformers receive `(block, tool_name, chat)` and may return a replacement block (or `None` to keep). Exceptions are logged and the prior block is kept; one transformer can't break the chain.
- `additive` Both sync `Chat` and `AsyncChat` get the same surface: `tool_stats`, `on_tool_result`, transformer pipeline.

#### Migration notes

None. Phase is purely additive. Consumers parsing CSV preambles by hand should switch:

- Before: `text = ''.join(b.get('text','') for b in block.content); rest = text.split('\n\n', 1)[1]`
- After:  `body = ToolResult(block, tool_name='sql_execute').as_text()`

### Phase 3 - state, persistence, multi-tenant

- `additive` `chat.dump()` returns a JSON-serializable snapshot tagged `"version": 1`. Includes `model, sp, credit_price_usd, session_id, usage, use_by_model, tool_stats, history`. Pass `include_tool_results=False` to elide bulky tool-result content with a `{"truncated": True, "len": N}` stub for compact dumps. `Chat.from_dump(d)` rehydrates an offline Chat (local replay; does NOT re-establish the SDK session).
- `BREAKING:` `from_dump` rejects dicts missing `"version"` or with a version != `1` with a clear `ValueError`. Future format changes will bump the version and ship a migration helper.
- `additive` `chat.copy()` -- snapshot this conversation. Carries `use, use_by_model, tool_stats, history`.
- `additive` `chat.local_fork()` -- branch this conversation. Copies `model, sp, credit_price_usd, history` but **resets** `use, use_by_model, tool_stats, session_id`.
- `additive` `chat.use_by_model: dict[str, Usage]` records per-model token rollups alongside the running `chat.use` total. Solves the cross-model-rate hazard when `set_model` is called mid-conversation.
- `additive` `chat.connection` property returns the connection name this Chat was built with (or `None`). `chat.set_connection(name)` swaps the underlying connection (busts session_info cache; warns if called on a connected Chat -- close + reopen for it to take effect).
- `additive` `chat.session_info()` -- one round-trip `SELECT current_warehouse, current_role, current_database, current_schema, current_account, current_user`. Cached for chat lifetime. `chat.refresh_session_info()` re-queries. Cache busted by `set_connection`/`set_warehouse`/`set_role` and any per-turn `warehouse=`/`role=` override.
- `additive` `chat.set_warehouse(name)` and `chat.set_role(name)` -- run `USE WAREHOUSE`/`USE ROLE` out-of-band (does NOT add to chat history or usage).
- `additive` Per-turn overrides: `chat(prompt, warehouse='X', role='Y')`. **Non-sticky** -- prior values restored on success AND on exception. Documented latency cost: 2 extra round-trips per overridden turn.

#### Migration notes

- Phase is purely additive at the Python API level. No existing call signatures change semantically -- `chat(prompt)` still works.
- `from_dump` requires `"version"` -- if you've been hand-rolling dumps, add `"version": 1` and use `dump()` going forward.
- New runtime dependency: `snowflake-connector-python` (used by `_run_sql_inline` / `session_info`). If you don't call those methods, the import is lazy and you don't pay for it. Add to `[snowflake]` extras when ready.

### Phase 4 - Streamlit & framework adapters

- `additive` New module `cocosdkagent.streamlit` (lazy `import streamlit`). Exports `StreamlitChat`, `render_tool_result`, `render_status_strip`, `make_heartbeat`. Module docstring documents state ownership: `StreamlitChat` lives in `st.session_state['chat']`, survives reruns, does NOT survive process restart -- use `Chat.dump()`/`Chat.from_dump()` for cold-start persistence.
- `additive` `StreamlitChat.get_or_create(key='chat', **chat_kwargs)` -- canonical setup. Reuses the in-session Chat across reruns; ``stream`` and ``__call__`` delegate to the wrapped Chat.
- `additive` `render_tool_result(block, *, tool_name=None)` picks the right Streamlit widget for the payload (dataframe for SQL CSV, JSON, code, error).
- `additive` `render_status_strip(chat, extra=None)` renders model / connection / MCP / turn count / usage chip header.
- `additive` `make_heartbeat(chat, interval=1.0)` returns a throttled `on_message` callback that triggers `st.rerun()` no more than once per interval. Docstring warns about `st.chat_input` focus loss and recommends raising the interval or wrapping in `@st.fragment`.
- `additive` Reference example at `examples/streamlit_chat.py`. AppTest at `examples/streamlit_chat_test.py` runs against `examples/fixtures/recorded_chat.json` -- no live Snowflake required in CI.

#### Migration notes

None. Phase is purely additive. Optional install: `pip install streamlit pandas` (will be wrapped in `[streamlit]` extras when packaging is finalized).

### Phase 5 - best-effort upstream-blocked workarounds

- `additive` `chat.predict_tools(prompt) -> list[dict]`. Best-effort prediction of which tools the agent would call. **Not deterministic.** One real round-trip; cost lands in `chat.use`. To isolate cost, call from `chat.local_fork()` first.
- `additive` `Chat(sql_format='json')` registers a built-in `ToolResult` transformer that runs LAST in the chain (after user transformers, verified by P2's ordering test). Strips the `"N row(s) returned."` preamble from `sql_execute` results and replaces the body with JSON records before the model sees them. Opt out with `sql_format=None` (default).

#### Honest caveats

- `predict_tools` is prompt-engineering, not a real plan-only mode. Cost is non-zero. Output format depends on the model honoring the system-prompt prefix.
- `sql_format='json'` only affects `sql_execute` results; other tool outputs pass through unchanged.

#### Migration notes

None. Both features are additive opt-ins.

### Phase 6 - critical bug fixes

- `BREAKING:` `cocosdkagent.streamlit.make_heartbeat` is **deprecated**. Calling it now emits a `DeprecationWarning` and the returned callback is a guarded no-op when invoked outside the main Streamlit script context (it previously called `st.rerun()` from cocosdkagent's background-loop daemon thread, which silently failed because that thread holds no `ScriptRunContext`).
- `additive` New `cocosdkagent.streamlit.auto_refresh(chat, render_fn, *, interval=1.0, key='cocosdk_status')`. Renders `render_fn(chat)` inside `st.fragment(run_every=interval)` so the status strip refreshes from the main thread without manual reruns. Requires Streamlit >= 1.32 for `st.fragment`; raises a clear `RuntimeError` on older versions.
- `additive` `render_tool_result`'s `st.dataframe` call now passes `width='stretch'` on Streamlit >= 1.40 and falls back to `use_container_width=True` on older versions. Removes the deprecation warning slated for the 2025-12-31 removal.
- `additive` `Chat.set_warehouse(name)` and `Chat.set_role(name)` now emit a `_log.warning` clarifying that they affect the side `snowflake.connector` connection only -- the SDK's `cortex` CLI subprocess keeps its own session state. Pointers to the per-turn `chat(prompt, warehouse=..., role=...)` override (which already wraps the SDK call correctly) are included in the warning and in the docstrings of both methods.
- `additive` `Chat.session_info()` docstring expanded with a "Connection-state caveats" section explaining the two-process reality.

#### Migration notes

- **`make_heartbeat` -> `auto_refresh`**: replace
  ```python
  chat.on_message(make_heartbeat(chat, interval=1.0))
  ```
  with
  ```python
  auto_refresh(chat, render_status_strip, interval=1.0)
  ```
  The old API still functions but is a no-op in practice (and emits `DeprecationWarning`). One minor of warning before removal.

### Phase 7 - public surface polish

- `additive` `chat.mcp` property -- exposes the MCP setting (False/None/True/list/dict) used at construction. Replaces `_mcp` private access in consumers.
- `additive` `chat.turn_count: int` -- counts user prompts (incremented on every `chat(prompt, ...)` call). Distinct from `len(chat.h)` which counts assistant Messages (multi-tool turns produce more than one).
- `additive` `Chat.from_dump` now rehydrates `ToolResultBlock`s as well as `TextBlock`/`ThinkingBlock`/`ToolUseBlock`. Tool-use IDs and `is_error` flags round-trip; content is reduced to a `[{"type": "text", "text": ...}]` placeholder. With `include_tool_results=False` the rehydrated block carries a `[truncated; N chars]` marker. UIs replaying history can now show prior tool results.
- `additive` `dump()` now includes `turn_count`; `from_dump` restores it.
- `additive` `render_tool_result` SQL detection tightened. Previously triggered on any body containing a comma in the first line (false-positive on prose like "Yes, that's correct."); now requires `row_count` from the `"N row(s) returned."` preamble PLUS CSV-header consistency between line 1 and line 2.
- `additive` `render_status_strip` now shows both **turns** (user-prompt count via `chat.turn_count`) and **messages** (`len(chat.h)`).

#### Migration notes

- Reading `chat._mcp` still works but is now a private fallback; switch to `chat.mcp`.
- Old dumps without `turn_count` rehydrate cleanly (defaults to 0).
- The `render_status_strip` layout changed from 5 columns to 6. Any consumer that placed something next to it should re-measure.

### Phase 8 - example app + test hardening

- `additive` Example `examples/streamlit_chat.py` now:
  - Replays both user and assistant turns by interleaving `StreamlitChat.user_prompts` with `chat.h`.
  - Accumulates assistant text deltas into a single `st.empty()` placeholder so multi-tool turns render in correct order.
  - Wires `auto_refresh(sc.chat, render_status_strip, interval=1.0)` for live status updates during long turns.
  - Adds a 50ms grace period after `chat.close()` on "New chat" to let the background loop drain.
- `additive` `StreamlitChat.user_prompts: list[str]` parallels `chat.h` for UI replay; `StreamlitChat.stream`/`__call__` log the prompt automatically.
- `additive` New AppTest cases: `test_apptest_reruns_reload_script_module`, `test_make_heartbeat_emits_deprecation_warning`, `test_heartbeat_callback_safe_from_background_thread`, `test_auto_refresh_present_and_callable`. Total 5/5 passing without a live Snowflake connection.

#### Migration notes

None for the example consumers (it's a reference). For library consumers: `StreamlitChat.user_prompts` is the canonical place to read user-side history.

### Phase 13 - SWE grooming + public-push readiness

- `additive` New `Message.tool_results(chat)` method — walks `chat.h` to correlate `ToolResultBlock`s by `tool_use_id`. Returns `ToolResult` wrappers in tool-use order. Stops at the next `UserTurn` boundary so each turn's results are scoped correctly.
- `additive` Streamlit example (`examples/streamlit_chat.py`) now: shows SQL inputs syntax-highlighted via `st.code(sql, language='sql')`; replays tool results in history via `m.tool_results(chat)`; shows per-turn token/cost caption.
- `additive` `cocosdkagent/streamlit.py` `render_tool_result()` opportunistically detects Vega-Lite specs and renders via `st.vega_lite_chart()`.
- `BREAKING:` Bumped version `0.0.1` → `0.1.0`. Reflects 13 phases of work; semver pre-1.0 means breaking changes are still possible at minor bumps.
- `BREAKING:` Pinned `cortex-code-agent-sdk>=1.0.2,<2.0.0`.
- `additive` `cocosdkagent/py.typed` marker — type-checkers (mypy/pyright) now pick up the package's annotations per PEP 561.
- `additive` Hardened CI workflow (`.github/workflows/test.yaml`) with explicit commands: `pytest`, `nbdev-export && git diff --exit-code`, `nbdev-readme && git diff --exit-code`, leakage check against `private/forbidden-patterns.txt`.
- `additive` `docs/upstream-watch.md` — public-facing version of `UPSTREAM.md` watch checklist (no internal names/channels).
- **Public-push prep**: moved internal docs (`ESCALATION.md`, `PROBE_NOTES.md`, `Investigating_CoCoSdk.md`, original `UPSTREAM.md`, `AGENTS.md` copy) to `private/` (gitignored). Removed live notebook output exposing internal Snowflake stage path. Parameterized hardcoded absolute output paths in `scripts/probe_*.py`.
- **Cleanup**: fixed verified duplicate definitions of `_project_cfg_path` and `_load_json` in `cocosdkagent/core.py` (artifact of an earlier notebook merge). Removed orphan dead code at the same site. `grep -c "^def _project_cfg_path"` now returns 1.
- `additive` Test count: 35 → 39. New tests cover `Message.tool_results` correlation, partial results, UserTurn boundary stop, and empty-tool-uses case.

#### What we explicitly did NOT add (after audit)

Three subagent reviews found these would be redundant with existing APIs or premature for our SDK transport:
- `cocosdkagent/display.py` (200-line IPython HTML module) — `Message._repr_markdown_` already handles notebook display; Streamlit is the actual delivery target.
- `Chat(reporter=fn)` typed-events callback — 70% rename of existing `on_message` + hooks.
- `Message.sql_queries`/`chart_specs`/`errors`/`tools_used` properties — 1-line idioms users already have, or premature (no chart data flows through this SDK today).
- `content_order` timeline — `m.m.content` and `chat.h` are already ordered.
- Streamlit "Report mode" toggle — speculative, no clear user story.

### Phase 12 - forward-compat seams + scalability hardening

- `additive` New `cocosdkagent/_sdk_compat.py` module: feature-detects `CortexCodeAgentOptions` fields at import time and exposes flags (`HAS_NATIVE_MODE`, `DATACLASS_HAS_TOOLS_FIELD`, `DATACLASS_HAS_SYSPROMPT_FIELD`). When the SDK ships a native `mode=` field, `_opts()` automatically prefers `kw['mode']` over `extra_args={'mode': ...}` — zero churn for consumers.
- `additive` `assert_cli_version()` runs at `Chat.__init__` and `AsyncChat.__init__`. Hard-fails on cortex CLI < `MINIMUM_CLI_VERSION` (1.0.49). Bypass with `Chat(skip_version_check=True)`.
- `additive` `Chat(skip_version_check=True)` / `AsyncChat(skip_version_check=True)` opt-out kwarg.
- `additive` New `tests/test_core.py` with 28 synthetic cases: `mode=` validation + threading, `UserTurn` round-trip, `sql_read_only_guard` parametrized over 11 write keywords + 4 read forms, `audit_to_list` redaction, `_sdk_compat` exports. Test count: 7 → 35.
- `additive` New `UPSTREAM.md` at repo root: date-stamped watch list of "what to re-check when SDK or CLI bumps". Includes today's known SDK gaps and token baselines.
- `additive` New `docs/probe-findings.md`: consolidated narrative + cross-links between PROBE_NOTES.md / UPSTREAM.md / ESCALATION.md / CHANGELOG.md / README.md.
- `additive` Probe scripts (`scripts/probe_mode_matrix.py`, `scripts/probe_tools_flags.py`) now record `_meta.sdk_version` and `_meta.cli_version` in their JSON output.
- `BREAKING:` Pinned SDK to `>=1.0.2,<2.0.0` in `pyproject.toml` + `settings.ini`. Major SDK releases will require an explicit bump.
- `additive` All notebooks (`nbs/*.ipynb`) now carry stable per-cell IDs (`nbformat_minor=5`). `nbdev-update` works for future `.py → .ipynb` syncs without the backup-and-restore dance.
- `additive` `chat.tool_set` is now case-insensitive when filtering by `disallowed_tools` — so `Chat(disallowed_tools=['Write','Edit','Bash'])` (the SDK-documented capitalization) correctly excludes the lowercase tool names.
- `additive` `# DELETE-WHEN:` markers at every forward-compat workaround. `grep -rn "DELETE-WHEN:" cocosdkagent/` is now the cleanup checklist on each SDK upgrade. **8 markers** landed in this phase.

#### Migration notes

- **Version check**: if you're on a CLI < 1.0.49, you'll get a `RuntimeError` at chat construction. Run `cortex update` or pass `skip_version_check=True`.
- **Notebook cell IDs**: one-time large diff in `nbs/*.ipynb`. Future syncs become trivial via `nbdev-update`.

### Phase 11 - skinny removed entirely (pre-1.0 cleanup)

> **Note on nbdev sync**: Phases 10-11 .py changes have been mirrored back into `nbs/00_core.ipynb`, `nbs/02_async.ipynb`, `nbs/03_cortex.ipynb`, and `nbs/index.ipynb` as of 2026-05-16. Round-trip verified via `nbdev-export` — only cosmetic diffs remain (cell IDs, line wrapping). README regenerated via `nbdev-readme` and includes the new "Token reality" section.

- `BREAKING:` Removed `tool_profile=` and `extra_tools=` kwargs from all four classes (`Chat`, `Client`, `AsyncChat`, `AsyncClient`). Pre-1.0 cleanup — these existed only for a permission-filter abstraction that was confusing (sounded like it saved tokens but didn't).
- `BREAKING:` Removed `cocosdkagent.SKINNY_DROPPED_TOOLS` and `cocosdkagent.tool_profiles` from the public API. Removed `_resolve_tool_profile` from internal use.
- `BREAKING:` `Chat.dump()` no longer emits `tool_profile`/`extra_tools` keys with meaningful values; `from_dump()` ignores them on legacy dumps.
- `additive` `chat.tool_set` property still works — now derived directly from `disallowed_tools` (no profile resolution).
- `additive` `cocosdkagent.sql_read_only_guard()` — PreToolUse hook factory that blocks SQL tool calls containing write keywords (CREATE/ALTER/DROP/INSERT/UPDATE/DELETE/MERGE/TRUNCATE/COPY/GRANT/REVOKE/REPLACE/RENAME/UNDROP/EXECUTE IMMEDIATE). Customizable via `tool_names=` and `pattern=` kwargs.
- `additive` `cocosdkagent.audit_to_list(audit_list)` — PostToolUse hook factory that appends `{ts, tool, input, tool_use_id}` rows to a Python list (e.g. `st.session_state['audit']`). Auto-redacts long string fields.
- `additive` `cocosdkagent.hooks` is now also importable as a real submodule (`from cocosdkagent.hooks import sql_read_only_guard`).

#### Migration

If you used `tool_profile='skinny'` for safety:
```python
# Before:
Chat(tool_profile='skinny')
# After: pass the explicit list directly
Chat(disallowed_tools=[
    'task','task_create','task_list','task_stats','task_get','task_next',
    'task_update','task_complete','task_fail','task_heartbeat','task_claim',
    'team_create','team_delete','cron_create','cron_delete','cron_list',
    'monitor','agent_output','kill_agent','send_message',
    'programmatic_tool_calling','direct_tool_calling',
    'python_repl','tool_search','request_secret',
])
```

If you used `tool_profile='skinny', extra_tools=['python_repl']`:
```python
# After:
Chat(disallowed_tools=[...same list minus 'python_repl']),
```

If you just wanted "block the dangerous file/shell tools":
```python
Chat(disallowed_tools=['Write','Edit','Bash'])
```

For real token reduction: `Chat(model='auto', mode='code')`.

### Phase 10 - mode= kwarg + skinny default reverted (real token lever exposed)

- `additive` New `mode=` kwarg on `Chat()`, `Client()`, `AsyncChat()`, `AsyncClient()`. Accepts `None` (CLI default), `'standard'`, or `'code'`. Threaded via the SDK's generic `extra_args` CLI passthrough since the Python SDK surface does NOT formally expose `--mode`.
- `BREAKING:` `tool_profile=` default reverted from `'skinny'` to `None`. The `'skinny'` profile remains available as opt-in, but is **no longer the default** because empirical measurement (see PROBE_NOTES.md) confirmed it does **not** reduce input tokens — the CLI ships all 44 tool schemas to the model regardless of `--disallowed-tools`.
- `additive` `Chat.dump()` / `Chat.from_dump()` now round-trip the `mode` field. Existing dumps without `mode` rehydrate as `mode=None` (CLI default).

#### Honest token reality (verified empirically, latest CLI 1.0.84 + SDK 1.0.2)

Cold-cache `myconnection` probe, prompt = `"ping"`, max_turns=1:

| model | mode | input_tokens | savings vs default |
|---|---|---|---|
| `auto` | (default `'standard'`) | 41,561 | baseline |
| `auto` | `'code'` | **14,831** | **−64%** |
| `claude-opus-4-7` | (default `'standard'`) | 59,228 | baseline |
| `claude-opus-4-7` | `'code'` | **20,846** | **−65%** |

Best-known combo: `Chat(model='auto', mode='code')` ≈ 14.8k input tokens (~75% reduction vs Opus default).

#### Why Phase 9's "skinny saves tokens" framing was wrong

Phase 9 claimed `tool_profile='skinny'` was a token-saving default (citing a 1.4% measurement). That number was real but the *interpretation* was wrong. We've since verified that:

1. **The Python SDK's `tools=` and `system_prompt=` kwargs are dead code** at the transport layer (TODOs at `cortex_code_agent_sdk/_internal/transport/subprocess_cli.py:141-165`). They're accepted but never reach the CLI.
2. **CLI `--disallowed-tools` is not a context pruner.** Even with wildcard `*`, init `tools_count` stays at 44 and `input_tokens` is unchanged. The flag is a permission/invocation filter despite the `cortex --help` description claiming "removed from the model's context".
3. **`--mode code` is the only structural lever** for context size (~65% reduction).

The 1.4% delta in our prior probe was prompt-template variation noise (small auto-approve list rendering differences), not tool-schema pruning.

`tool_profile='skinny'` retains real **safety/scoping** value — the agent literally cannot invoke `python_repl` or spawn sub-teams. It just doesn't save tokens. We've kept the kwarg, demoted it to opt-in, and rewritten its docstring honestly.

#### Migration notes

- **Default behavior change**: previously `tool_profile='skinny'` (22 tools blocked); now `tool_profile=None` (all 44 tools usable). If you relied on the agent NOT being able to invoke `python_repl`/`task_*`/`cron_*`/etc., add `tool_profile='skinny'` explicitly.
- **For token reduction**: pass `mode='code'`. Combine with `model='auto'` for the cheapest setup.
- Existing `Chat.dump()` payloads without `mode` rehydrate with `mode=None` (CLI default = `'standard'`).
- The `tool_profile='full'` value is now redundant with `None` but still accepted.

### Phase 9 - skinny tool defaults (REVERTED in Phase 10 — see correction above)

- `BREAKING:` `Chat()`, `Client()`, `AsyncChat()`, `AsyncClient()` now default to `tool_profile='skinny'`. **22 of 44 CLI tools are blocked from invocation by default**: the `task_*` family (11 tools), `team_create`/`team_delete`, `cron_*`, `monitor`/`agent_output`/`kill_agent`/`send_message`, `programmatic_tool_calling`/`direct_tool_calling`, `python_repl`, `tool_search`, `request_secret`. Restore the prior behavior with `Chat(tool_profile='full')`.
- `additive` New kwargs on all four classes: `tool_profile=` (`'skinny'` | `'full'` | `None`), `extra_tools=[...]` (re-enable individual dropped tools), `disallowed_tools=[...]` (further subtract).
- `additive` `cocosdkagent.SKINNY_DROPPED_TOOLS` constant + `cocosdkagent.tool_profiles` dict for inspection.
- `additive` `chat.tool_set: list[str]` property -- final CLI tool catalog after profile + extras + disallowed are resolved. Round-trips through `dump`/`from_dump` along with `tool_profile`, `extra_tools`, `disallowed_tools`.

#### Honest scope of this change

Live measurement against `myconnection` showed only ~1.4% input-token reduction between `skinny` and `full`. The CLI ships full tool schemas in context regardless of `disallowed_tools`; that kwarg is a runtime invocation filter, not a tokenizer-time exclusion. **The real value of `tool_profile='skinny'` is safety/scoping** (the agent literally cannot invoke `python_repl` or spawn sub-teams) -- not token spend. For real token reduction we'd need `allowed_tools=` (positive list) coupled with whatever CLI flag actually trims the embedded schemas; that work is on the **Phase 11** roadmap.

#### Migration notes

- If your code relied on the agent calling `task_create`, `python_repl`, or any other dropped tool: pass `tool_profile='full'` or `extra_tools=['task_create', 'python_repl']`.
- Existing dumps without `tool_profile` rehydrate as `skinny` (the new default).

---

## Deferred / not-shipping (with reasoning)

These items were considered and explicitly NOT implemented. Documented here so they don't get re-litigated.

- **PreToolUse `tool_input` re-issue / patching** -- DROPPED. The Cortex Code SDK's `PreToolUse` decision API can block or allow but cannot rewrite `tool_input`. We considered re-issuing patched calls at our layer; that approach silently breaks multi-turn reasoning ("you already ran X, why are you running it again?"). Until the SDK supports input mutation directly, `PreToolUse` only blocks. Track upstream.
- **`experimental_cache_tools=`** -- DEFERRED to a v2 milestone. When it ships, it will be opt-in per tool with a default 10s TTL (not 60s), `from_cache=True` audit markers, and `cache_hits`/`cache_misses` already plumbed through `chat.tool_stats` (see Phase 2). Open caveats: invalidation when underlying tables change is impossible to detect generically; consumers accept TTL-bounded staleness.
- **`MessageDelta` smoothing for sub-block streaming** -- DROPPED. Visual-only smoothing creates support burden ("why is my counter wrong?") for negligible UX gain at block-level granularity. Revisit if/when the SDK exposes real token streams.
- **Cross-process server-side session resumption** -- NOT SUPPORTED. Phase 3's `Chat.from_dump()` is local replay only; the agent has no memory of the original tool calls beyond the dump. True server-side session resumption is upstream-blocked.
