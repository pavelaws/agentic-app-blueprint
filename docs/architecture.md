# Architecture

## Three layers

The framework separates **what a use case is** from **how agentic applications run** and from
**the platform they run on**. It is an application accelerator on top of an enterprise agentic
platform (such as one built on Amazon Bedrock AgentCore), not a competing platform.

```mermaid
flowchart TB
  subgraph UC["Use case definition (configuration)"]
    M["application.yaml<br/>inputs, fields, workflow, thresholds, approval policy"]
    P["prompts/*.md"]
    T["Word template<br/>{{placeholders}}"]
  end
  subgraph ENG["Application engine (this repo)"]
    GB["Graph builder"] --> NR["Node registry"]
    NR --> N1["ingest"] & N2["extract"] & N3["semantic_mapping<br/>(bounded ReAct)"] & N4["human_review<br/>(interrupt)"] & N5["generate<br/>(deterministic)"]
    MR["Model router + cache"]
    AU["Audit trail"]
  end
  subgraph PLAT["Agentic platform (AgentCore)"]
    RT["Runtime<br/>microVM per session"]
    GW["Gateway + policies"]
    ID["Identity"]
    OB["Observability"]
  end
  UC --> ENG
  ENG --> PLAT
  MR --> BR["Amazon Bedrock<br/>approved model catalog"]
```

| Application accelerator (this repo) | Agentic platform |
|---|---|
| Workflow composition from manifests | Agent runtime and isolation |
| React UI and human review experience | Agent identity and authorization |
| Domain prompts, schemas, templates | Governed model access |
| Reusable LangGraph nodes | Governed tool connectivity (Gateway) |
| Validation rules, approval policy | Platform policies, kill switch |
| Artifact management, audit records | Deployment lifecycle, observability |

## Deployment topology

```mermaid
flowchart LR
  U["Scientist"] -->|HTTPS| PX["OIDC auth proxy / ALB"]
  PX --> API["API container<br/>FastAPI + React<br/>(target: api)"]
  API -->|InvokeAgentRuntime| RT["AgentCore Runtime<br/>workflow engine<br/>(target: agentcore, arm64)"]
  API --> S3[("S3 artifacts<br/>uploads, intermediates,<br/>outputs, audit")]
  RT --> S3
  RT --> PG[("Postgres<br/>LangGraph checkpoints")]
  RT --> BR["Amazon Bedrock"]
  RT -.OTel.-> OB["AgentCore Observability<br/>/ CloudWatch"]
  API -.OTel.-> OB
```

`ENGINE_MODE=local` collapses this into one process for development. `ENGINE_MODE=agentcore`
requires shared state on both sides: `ARTIFACT_STORE=s3` and `CHECKPOINTER=postgres`.
The contract between API and runtime is covered by `tests/test_agentcore.py`.

## Workflow (reference use case)

```mermaid
flowchart LR
  A["ingest<br/>PDF/text, XLSX/CSV"] --> B["extract<br/>LLM, parallel per document"]
  B --> C["discover_template<br/>read {{placeholders}}"]
  C --> D["semantic_mapping<br/>bounded ReAct agent"]
  D --> E["validate<br/>flag low confidence"]
  E --> F{"human_review<br/>interrupt()"}
  F -->|approved / edited| G["generate<br/>deterministic .docx"]
  F -->|rejected| H
  G --> H["persist<br/>summary + audit"]
```

## Design decisions

**Manifests reference approved components, never code.** A manifest can only compose nodes that
exist in the registry. That keeps every executable path reviewed once, and makes a new use case a
configuration change that can be validated in CI (`tests/test_manifest.py`).

**Bounded ReAct.** The mapping agent is an explicit Reason, Act, Observe loop with a hard
`max_iterations` ceiling enforced in code. Malformed model output and tool errors become
observations, not crashes. Every step is written to the audit trail.

**Confidence-routed human review.** `human_approval: on_low_confidence` pauses only when a value is
missing or below `confidence_threshold`; `required` always pauses. The pause is a LangGraph
`interrupt()`, checkpointed, so the run survives restarts and resumes on any instance.

**Deterministic last mile.** No model is called in `generate`. Approved values are written into the
template by code, so a hallucination cannot enter the output at the final step.

**Model routing through logical names.** Nodes ask for `primary` or `lightweight`; the manifest maps
those to `reasoning` or `extraction`; runtime settings map those to approved Bedrock model IDs.
Use cases never hardcode a model, and the platform's model catalog stays authoritative.

**Response cache.** Identical (model, system, prompt) calls are served from disk with TTL and size
bounds. Re-runs of the same documents cost no tokens.

**Audit by default.** `run_started` records the full manifest and version; every model call records
prompt, output, tokens and cache hit; review decisions record reviewer, edits and comment.

**OpenTelemetry.** Spans per run, node, ReAct step and model call, using GenAI semantic conventions
(`gen_ai.request.model`, `gen_ai.usage.*`). In AgentCore Runtime, run under ADOT
(`opentelemetry-instrument`) and spans flow to AgentCore Observability.

## Known limits of the blueprint

- Sessions and the SSE event bus are in-memory in the API process. For more than one API instance,
  move sessions to the application database and events to a shared channel.
- In `agentcore` mode, progress events arrive when each invocation returns rather than live.
- Workflows are linear. Branching (`add_conditional_edges`) is a graph builder extension.
- The audit trail is rewritten whole on each record. For high volume, stream it to CloudWatch Logs
  or Firehose.
