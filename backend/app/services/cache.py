"""Inference response cache: identical (model, system, prompt) calls are served from disk.

Re-runs of the same documents skip the model entirely, cutting both latency and token cost.
Bounded by TTL and total size; the oldest entries are evicted first.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from pathlib import Path


class ResponseCache:
    def __init__(self, directory: Path, ttl_days: int, max_size_mb: int):
        self.dir = directory
        self.ttl = ttl_days * 86400
        self.max_bytes = max_size_mb * 1024 * 1024
        self._lock = threading.Lock()
        self.dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def key(model_id: str, system: str, prompt: str) -> str:
        return hashlib.sha256(f"{model_id}\x00{system}\x00{prompt}".encode()).hexdigest()

    def get(self, key: str) -> str | None:
        path = self.dir / f"{key}.json"
        if not path.exists():
            return None
        entry = json.loads(path.read_text())
        if self.ttl and time.time() - entry["ts"] > self.ttl:
            path.unlink(missing_ok=True)
            return None
        return entry["text"]

    def put(self, key: str, text: str) -> None:
        with self._lock:
            (self.dir / f"{key}.json").write_text(json.dumps({"ts": time.time(), "text": text}))
            self._evict()

    def _evict(self) -> None:
        files = sorted(self.dir.glob("*.json"), key=lambda p: p.stat().st_mtime)
        total = sum(p.stat().st_size for p in files)
        while files and total > self.max_bytes:
            oldest = files.pop(0)
            total -= oldest.stat().st_size
            oldest.unlink(missing_ok=True)

    def stats(self) -> dict[str, int]:
        files = list(self.dir.glob("*.json"))
        return {"entries": len(files), "bytes": sum(p.stat().st_size for p in files)}
