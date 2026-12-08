# Deployment Guide

## Backend

1. Create PostgreSQL database.
2. Copy and configure `.env`.
3. Install dependencies.
4. Run `alembic upgrade head`.
5. Start with `uvicorn app.main:app --host 127.0.0.1 --port 8000`.
6. Verify `/api/v1/health`.

## Frontend

1. Configure `.env.local`.
2. Install dependencies.
3. Run `pnpm build`.
4. Start with `pnpm start` or deploy the Next.js build.

## Verification

- Login.
- Create project.
- Upload document.
- Generate brief.
- Run monitoring.
- Generate and export report.