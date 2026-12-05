# BriefReady Studio

Evidence-driven project scope intelligence system.

> **Core Principle:** The LLM proposes. Deterministic code verifies. The human approves. Version history preserves the decision.

## Repository Structure

```text
.
├── frontend/             # Next.js + React + TypeScript + Tailwind CSS + shadcn/ui
├── backend/              # Python FastAPI + SQLAlchemy + Pydantic + PostgreSQL
├── .gitignore            # Shared repository ignore rules
└── README.md             # Repository overview and quick start
```

## Quick Start

Both applications run independently in local development.

### 1. Backend (FastAPI + PostgreSQL)

See [backend/README.md](./backend/README.md) for full details.

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
# Update DATABASE_URL in backend/.env with your PostgreSQL credentials
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Verify health endpoint: `http://127.0.0.1:8000/api/v1/health`

### 2. Frontend (Next.js + TypeScript + Tailwind CSS + shadcn/ui)

See [frontend/README.md](./frontend/README.md) for full details.

```powershell
cd frontend
pnpm install
Copy-Item .env.example .env.local
pnpm dev
```

Open: `http://localhost:3000`
