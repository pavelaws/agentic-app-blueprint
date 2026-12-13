import io

from docx import Document

from app.engine.runner import Engine

APP = "scientific-reporting"


def _upload(engine: Engine, sid: str, files: dict) -> dict[str, str]:
    keys = {}
    for input_id, path in files.items():
        key = f"sessions/{sid}/inputs/{input_id}/{path.name}"
        engine.artifacts.put_bytes(key, path.read_bytes())
        keys[input_id] = key
    return keys


def _doc_text(data: bytes) -> str:
    doc = Document(io.BytesIO(data))
    parts = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            parts.extend(c.text for c in row.cells)
    return "\n".join(parts)


def test_full_run_pauses_for_review_then_generates_deterministic_report(settings, sample_files):
    engine = Engine(settings)
    sid = "s-test-0000000000000000000000000000001"
    inputs = _upload(engine, sid, sample_files)

    result = engine.start(sid, APP, inputs, "scientist@example.com")

    # reviewer_signature has no source, so the run must stop for a human.
    assert result["status"] == "awaiting_review"
    flagged = {item["target"] for item in result["review"]["review_items"]}
    assert flagged == {"reviewer_signature"}
    mapped = {m["target"]: m["value"] for m in result["review"]["mappings"]}
    assert mapped["lloq"] == "1.0 ng/mL"
    assert mapped["mean_recovery"] == "98.4"
    assert mapped["run_date"] == "2026-06-02"

    result = engine.resume(
        sid, APP, {"approved": True, "edits": {"reviewer_signature": "Dr. A. Reviewer"}}
    )
    assert result["status"] == "completed"

    text = _doc_text(engine.artifacts.get_bytes(result["output_key"]))
    assert "{{" not in text
    assert "LC-MS/MS quantification of Compound X" in text
    assert "Dr. A. Reviewer" in text

    kinds = [r["kind"] for r in engine.audit.read(sid)]
    assert kinds[0] == "run_started"
    assert "model_call" in kinds and "review_decision" in kinds
    assert "run_completed" in kinds[-2:]


def test_rejection_produces_no_output(settings, sample_files):
    engine = Engine(settings)
    sid = "s-test-0000000000000000000000000000002"
    engine.start(sid, APP, _upload(engine, sid, sample_files), "u")
    result = engine.resume(sid, APP, {"approved": False, "comment": "wrong plan"})
    assert result["status"] == "rejected"
    assert not engine.artifacts.exists(f"sessions/{sid}/output/method_validation_report.docx")


def test_second_identical_run_is_served_from_cache(settings, sample_files):
    engine = Engine(settings)
    for n in (3, 4):
        sid = f"s-test-000000000000000000000000000000{n}"
        engine.start(sid, APP, _upload(engine, sid, sample_files), "u")
    calls = [r for r in engine.audit.read(sid) if r["kind"] == "model_call"]
    assert calls and all(c["cache_hit"] for c in calls)


def test_without_template_falls_back_to_manifest_fields(settings, sample_files):
    engine = Engine(settings)
    sid = "s-test-0000000000000000000000000000005"
    files = {k: v for k, v in sample_files.items() if k != "template"}
    result = engine.start(sid, APP, _upload(engine, sid, files), "u")
    # Every fallback field has a confident source, so no human gate is needed.
    assert result["status"] == "completed"
    assert "Compound X" in _doc_text(engine.artifacts.get_bytes(result["output_key"]))


def test_xlsx_lab_results_are_ingested(settings, sample_files, tmp_path):
    from openpyxl import Workbook

    wb = Workbook()
    wb.active.append(["run_id", "run_date", "mean_recovery", "cv_percent"])
    wb.active.append(["R1", "2026-06-02", 98.4, 4.1])
    xlsx = tmp_path / "lab_results.xlsx"
    wb.save(xlsx)

    engine = Engine(settings)
    sid = "s-test-0000000000000000000000000000006"
    files = {"plan": sample_files["plan"], "lab_results": xlsx}
    result = engine.start(sid, APP, _upload(engine, sid, files), "u")
    assert result["status"] == "completed"
    assert "98.4" in _doc_text(engine.artifacts.get_bytes(result["output_key"]))
