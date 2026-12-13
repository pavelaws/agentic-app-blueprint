"""Discover template: read {{placeholder}} fields from a Word template, so a template change
needs no code change. Falls back to the manifest's output.fields when no template is supplied."""

from __future__ import annotations

import io
import re
from collections.abc import Iterator
from typing import Any

from app.engine.registry import NodeContext, register
from app.engine.state import WorkflowState

PLACEHOLDER = re.compile(r"\{\{\s*([A-Za-z0-9_.]+)\s*\}\}")


def iter_paragraphs(doc) -> Iterator[Any]:
    yield from doc.paragraphs
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                yield from cell.paragraphs


def template_input(state: WorkflowState, ctx: NodeContext) -> str | None:
    for input_id, key in state.get("inputs", {}).items():
        spec = ctx.manifest.input_spec(input_id)
        if spec is not None and spec.role == "template":
            return key
    return None


@register("discover_template", "Discover target fields from template placeholders.")
def discover_template(state: WorkflowState, ctx: NodeContext) -> dict[str, Any]:
    key = template_input(state, ctx)
    if key is None:
        targets = list(ctx.manifest.output.fields)
    else:
        from docx import Document

        doc = Document(io.BytesIO(ctx.artifacts.get_bytes(key)))
        seen: dict[str, None] = {}
        for p in iter_paragraphs(doc):
            for name in PLACEHOLDER.findall(p.text):
                seen.setdefault(name, None)
        targets = list(seen)

    if not targets:
        raise ValueError(
            "no target fields: template has no {{placeholders}} and output.fields is empty"
        )
    return {"targets": targets}
