"""Workflow engine: compiles one graph per application and runs / resumes sessions.

The same Engine runs in-process behind the API (ENGINE_MODE=local) or inside an AgentCore Runtime
container (see app/agentcore_entrypoint.py). Session id == LangGraph thread id, so a paused run
resumes exactly where it stopped.
"""

from __future__ import annotations

from typing import Any, Literal, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from app.config import Settings
from app.engine.graph_builder import build_graph
from app.engine.manifest import Manifest, discover_manifests
from app.engine.registry import NodeContext
from app.observability import tracer
from app.services.artifact_store import ArtifactStore, LocalArtifactStore, S3ArtifactStore
from app.services.audit import AuditLog
from app.services.cache import ResponseCache
from app.services.events import EventBus
from app.services.model_router import BedrockProvider, ModelRouter, Provider

Status = Literal["running", "awaiting_review", "completed", "rejected", "failed"]


class RunStatus(TypedDict, total=False):
    status: Status
    review: dict[str, Any]
    output_key: str | None
    error: str


def make_artifact_store(settings: Settings) -> ArtifactStore:
    if settings.artifact_store == "s3":
        if not settings.artifacts_bucket:
            raise ValueError("ARTIFACTS_BUCKET is required when ARTIFACT_STORE=s3")
        return S3ArtifactStore(
            settings.artifacts_bucket, settings.artifacts_prefix, settings.aws_region
        )
    return LocalArtifactStore(settings.artifacts_dir)


def make_provider(settings: Settings) -> Provider:
    if settings.model_provider == "bedrock":
        return BedrockProvider(settings.aws_region)
    from app.services.stub_model import StubProvider

    return StubProvider()


def make_checkpointer(settings: Settings) -> BaseCheckpointSaver:
    if settings.checkpointer == "postgres":
        from langgraph.checkpoint.postgres import PostgresSaver
        from psycopg_pool import ConnectionPool

        pool = ConnectionPool(
            conninfo=settings.database_url,
            kwargs={"autocommit": True, "prepare_threshold": 0},
        )
        saver = PostgresSaver(pool)
        saver.setup()
        return saver
    return InMemorySaver()


class Engine:
    def __init__(
        self,
        settings: Settings,
        *,
        provider: Provider | None = None,
        artifacts: ArtifactStore | None = None,
        events: EventBus | None = None,
        checkpointer: BaseCheckpointSaver | None = None,
    ):
        self.settings = settings
        self.manifests: dict[str, Manifest] = discover_manifests(settings.applications_dir)
        self.artifacts = artifacts or make_artifact_store(settings)
        self.events = events or EventBus()
        self.audit = AuditLog(self.artifacts)
        provider = provider or make_provider(settings)
        checkpointer = checkpointer or make_checkpointer(settings)

        self._graphs = {}
        for app_id, manifest in self.manifests.items():
            cache = (
                ResponseCache(
                    settings.cache_dir / app_id, manifest.cache.ttl_days, manifest.cache.max_size_mb
                )
                if manifest.cache.enabled
                else None
            )
            ctx = NodeContext(
                manifest=manifest,
                settings=settings,
                models=ModelRouter(manifest, settings, provider, cache, self.audit),
                artifacts=self.artifacts,
                events=self.events,
                audit=self.audit,
            )
            self._graphs[app_id] = build_graph(
                ctx, checkpointer if manifest.execution.checkpointing else InMemorySaver()
            )

    def _graph(self, app_id: str):
        try:
            return self._graphs[app_id]
        except KeyError:
            raise KeyError(f"unknown application {app_id!r}") from None

    @staticmethod
    def _config(session_id: str) -> dict[str, Any]:
        return {"configurable": {"thread_id": session_id}}

    def start(self, session_id: str, app_id: str, inputs: dict[str, str], user: str) -> RunStatus:
        manifest = self.manifests[app_id]
        self.audit.record(
            session_id,
            "run_started",
            app_id=app_id,
            app_version=manifest.application.version,
            user=user,
            inputs=inputs,
            config=manifest.model_dump(mode="json"),
        )
        initial = {"session_id": session_id, "app_id": app_id, "user": user, "inputs": inputs}
        return self._run(session_id, app_id, initial)

    def resume(self, session_id: str, app_id: str, decision: dict[str, Any]) -> RunStatus:
        return self._run(session_id, app_id, Command(resume=decision))

    def status(self, session_id: str, app_id: str) -> RunStatus:
        snapshot = self._graph(app_id).get_state(self._config(session_id))
        if snapshot.next:
            review = snapshot.interrupts[0].value if snapshot.interrupts else {}
            return {"status": "awaiting_review", "review": review}
        values = snapshot.values or {}
        if not values:
            return {"status": "running"}
        if values.get("rejected"):
            return {"status": "rejected", "output_key": None}
        return {"status": "completed", "output_key": values.get("output_key")}

    def _run(self, session_id: str, app_id: str, payload: Any) -> RunStatus:
        graph = self._graph(app_id)
        self.events.publish(session_id, "run_running")
        with tracer().start_as_current_span("workflow.run") as span:
            span.set_attribute("app.id", app_id)
            span.set_attribute("app.session_id", session_id)
            try:
                graph.invoke(payload, self._config(session_id))
            except Exception as exc:
                span.record_exception(exc)
                self.audit.record(session_id, "run_failed", error=str(exc))
                self.events.publish(session_id, "run_failed", error=str(exc))
                return {"status": "failed", "error": str(exc)}
            result = self.status(session_id, app_id)
            span.set_attribute("app.status", result["status"])
        self.events.publish(session_id, f"run_{result['status']}")
        return result
