"""Multi-model inference routing over Amazon Bedrock.

Nodes ask for a role ("primary" or "lightweight"); the manifest maps roles to logical models
("reasoning", "extraction"); runtime settings map logical models to approved Bedrock model IDs.
So a use case never hardcodes a model ID, and the platform's model catalog stays authoritative.

Every call is cached, traced (gen_ai.* span attributes) and written to the audit trail.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from app.config import Settings
from app.engine.manifest import Manifest
from app.observability import tracer
from app.services.audit import AuditLog
from app.services.cache import ResponseCache

Role = Literal["primary", "lightweight"]


@dataclass
class Completion:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0


class Provider(Protocol):
    name: str

    def complete(
        self, model_id: str, system: str, prompt: str, task: str, context: dict[str, Any]
    ) -> Completion: ...


class BedrockProvider:
    name = "aws.bedrock"

    def __init__(self, region: str):
        import boto3
        from botocore.config import Config

        self.client = boto3.client(
            "bedrock-runtime",
            region_name=region,
            config=Config(retries={"max_attempts": 6, "mode": "adaptive"}, read_timeout=300),
        )

    def complete(
        self, model_id: str, system: str, prompt: str, task: str, context: dict[str, Any]
    ) -> Completion:
        resp = self.client.converse(
            modelId=model_id,
            system=[{"text": system}],
            messages=[{"role": "user", "content": [{"text": prompt}]}],
            inferenceConfig={"maxTokens": 4096, "temperature": 0.0},
        )
        text = "".join(c.get("text", "") for c in resp["output"]["message"]["content"])
        usage = resp.get("usage", {})
        return Completion(text, usage.get("inputTokens", 0), usage.get("outputTokens", 0))


class ModelRouter:
    def __init__(
        self,
        manifest: Manifest,
        settings: Settings,
        provider: Provider,
        cache: ResponseCache | None,
        audit: AuditLog,
    ):
        self.manifest = manifest
        self.settings = settings
        self.provider = provider
        self.cache = cache
        self.audit = audit

    def model_id(self, role: Role) -> str:
        logical = (
            self.manifest.models.primary if role == "primary" else self.manifest.models.lightweight
        )
        return (
            self.settings.model_reasoning_id
            if logical == "reasoning"
            else self.settings.model_extraction_id
        )

    def role_for(self, node: str, default: Role) -> Role:
        return self.manifest.models.routing.get(node, default)

    def complete(
        self,
        *,
        session_id: str,
        node: str,
        task: str,
        system: str,
        prompt: str,
        role: Role,
        context: dict[str, Any] | None = None,
    ) -> str:
        """Run one model call. `context` is structured input used by the offline stub provider
        and recorded for audit; real providers rely on the rendered prompt only."""
        model_id = self.model_id(role)
        key = ResponseCache.key(model_id, system, prompt)

        with tracer().start_as_current_span(f"chat {model_id}") as span:
            span.set_attribute("gen_ai.operation.name", "chat")
            span.set_attribute("gen_ai.system", self.provider.name)
            span.set_attribute("gen_ai.request.model", model_id)
            span.set_attribute("app.node", node)
            span.set_attribute("app.task", task)

            cached = self.cache.get(key) if self.cache else None
            span.set_attribute("app.cache_hit", cached is not None)
            if cached is not None:
                text, completion = cached, None
            else:
                started = time.perf_counter()
                completion = self.provider.complete(model_id, system, prompt, task, context or {})
                text = completion.text
                span.set_attribute("gen_ai.usage.input_tokens", completion.input_tokens)
                span.set_attribute("gen_ai.usage.output_tokens", completion.output_tokens)
                span.set_attribute("app.latency_ms", int((time.perf_counter() - started) * 1000))
                if self.cache:
                    self.cache.put(key, text)

        self.audit.record(
            session_id,
            "model_call",
            node=node,
            task=task,
            model_id=model_id,
            cache_hit=completion is None,
            input_tokens=completion.input_tokens if completion else 0,
            output_tokens=completion.output_tokens if completion else 0,
            system=system,
            prompt=prompt,
            output=text,
        )
        return text
