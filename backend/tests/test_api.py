import time

from fastapi.testclient import TestClient

from app.main import create_app

APP = "scientific-reporting"


def _wait(client: TestClient, sid: str, statuses: set[str], timeout: float = 30) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        body = client.get(f"/api/sessions/{sid}").json()
        if body["status"] in statuses:
            return body
        time.sleep(0.1)
    raise AssertionError(f"session never reached {statuses}: {body}")


def test_end_to_end_over_http(settings, sample_files):
    client = TestClient(create_app(settings))

    apps = client.get("/api/applications").json()
    assert apps[0]["id"] == APP
    assert "semantic_mapping" in apps[0]["workflow"]

    files = {k: (p.name, p.read_bytes()) for k, p in sample_files.items()}
    resp = client.post(f"/api/applications/{APP}/sessions", files=files)
    assert resp.status_code == 202
    sid = resp.json()["session_id"]

    body = _wait(client, sid, {"awaiting_review"})
    assert body["review"]["review_items"][0]["target"] == "reviewer_signature"

    with client.stream("GET", f"/api/sessions/{sid}/events") as stream:
        events = [line for line in stream.iter_lines() if line.startswith("data:")]
    assert any('"node_completed"' in e for e in events)
    assert '"awaiting_review"' in events[-1]

    resp = client.post(
        f"/api/sessions/{sid}/review",
        json={"approved": True, "edits": {"reviewer_signature": "QA Lead"}},
    )
    assert resp.status_code == 202
    body = _wait(client, sid, {"completed"})
    assert body["has_output"]

    out = client.get(f"/api/sessions/{sid}/output")
    assert out.status_code == 200
    assert out.content[:2] == b"PK"  # docx is a zip

    audit = client.get(f"/api/sessions/{sid}/audit").json()
    assert "run_completed" in {r["kind"] for r in audit}


def test_upload_validation(settings, sample_files):
    client = TestClient(create_app(settings))
    resp = client.post(
        f"/api/applications/{APP}/sessions",
        files={"plan": ("plan.exe", b"x"), "lab_results": ("r.csv", b"a,b\n1,2\n")},
    )
    assert resp.status_code == 422
    resp = client.post(f"/api/applications/{APP}/sessions", files={"lab_results": ("r.csv", b"a")})
    assert resp.status_code == 422


def test_sessions_are_private_to_their_owner(settings, sample_files):
    settings.auth_mode = "trusted-header"
    client = TestClient(create_app(settings))
    files = {k: (p.name, p.read_bytes()) for k, p in sample_files.items()}
    alice = {"x-auth-request-email": "alice@example.com"}
    bob = {"x-auth-request-email": "bob@example.com"}

    assert client.get("/api/applications").status_code == 401
    sid = client.post(f"/api/applications/{APP}/sessions", files=files, headers=alice).json()[
        "session_id"
    ]
    assert client.get(f"/api/sessions/{sid}", headers=alice).status_code == 200
    assert client.get(f"/api/sessions/{sid}", headers=bob).status_code == 404
    assert client.get(f"/api/sessions/{sid}/audit", headers=bob).status_code == 404
