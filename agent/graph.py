"""
Outer LangGraph workflow.

Nodes: load_finding -> agent -> approval_gate -> apply -> summarize

LangGraph owns: state, sequencing, checkpointing, interrupt/resume.
LangGraph never calls the LLM directly — that is the inner loop's job.
"""

import json
import operator
from typing import Annotated, Any

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, StateGraph
from langgraph.types import Command, interrupt
from pydantic import BaseModel
from typing_extensions import TypedDict

from agent.config import FINDINGS_FILE, MEMORY_FILE, ROOT
from agent.loop import AgentResult, run_agent
from agent.tools import TOOLS, dispatch


# ---------------------------------------------------------------------------
# Graph state
# ---------------------------------------------------------------------------

class GraphState(TypedDict):
    # Inputs (set by the caller)
    finding_id: str | None
    finding: dict[str, Any] | None      # inline finding, alternative to finding_id
    auto_approve: bool

    # Populated by load_finding
    finding_data: dict[str, Any] | None
    memory_notes: str

    # Populated by agent node
    agent_result: dict[str, Any] | None  # AgentResult.model_dump()
    proposed_diff: dict[str, str] | None

    # Populated by approval_gate / apply
    approved: bool | None
    approved_actions: Annotated[list[str], operator.add]

    # Final output
    status: str   # awaiting_approval | completed | rejected | error
    summary: str | None
    tool_calls: Annotated[list[dict[str, Any]], operator.add]


# ---------------------------------------------------------------------------
# Nodes
# ---------------------------------------------------------------------------

def load_finding(state: GraphState) -> dict[str, Any]:
    """Resolve the finding and load memory notes into state."""
    finding_data: dict[str, Any] | None = state.get("finding")

    if finding_data is None:
        finding_id = state.get("finding_id")
        findings: list[dict[str, Any]] = json.loads(FINDINGS_FILE.read_text())
        finding_data = next((f for f in findings if f["id"] == finding_id), None)
        if finding_data is None:
            return {
                "finding_data": None,
                "memory_notes": "",
                "status": "error",
                "summary": f"Finding '{finding_id}' not found.",
            }

    memory: dict[str, Any] = json.loads(MEMORY_FILE.read_text())
    conventions = "\n".join(f"- {c}" for c in memory.get("conventions", []))
    notes = "\n".join(f"- {n}" for n in memory.get("notes", []))
    memory_notes = "\n".join(filter(None, [conventions, notes]))

    return {
        "finding_data": finding_data,
        "memory_notes": memory_notes,
        "status": "running",
    }


def agent(state: GraphState) -> dict[str, Any]:
    """Call the inner loop once and store the result in state."""
    finding = state["finding_data"]
    if finding is None:
        return {"status": "error", "summary": "No finding data to process."}

    context = {
        "finding": json.dumps(finding, indent=2),
        "memory_notes": state.get("memory_notes", ""),
    }
    task = (
        f"Analyse finding {finding.get('id', 'unknown')} "
        f"({finding.get('rule', '')}) in {finding.get('file', '')} "
        f"and propose a fix."
    )

    result: AgentResult = run_agent(
        task=task,
        context=context,
        tools=TOOLS,
    )

    return {
        "agent_result": result.model_dump(),
        "proposed_diff": result.proposed_diff,
        "tool_calls": [tc.model_dump() for tc in result.tool_calls],
        "status": "awaiting_approval" if result.proposed_diff else result.stop_reason,
    }


def approval_gate(state: GraphState) -> dict[str, Any]:
    """Interrupt for human approval, or auto-approve if requested."""
    if state.get("auto_approve"):
        return {"approved": True}

    # Pause execution here — the API's /approve endpoint resumes with Command(resume=...)
    decision: dict[str, Any] = interrupt({
        "proposed_diff": state.get("proposed_diff"),
        "finding": state.get("finding_data"),
    })
    return {"approved": decision.get("approved", False)}


def apply(state: GraphState) -> dict[str, Any]:
    """Apply the approved fix. Called by the graph, not by the model."""
    diff = state.get("proposed_diff")
    if not diff:
        return {"status": "error", "summary": "No proposed diff to apply."}

    result = dispatch("apply_fix", {"file": diff["file"], "diff": diff["diff"]})
    return {
        "approved_actions": [result],
        "status": "completed",
    }


def summarize(state: GraphState) -> dict[str, Any]:
    """Build the final human-readable summary."""
    agent_result = state.get("agent_result") or {}
    finding = state.get("finding_data") or {}
    status = state.get("status", "unknown")

    if status == "completed":
        diff = state.get("proposed_diff", {})
        summary = (
            f"Finding {finding.get('id')} resolved. "
            f"Fix applied to {diff.get('file', 'unknown')}."
        )
    elif status == "rejected":
        summary = f"Finding {finding.get('id')} fix was rejected. No changes made."
    else:
        summary = agent_result.get("final_text") or "Agent completed without a summary."

    return {"summary": summary}


# ---------------------------------------------------------------------------
# Routing
# ---------------------------------------------------------------------------

def _route_after_approval(state: GraphState) -> str:
    if state.get("approved"):
        return "apply"
    return "summarize_rejected"


# ---------------------------------------------------------------------------
# Graph assembly
# ---------------------------------------------------------------------------

def build_graph(db_path: str | None = None) -> tuple[Any, Any]:
    """Build and compile the workflow graph.

    Returns (graph, checkpointer). The checkpointer must stay open for the
    lifetime of the graph (it holds the SQLite connection).
    """
    import sqlite3

    resolved_path = db_path or str(ROOT / "checkpoints.db")
    conn = sqlite3.connect(resolved_path, check_same_thread=False)
    checkpointer = SqliteSaver(conn)

    workflow = StateGraph(GraphState)

    workflow.add_node("load_finding", load_finding)
    workflow.add_node("agent", agent)
    workflow.add_node("approval_gate", approval_gate)
    workflow.add_node("apply", apply)
    workflow.add_node("summarize", summarize)

    workflow.set_entry_point("load_finding")
    workflow.add_edge("load_finding", "agent")
    workflow.add_edge("agent", "approval_gate")
    workflow.add_conditional_edges(
        "approval_gate",
        _route_after_approval,
        {
            "apply": "apply",
            "summarize_rejected": "summarize",
        },
    )
    workflow.add_edge("apply", "summarize")
    workflow.add_edge("summarize", END)

    graph = workflow.compile(checkpointer=checkpointer)

    return graph, checkpointer
