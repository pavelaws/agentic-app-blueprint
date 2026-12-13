"""Node registry: the catalogue of approved, reusable workflow components.

Manifests compose workflows only from registered nodes. Adding a capability means writing and
reviewing one node here; every application can then use it by name.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.config import Settings
from app.engine.manifest import Manifest
from app.engine.state import WorkflowState
from app.services.artifact_store import ArtifactStore
from app.services.audit import AuditLog
from app.services.events import EventBus
from app.services.model_router import ModelRouter


@dataclass
class NodeContext:
    """Everything a node may use. Nodes get no other access to the platform."""

    manifest: Manifest
    settings: Settings
    models: ModelRouter
    artifacts: ArtifactStore
    events: EventBus
    audit: AuditLog


NodeFn = Callable[[WorkflowState, NodeContext], dict[str, Any]]


@dataclass
class NodeDef:
    name: str
    description: str
    fn: NodeFn


_REGISTRY: dict[str, NodeDef] = {}


def register(name: str, description: str) -> Callable[[NodeFn], NodeFn]:
    def decorator(fn: NodeFn) -> NodeFn:
        if name in _REGISTRY:
            raise ValueError(f"node {name!r} registered twice")
        _REGISTRY[name] = NodeDef(name, description, fn)
        return fn

    return decorator


def get_node(name: str) -> NodeDef:
    _load_builtin_nodes()
    try:
        return _REGISTRY[name]
    except KeyError:
        raise KeyError(f"unknown workflow node {name!r}; registered: {sorted(_REGISTRY)}") from None


def list_nodes() -> list[NodeDef]:
    _load_builtin_nodes()
    return sorted(_REGISTRY.values(), key=lambda n: n.name)


def _load_builtin_nodes() -> None:
    import app.nodes  # noqa: F401  (registers nodes on import)
