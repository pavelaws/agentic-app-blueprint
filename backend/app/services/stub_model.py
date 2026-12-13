"""Deterministic offline model, so the whole framework runs without AWS (dev, tests, CI).

It answers the same task contracts as a real model (strict JSON), using the structured `context`
that nodes pass alongside the prompt. Swap to Bedrock with MODEL_PROVIDER=bedrock.
"""

from __future__ import annotations

import json
import re
from difflib import SequenceMatcher
from typing import Any

from app.services.model_router import Completion


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def _similarity(a: str, b: str) -> float:
    a_n, b_n = _norm(a), _norm(b)
    if a_n == b_n:
        return 1.0
    # Score the last path segment too, so "lab_results.mean_recovery" matches "mean_recovery".
    tail = _norm(b.split(".")[-1])
    return max(SequenceMatcher(None, a_n, b_n).ratio(), SequenceMatcher(None, a_n, tail).ratio())


class StubProvider:
    name = "stub"

    def complete(
        self, model_id: str, system: str, prompt: str, task: str, context: dict[str, Any]
    ) -> Completion:
        handler = getattr(self, f"_task_{task}", None)
        if handler is None:
            raise ValueError(f"stub provider has no handler for task {task!r}")
        text = json.dumps(handler(context))
        return Completion(text=text, input_tokens=len(prompt) // 4, output_tokens=len(text) // 4)

    @staticmethod
    def _task_extract(ctx: dict[str, Any]) -> dict[str, Any]:
        """Find 'Label: value' lines matching each field id or description."""
        out: dict[str, Any] = {}
        lines = ctx["document"].splitlines()
        for field in ctx["fields"]:
            names = {_norm(field["id"]), _norm(field["description"])}
            for line in lines:
                if ":" not in line:
                    continue
                label, value = line.split(":", 1)
                if _norm(label) in names and value.strip():
                    out[field["id"]] = {
                        "value": value.strip(),
                        "confidence": 0.95,
                        "evidence": line.strip(),
                    }
                    break
        return out

    @staticmethod
    def _task_react_step(ctx: dict[str, Any]) -> dict[str, Any]:
        """Scripted ReAct policy: look around, then propose the best source for each target."""
        observed = {step["action"] for step in ctx["history"]}
        if "list_targets" not in observed:
            return {"thought": "I need the fields to fill.", "action": "list_targets", "input": {}}
        if "list_sources" not in observed:
            return {"thought": "I need the available data.", "action": "list_sources", "input": {}}

        proposed = {p["target"] for p in ctx["proposals"]}
        for target in ctx["targets"]:
            if target in proposed:
                continue
            best, score = None, 0.0
            for source in ctx["sources"]:
                s = _similarity(target, source)
                if s > score:
                    best, score = source, s
            if score < 0.5:
                best = None
            return {
                "thought": f"Best match for {target} is {best} ({score:.2f}).",
                "action": "propose",
                "input": {
                    "target": target,
                    "source": best,
                    "confidence": round(score, 2),
                    "rationale": "name similarity" if best else "no plausible source",
                },
            }
        return {"thought": "All targets have a proposal.", "action": "finish", "input": {}}
