"""Synthetic tests for cocosdkagent — no live Snowflake connection required.

Run with::

    pytest tests/test_core.py

These cover the public surface contractually:
- `Chat(mode=...)` validation + threading via extra_args / native field
- `UserTurn` dataclass + role_ semantics
- `Chat.dump()` / `Chat.from_dump()` round-trip
- `sql_read_only_guard()` blocks write keywords, allows reads
- `audit_to_list()` captures + redacts
- `_sdk_compat` exports
- Forward-compat seams behave per the SDK fields they detect
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from cocosdkagent import (
    Chat, UserTurn, Message, sql_read_only_guard, audit_to_list,
)
from cocosdkagent._sdk_compat import (
    HAS_NATIVE_MODE, DATACLASS_HAS_TOOLS_FIELD, DATACLASS_HAS_SYSPROMPT_FIELD,
    get_sdk_version, get_cli_version, MINIMUM_CLI_VERSION,
)


# ---------- mode= validation + threading ------------------------------------

def test_mode_validation_rejects_unknown():
    with pytest.raises(ValueError, match="mode must be None"):
        Chat(model='auto', mode='nope', mcp=False, skip_version_check=True)


def test_mode_code_threads_through_extra_args_or_native():
    c = Chat(model='auto', mode='code', mcp=False, skip_version_check=True)
    try:
        opts = c._session.options
        if HAS_NATIVE_MODE:
            assert getattr(opts, 'mode', None) == 'code'
        else:
            assert (opts.extra_args or {}).get('mode') == 'code'
        assert c.mode == 'code'
    finally:
        c.close()


def test_mode_default_is_none():
    c = Chat(model='auto', mcp=False, skip_version_check=True)
    try:
        assert c.mode is None
        assert (c._session.options.extra_args or {}).get('mode') is None
    finally:
        c.close()


# ---------- UserTurn ---------------------------------------------------------

def test_userturn_basics():
    ut = UserTurn(prompt='hello', model='auto', mode='code')
    assert ut.role_ == 'user'
    assert ut.text == 'hello'
    assert str(ut) == 'hello'
    assert 'hello' in repr(ut)
    assert ut.ts > 0


def test_userturn_round_trip_via_dump():
    c = Chat(model='auto', mode='code', mcp=False, skip_version_check=True)
    try:
        from cortex_code_agent_sdk import AssistantMessage, TextBlock
        c.h.append(UserTurn(prompt='what is 1+1?', model='auto', mode='code'))
        c.h.append(Message(AssistantMessage(content=[TextBlock(text='2')], model='auto', usage=None)))

        snap = c.dump()
        assert snap['mode'] == 'code'
        assert snap['history'][0]['role'] == 'user'
        assert snap['history'][0]['prompt'] == 'what is 1+1?'
        assert snap['history'][1]['role'] == 'assistant'

        c2 = Chat.from_dump(snap)
        try:
            assert c2.mode == 'code'
            assert len(c2.h) == 2
            assert c2.h[0].role_ == 'user'
            assert c2.h[1].role_ == 'assistant'
        finally:
            c2.close()
    finally:
        c.close()


def test_message_role_is_assistant():
    from cortex_code_agent_sdk import AssistantMessage, TextBlock
    m = Message(AssistantMessage(content=[TextBlock(text='hi')], model='auto', usage=None))
    assert m.role_ == 'assistant'


# ---------- sql_read_only_guard ---------------------------------------------

@pytest.mark.parametrize('query', [
    'DROP TABLE foo',
    'INSERT INTO t VALUES (1)',
    'UPDATE t SET x=1',
    'DELETE FROM t',
    'CREATE TABLE x (a INT)',
    'ALTER TABLE x ADD COLUMN b INT',
    'MERGE INTO t USING s ON ...',
    'TRUNCATE TABLE t',
    'GRANT SELECT ON t TO ROLE x',
    'REVOKE SELECT ON t FROM ROLE x',
    'EXECUTE IMMEDIATE :sql_text',
])
def test_sql_read_only_guard_blocks_writes(query):
    g = sql_read_only_guard()
    r = g({'tool_name': 'sql_execute', 'tool_input': {'query': query}}, 'tu', None)
    assert r.get('continue_') is False, f"Expected block for {query!r}, got {r}"
    assert r.get('decision') == 'block'


@pytest.mark.parametrize('query', [
    'SELECT 1',
    'SHOW TABLES',
    'DESCRIBE TABLE foo',
    'WITH t AS (SELECT 1) SELECT * FROM t',
])
def test_sql_read_only_guard_allows_reads(query):
    g = sql_read_only_guard()
    r = g({'tool_name': 'sql_execute', 'tool_input': {'query': query}}, 'tu', None)
    assert r.get('continue_') is True, f"Expected allow for {query!r}, got {r}"


def test_sql_read_only_guard_ignores_non_sql_tools():
    g = sql_read_only_guard()
    r = g({'tool_name': 'Read', 'tool_input': {'path': '/etc/passwd'}}, 'tu', None)
    assert r.get('continue_') is True


def test_sql_read_only_guard_custom_pattern():
    import re
    g = sql_read_only_guard(pattern=re.compile(r'\bDROP\b', re.I))
    # DROP still blocks
    r1 = g({'tool_name': 'sql_execute', 'tool_input': {'query': 'DROP TABLE x'}}, 'tu', None)
    assert r1.get('continue_') is False
    # INSERT now ALLOWED (not in custom pattern)
    r2 = g({'tool_name': 'sql_execute', 'tool_input': {'query': 'INSERT INTO t VALUES (1)'}}, 'tu', None)
    assert r2.get('continue_') is True


# ---------- audit_to_list ----------------------------------------------------

def test_audit_to_list_captures_basic():
    log: list[dict] = []
    a = audit_to_list(log)
    a({'tool_name': 'sql_execute', 'tool_input': {'query': 'SELECT 1'}}, 'tu1', None)
    a({'tool_name': 'Read', 'tool_input': {'path': '/x'}}, 'tu2', None)
    assert len(log) == 2
    assert log[0]['tool'] == 'sql_execute'
    assert log[0]['tool_use_id'] == 'tu1'
    assert log[1]['tool'] == 'Read'


def test_audit_to_list_redacts_long_strings():
    log: list[dict] = []
    a = audit_to_list(log, redact_limit=20)
    long_query = 'SELECT * FROM t WHERE x = ' + ('a' * 1000)
    a({'tool_name': 'sql_execute', 'tool_input': {'query': long_query}}, 'tu', None)
    assert '[+' in log[0]['input']['query'], "long string should be redacted"


# ---------- _sdk_compat ------------------------------------------------------

def test_sdk_compat_exports():
    # All flags are bool-valued
    assert isinstance(HAS_NATIVE_MODE, bool)
    assert isinstance(DATACLASS_HAS_TOOLS_FIELD, bool)
    assert isinstance(DATACLASS_HAS_SYSPROMPT_FIELD, bool)
    # SDK version is non-empty
    sdk = get_sdk_version()
    assert sdk and sdk != 'unknown'
    # Floor is parseable
    parts = MINIMUM_CLI_VERSION.split('.')
    assert len(parts) == 3 and all(p.isdigit() for p in parts)


def test_sdk_compat_today_known_state():
    """Captures today's known SDK state. If this fails post-upgrade, update
    UPSTREAM.md and the assertions below to reflect new reality."""
    # Today: dataclass has the fields but transport doesn't wire them.
    # Mode is NOT yet a native field.
    assert HAS_NATIVE_MODE is False, (
        "HAS_NATIVE_MODE flipped to True! Update UPSTREAM.md, drop the "
        "extra_args fallback in _opts(), and remove this assertion."
    )


# ---------- disallowed_tools (gating, not pruning) --------------------------

def test_disallowed_tools_filters_tool_set():
    c = Chat(model='auto', mcp=False, skip_version_check=True,
             disallowed_tools=['Write', 'Edit', 'Bash'])
    try:
        # tool_set is the invocation set (full minus disallowed, lowercase)
        assert 'write' not in c.tool_set
        assert 'edit' not in c.tool_set
        assert 'bash' not in c.tool_set
        # Read/SQL still permitted
        assert 'read' in c.tool_set
        assert 'sql_execute' in c.tool_set
    finally:
        c.close()


# ---------- Message.tool_results (Phase 13 cross-message stitching) ---------

def test_tool_results_empty_for_message_without_tool_calls():
    from cortex_code_agent_sdk import AssistantMessage, TextBlock
    c = Chat(model='auto', mcp=False, skip_version_check=True)
    try:
        m = Message(AssistantMessage(content=[TextBlock(text='hi')], model='auto', usage=None))
        c.h.append(m)
        assert list(m.tool_results(c)) == []
    finally:
        c.close()


def test_tool_results_correlates_by_tool_use_id():
    from cortex_code_agent_sdk import (
        AssistantMessage, TextBlock, ToolUseBlock, ToolResultBlock, UserMessage,
    )
    c = Chat(model='auto', mcp=False, skip_version_check=True)
    try:
        # Build: Message with two tool calls, then UserMessage with both results
        tu1 = ToolUseBlock(id='tu_a', name='sql_execute', input={'sql': 'SELECT 1'})
        tu2 = ToolUseBlock(id='tu_b', name='read', input={'path': '/x'})
        am = AssistantMessage(
            content=[TextBlock(text='let me check'), tu1, tu2],
            model='auto', usage=None,
        )
        m = Message(am)
        c.h.append(m)
        # Subsequent UserMessage with the matching results
        result_um = UserMessage(content=[
            ToolResultBlock(tool_use_id='tu_a', content=[{'type': 'text', 'text': '1\n1'}], is_error=False),
            ToolResultBlock(tool_use_id='tu_b', content=[{'type': 'text', 'text': 'file contents'}], is_error=False),
        ])
        c.h.append(result_um)

        results = list(m.tool_results(c))
        assert len(results) == 2
        # Order matches tool_uses order
        assert results[0].metadata.get('tool_name') == 'sql_execute'
        assert results[1].metadata.get('tool_name') == 'read'
    finally:
        c.close()


def test_tool_results_stops_at_next_user_turn():
    from cortex_code_agent_sdk import (
        AssistantMessage, TextBlock, ToolUseBlock, ToolResultBlock, UserMessage,
    )
    from cocosdkagent import UserTurn
    c = Chat(model='auto', mcp=False, skip_version_check=True)
    try:
        tu = ToolUseBlock(id='tu_x', name='sql_execute', input={'sql': 'SELECT 1'})
        m = Message(AssistantMessage(content=[tu], model='auto', usage=None))
        c.h.append(m)
        # A NEW user turn before the result -- should cause tool_results to stop
        c.h.append(UserTurn(prompt='nevermind'))
        # Result that came "later" (shouldn't be matched)
        c.h.append(UserMessage(content=[
            ToolResultBlock(tool_use_id='tu_x', content=[{'type': 'text', 'text': '1'}], is_error=False),
        ]))
        results = list(m.tool_results(c))
        # Walk stops at UserTurn boundary -- result NOT picked up
        assert len(results) == 0
    finally:
        c.close()


def test_tool_results_handles_partial_results():
    """If only some tool calls have returned, the helper returns what's there
    in order, skipping missing IDs."""
    from cortex_code_agent_sdk import (
        AssistantMessage, ToolUseBlock, ToolResultBlock, UserMessage,
    )
    c = Chat(model='auto', mcp=False, skip_version_check=True)
    try:
        tu1 = ToolUseBlock(id='tu_1', name='sql_execute', input={'sql': 'SELECT 1'})
        tu2 = ToolUseBlock(id='tu_2', name='read', input={'path': '/x'})
        m = Message(AssistantMessage(content=[tu1, tu2], model='auto', usage=None))
        c.h.append(m)
        # Only first result has come back
        c.h.append(UserMessage(content=[
            ToolResultBlock(tool_use_id='tu_1', content=[{'type': 'text', 'text': '1'}], is_error=False),
        ]))
        results = list(m.tool_results(c))
        assert len(results) == 1
        assert results[0].metadata.get('tool_name') == 'sql_execute'
    finally:
        c.close()
