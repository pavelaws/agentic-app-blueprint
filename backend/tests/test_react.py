import json

from app.agents.react import Tool, run_react


def test_react_stops_at_iteration_bound():
    calls = []

    def never_finishes(prompt, context):
        calls.append(1)
        return json.dumps({"thought": "again", "action": "ping", "input": {}})

    result = run_react(
        call_model=never_finishes,
        instructions="loop",
        tools=[Tool("ping", "noop", lambda _: "pong")],
        max_iterations=5,
        step_context=lambda h: {},
    )
    assert not result.finished
    assert result.iterations == 5
    assert len(calls) == 5


def test_react_turns_bad_output_and_tool_errors_into_observations():
    steps = iter(
        [
            "not json at all",
            json.dumps({"action": "boom", "input": {}}),
            json.dumps({"action": "missing_tool", "input": {}}),
            'Sure! ```json\n{"action": "finish", "input": {"ok": true}}\n```',
        ]
    )

    def boom(_):
        raise RuntimeError("tool failed")

    result = run_react(
        call_model=lambda p, c: next(steps),
        instructions="x",
        tools=[Tool("boom", "fails", boom)],
        max_iterations=10,
        step_context=lambda h: {},
    )
    assert result.finished
    assert result.final == {"ok": True}
    observations = [h["observation"] for h in result.history]
    assert "not JSON" in observations[0]
    assert observations[1] == "error: tool failed"
    assert "unknown tool" in observations[2]
