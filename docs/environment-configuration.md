# Environment Configuration Guide

## Backend

Copy `backend/.env.example` to `backend/.env`. Never commit `.env`.

Required production values:

- `APP_ENV=production`
- `DEBUG=false`
- `DATABASE_URL` pointing to PostgreSQL
- `SECURITY_SECRET_KEY` long random value
- `CORS_ORIGINS` exact frontend origin(s)

Optional:

- `AI_BASE_URL`, `AI_API_KEY`, `AI_MODEL` for AI extraction
- `BRIEFREADY_EMBEDDING_MODEL_PATH` for local embeddings
- `DB_ECHO`, `DB_POOL_PRE_PING`, `DB_CONNECT_TIMEOUT_SECONDS`

## Frontend

Copy `frontend/.env.example` to `frontend/.env.local`. Never commit `.env.local`.

Required:

- `NEXT_PUBLIC_API_BASE_URL` pointing to the backend API origin

## Secret handling

- Secrets are stored only in environment variables or the host secret store.
- No secrets are committed.
- CSRF signing key is mandatory in production.
- AI keys are read from settings and never returned to clients.