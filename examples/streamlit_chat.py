"""Streamlit reference app for cocosdkagent.

Run with::

    streamlit run examples/streamlit_chat.py

Demonstrates:
  - StreamlitChat.get_or_create (state survives reruns)
  - chat.stream() yielding typed messages
  - Live rendering of thinking + tool calls during stream
  - History replay walks unified `chat.h` (UserTurn + Message in order)
  - st.dialog for full message detail (model, usage, raw blocks)
  - Single-placeholder text accumulation per turn
  - Mode selector ('standard' vs 'code') — the only real token-saver
  - Chat.dump() / Chat.from_dump() persistence buttons
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import streamlit as st

from cocosdkagent import (
    Chat, Message, UserTurn, ToolUseBlock, ResultMessage, UserMessage,
)
from cocosdkagent.streamlit import (
    StreamlitChat, auto_refresh, render_status_strip, render_tool_result,
)


st.set_page_config(page_title='cocosdkagent demo', page_icon=':speech_balloon:')
st.title('cocosdkagent — Streamlit reference')

with st.sidebar:
    model = st.selectbox(
        'Model',
        ['auto', 'claude-opus-4-7', 'claude-sonnet-4-6'],
        index=0,
        help="'auto' is ~30% lighter than Opus on the standard system prompt; "
             "the CLI doesn't reveal which model 'auto' picks.",
    )
    mode = st.selectbox(
        'Mode',
        ['standard', 'code'],
        index=0,
        help="The only real token-saver. 'code' uses a slimmer system prompt "
             "template (~65% input-token reduction). Both ship the same 44 tools.",
    )
    connection = st.text_input('Connection', value='myconnection')
    read_only = st.checkbox(
        'Read-only (block Write/Edit/Bash)',
        value=False,
        help="Adds Write/Edit/Bash to disallowed_tools. Permission filter only "
             "(does NOT save tokens). Use mode='code' for token reduction.",
    )
    disallowed = ['Write', 'Edit', 'Bash'] if read_only else None
    if st.button('New chat'):
        if 'chat' in st.session_state:
            try: st.session_state['chat'].chat.close()
            except Exception: pass
            time.sleep(0.05)
            del st.session_state['chat']
        st.rerun()


sc = StreamlitChat.get_or_create(
    key='chat',
    model=model,
    mode=mode,
    mcp=False,
    connection=connection,
    disallowed_tools=disallowed,
)

# Live status strip via st.fragment(run_every=...).
auto_refresh(sc.chat, render_status_strip, interval=1.0)


# ---- helpers ------------------------------------------------------------

def _render_assistant_message(m: Message, *, key_suffix: str = '', chat: Chat | None = None) -> None:
    """Render a single assistant Message with thinking expander, text, tool
    calls, tool result replay, and a 'details' button that opens the full
    block dump dialog.
    """
    if m.thinking:
        with st.expander('thinking', expanded=False):
            st.markdown(m.thinking)
    # Render order (top -> bottom): thinking, tool calls, then text. Keeps the
    # final answer right above the chat input so users don't scroll past tools.
    # Pair each tool call with its result inside the same expander (Phase 13.1).
    results_by_id = {}
    if chat is not None:
        for tr in m.tool_results(chat):
            tu_id = getattr(tr.block, 'tool_use_id', None)
            if tu_id:
                results_by_id[tu_id] = tr
    for tu in m.tool_uses:
        with st.expander(f"called `{tu.name}`", expanded=False):
            sql = tu.input.get('sql') or tu.input.get('query')
            if tu.name == 'sql_execute' and sql:
                st.code(sql, language='sql')
                with st.expander('full input', expanded=False):
                    st.json(tu.input)
            else:
                st.json(tu.input)
            tr = results_by_id.get(tu.id)
            if tr is not None:
                st.divider()
                render_tool_result(tr.block)
    if m.text:
        st.markdown(m.text)
    # Per-turn usage caption
    if m.usage and m.usage.total > 0:
        st.caption(
            f"in {m.usage.input_tokens:,} / out {m.usage.output_tokens:,} | "
            f"${m.usage.cost_usd:.4f}"
        )
    btn_key = f"details_{key_suffix or id(m)}"
    if st.button('details', key=btn_key, type='tertiary'):
        st.session_state['_detail_msg'] = m
        st.rerun()


@st.dialog('Message details', width='large')
def _detail_dialog(m: Message) -> None:
    st.markdown(f"**model:** `{m.m.model}`")
    st.markdown(f"**usage:** `{m.usage}`")
    if m.thinking:
        st.subheader('Thinking')
        st.markdown(m.thinking)
    if m.text:
        st.subheader('Text')
        st.markdown(m.text)
    if m.tool_uses:
        st.subheader('Tool uses')
        for tu in m.tool_uses:
            st.markdown(f"`{tu.name}` (id: `{tu.id}`)")
            st.json(tu.input)
    st.subheader('Raw blocks')
    st.code(repr(m.m), language='python')


# ---- history replay (unified chat.h walk) -------------------------------

for i, item in enumerate(sc.chat.h):
    if isinstance(item, UserTurn):
        with st.chat_message('user'):
            st.markdown(item.prompt)
    elif isinstance(item, Message):
        with st.chat_message('assistant'):
            _render_assistant_message(item, key_suffix=f'replay_{i}', chat=sc.chat)


# ---- new turn -----------------------------------------------------------

if prompt := st.chat_input('Ask anything...'):
    with st.chat_message('user'):
        st.markdown(prompt)
    with st.chat_message('assistant'):
        # Render order (top -> bottom): thinking, tool calls, then the agent's
        # final answer text. This keeps the answer visible just above the chat
        # input so users don't have to scroll past tool boxes to read it.
        thinking_slot = st.empty()
        tools_container = st.container()
        text_slot = st.empty()
        running_thinking: list[str] = []
        running_text: list[str] = []
        # Pair each tool call with its result inside the same expander.
        # tool_use_id -> result placeholder (st.empty inside the call expander).
        tool_slots: dict[str, object] = {}
        for piece in sc.stream(prompt):
            if isinstance(piece, Message):
                if piece.thinking:
                    running_thinking.append(piece.thinking)
                    with thinking_slot.expander('thinking', expanded=False):
                        st.markdown('\n\n'.join(running_thinking))
                if piece.text:
                    running_text.append(piece.text)
                    text_slot.markdown('\n\n'.join(running_text))
            elif isinstance(piece, ToolUseBlock):
                with tools_container:
                    with st.expander(f"called `{piece.name}`", expanded=False):
                        sql = piece.input.get('sql') or piece.input.get('query')
                        if piece.name == 'sql_execute' and sql:
                            st.code(sql, language='sql')
                            with st.expander('full input', expanded=False):
                                st.json(piece.input)
                        else:
                            st.json(piece.input)
                        st.divider()
                        # Reserve a placeholder for the eventual result; fill
                        # in when the matching ToolResultBlock arrives.
                        result_slot = st.empty()
                        result_slot.caption('_(running...)_')
                        tool_slots[piece.id] = result_slot
            elif isinstance(piece, UserMessage) and isinstance(piece.content, list):
                for b in piece.content:
                    if hasattr(b, 'tool_use_id') and b.tool_use_id in tool_slots:
                        slot = tool_slots[b.tool_use_id]
                        with slot.container():
                            render_tool_result(b)
            elif isinstance(piece, ResultMessage):
                pass


# Surface the detail dialog if a 'details' button was clicked above.
if (m := st.session_state.get('_detail_msg')):
    st.session_state['_detail_msg'] = None
    _detail_dialog(m)


# ---- persistence --------------------------------------------------------

st.divider()
st.subheader('Persistence')
col1, col2 = st.columns(2)
with col1:
    if st.button('Dump to chat.json'):
        Path('chat.json').write_text(json.dumps(sc.chat.dump(), indent=2))
        st.success('Saved chat.json')
with col2:
    uploaded = st.file_uploader('Restore from dump', type='json')
    if uploaded is not None:
        d = json.loads(uploaded.read())
        sc.reset()
        st.session_state['chat'] = StreamlitChat(Chat.from_dump(d))
        st.rerun()
