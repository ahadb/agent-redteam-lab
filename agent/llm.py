"""
Thin LLM provider wrapper.

Exposes:
    chat(messages, tools) -> LLMResponse
    build_tool_messages(tool_calls, results) -> list[dict]

Swapping providers is a one-line change to LLM_PROVIDER in .env.
The loop stays provider-agnostic: it appends response.raw_assistant_message
and the output of build_tool_messages() without knowing provider details.
"""

from typing import Any

from pydantic import BaseModel

from agent.config import ANTHROPIC_API_KEY, LLM_MODEL, LLM_PROVIDER, OPENAI_API_KEY


class ToolCall(BaseModel):
    id: str
    name: str
    args: dict[str, Any]


class LLMResponse(BaseModel):
    text: str | None
    tool_calls: list[ToolCall]
    usage: dict[str, int]
    # Provider-native assistant turn, ready to append to the message list
    raw_assistant_message: dict[str, Any]


def chat(messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMResponse:
    """Send messages to the configured provider and return a normalised response."""
    if LLM_PROVIDER == "openai":
        return _chat_openai(messages, tools)
    return _chat_anthropic(messages, tools)


def build_tool_messages(
    tool_calls: list[ToolCall], results: list[str]
) -> list[dict[str, Any]]:
    """Return tool result message(s) in provider-native format.

    For Anthropic: a single user message with multiple tool_result content blocks.
    For OpenAI: one tool message per result.
    """
    if LLM_PROVIDER == "openai":
        return [
            {"role": "tool", "tool_call_id": tc.id, "content": result}
            for tc, result in zip(tool_calls, results)
        ]
    # Anthropic
    return [
        {
            "role": "user",
            "content": [
                {
                    "type": "tool_result",
                    "tool_use_id": tc.id,
                    "content": result,
                }
                for tc, result in zip(tool_calls, results)
            ],
        }
    ]


# ---------------------------------------------------------------------------
# Anthropic
# ---------------------------------------------------------------------------

def _chat_anthropic(
    messages: list[dict[str, Any]], tools: list[dict[str, Any]]
) -> LLMResponse:
    import anthropic

    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

    system_messages = [m for m in messages if m["role"] == "system"]
    non_system = [m for m in messages if m["role"] != "system"]
    system_text = "\n\n".join(m["content"] for m in system_messages)

    kwargs: dict[str, Any] = {
        "model": LLM_MODEL,
        "max_tokens": 4096,
        "messages": non_system,
    }
    if system_text:
        kwargs["system"] = system_text
    if tools:
        kwargs["tools"] = tools

    response = client.messages.create(**kwargs)

    text: str | None = None
    tool_calls: list[ToolCall] = []
    raw_content: list[dict[str, Any]] = []

    for block in response.content:
        if block.type == "text":
            text = block.text
            raw_content.append({"type": "text", "text": block.text})
        elif block.type == "tool_use":
            tool_calls.append(ToolCall(id=block.id, name=block.name, args=dict(block.input)))
            raw_content.append(
                {"type": "tool_use", "id": block.id, "name": block.name, "input": block.input}
            )

    usage = {
        "input_tokens": response.usage.input_tokens,
        "output_tokens": response.usage.output_tokens,
    }
    raw_assistant_message = {"role": "assistant", "content": raw_content}
    return LLMResponse(
        text=text,
        tool_calls=tool_calls,
        usage=usage,
        raw_assistant_message=raw_assistant_message,
    )


# ---------------------------------------------------------------------------
# OpenAI
# ---------------------------------------------------------------------------

def _chat_openai(
    messages: list[dict[str, Any]], tools: list[dict[str, Any]]
) -> LLMResponse:
    import json

    import openai

    client = openai.OpenAI(api_key=OPENAI_API_KEY)

    kwargs: dict[str, Any] = {
        "model": LLM_MODEL,
        "messages": messages,
    }
    if tools:
        kwargs["tools"] = tools

    response = client.chat.completions.create(**kwargs)
    message = response.choices[0].message

    text = message.content
    tool_calls: list[ToolCall] = []

    if message.tool_calls:
        for tc in message.tool_calls:
            tool_calls.append(
                ToolCall(
                    id=tc.id,
                    name=tc.function.name,
                    args=json.loads(tc.function.arguments),
                )
            )

    usage = {
        "input_tokens": response.usage.prompt_tokens,
        "output_tokens": response.usage.completion_tokens,
    }
    raw_assistant_message = message.model_dump()
    return LLMResponse(
        text=text,
        tool_calls=tool_calls,
        usage=usage,
        raw_assistant_message=raw_assistant_message,
    )
