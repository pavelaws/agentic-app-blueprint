"""Semantic mapping: a bounded ReAct agent decides which source value fills each target field.

This is the one genuinely agentic step. Its output is a proposal with a confidence per target;
it never writes the document. Validation and human review decide what is accepted.
"""

from __future__ import annotations

from typing import Any

from app.agents.react import Tool, run_react
from app.engine.registry import NodeContext, register
from app.engine.state import Mapping, WorkflowState

SYSTEM = (
    "You are a careful mapping agent. You map source data to target fields of an output "
    "document. Use the tools to inspect data. Give a calibrated confidence between 0 and 1. "
    "If no source fits a target, propose source null with confidence 0."
)


def build_sources(state: WorkflowState) -> dict[str, Any]:
    """Flatten extracted fields and table columns into named sources."""
    sources: dict[str, Any] = {k: v.get("value") for k, v in state.get("extracted", {}).items()}
    for input_id, table in state.get("tables", {}).items():
        for i, column in enumerate(table["columns"]):
            values = [str(row[i]) for row in table["rows"] if i < len(row) and str(row[i]) != ""]
            sources[f"{input_id}.{column}"] = values[0] if len(values) == 1 else ", ".join(values)
    return sources


@register("semantic_mapping", "Bounded ReAct agent that maps sources to target fields.")
def semantic_mapping(state: WorkflowState, ctx: NodeContext) -> dict[str, Any]:
    targets = state["targets"]
    sources = build_sources(state)
    proposals: dict[str, Mapping] = {}

    def propose(args: dict[str, Any]) -> str:
        target, source = args.get("target"), args.get("source")
        if target not in targets:
            return f"error: {target!r} is not a target"
        if source is not None and source not in sources:
            return f"error: {source!r} is not a source"
        proposals[target] = {
            "target": target,
            "source": source,
            "value": sources.get(source) if source else None,
            "confidence": float(args.get("confidence", 0.0)),
            "rationale": str(args.get("rationale", "")),
            "status": "proposed",
        }
        return f"recorded {target} <- {source}"

    tools = [
        Tool("list_targets", "List the target fields to fill.", lambda _: targets),
        Tool(
            "list_sources",
            "List source names with a short preview of each value.",
            lambda _: {k: str(v)[:80] for k, v in sources.items()},
        ),
        Tool(
            "inspect_source",
            'Full value of one source. input: {"name": "..."}',
            lambda a: sources.get(a.get("name"), "error: unknown source"),
        ),
        Tool(
            "propose",
            'Record a mapping. input: {"target", "source" (or null), "confidence", "rationale"}',
            propose,
        ),
    ]

    role = ctx.models.role_for("semantic_mapping", "primary")
    agent_spec = ctx.manifest.agent

    def call_model(prompt: str, context: dict[str, Any]) -> str:
        return ctx.models.complete(
            session_id=state["session_id"],
            node="semantic_mapping",
            task="react_step",
            system=SYSTEM,
            prompt=prompt,
            role=role,
            context=context,
        )

    result = run_react(
        call_model=call_model,
        instructions=ctx.manifest.prompt(agent_spec.prompt),
        tools=tools,
        max_iterations=agent_spec.max_iterations,
        step_context=lambda history: {
            "history": history,
            "targets": targets,
            "sources": list(sources),
            "proposals": list(proposals.values()),
        },
    )

    # Every target gets a row, even if the agent ran out of iterations before reaching it.
    mappings: list[Mapping] = [
        proposals.get(
            t,
            {
                "target": t,
                "source": None,
                "value": None,
                "confidence": 0.0,
                "rationale": "not mapped by agent",
                "status": "proposed",
            },
        )
        for t in targets
    ]
    agent_run = {"finished": result.finished, "iterations": result.iterations}
    ctx.artifacts.put_json(
        f"sessions/{state['session_id']}/intermediate/mapping.json",
        {"agent_run": agent_run, "history": result.history, "mappings": mappings},
    )
    return {"mappings": mappings, "agent_run": agent_run}
