"""Workflow state shared by every node. JSON-serialisable so any checkpointer can persist it."""

from __future__ import annotations

from typing import Any, TypedDict


class Mapping(TypedDict, total=False):
    target: str
    source: str | None
    value: Any
    confidence: float
    rationale: str
    # proposed | approved | edited | rejected
    status: str


class WorkflowState(TypedDict, total=False):
    session_id: str
    app_id: str
    user: str
    # input id -> artifact key
    inputs: dict[str, str]
    # input id -> plain text (documents) ; tables are stored separately
    documents: dict[str, str]
    # input id -> {"columns": [...], "rows": [[...]]}
    tables: dict[str, dict[str, Any]]
    # field id -> {"value", "confidence", "evidence", "input"}
    extracted: dict[str, dict[str, Any]]
    # fields the output must fill (template placeholders or manifest fallback)
    targets: list[str]
    mappings: list[Mapping]
    # agent run metadata (iterations used, exhausted flag)
    agent_run: dict[str, Any]
    review_items: list[dict[str, Any]]
    issues: list[str]
    decision: dict[str, Any]
    rejected: bool
    output_key: str
