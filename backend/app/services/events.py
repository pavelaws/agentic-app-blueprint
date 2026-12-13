"""In-process event bus feeding Server-Sent Events to the UI.

Thread-safe because workflows run in worker threads. For multi-instance API deployments,
replace with a shared channel (e.g. Redis streams or DynamoDB + polling).
"""

from __future__ import annotations

import threading
import time
from typing import Any


class EventBus:
    def __init__(self) -> None:
        self._events: dict[str, list[dict[str, Any]]] = {}
        self._lock = threading.Lock()

    def publish(self, session_id: str, type_: str, **data: Any) -> None:
        event = {"type": type_, "ts": time.time(), **data}
        with self._lock:
            self._events.setdefault(session_id, []).append(event)

    def since(self, session_id: str, index: int) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._events.get(session_id, [])[index:])
