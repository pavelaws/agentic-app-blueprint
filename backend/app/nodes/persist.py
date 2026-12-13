"""Persist: write the run summary so the result is reconstructable without the checkpointer."""

from __future__ import annotations

from typing import Any

from app.engine.registry import NodeContext, register
from app.engine.state import WorkflowState


@register("persist", "Store the run summary and close the audit trail.")
def persist(state: WorkflowState, ctx: NodeContext) -> dict[str, Any]:
    sid = state["session_id"]
    summary = {
        "session_id": sid,
        "application": ctx.manifest.application.model_dump(),
        "user": state.get("user"),
        "rejected": bool(state.get("rejected")),
        "output_key": state.get("output_key"),
        "mappings": state.get("mappings", []),
        "issues": state.get("issues", []),
        "decision": state.get("decision", {}),
        "agent_run": state.get("agent_run", {}),
    }
    ctx.artifacts.put_json(f"sessions/{sid}/result.json", summary)
    ctx.audit.record(
        sid, "run_completed", rejected=summary["rejected"], output_key=summary["output_key"]
    )
    return {}
