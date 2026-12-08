# CodeAstra / BriefReady Studio — Architecture Overview

## Applications

- `frontend/`: Next.js App Router, React, TypeScript, Tailwind CSS, shadcn/ui.
- `backend/`: FastAPI, SQLAlchemy, Alembic, PostgreSQL.
- `backend/tests/`: pytest API/integration tests.
- `frontend/tests/`: Playwright browser tests.

## Backend modules

- `app/api/v1/endpoints`: HTTP controllers.
- `app/modules`: domain services for analysis, briefs, clarifications, changes, risks, monitoring, reporting, documents, embeddings, audit, auth, workspaces.
- `app/models`: SQLAlchemy models.
- `migrations/versions`: Alembic migration chain through `0023_project_monitoring`.

## Data flow

1. Client request text or document is stored verbatim as immutable evidence.
2. Analysis extracts requirements.
3. Requirement quality findings, dependencies, risks, clarifications, brief generation, change impact, monitoring and reporting derive from persisted records.
4. All analytics use actual database rows; unavailable values are reported as unavailable.

## Multi-tenancy

- Workspace is the tenant boundary.
- Projects belong to workspaces.
- RBAC checks occur in endpoints through `require_project_permission`.
- Queries are scoped by `project_id` and, where applicable, `workspace_id`.

## External services

- Optional OpenAI-compatible AI extraction; deterministic rule fallback when unconfigured.
- Optional local CPU-only embedding model; semantic features degrade safely when unavailable.
- No GPU or paid API is required for core operation.