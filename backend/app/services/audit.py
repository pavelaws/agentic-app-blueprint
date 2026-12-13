"""Audit trail: everything needed to reconstruct a run (prompts, outputs, decisions, versions).

Records are written to the artifact store at sessions/<id>/audit.jsonl. Each record carries the
application id and version so a past output can be traced to the exact configuration that made it.
"""

from __future__ import annotations

import json
import threading
import time
from typing import Any

from app.services.artifact_store import ArtifactStore


class AuditLog:
    def __init__(self, store: ArtifactStore):
        self.store = store
        self._buffers: dict[str, list[str]] = {}
        self._lock = threading.Lock()

    def _key(self, session_id: str) -> str:
        return f"sessions/{session_id}/audit.jsonl"

    def record(self, session_id: str, kind: str, **data: Any) -> None:
        line = json.dumps({"ts": time.time(), "kind": kind, **data}, default=str)
        with self._lock:
            buf = self._buffers.get(session_id)
            if buf is None:
                # Resume after restart: continue the existing trail rather than overwrite it.
                key = self._key(session_id)
                existing = self.store.get_bytes(key).decode() if self.store.exists(key) else ""
                buf = [ln for ln in existing.splitlines() if ln]
                self._buffers[session_id] = buf
            buf.append(line)
            # Object stores have no append, so the trail is rewritten whole. Fine at blueprint
            # scale; for high volume, stream records to CloudWatch Logs / Firehose instead.
            self.store.put_bytes(self._key(session_id), ("\n".join(buf) + "\n").encode())

    def read(self, session_id: str) -> list[dict[str, Any]]:
        key = self._key(session_id)
        if not self.store.exists(key):
            return []
        return [json.loads(ln) for ln in self.store.get_bytes(key).decode().splitlines() if ln]
