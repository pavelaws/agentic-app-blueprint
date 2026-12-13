"""Ingest: turn uploaded source files into text documents and tables. No model calls."""

from __future__ import annotations

import csv
import io
from typing import Any

from app.engine.registry import NodeContext, register
from app.engine.state import WorkflowState


def _pdf_text(data: bytes) -> str:
    from pypdf import PdfReader

    return "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(data)).pages)


def _xlsx_table(data: bytes) -> dict[str, Any]:
    from openpyxl import load_workbook

    ws = load_workbook(io.BytesIO(data), read_only=True, data_only=True).worksheets[0]
    rows = [[("" if c is None else c) for c in row] for row in ws.iter_rows(values_only=True)]
    rows = [r for r in rows if any(str(c).strip() for c in r)]
    return {"columns": [str(c) for c in rows[0]] if rows else [], "rows": rows[1:]}


def _csv_table(data: bytes) -> dict[str, Any]:
    rows = [r for r in csv.reader(io.StringIO(data.decode("utf-8-sig"))) if any(r)]
    return {"columns": rows[0] if rows else [], "rows": rows[1:]}


@register("ingest", "Parse uploaded PDF/text into documents and XLSX/CSV into tables.")
def ingest(state: WorkflowState, ctx: NodeContext) -> dict[str, Any]:
    documents: dict[str, str] = {}
    tables: dict[str, dict[str, Any]] = {}

    for input_id, key in state["inputs"].items():
        spec = ctx.manifest.input_spec(input_id)
        if spec is None or spec.role != "source":
            continue
        ext = key.rsplit(".", 1)[-1].lower()
        data = ctx.artifacts.get_bytes(key)
        if ext == "pdf":
            documents[input_id] = _pdf_text(data)
        elif ext in {"txt", "md"}:
            documents[input_id] = data.decode("utf-8")
        elif ext == "xlsx":
            tables[input_id] = _xlsx_table(data)
        elif ext == "csv":
            tables[input_id] = _csv_table(data)
        else:
            raise ValueError(f"unsupported format .{ext} for input {input_id!r}")

    sid = state["session_id"]
    ctx.artifacts.put_json(
        f"sessions/{sid}/intermediate/ingest.json", {"documents": documents, "tables": tables}
    )
    return {"documents": documents, "tables": tables}
