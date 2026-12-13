"""Application manifest: the versioned, declarative definition of one use case.

A manifest references approved processing components (registered nodes) by name. It never
carries executable code, so a new use case is a configuration change, not a new application.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, field_validator


class ApplicationInfo(BaseModel):
    id: str
    name: str
    version: str
    description: str = ""


class InputSpec(BaseModel):
    id: str
    label: str
    formats: list[str]
    required: bool = True
    role: Literal["source", "template"] = "source"


class FieldSpec(BaseModel):
    id: str
    description: str
    type: Literal["string", "number", "date"] = "string"
    required: bool = True


class ExtractionSpec(BaseModel):
    prompt: str = "extract.md"
    fields: list[FieldSpec] = Field(default_factory=list)


class WorkflowSpec(BaseModel):
    nodes: list[str]

    @field_validator("nodes")
    @classmethod
    def _not_empty(cls, v: list[str]) -> list[str]:
        if not v:
            raise ValueError("workflow.nodes must not be empty")
        return v


class ModelSpec(BaseModel):
    # Logical model names, resolved to approved model IDs by runtime settings.
    primary: Literal["reasoning", "extraction"] = "reasoning"
    lightweight: Literal["reasoning", "extraction"] = "extraction"
    # Per-node override, e.g. {"extract": "lightweight", "semantic_mapping": "primary"}.
    routing: dict[str, Literal["primary", "lightweight"]] = Field(default_factory=dict)


class AgentSpec(BaseModel):
    strategy: Literal["react"] = "react"
    prompt: str = "map.md"
    max_iterations: int = Field(default=40, ge=1, le=200)
    confidence_threshold: float = Field(default=0.8, ge=0.0, le=1.0)


class ExecutionSpec(BaseModel):
    parallel_workers: int = Field(default=4, ge=1, le=32)
    checkpointing: bool = True
    streaming: bool = True


class CacheSpec(BaseModel):
    enabled: bool = True
    ttl_days: int = Field(default=14, ge=0)
    max_size_mb: int = Field(default=256, ge=1)


class ValidationSpec(BaseModel):
    schema_validation: bool = True
    # required: always pause for a human. on_low_confidence: pause only when something is flagged.
    human_approval: Literal["required", "on_low_confidence", "none"] = "on_low_confidence"


class OutputSpec(BaseModel):
    format: Literal["docx"] = "docx"
    generation: Literal["deterministic"] = "deterministic"
    # Fallback target fields when no template input is provided.
    fields: list[str] = Field(default_factory=list)
    filename: str = "report.docx"


class GovernanceSpec(BaseModel):
    authentication: Literal["required"] = "required"
    audit_trail: bool = True
    data_classification: str = "internal"


class Manifest(BaseModel):
    application: ApplicationInfo
    inputs: list[InputSpec]
    extraction: ExtractionSpec = Field(default_factory=ExtractionSpec)
    workflow: WorkflowSpec
    models: ModelSpec = Field(default_factory=ModelSpec)
    agent: AgentSpec = Field(default_factory=AgentSpec)
    execution: ExecutionSpec = Field(default_factory=ExecutionSpec)
    cache: CacheSpec = Field(default_factory=CacheSpec)
    validation: ValidationSpec = Field(default_factory=ValidationSpec)
    output: OutputSpec = Field(default_factory=OutputSpec)
    governance: GovernanceSpec = Field(default_factory=GovernanceSpec)

    # Set by the loader, not by authors.
    base_dir: Path | None = Field(default=None, exclude=True)

    @property
    def id(self) -> str:
        return self.application.id

    def prompt(self, name: str) -> str:
        if self.base_dir is None:
            raise RuntimeError("manifest has no base_dir; load it with load_manifest()")
        return (self.base_dir / "prompts" / name).read_text(encoding="utf-8")

    def input_spec(self, input_id: str) -> InputSpec | None:
        return next((i for i in self.inputs if i.id == input_id), None)


def load_manifest(path: Path) -> Manifest:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    manifest = Manifest.model_validate(data)
    manifest.base_dir = path.parent
    return manifest


def discover_manifests(applications_dir: Path) -> dict[str, Manifest]:
    manifests: dict[str, Manifest] = {}
    for path in sorted(applications_dir.glob("*/application.yaml")):
        m = load_manifest(path)
        if m.id in manifests:
            raise ValueError(f"duplicate application id {m.id!r} in {path}")
        manifests[m.id] = m
    return manifests
