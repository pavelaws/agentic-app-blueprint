"""Runtime settings. Everything environment-specific lives here, never in application manifests."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Where use-case definitions (application.yaml + prompts) live.
    applications_dir: Path = REPO_ROOT / "applications"

    # Model access. "stub" runs fully offline with deterministic behaviour (dev, tests, CI).
    model_provider: Literal["stub", "bedrock"] = "stub"
    aws_region: str = "eu-west-1"
    # Logical model names used by manifests, mapped to approved Bedrock inference profile IDs.
    # Keep these on the platform's approved model catalog (e.g. EU inference profiles).
    model_reasoning_id: str = "eu.anthropic.claude-sonnet-4-5-20250929-v1:0"
    model_extraction_id: str = "eu.anthropic.claude-haiku-4-5-20251001-v1:0"

    # Inference response cache (local disk).
    cache_dir: Path = Path(".cache/llm")

    # Artifact storage: uploads, intermediate artifacts, outputs, audit trail.
    artifact_store: Literal["local", "s3"] = "local"
    artifacts_dir: Path = Path(".artifacts")
    artifacts_bucket: str = ""
    artifacts_prefix: str = "agentic-app"

    # Workflow checkpointing. Use postgres whenever runs must survive a process restart
    # or resume on a different runtime instance (required for AgentCore engine mode).
    checkpointer: Literal["memory", "postgres"] = "memory"
    database_url: str = ""

    # Where the workflow engine runs: in-process, or as an AgentCore Runtime agent.
    engine_mode: Literal["local", "agentcore"] = "local"
    agent_runtime_arn: str = ""

    # Auth: dev (none), trusted-header (behind an OIDC auth proxy), jwt (validate bearer token).
    auth_mode: Literal["dev", "trusted-header", "jwt"] = "dev"
    auth_user_header: str = "x-auth-request-email"
    jwt_jwks_url: str = ""
    jwt_audience: str = ""
    jwt_issuer: str = ""

    # Observability.
    service_name: str = "agentic-app-blueprint"
    otel_console: bool = False

    # Optional: serve the built React app from the API container.
    frontend_dist: Path = REPO_ROOT / "frontend" / "dist"


@lru_cache
def get_settings() -> Settings:
    return Settings()
