"""Bounded ReAct agent (Reason -> Act -> Observe), with a hard iteration ceiling.

The loop is explicit rather than delegated to a framework so that every step is auditable and
the bound is enforced by code, not by the model. Tools are plain Python callables; the model
picks one per step by returning strict JSON:

    {"thought": "...", "action": "<tool name | finish>", "input": {...}}
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from app.observability import tracer


@dataclass
class Tool:
    name: str
    description: str
    fn: Callable[[dict[str, Any]], Any]


@dataclass
class ReactResult:
    finished: bool
    iterations: int
    history: list[dict[str, Any]] = field(default_factory=list)
    final: dict[str, Any] = field(default_factory=dict)


class ReactStepError(ValueError):
    pass


def extract_json_object(text: str) -> dict[str, Any]:
    """Accept bare JSON or a JSON object wrapped in prose / code fences."""
    try:
        obj = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if not match:
            raise ReactStepError(f"model output is not JSON: {text[:200]!r}") from None
        obj = json.loads(match.group(0))
    if not isinstance(obj, dict):
        raise ReactStepError("model output is not a JSON object")
    return obj


def parse_step(text: str) -> dict[str, Any]:
    step = extract_json_object(text)
    if "action" not in step:
        raise ReactStepError("model step has no 'action'")
    step.setdefault("thought", "")
    step.setdefault("input", {})
    return step


def run_react(
    *,
    call_model: Callable[[str, dict[str, Any]], str],
    instructions: str,
    tools: list[Tool],
    max_iterations: int,
    step_context: Callable[[list[dict[str, Any]]], dict[str, Any]],
) -> ReactResult:
    """Run the loop until the model calls `finish` or the iteration bound is hit.

    call_model(prompt, context) -> raw model text
    step_context(history) -> structured context passed with each step (stub provider + audit)
    """
    by_name = {t.name: t for t in tools}
    tool_doc = "\n".join(f"- {t.name}: {t.description}" for t in tools)
    history: list[dict[str, Any]] = []

    for i in range(1, max_iterations + 1):
        transcript = "\n".join(
            f"Thought: {h['thought']}\nAction: {h['action']} {json.dumps(h['input'])}\n"
            f"Observation: {json.dumps(h['observation'], default=str)[:2000]}"
            for h in history
        )
        prompt = (
            f"{instructions}\n\nTools:\n{tool_doc}\n- finish: end the task.\n\n"
            f"Previous steps:\n{transcript or '(none)'}\n\n"
            'Respond with JSON only: {"thought": "...", "action": "...", "input": {...}}'
        )
        with tracer().start_as_current_span("react.step") as span:
            span.set_attribute("react.iteration", i)
            try:
                step = parse_step(call_model(prompt, step_context(history)))
            except (ReactStepError, json.JSONDecodeError) as exc:
                # Feed the error back as an observation instead of failing the run.
                history.append(
                    {"thought": "", "action": "invalid", "input": {}, "observation": str(exc)}
                )
                continue

            action = step["action"]
            span.set_attribute("react.action", action)
            if action == "finish":
                history.append({**step, "observation": "done"})
                return ReactResult(True, i, history, step["input"])

            tool = by_name.get(action)
            if tool is None:
                observation: Any = f"unknown tool {action!r}"
            else:
                try:
                    observation = tool.fn(step["input"])
                except Exception as exc:  # tool errors are observations, not crashes
                    observation = f"error: {exc}"
            history.append({**step, "observation": observation})

    return ReactResult(False, max_iterations, history)
