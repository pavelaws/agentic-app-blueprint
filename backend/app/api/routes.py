"""HTTP API used by the React application."""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Request,
    Response,
    status,
)
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from starlette.datastructures import UploadFile

from app.api.engine_client import EngineClient
from app.api.sessions import SessionRecord, SessionStore, new_session_id
from app.auth import current_user
from app.engine.manifest import Manifest
from app.engine.registry import list_nodes
from app.engine.runner import RunStatus
from app.services.artifact_store import ArtifactStore
from app.services.audit import AuditLog

MAX_UPLOAD_BYTES = 50 * 1024 * 1024
TERMINAL = {"completed", "rejected", "failed"}

router = APIRouter(prefix="/api")


class Services:
    def __init__(
        self,
        manifests: dict[str, Manifest],
        artifacts: ArtifactStore,
        client: EngineClient,
        sessions: SessionStore,
    ):
        self.manifests = manifests
        self.artifacts = artifacts
        self.client = client
        self.sessions = sessions
        self.audit = AuditLog(artifacts)


def services(request: Request) -> Services:
    return request.app.state.services


def owned_session(
    session_id: str, user: str = Depends(current_user), svc: Services = Depends(services)
) -> SessionRecord:
    record = svc.sessions.get(session_id)
    # Same 404 for "missing" and "not yours", so session ids cannot be probed.
    if record is None or record.owner != user:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "session not found")
    return record


def _apply(svc: Services, session_id: str, result: RunStatus) -> None:
    svc.sessions.update(
        session_id,
        status=result["status"],
        review=result.get("review"),
        output_key=result.get("output_key"),
        error=result.get("error"),
    )


def _safe_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", name)[:120] or "upload"


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/me")
def me(user: str = Depends(current_user)) -> dict[str, str]:
    return {"user": user}


@router.get("/applications")
def applications(
    _: str = Depends(current_user), svc: Services = Depends(services)
) -> list[dict[str, Any]]:
    return [
        {
            **m.application.model_dump(),
            "inputs": [i.model_dump() for i in m.inputs],
            "workflow": m.workflow.nodes,
            "human_approval": m.validation.human_approval,
            "confidence_threshold": m.agent.confidence_threshold,
        }
        for m in svc.manifests.values()
    ]


@router.get("/nodes")
def nodes(_: str = Depends(current_user)) -> list[dict[str, str]]:
    return [{"name": n.name, "description": n.description} for n in list_nodes()]


@router.post("/applications/{app_id}/sessions", status_code=status.HTTP_202_ACCEPTED)
async def create_session(
    app_id: str,
    request: Request,
    background: BackgroundTasks,
    user: str = Depends(current_user),
    svc: Services = Depends(services),
) -> dict[str, str]:
    manifest = svc.manifests.get(app_id)
    if manifest is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "application not found")

    form = await request.form()
    session_id = new_session_id()
    inputs: dict[str, str] = {}
    for spec in manifest.inputs:
        upload = form.get(spec.id)
        if not isinstance(upload, UploadFile) or not upload.filename:
            if spec.required:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT, f"missing input '{spec.id}'"
                )
            continue
        ext = upload.filename.rsplit(".", 1)[-1].lower()
        if ext not in spec.formats:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"input '{spec.id}' accepts {spec.formats}, got .{ext}",
            )
        data = await upload.read()
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, f"'{spec.id}' too large")
        key = f"sessions/{session_id}/inputs/{spec.id}/{_safe_name(upload.filename)}"
        svc.artifacts.put_bytes(key, data)
        inputs[spec.id] = key

    svc.sessions.add(SessionRecord(id=session_id, app_id=app_id, owner=user, inputs=inputs))

    def run() -> None:
        _apply(svc, session_id, svc.client.start(session_id, app_id, inputs, user))

    background.add_task(run)
    return {"session_id": session_id}


@router.get("/sessions")
def list_sessions(
    user: str = Depends(current_user), svc: Services = Depends(services)
) -> list[dict[str, Any]]:
    return [r.public() for r in svc.sessions.for_owner(user)]


@router.get("/sessions/{session_id}")
def get_session(record: SessionRecord = Depends(owned_session)) -> dict[str, Any]:
    return record.public()


@router.get("/sessions/{session_id}/events")
async def session_events(
    request: Request,
    record: SessionRecord = Depends(owned_session),
    svc: Services = Depends(services),
) -> StreamingResponse:
    async def stream():
        index = 0
        while not await request.is_disconnected():
            for event in svc.client.events.since(record.id, index):
                index += 1
                yield f"data: {json.dumps(event)}\n\n"
            current = svc.sessions.get(record.id)
            if current and current.status in TERMINAL | {"awaiting_review"}:
                yield f"data: {json.dumps({'type': 'status', 'status': current.status})}\n\n"
                return
            await asyncio.sleep(0.3)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


class ReviewDecision(BaseModel):
    approved: bool
    edits: dict[str, str] = {}
    comment: str = ""


@router.post("/sessions/{session_id}/review", status_code=status.HTTP_202_ACCEPTED)
def review(
    decision: ReviewDecision,
    background: BackgroundTasks,
    record: SessionRecord = Depends(owned_session),
    user: str = Depends(current_user),
    svc: Services = Depends(services),
) -> dict[str, str]:
    if record.status != "awaiting_review":
        raise HTTPException(status.HTTP_409_CONFLICT, f"session is {record.status}")
    svc.sessions.update(record.id, status="running", review=None)
    payload = {**decision.model_dump(), "reviewer": user}

    def run() -> None:
        _apply(svc, record.id, svc.client.resume(record.id, record.app_id, payload, user))

    background.add_task(run)
    return {"status": "running"}


@router.get("/sessions/{session_id}/output")
def download_output(
    record: SessionRecord = Depends(owned_session), svc: Services = Depends(services)
) -> Response:
    if not record.output_key:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no output yet")
    filename = record.output_key.rsplit("/", 1)[-1]
    return Response(
        svc.artifacts.get_bytes(record.output_key),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/sessions/{session_id}/audit")
def audit_trail(
    record: SessionRecord = Depends(owned_session), svc: Services = Depends(services)
) -> list[dict[str, Any]]:
    return svc.audit.read(record.id)
