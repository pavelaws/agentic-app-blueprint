# One Dockerfile, two images (build from the repo root):
#   docker build --target api       -t agentic-app-api .        # FastAPI + React UI (ECS/App Runner)
#   docker build --target agentcore -t agentic-app-engine .     # workflow engine for AgentCore Runtime
# AgentCore Runtime requires linux/arm64 images:
#   docker buildx build --platform linux/arm64 --target agentcore ...

FROM node:22-alpine AS frontend
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /srv
COPY backend/ ./backend/
RUN pip install ./backend
COPY applications/ ./applications/
ENV APPLICATIONS_DIR=/srv/applications CACHE_DIR=/tmp/llm-cache ARTIFACTS_DIR=/tmp/artifacts
RUN useradd --uid 10001 --create-home app && chown -R app /srv
USER app
WORKDIR /srv/backend

FROM base AS api
COPY --from=frontend --chown=app /src/frontend/dist /srv/frontend/dist
ENV FRONTEND_DIST=/srv/frontend/dist
EXPOSE 8000
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/health')"
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]

FROM base AS agentcore
EXPOSE 8080
CMD ["python", "-m", "app.agentcore_entrypoint"]
