"""FastAPI application: the application layer (UI API, uploads, sessions, review, downloads).

Run with the factory:  uvicorn app.main:create_app --factory
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

from app.api.engine_client import AgentCoreEngineClient, EngineClient, LocalEngineClient
from app.api.routes import Services, router
from app.api.sessions import SessionStore
from app.config import Settings, get_settings
from app.engine.manifest import discover_manifests
from app.engine.runner import Engine, make_artifact_store
from app.observability import setup_tracing
from app.services.artifact_store import ArtifactStore
from app.services.events import EventBus


def create_app(
    settings: Settings | None = None,
    client: EngineClient | None = None,
    artifacts: ArtifactStore | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    if settings.engine_mode == "agentcore" and settings.auth_mode == "dev":
        raise RuntimeError("AUTH_MODE=dev is not allowed with ENGINE_MODE=agentcore")
    setup_tracing(settings.service_name, settings.otel_console)

    if client is None:
        if settings.engine_mode == "agentcore":
            client = AgentCoreEngineClient(settings, EventBus())
        else:
            engine = Engine(settings)
            client, artifacts = LocalEngineClient(engine), engine.artifacts
    artifacts = artifacts or make_artifact_store(settings)

    app = FastAPI(title="Agentic Application Blueprint", version="0.1.0")
    app.state.settings = settings
    app.state.services = Services(
        manifests=discover_manifests(settings.applications_dir),
        artifacts=artifacts,
        client=client,
        sessions=SessionStore(),
    )
    app.include_router(router)
    FastAPIInstrumentor.instrument_app(app, excluded_urls="api/health")

    # Serve the built React app when present (single-container deployments).
    if settings.frontend_dist.is_dir():
        app.mount("/", StaticFiles(directory=settings.frontend_dist, html=True), name="frontend")
    return app
