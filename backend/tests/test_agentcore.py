"""Contract test: the API's AgentCore client and the AgentCore entrypoint agree on the payload."""

import importlib
import io
import json

from app.api.engine_client import AgentCoreEngineClient
from app.config import get_settings
from app.services.events import EventBus

APP = "scientific-reporting"


def test_api_client_round_trips_through_agentcore_entrypoint(
    monkeypatch, tmp_path, settings, sample_files
):
    for key, value in {
        "ARTIFACTS_DIR": str(tmp_path / "artifacts"),
        "CACHE_DIR": str(tmp_path / "cache"),
        "MODEL_PROVIDER": "stub",
    }.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    entrypoint = importlib.import_module("app.agentcore_entrypoint")
    entrypoint = importlib.reload(entrypoint)

    class FakeAgentCore:
        """Stands in for boto3 'bedrock-agentcore'; calls the entrypoint in-process."""

        def invoke_agent_runtime(self, **kwargs):
            assert len(kwargs["runtimeSessionId"]) >= 33
            body = entrypoint.invoke(json.loads(kwargs["payload"]))
            return {"response": io.BytesIO(json.dumps(body).encode())}

    settings.agent_runtime_arn = "arn:aws:bedrock-agentcore:eu-west-1:111122223333:runtime/x"
    client = AgentCoreEngineClient(settings, EventBus())
    client.client = FakeAgentCore()

    sid = "s-agentcore-000000000000000000000000000001"
    inputs = {}
    for input_id, path in sample_files.items():
        key = f"sessions/{sid}/inputs/{input_id}/{path.name}"
        entrypoint.engine.artifacts.put_bytes(key, path.read_bytes())
        inputs[input_id] = key

    result = client.start(sid, APP, inputs, "user@example.com")
    assert result["status"] == "awaiting_review"
    assert any(e["type"] == "node_completed" for e in client.events.since(sid, 0))

    result = client.resume(sid, APP, {"approved": True, "edits": {"reviewer_signature": "X"}}, "u")
    assert result["status"] == "completed"
    assert result["output_key"].endswith(".docx")
    get_settings.cache_clear()
