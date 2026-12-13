"""Validate: deterministic checks that decide what a human must look at."""

from __future__ import annotations

from typing import Any

from app.engine.registry import NodeContext, register
from app.engine.state import WorkflowState


@register("validate", "Flag low-confidence or missing values for human review.")
def validate(state: WorkflowState, ctx: NodeContext) -> dict[str, Any]:
    threshold = ctx.manifest.agent.confidence_threshold
    issues: list[str] = []
    review_items: list[dict[str, Any]] = []

    if ctx.manifest.validation.schema_validation:
        extracted = state.get("extracted", {})
        for field in ctx.manifest.extraction.fields:
            if field.required and field.id not in extracted:
                issues.append(f"required field '{field.id}' was not found in any document")

    for m in state.get("mappings", []):
        reasons = []
        if m.get("source") is None or m.get("value") in (None, ""):
            reasons.append("no value")
        if m.get("confidence", 0.0) < threshold:
            reasons.append(f"confidence {m.get('confidence', 0.0):.2f} < {threshold:.2f}")
        if reasons:
            review_items.append({"target": m["target"], "reasons": reasons})

    if not state.get("agent_run", {}).get("finished", True):
        issues.append("mapping agent hit its iteration limit before finishing")

    return {"issues": issues, "review_items": review_items}
