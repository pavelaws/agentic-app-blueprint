"""Session records: ownership and last known run status.

In-memory for the blueprint. In production back this with the application database
(sessions, ownership, workflow metadata, file mappings), not with the checkpointer.
"""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any


def new_session_id() -> str:
    # 's-' + uuid4 = 38 chars; AgentCore runtimeSessionId requires at least 33.
    return f"s-{uuid.uuid4()}"


@dataclass
class SessionRecord:
    id: str
    app_id: str
    owner: str
    status: str = "running"
    created_at: float = field(default_factory=time.time)
    inputs: dict[str, str] = field(default_factory=dict)
    review: dict[str, Any] | None = None
    output_key: str | None = None
    error: str | None = None

    def public(self) -> dict[str, Any]:
        data = asdict(self)
        data.pop("inputs")
        data["has_output"] = bool(self.output_key)
        data.pop("output_key")
        return data


class SessionStore:
    def __init__(self) -> None:
        self._records: dict[str, SessionRecord] = {}
        self._lock = threading.Lock()

    def add(self, record: SessionRecord) -> None:
        with self._lock:
            self._records[record.id] = record

    def get(self, session_id: str) -> SessionRecord | None:
        return self._records.get(session_id)

    def for_owner(self, owner: str) -> list[SessionRecord]:
        return sorted(
            (r for r in self._records.values() if r.owner == owner),
            key=lambda r: r.created_at,
            reverse=True,
        )

    def update(self, session_id: str, **changes: Any) -> None:
        with self._lock:
            record = self._records[session_id]
            for k, v in changes.items():
                setattr(record, k, v)
