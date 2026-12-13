"""Generate: deterministic last-mile output. No model is called here.

Approved values are written into the template's {{placeholders}} (or a simple fallback document).
Because generation is code, a hallucination cannot enter the output at this stage.
"""

from __future__ import annotations

import io
from typing import Any

from docx import Document

from app.engine.registry import NodeContext, register
from app.engine.state import WorkflowState
from app.nodes.discover_template import PLACEHOLDER, iter_paragraphs, template_input


def _fill_paragraph(paragraph, values: dict[str, str]) -> None:
    text = paragraph.text
    if not PLACEHOLDER.search(text):
        return
    filled = PLACEHOLDER.sub(lambda m: values.get(m.group(1), m.group(0)), text)
    # Placeholders may be split across runs; collapse into the first run to keep its style.
    runs = paragraph.runs
    if not runs:
        paragraph.add_run(filled)
        return
    runs[0].text = filled
    for run in runs[1:]:
        run.text = ""


@register("generate", "Deterministically render approved values into the output document.")
def generate(state: WorkflowState, ctx: NodeContext) -> dict[str, Any]:
    if state.get("rejected"):
        return {}

    values = {
        m["target"]: "" if m.get("value") is None else str(m["value"])
        for m in state.get("mappings", [])
    }
    key = template_input(state, ctx)
    if key is not None:
        doc = Document(io.BytesIO(ctx.artifacts.get_bytes(key)))
        for paragraph in iter_paragraphs(doc):
            _fill_paragraph(paragraph, values)
    else:
        doc = Document()
        doc.add_heading(ctx.manifest.application.name, level=1)
        table = doc.add_table(rows=1, cols=2)
        table.rows[0].cells[0].text, table.rows[0].cells[1].text = "Field", "Value"
        for target, value in values.items():
            row = table.add_row()
            row.cells[0].text, row.cells[1].text = target, value

    buf = io.BytesIO()
    doc.save(buf)
    output_key = f"sessions/{state['session_id']}/output/{ctx.manifest.output.filename}"
    ctx.artifacts.put_bytes(output_key, buf.getvalue())
    return {"output_key": output_key}
