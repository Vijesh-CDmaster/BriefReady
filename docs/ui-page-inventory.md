# BriefReady Studio — UI Page Inventory & Coverage (Final)

Last updated after the UI upgrade phases 1–3 (design foundation, app shell/dashboard,
analysis workspace) and the Playwright audit.

Legend:
- **Exists**: yes / partial / no (missing)
- **Shared layout**: `MarketingLayout`, `AuthLayout`, `DashboardShell` (root layout is always applied)
- **Tokens only**: no hardcoded palette/inline styles; uses design tokens and shared primitives
- **Audited**: passes axe WCAG 2.0/2.1 A+AA on desktop (1440×900) and mobile (390×844), no horizontal
  overflow, screenshots captured in light and dark (see `docs/screenshots/`)

## 1. Route & Screen Inventory

| Route | Screen name | Exists? | Shared layout | Tokens only | Restyled | Audited (axe + 4 screenshots) | Notes / backend status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `/` | Landing | yes | Marketing | yes | yes | yes | 3D hero (R3F) with static/reduced-motion fallback; scroll sections |
| `/register` | Sign Up | yes | Auth | yes | yes | yes | `POST /auth/register` |
| `/login` | Login | yes | Auth | yes | yes | yes | `POST /auth/login` |
| `/forgot-password` | Password Recovery (request) | yes | Auth | yes | yes | yes | `POST /auth/password/forgot` |
| `/reset-password` | Password Recovery (reset) | yes | Auth | yes | yes | yes | `POST /auth/password/reset` |
| `/dashboard` | Dashboard / project list | yes | DashboardShell | yes | yes | yes | Real-data stat cards, filter, table, single-CTA empty state; empty + populated captured |
| `/dashboard/projects/new` | Create Project | yes | DashboardShell | yes | yes | yes | `POST /workspaces/{id}/projects`, `detect-type` |
| `/dashboard/projects/[projectId]` | Project Detail & Request Intake | yes | DashboardShell | yes | yes | yes | Sources list, integrity hash, link to Analyse |
| `/dashboard/projects/[projectId]/analyse` | Analysis Launcher | yes | DashboardShell | yes | yes | yes | Lists preserved sources and prior runs, runs analysis |
| `/dashboard/projects/[projectId]/analysis` | Analysis Index Redirect | yes | server redirect | n/a | n/a | n/a | Redirects to `/analyse` |
| `/dashboard/projects/[projectId]/analysis/[analysisId]` | Analysis Workspace (incl. Evidence Viewer) | yes | DashboardShell | yes | yes | yes | Three-pane desktop / tabbed mobile, evidence highlight, animated connector, verify + human approval |
| `/design-system` | Design System reference | yes | Marketing | yes | yes | yes | Tokens, 9 requirement states, evidence primitives, motion |
| `not-found.tsx` | 404 | yes | Shared shell | yes | yes | yes | Real 404 route audited |
| `error.tsx` | Segment error boundary (500) | yes | Shared shell | yes | yes | no | Retry UI; not screenshot-audited (no deterministic trigger) |
| `dashboard/loading.tsx` + Skeletons | Loading states | yes | DashboardShell | yes | yes | n/a | Skeletons instead of spinners on data screens |
| Sheet / Command palette / Dialogs | Modals & overlays | yes | — | yes | yes | partial | Mobile nav sheet and ⌘K palette exercised in dashboards; axe covered |

### Missing screens (reported, not invented)

No route or backend workflow exists for these; they are **not** built:

| Screen | Status |
| --- | --- |
| Onboarding | no (missing) — no onboarding route or backend state |
| Scope Intelligence UI | no (missing) — `scope.py` engine exists but its router is **not mounted** in `app/api/v1/router.py`, so even the API is unreachable |
| Dependency Graph | no (missing) — no dependency endpoint |
| Conflict Resolution | no (missing) — findings exist only in the unmounted scope engine |
| Clarification Center | no (missing) — no questions endpoint |
| Client Reply Workspace | no (missing) — no reply-diff workflow |
| Scope Diff Review | no (missing) — no scope-diff endpoint |
| Brief Editor | no (missing) — no brief endpoint |
| Deliverables Checklist | no (missing) — no checklist endpoint |
| Approval Center | no (missing) — no brief-approval endpoint (per-requirement approval exists inside the workspace) |
| Version History | no (missing) — no brief-version endpoint |
| Project Settings | no (missing) — `PATCH /projects/{id}` and archive exist in the client but have no screen |
| Integration Settings | no (missing) — no integration endpoint |
| Export Center | no (missing) — no export endpoint |
| User Profile | no (missing) — only read-only `GET /auth/me` |

## 2. Shared Layouts & Components

| Group | Path | Status |
| --- | --- | --- |
| Root layout, fonts, providers | `src/app/layout.tsx`, `components/providers.tsx` | Geist Mono + Inter + Fraunces, theme provider, toaster |
| Marketing layout | `components/layouts/marketing-layout.tsx` | Header, theme toggle, footer, overflow-safe |
| Auth layout | `components/layouts/auth-layout.tsx` | Shared header + card frame |
| App shell | `src/app/dashboard/dashboard-shell.tsx` | Collapsible sidebar, mobile sheet, ⌘K palette, theme toggle, user menu, page transition |
| Design tokens | `src/app/globals.css` | Colors, 9 requirement-state tokens, radii, shadows, glass, motion durations/easings, light + dark |
| UI primitives | `src/components/ui/*` | button, badge, card, input, textarea, label, select, table, tabs, sheet, dialog, tooltip, skeleton, separator, command, sonner |
| Domain components | `components/status-badge.tsx`, `evidence-quote.tsx`, `motion-card.tsx`, `animated-number.tsx` | Status must pair color + icon + label; evidence quote states |
| Motion rules | `src/lib/motion.ts` | Shared easings/durations, `prefers-reduced-motion` respected |

## 3. Legacy style sweep (completed)

- No hardcoded palette classes remain in `src/**/*.tsx` (`slate-*`, `emerald-*`, `rose-*`, `amber-*`,
  `sky-*`, `violet-*`, `bg-white`, `text-white`): verified by repository-wide scan; only false positives
  (`translate-y-*`) remain.
- Hex colors remain only inside the WebGL scene (`components/landing/hero-3d-canvas.tsx`, three.js
  material colors) and CSS token definitions — intentional, not UI styling.
- Raw `<input>`/`<button>`/`<select>` replaced by shared primitives across auth, dashboard, project,
  and analysis screens; the one remaining native `<select>` (project type, analyse source) is styled
  with the same token classes because no shared Select primitive is wired for uncontrolled use.
- Inline `style=` props no longer used for layout/typography.

## 4. Audit evidence

`frontend/tests/ui-audit.spec.ts` (Playwright + `@axe-core/playwright`), 18 tests:
- 7 public routes × desktop/mobile × light/dark = 28 screenshots
- authenticated flow (dashboard empty/populated, new project, project detail, analyse launcher,
  analysis workspace) × desktop/mobile × light/dark = 16 screenshots
- reduced-motion check (no WebGL canvas, hero text intact)
- every run asserts zero axe violations (WCAG 2A/2AA) and no horizontal overflow

Screenshots are written to `docs/screenshots/`.

Latest run: 18 passed.

## 5. Verification commands run

- `backend/.venv/Scripts/python.exe -m pytest -q` → 87 passed
- `frontend`: `pnpm lint` → 0, `pnpm exec tsc --noEmit` → 0, `pnpm build` → 0
- `frontend`: `pnpm exec playwright test` → 18 passed
