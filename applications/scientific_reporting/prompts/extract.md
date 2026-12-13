Extract the following fields from the document below.

Fields (JSON schema of what to look for):
{{fields}}

Rules:
- Copy values exactly as written, including units.
- If a field is not stated, omit it. Never infer or invent a value.
- Give a confidence between 0 and 1 and quote the evidence line.

Return JSON only, in this shape:
{"<field id>": {"value": "...", "confidence": 0.0, "evidence": "..."}}

Document:
<document>
{{document}}
</document>
