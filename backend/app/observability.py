"""OpenTelemetry setup.

Spans follow the GenAI semantic conventions (gen_ai.*) so they render in AgentCore Observability
and any OTLP backend (CloudWatch via ADOT, Splunk, Datadog, Jaeger).

Export is configured by standard OTel env vars:
  OTEL_EXPORTER_OTLP_ENDPOINT  -> OTLP/HTTP exporter
  OTEL_CONSOLE=true            -> print spans to stdout (local debugging)
Inside AgentCore Runtime, prefer running under the AWS Distro for OpenTelemetry
(`opentelemetry-instrument`), which configures export for you.
"""

from __future__ import annotations

import os

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter

_configured = False


def setup_tracing(service_name: str, console: bool = False) -> None:
    global _configured
    if _configured:
        return
    # Respect a provider configured by auto-instrumentation (e.g. ADOT in AgentCore).
    if not isinstance(trace.get_tracer_provider(), trace.ProxyTracerProvider):
        _configured = True
        return

    provider = TracerProvider(resource=Resource.create({"service.name": service_name}))
    if os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"):
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    if console:
        provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))
    trace.set_tracer_provider(provider)
    _configured = True


def tracer() -> trace.Tracer:
    return trace.get_tracer("agentic_app_blueprint")
