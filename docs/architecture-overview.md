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
3. Scope intelligence selects a deterministic decision schema from the project type, checks explicit coverage phrases, and stores missing decisions with both rationale and a suggested client question.
4. Requirement quality findings, dependencies, risks, clarifications, brief generation, change impact, monitoring and reporting derive from persisted records.
5. All analytics use actual database rows; unavailable values are reported as unavailable.

## Multi-tenancy

- Workspace is the tenant boundary.
- Projects belong to workspaces.
- RBAC checks occur in endpoints through `require_project_permission`.
- Queries are scoped by `project_id` and, where applicable, `workspace_id`.

## External services

- Optional OpenAI-compatible AI extraction; deterministic rule fallback when unconfigured.
- Optional local CPU-only embedding model; semantic features degrade safely when unavailable.
- No GPU or paid API is required for core operation.

## Client collaboration

- Workspace members create project-scoped invitation links with hashed tokens, expiry, and revocation.
- The public client portal exposes only questions submitted for client response and accepts clarification answers or project messages as immutable client-reply evidence.
- Invitation links are bearer credentials. The recipient email is informational only; no email delivery provider is configured.