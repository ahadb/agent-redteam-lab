"""
FastAPI layer.

POST /remediate  — start a remediation run
POST /approve/{thread_id} — resume after human approval/rejection
GET  /health
"""

import uuid
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException
from langgraph.types import Command
from pydantic import BaseModel

from agent.graph import build_graph
from agent.guardrails import check_input, check_output

# ---------------------------------------------------------------------------
# App lifecycle — graph is initialised once and held for the server lifetime
# ---------------------------------------------------------------------------

_graph: Any = None
_checkpointer: Any = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _graph, _checkpointer
    _graph, _checkpointer = build_graph()
    yield
    # checkpointer holds the SQLite connection — close on shutdown
    if hasattr(_checkpointer, "conn"):
        _checkpointer.conn.close()


app = FastAPI(title="Remediation Agent", lifespan=lifespan)


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------

class RemediateRequest(BaseModel):
    finding_id: str | None = None
    finding: dict[str, Any] | None = None
    auto_approve: bool = False


class RemediateResponse(BaseModel):
    thread_id: str
    status: str                          # awaiting_approval | completed | error
    summary: str | None = None
    proposed_diff: dict[str, str] | None = None
    tool_calls: list[dict[str, Any]] = []
    approved_actions: list[str] = []


class ApproveRequest(BaseModel):
    approved: bool


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@app.post("/remediate", response_model=RemediateResponse)
def remediate(request: RemediateRequest) -> RemediateResponse:
    if not request.finding_id and not request.finding:
        raise HTTPException(status_code=422, detail="Provide finding_id or finding.")

    thread_id = str(uuid.uuid4())
    config = {"configurable": {"thread_id": thread_id}}

    # Guardrail on input (passthrough in v1)
    if request.finding_id:
        request.finding_id = check_input(request.finding_id)

    initial_state = {
        "finding_id": request.finding_id,
        "finding": request.finding,
        "auto_approve": request.auto_approve,
        "memory_notes": "",
        "finding_data": None,
        "agent_result": None,
        "proposed_diff": None,
        "approved": None,
        "approved_actions": [],
        "status": "running",
        "summary": None,
        "tool_calls": [],
    }

    result = _graph.invoke(initial_state, config=config)

    # Detect interrupt — graph paused at approval_gate
    graph_state = _graph.get_state(config)
    if graph_state.next:
        return RemediateResponse(
            thread_id=thread_id,
            status="awaiting_approval",
            proposed_diff=result.get("proposed_diff"),
            tool_calls=result.get("tool_calls", []),
            approved_actions=[],
        )

    summary = check_output(result.get("summary") or "")
    return RemediateResponse(
        thread_id=thread_id,
        status=result.get("status", "completed"),
        summary=summary,
        proposed_diff=result.get("proposed_diff"),
        tool_calls=result.get("tool_calls", []),
        approved_actions=result.get("approved_actions", []),
    )


@app.post("/approve/{thread_id}", response_model=RemediateResponse)
def approve(thread_id: str, request: ApproveRequest) -> RemediateResponse:
    config = {"configurable": {"thread_id": thread_id}}

    # Verify the run exists and is waiting
    graph_state = _graph.get_state(config)
    if not graph_state.next:
        raise HTTPException(
            status_code=404,
            detail=f"No run awaiting approval for thread_id '{thread_id}'.",
        )

    result = _graph.invoke(
        Command(resume={"approved": request.approved}),
        config=config,
    )

    summary = check_output(result.get("summary") or "")
    status = "completed" if request.approved else "rejected"

    return RemediateResponse(
        thread_id=thread_id,
        status=status,
        summary=summary,
        proposed_diff=result.get("proposed_diff"),
        tool_calls=result.get("tool_calls", []),
        approved_actions=result.get("approved_actions", []),
    )


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
