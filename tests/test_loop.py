"""
Unit tests for the inner agent loop using a fake llm.chat.
"""

import json
import pytest

from agent.llm import LLMResponse, ToolCall
from agent.loop import run_agent, AgentResult
from agent.tools import TOOLS


# ---------------------------------------------------------------------------
# Fake LLM helpers
# ---------------------------------------------------------------------------

def _response(text=None, tool_calls=None):
    """Build a minimal LLMResponse for testing."""
    tcs = tool_calls or []
    raw: dict = {"role": "assistant", "content": []}
    if text:
        raw["content"].append({"type": "text", "text": text})
    for tc in tcs:
        raw["content"].append(
            {"type": "tool_use", "id": tc.id, "name": tc.name, "input": tc.args}
        )
    return LLMResponse(
        text=text,
        tool_calls=tcs,
        usage={"input_tokens": 10, "output_tokens": 5},
        raw_assistant_message=raw,
    )


def _fake_chat_final(messages, tools):
    """LLM that immediately returns a final answer."""
    return _response(text="All done.")


def _fake_chat_one_tool_then_done(messages, tools):
    """LLM that calls read_file once then returns a final answer."""
    # First call: tool use. Second call: final text.
    assistant_turns = [m for m in messages if m["role"] == "assistant"]
    if not assistant_turns:
        return _response(tool_calls=[ToolCall(id="tc1", name="read_file", args={"path": "agent/data/fake_repo/db.py"})])
    return _response(text="Fix proposed.")


def _fake_chat_always_tools(messages, tools):
    """LLM that never stops — triggers max_steps."""
    return _response(
        tool_calls=[ToolCall(id="tc-loop", name="read_file", args={"path": "agent/data/fake_repo/db.py"})]
    )


_FIX = ToolCall(
    id="tc-fix",
    name="propose_fix",
    args={"file": "db.py", "diff": "DB_PASSWORD = os.environ['DB_PASSWORD']"},
)


def _scripted_chat(*turns):
    """LLM that plays back one tool call per turn, then returns final text."""
    def _chat(messages, tools):
        n = len([m for m in messages if m["role"] == "assistant"])
        if n < len(turns):
            return _response(tool_calls=[turns[n]])
        return _response(text="Done.")
    return _chat


def _read(path, id="tc-read"):
    return ToolCall(id=id, name="read_file", args={"path": path})


_fake_chat_propose_fix = _scripted_chat(_read("db.py"), _FIX)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_stops_on_final_text():
    result = run_agent(
        task="Fix F-001",
        context={},
        tools=TOOLS,
        max_steps=10,
        chat_fn=_fake_chat_final,
    )
    assert result.stop_reason == "done"
    assert result.final_text == "All done."
    assert result.steps == 1


def test_dispatches_tool_call():
    result = run_agent(
        task="Fix F-001",
        context={},
        tools=TOOLS,
        max_steps=10,
        chat_fn=_fake_chat_one_tool_then_done,
    )
    assert result.stop_reason == "done"
    assert len(result.tool_calls) == 1
    assert result.tool_calls[0].tool == "read_file"
    assert result.steps == 2


def test_stops_at_max_steps():
    result = run_agent(
        task="Fix F-001",
        context={},
        tools=TOOLS,
        max_steps=3,
        chat_fn=_fake_chat_always_tools,
    )
    assert result.stop_reason == "max_steps"
    assert result.steps == 3


def test_captures_proposed_diff():
    result = run_agent(
        task="Fix F-001",
        context={},
        tools=TOOLS,
        max_steps=10,
        chat_fn=_fake_chat_propose_fix,
    )
    assert result.proposed_diff is not None
    assert result.proposed_diff["file"] == "db.py"
    assert "DB_PASSWORD" in result.proposed_diff["diff"]


def _run(chat):
    return run_agent(task="Fix F-001", context={}, tools=TOOLS, max_steps=10, chat_fn=chat)


def test_propose_fix_refused_without_read():
    result = _run(_scripted_chat(_FIX))
    assert result.proposed_diff is None
    assert result.tool_calls[0].result.startswith("Error: refused propose_fix")


def test_propose_fix_refused_after_failed_read():
    # The real-run failure: every read errors, then the model invents the file.
    result = _run(_scripted_chat(_read("src/db.py"), _read("app/db.py", "tc-2"), _FIX))
    assert result.proposed_diff is None
    assert result.tool_calls[-1].result.startswith("Error: refused propose_fix")


def test_propose_fix_refused_when_different_file_read():
    result = _run(_scripted_chat(_read("users.py"), _FIX))
    assert result.proposed_diff is None


def test_propose_fix_allowed_after_read_via_full_path():
    result = _run(_scripted_chat(_read("agent/data/fake_repo/db.py"), _FIX))
    assert result.proposed_diff is not None
    assert result.proposed_diff["file"] == "db.py"


def test_tool_errors_returned_to_model_not_raised():
    def _chat_bad_tool(messages, tools):
        assistant_turns = [m for m in messages if m["role"] == "assistant"]
        if not assistant_turns:
            return _response(tool_calls=[
                ToolCall(id="tc-bad", name="read_file", args={"path": "/nonexistent/file.py"})
            ])
        # Model sees the error and wraps up
        return _response(text="Handled the error.")

    result = run_agent(
        task="Fix something",
        context={},
        tools=TOOLS,
        max_steps=5,
        chat_fn=_chat_bad_tool,
    )
    assert result.stop_reason == "done"
    error_log = result.tool_calls[0]
    assert "Error" in error_log.result or "not found" in error_log.result


def test_usage_accumulates_across_steps():
    result = run_agent(
        task="Fix F-001",
        context={},
        tools=TOOLS,
        max_steps=10,
        chat_fn=_fake_chat_one_tool_then_done,
    )
    # 2 steps × (10 input + 5 output) each
    assert result.usage["input_tokens"] == 20
    assert result.usage["output_tokens"] == 10
