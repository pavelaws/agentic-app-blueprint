"""Extract: pull the manifest's field schema out of each document, documents in parallel."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from app.agents.react import ReactStepError, extract_json_object
from app.engine.registry import NodeContext, register
from app.engine.state import WorkflowState

SYSTEM = (
    "You extract structured facts from documents. Return strict JSON only. "
    "Never invent values: omit a field rather than guess."
)


def _parse(text: str) -> dict[str, Any]:
    try:
        return extract_json_object(text)
    except (ReactStepError, json.JSONDecodeError):
        return {}  # unparseable output: fields stay missing and validation flags them


@register("extract", "Extract the manifest field schema from each document using an LLM.")
def extract(state: WorkflowState, ctx: NodeContext) -> dict[str, Any]:
    spec = ctx.manifest.extraction
    if not spec.fields or not state.get("documents"):
        return {"extracted": {}}

    fields = [f.model_dump() for f in spec.fields]
    template = ctx.manifest.prompt(spec.prompt)
    role = ctx.models.role_for("extract", "lightweight")

    def run(item: tuple[str, str]) -> tuple[str, dict[str, Any]]:
        input_id, text = item
        prompt = template.replace("{{fields}}", json.dumps(fields, indent=2)).replace(
            "{{document}}", text
        )
        raw = ctx.models.complete(
            session_id=state["session_id"],
            node="extract",
            task="extract",
            system=SYSTEM,
            prompt=prompt,
            role=role,
            context={"fields": fields, "document": text},
        )
        return input_id, _parse(raw)

    extracted: dict[str, dict[str, Any]] = {}
    workers = ctx.manifest.execution.parallel_workers
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for input_id, result in pool.map(run, state["documents"].items()):
            for field_id, item in result.items():
                if not isinstance(item, dict) or "value" not in item:
                    continue
                # Keep the most confident value when several documents mention a field.
                if item.get("confidence", 0) >= extracted.get(field_id, {}).get("confidence", -1):
                    extracted[field_id] = {**item, "input": input_id}

    ctx.artifacts.put_json(f"sessions/{state['session_id']}/intermediate/extract.json", extracted)
    return {"extracted": extracted}
