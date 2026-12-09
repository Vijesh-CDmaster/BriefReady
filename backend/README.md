# BriefReady Studio — Backend

FastAPI + SQLAlchemy + Pydantic backend foundation for **BriefReady Studio**.

## Structure

```text
backend/
├── .env.example          # Environment variable template (never commit .env)
├── pyproject.toml        # Project metadata & pytest configuration
├── requirements.txt      # Core runtime and test dependencies
├── app/
│   ├── main.py           # FastAPI app factory, CORS, and router mounting
│   ├── core/             # Environment settings and safe logging configuration
│   ├── db/               # SQLAlchemy DeclarativeBase, engine, session, DB health probe
│   ├── schemas/          # Pydantic v2 response contracts
│   ├── api/v1/           # Versioned HTTP endpoints (/api/v1)
│   └── modules/          # Future domain modules (isolated from HTTP handlers)
└── tests/
    └── test_health.py    # Health-check endpoint tests
```

## Prerequisites

- Python 3.11+
- PostgreSQL 15+ (optional for initial liveness checks; required for database connectivity)

## Local Setup (Windows PowerShell)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` and set your PostgreSQL credentials in `DATABASE_URL`:

```env
DATABASE_URL="postgresql+psycopg://<username>:<password>@localhost:5432/briefready_studio"
```

Create the database in PostgreSQL if it does not exist yet:

```sql
CREATE DATABASE briefready_studio;
```

## Running the API Server

```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- Health check: `http://127.0.0.1:8000/api/v1/health`
- OpenAPI docs: `http://127.0.0.1:8000/api/v1/docs`

## Database Migrations (Alembic)

Alembic reads `DATABASE_URL` from `.env`; migrations are additive and must never
recreate the database.

```powershell
cd backend
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic downgrade -1
```

Inspect the live database before/after migrating:

```powershell
.\.venv\Scripts\python.exe -m scripts.inspect_database
```

### Schema overview (Milestone 1)

| Table | Purpose |
| --- | --- |
| `users` | Accounts; Argon2id `password_hash` column reserved for Milestone 2 |
| `auth_sessions` | Opaque session tokens (SHA-256 digest only) with expiry/revocation |
| `workspaces` | Tenant boundary |
| `workspace_members` | Per-workspace role; CHECK constraint limits roles |
| `projects` | Workspace projects; CHECK constraint limits statuses |
| `client_requests` | Immutable original client evidence with integrity hash and soft delete |

`client_requests` is protected twice: SQLAlchemy guards reject evidence rewrites
and hard deletes, and the initial migration installs a PostgreSQL trigger that
rejects the same operations for SQL issued outside the ORM.

## Demo Account (development only)

Create a ready-to-use login for demos and reviews:

```powershell
cd backend
.\.venv\Scripts\python.exe -m scripts.create_demo_user
```

| Field | Value |
| --- | --- |
| Email | `demo@briefready.studio` |
| Password | `DemoPass123!` |

The script is safe to run again: it keeps an existing account and changes
nothing. Add `--reset-password` to set the demo password again. These
credentials are for local development only; never seed them in production.

## Running Tests

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest
```

Tests never read `.env`: the `tests/conftest.py` fixture disables the settings
env file and resets cached settings and engine state before and after each test.
