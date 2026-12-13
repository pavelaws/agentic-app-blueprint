"""Human review: pause the workflow (LangGraph interrupt) until a person approves or edits.

The run is checkpointed while paused, so it survives restarts (with the postgres checkpointer)
and can be resumed by any instance. Nothing is generated until a decision is recorded.
"""

from __future__ import annotations

from typing import Any

from langgraph.types import interrupt

from app.engine.registry import NodeContext, register
from app.engine.state import WorkflowState


@register("human_review", "Pause for human approval of flagged (or all) mappings.")
def human_review(state: WorkflowState, ctx: NodeContext) -> dict[str, Any]:
    policy = ctx.manifest.validation.human_approval
    review_items = state.get("review_items", [])
    needs_review = policy == "required" or (
        policy == "on_low_confidence" and (review_items or state.get("issues"))
    )
    mappings = [dict(m) for m in state.get("mappings", [])]

    if not needs_review:
        for m in mappings:
            m["status"] = "approved"
        return {"mappings": mappings, "decision": {"approved": True, "auto": True}}

    # Everything before interrupt() runs again on resume, so keep it free of side effects.
    decision = interrupt(
        {
            "review_items": review_items,
            "issues": state.get("issues", []),
            "mappings": mappings,
            "confidence_threshold": ctx.manifest.agent.confidence_threshold,
        }
    )
    if not isinstance(decision, dict) or "approved" not in decision:
        raise ValueError("review decision must be an object with an 'approved' flag")

    edits: dict[str, Any] = decision.get("edits") or {}
    for m in mappings:
        if m["target"] in edits:
            m["value"] = edits[m["target"]]
            m["status"] = "edited"
        else:
            m["status"] = "approved" if decision["approved"] else "rejected"

    ctx.audit.record(
        state["session_id"],
        "review_decision",
        reviewer=decision.get("reviewer", state.get("user")),
        approved=bool(decision["approved"]),
        edits=edits,
        comment=decision.get("comment", ""),
    )
    return {"mappings": mappings, "decision": decision, "rejected": not decision["approved"]}
