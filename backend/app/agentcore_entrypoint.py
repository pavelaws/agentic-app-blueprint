"""AgentCore Runtime entrypoint: the workflow engine packaged as a managed agent.

AgentCore Runtime gives the engine per-session microVM isolation, workload identity, scaling and
platform observability; the platform Gateway and policies apply to it like to any other agent.

Payload contract (JSON):
  {"action": "start",  "session_id", "app_id", "inputs": {input_id: artifact_key}, "user"}
  {"action": "resume", "session_id", "app_id", "decision": {"approved", "edits", "comment"}}
Returns the RunStatus plus the progress events emitted during the call.

State must be shared with the API: run with ARTIFACT_STORE=s3 and CHECKPOINTER=postgres.
"""

from __future__ import annotations

from typing import Any

from bedrock_agentcore.runtime import BedrockAgentCoreApp

from app.config import get_settings
from app.engine.runner import Engine
from app.observability import setup_tracing

settings = get_settings()
setup_tracing(settings.service_name, settings.otel_console)
engine = Engine(settings)
app = BedrockAgentCoreApp()


@app.entrypoint
def invoke(payload: dict[str, Any]) -> dict[str, Any]:
    action = payload.get("action")
    session_id, app_id = payload["session_id"], payload["app_id"]
    before = len(engine.events.since(session_id, 0))

    if action == "start":
        result = engine.start(session_id, app_id, payload["inputs"], payload.get("user", "unknown"))
    elif action == "resume":
        result = engine.resume(session_id, app_id, payload["decision"])
    else:
        return {"status": "failed", "error": f"unknown action {action!r}"}

    return {**result, "events": engine.events.since(session_id, before)}


if __name__ == "__main__":
    app.run()  # serves /invocations and /ping on port 8080
