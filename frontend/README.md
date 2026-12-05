# BriefReady Studio — Frontend

Next.js (App Router) + React + TypeScript + Tailwind CSS + shadcn/ui foundation for **BriefReady Studio**.

## Structure

```text
frontend/
├── .env.example          # Environment variable template (never commit .env.local)
├── components.json       # shadcn/ui configuration
├── next.config.ts        # Next.js configuration
├── package.json          # Frontend dependencies & scripts
├── tsconfig.json         # TypeScript configuration
└── src/
    ├── app/              # App Router pages, layout, and global Tailwind CSS
    ├── components/       # Application and shadcn/ui components
    └── lib/              # API client utilities and Tailwind class helpers
```

## Prerequisites

- Node.js 20+
- pnpm 10+

## Local Setup (Windows PowerShell)

```powershell
cd frontend
pnpm install
Copy-Item .env.example .env.local
```

Ensure `NEXT_PUBLIC_API_BASE_URL` in `.env.local` points to your running FastAPI server (default `http://127.0.0.1:8000`).

## Running the Frontend

```powershell
cd frontend
pnpm dev
```

Open `http://localhost:3000`.

## Build & Lint Checks

```powershell
cd frontend
pnpm lint
pnpm build
```
