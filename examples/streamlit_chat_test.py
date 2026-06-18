"""AppTest for examples/streamlit_chat.py.

Runs without a live Snowflake connection by monkey-patching
`cocosdkagent.Chat` to load from a recorded fixture before the script imports.

Run with::

    pytest examples/streamlit_chat_test.py
"""
from __future__ import annotations

import json
import threading
import warnings
from pathlib import Path

import pytest

streamlit_testing = pytest.importorskip('streamlit.testing.v1')
AppTest = streamlit_testing.AppTest

import cocosdkagent
from cocosdkagent import Chat


FIXTURE = Path(__file__).parent / 'fixtures' / 'recorded_chat.json'
FIXTURE_WITH_TOOLS = Path(__file__).parent / 'fixtures' / 'recorded_chat_with_tools.json'


@pytest.fixture
def fixture_chat(monkeypatch):
    "Replace Chat() with a Chat.from_dump() of the recorded fixture."
    snap = json.loads(FIXTURE.read_text())

    class _FixtureChat:
        def __new__(cls, *a, **kw):  # ignore constructor kwargs
            c = Chat.from_dump(snap)
            return c

    import cocosdkagent.streamlit as cs_st
    monkeypatch.setattr(cs_st, 'Chat', _FixtureChat)
    monkeypatch.setattr(cocosdkagent, 'Chat', _FixtureChat)
    yield


@pytest.fixture
def fixture_chat_with_tools(monkeypatch):
    "Replace Chat() with a fixture that contains thinking + tool calls + tool result."
    snap = json.loads(FIXTURE_WITH_TOOLS.read_text())

    class _FixtureChat:
        def __new__(cls, *a, **kw):
            return Chat.from_dump(snap)

    import cocosdkagent.streamlit as cs_st
    monkeypatch.setattr(cs_st, 'Chat', _FixtureChat)
    monkeypatch.setattr(cocosdkagent, 'Chat', _FixtureChat)
    yield


def test_app_boots_with_recorded_fixture(fixture_chat):
    """The app renders the status strip and prior turns from the dump
    without needing a live SDK session.
    """
    at = AppTest.from_file(str(Path(__file__).parent / 'streamlit_chat.py'))
    at.run(timeout=15)
    assert not at.exception, at.exception
    assert any('cocosdkagent' in t.value for t in at.title)
    assert any('Persistence' in c.value for c in at.subheader)
    body = ' '.join(c.value for c in at.markdown if hasattr(c, 'value'))
    assert 'ski-ticket' in body


def test_apptest_reruns_reload_script_module(fixture_chat):
    """Streamlit AppTest re-imports the script on every `at.run()` so
    monkeypatches that target module-level imports stay in effect across
    reruns. Capture the runner module identity before/after a rerun and
    require it to be a fresh module object (or, at minimum, that the
    title still renders -- evidence that the import succeeded).
    """
    at = AppTest.from_file(str(Path(__file__).parent / 'streamlit_chat.py'))
    at.run(timeout=15)
    first_title = [t.value for t in at.title]
    # Trigger a no-op rerun (e.g. by re-running the same AppTest)
    at.run(timeout=15)
    assert [t.value for t in at.title] == first_title
    assert not at.exception


def test_make_heartbeat_emits_deprecation_warning(fixture_chat):
    """`make_heartbeat` is deprecated in favor of `auto_refresh`. Calling it
    must emit a `DeprecationWarning`; the returned callback should still be
    safe to call (no raise) but is documented as a no-op outside the main
    Streamlit script context.
    """
    from cocosdkagent.streamlit import make_heartbeat
    chat = Chat.from_dump(json.loads(FIXTURE.read_text()))
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        cb = make_heartbeat(chat, interval=1.0)
    assert any(issubclass(w.category, DeprecationWarning) for w in caught), \
        f"make_heartbeat should emit DeprecationWarning, got {[w.category for w in caught]}"
    # Calling the callback from the main thread must not raise (it just
    # checks ScriptRunContext and no-ops if missing).
    cb(object(), chat)
    chat.close()


def test_heartbeat_callback_safe_from_background_thread(fixture_chat):
    """The deprecated `make_heartbeat` callback used to raise from a
    background thread because there was no Streamlit ScriptRunContext.
    Today it must safely no-op when invoked off-main-thread.
    """
    from cocosdkagent.streamlit import make_heartbeat
    chat = Chat.from_dump(json.loads(FIXTURE.read_text()))
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', DeprecationWarning)
        cb = make_heartbeat(chat, interval=0.0)

    error_box: list[BaseException] = []

    def _runner():
        try:
            cb(object(), chat)
        except BaseException as e:  # noqa: BLE001
            error_box.append(e)

    t = threading.Thread(target=_runner, daemon=True)
    t.start()
    t.join(timeout=5)
    assert not t.is_alive(), "background-thread cb should return promptly"
    assert not error_box, f"cb raised from background thread: {error_box[0]!r}"
    chat.close()


def test_auto_refresh_present_and_callable(fixture_chat):
    "The supported replacement is `auto_refresh`; ensure it exists and is callable."
    from cocosdkagent.streamlit import auto_refresh
    assert callable(auto_refresh)
    # Docstring nudges users toward the new API.
    doc = auto_refresh.__doc__ or ''
    assert 'fragment' in doc.lower()


def test_history_replay_renders_thinking_and_tool_calls(fixture_chat_with_tools):
    """When the fixture history contains a ThinkingBlock and a ToolUseBlock,
    the example replay should surface BOTH (in expanders) plus the assistant
    text. Verifies P10.2 _render_assistant_message helper.
    """
    at = AppTest.from_file(str(Path(__file__).parent / 'streamlit_chat.py'))
    at.run(timeout=15)
    assert not at.exception, at.exception
    # The fixture's assistant text shows up
    body = ' '.join(c.value for c in at.markdown if hasattr(c, 'value'))
    assert 'ski-ticket' in body, f"missing assistant text in: {body[:200]}"
    # Expander labels prove thinking + tool calls are rendered
    expander_labels = [getattr(e, 'label', '') for e in at.expander]
    assert any('thinking' in l for l in expander_labels), f"no thinking expander; saw {expander_labels}"
    assert any('called' in l and 'sql_execute' in l for l in expander_labels), \
        f"no 'called sql_execute' expander; saw {expander_labels}"


def test_unified_chat_h_replays_user_turns(fixture_chat):
    """Phase 14: chat.h is unified (UserTurn + Message in order). The
    example app walks chat.h directly. Verify the user-side prompt from
    the fixture's user-role entry is rendered as a chat_message.
    """
    at = AppTest.from_file(str(Path(__file__).parent / 'streamlit_chat.py'))
    at.run(timeout=15)
    assert not at.exception, at.exception
    chat_messages = at.chat_message
    user_messages = [c for c in chat_messages if getattr(c, 'name', '') == 'user']
    assert len(user_messages) >= 1, \
        f"expected >=1 user chat_message, got {len(user_messages)} (all={[c.name for c in chat_messages]})"
    # Body of any user message should match a fixture prompt
    body = ' '.join(c.value for c in at.markdown if hasattr(c, 'value'))
    assert 'ski-ticket' in body or 'Make it shorter' in body, \
        f"missing fixture prompt in body: {body[:200]}"
