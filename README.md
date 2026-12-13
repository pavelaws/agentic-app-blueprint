# Agentic Application Blueprint

A configuration-driven framework for building enterprise agentic applications.
A use case is a folder of configuration (manifest, prompts, template), not a new codebase.

The reference use case is **Method Validation Report generation** (the DocGenie pattern):
plan + lab results + Word template in, compliant report out. The LLM extracts and maps,
a human reviews what the system is unsure about, and the document is assembled by code.

**Stack:** React · FastAPI · Python · LangGraph · ReAct · Amazon Bedrock · AgentCore · OpenTelemetry · GitHub Actions

## How it fits together

```
applications/<use case>/   application.yaml + prompts + samples      (what to build)
backend/app/engine/        manifest schema, node registry, graph builder, runner
backend/app/nodes/         reusable workflow nodes (ingest, extract, map, review, generate ...)
backend/app/agents/        bounded ReAct agent
backend/app/services/      model routing, response cache, artifacts, audit, events
backend/app/api/           FastAPI application layer (uploads, sessions, review, SSE)
frontend/                  React UI generated from the manifest
```

The engine runs **in-process** for development, or as an **AgentCore Runtime** agent in deployed
environments, where it inherits the platform's identity, isolation, gateway policies and observability.
See [docs/architecture.md](docs/architecture.md).

## Run locally (no AWS needed)

The default `MODEL_PROVIDER=stub` is a deterministic offline model, so the whole flow works without credentials.

```bash
# backend
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
uvicorn app.main:create_app --factory --reload --port 8000

# frontend (second terminal)
cd frontend
npm ci
npm run dev        # http://localhost:5173, proxies /api to :8000
```

Try it with the files in `applications/scientific_reporting/samples/`. The run pauses at review
because the template asks for a reviewer signature that no source provides.

To use Bedrock, copy `backend/.env.example` to `backend/.env` and set `MODEL_PROVIDER=bedrock`
with model IDs from your approved catalog.

## Add a new use case

1. Copy `applications/scientific_reporting` to `applications/<your_use_case>`.
2. Edit `application.yaml`: inputs, extraction fields, workflow nodes, thresholds, approval policy.
3. Edit the prompts in `prompts/`. Put `{{placeholders}}` in your Word template.
4. Run `pytest`. The manifest test fails if you reference a node that does not exist.

New behaviour that configuration cannot express goes into a new **registered node**
(`backend/app/nodes/`), reviewed once and reusable by every application.

## Test and lint

```bash
cd backend && ruff check . && ruff format --check . && pytest
cd frontend && npm run build
```

## CI/CD

| Workflow | Trigger | What it does |
|---|---|---|
| `ci.yml` | push, PR | lint + tests (offline), frontend typecheck + build, both images built |
| `deploy.yml` | manual (dev/qa/prod) or `v*` tag | builds the arm64 engine image, pushes to ECR, updates the AgentCore Runtime |

Deployments authenticate with GitHub OIDC (no stored AWS keys). Each target is a GitHub Environment;
protect `qa` and `prod` with required reviewers to make promotion an explicit approval.

## Configuration

All environment settings are in [`backend/.env.example`](backend/.env.example).
Deployed environments should use `ARTIFACT_STORE=s3`, `CHECKPOINTER=postgres` and `AUTH_MODE=jwt`
(or `trusted-header` behind an OIDC proxy).
