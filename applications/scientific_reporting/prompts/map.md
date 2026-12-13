Task: fill every target field of a Method Validation Report from the available sources.

Sources are values extracted from the validation plan and columns from the lab results
(named "<input>.<column>"). For each target, call `propose` exactly once.

Guidance:
- Prefer an exact semantic match (same quantity, same unit) over a similar name.
- Inspect a source before proposing it when its preview is ambiguous.
- If nothing fits, propose source null with confidence 0. A human will fill it in.
- Confidence must be calibrated: below 0.8 means a reviewer must check it.
- Call `finish` once every target has a proposal.
