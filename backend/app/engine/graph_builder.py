"""Builds a validated LangGraph workflow from a manifest and the node registry.

Each node is wrapped with the cross-cutting concerns every node needs: an OpenTelemetry span,
progress events for the UI, and audit records. Nodes themselves stay pure business logic.
"""

from __future__ import annotations

from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.errors import GraphInterrupt
from langgraph.graph import END, START, StateGraph

from app.engine.registry import NodeContext, NodeDef, get_node
from app.engine.state import WorkflowState
from app.observability import tracer


def _wrap(node: NodeDef, ctx: NodeContext):
    def run(state: WorkflowState) -> dict[str, Any]:
        sid = state["session_id"]
        with tracer().start_as_current_span(f"node {node.name}") as span:
            span.set_attribute("app.id", ctx.manifest.id)
            span.set_attribute("app.version", ctx.manifest.application.version)
            span.set_attribute("app.session_id", sid)
            span.set_attribute("app.node", node.name)
            ctx.events.publish(sid, "node_started", node=node.name)
            try:
                update = node.fn(state, ctx)
            except GraphInterrupt:
                # Human-in-the-loop pause, not a failure. Re-raise for LangGraph to checkpoint.
                ctx.events.publish(sid, "awaiting_review", node=node.name)
                raise
            except Exception as exc:
                span.record_exception(exc)
                ctx.events.publish(sid, "node_failed", node=node.name, error=str(exc))
                ctx.audit.record(sid, "node_failed", node=node.name, error=str(exc))
                raise
            ctx.events.publish(sid, "node_completed", node=node.name)
            ctx.audit.record(sid, "node_completed", node=node.name, keys=sorted(update))
            return update

    run.__name__ = f"node_{node.name}"
    return run


def build_graph(ctx: NodeContext, checkpointer: BaseCheckpointSaver | None):
    names = ctx.manifest.workflow.nodes
    graph = StateGraph(WorkflowState)
    for name in names:
        graph.add_node(name, _wrap(get_node(name), ctx))

    graph.add_edge(START, names[0])
    for a, b in zip(names, names[1:], strict=False):
        graph.add_edge(a, b)
    graph.add_edge(names[-1], END)
    return graph.compile(checkpointer=checkpointer)
