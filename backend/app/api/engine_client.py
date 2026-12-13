"""How the API reaches the workflow engine.

local:      run the Engine in this process (dev, simple single-container deployments).
agentcore:  invoke the Engine deployed as an AgentCore Runtime agent. The API stays a thin
            application layer; execution, identity, isolation and scaling come from the platform.
            Requires ARTIFACT_STORE=s3 and CHECKPOINTER=postgres so both sides share state.
"""

from __future__ import annotations

import json
from typing import Any, Protocol

from app.config import Settings
from app.engine.runner import Engine, RunStatus
from app.services.events import EventBus


class EngineClient(Protocol):
    events: EventBus

    def start(
        self, session_id: str, app_id: str, inputs: dict[str, str], user: str
    ) -> RunStatus: ...
    def resume(
        self, session_id: str, app_id: str, decision: dict[str, Any], user: str
    ) -> RunStatus: ...


class LocalEngineClient:
    def __init__(self, engine: Engine):
        self.engine = engine
        self.events = engine.events

    def start(self, session_id: str, app_id: str, inputs: dict[str, str], user: str) -> RunStatus:
        return self.engine.start(session_id, app_id, inputs, user)

    def resume(
        self, session_id: str, app_id: str, decision: dict[str, Any], user: str
    ) -> RunStatus:
        return self.engine.resume(session_id, app_id, decision)


class AgentCoreEngineClient:
    def __init__(self, settings: Settings, events: EventBus):
        import boto3
        from botocore.config import Config

        if not settings.agent_runtime_arn:
            raise ValueError("AGENT_RUNTIME_ARN is required when ENGINE_MODE=agentcore")
        self.arn = settings.agent_runtime_arn
        self.events = events
        # Workflows can run for many minutes; keep the read timeout generous.
        self.client = boto3.client(
            "bedrock-agentcore",
            region_name=settings.aws_region,
            config=Config(read_timeout=900, retries={"max_attempts": 2}),
        )

    def _invoke(self, session_id: str, user: str, payload: dict[str, Any]) -> RunStatus:
        resp = self.client.invoke_agent_runtime(
            agentRuntimeArn=self.arn,
            runtimeSessionId=session_id,  # AgentCore session ids must be >= 33 chars
            runtimeUserId=user,
            contentType="application/json",
            accept="application/json",
            payload=json.dumps(payload).encode(),
        )
        body = json.loads(resp["response"].read())
        # Replay the runtime's progress events into the local bus for the SSE stream.
        for event in body.pop("events", []):
            self.events.publish(session_id, event.pop("type"), **event)
        return body

    def start(self, session_id: str, app_id: str, inputs: dict[str, str], user: str) -> RunStatus:
        return self._invoke(
            session_id,
            user,
            {
                "action": "start",
                "session_id": session_id,
                "app_id": app_id,
                "inputs": inputs,
                "user": user,
            },
        )

    def resume(
        self, session_id: str, app_id: str, decision: dict[str, Any], user: str
    ) -> RunStatus:
        return self._invoke(
            session_id,
            user,
            {"action": "resume", "session_id": session_id, "app_id": app_id, "decision": decision},
        )
