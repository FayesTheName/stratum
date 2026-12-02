# Stratum — System Architecture

Deliverables covered here: **(1) system architecture diagram, (2) module dependency diagram,
(7) API architecture, (8) frontend structure, (9) backend structure.**

> **Runtime note.** The specification recommends Node.js/TypeScript/PostgreSQL/React. The build
> machine for this iteration had only Python 3.9 and SQLite available (no Node, npm, Homebrew or
> PostgreSQL). To deliver a *working* system instead of an un-runnable one, Phase 1–5 are built on a
> **zero-dependency Python standard-library backend + SQLite**, with a **framework-free,
> component-based ES-module frontend**. Everything is layered so the production path is a port, not
> a rewrite — see "Production target" below.

## 1. System architecture

```mermaid
flowchart TB
  subgraph Clients["Browser clients (desktop / tablet / mobile)"]
    S[Student portal]:::c
    T[Teacher workspace]:::c
    P[Parent portal]:::c
    A[Admin & department workspaces]:::c
    X[Command Terminal]:::c
  end

  subgraph Edge["HTTP layer  (server/http_core.py)"]
    SEC[Security headers · CSP · body limits · rate limiting]
    AUTH[Session auth · CSRF · MFA (TOTP)]
    ROUTER[Router → JSON REST API + static SPA]
  end

  subgraph Core["Application services"]
    RBAC[RBAC + ABAC scope engine<br/>server/rbac.py, scopes.py]
    RES[Generic resource service<br/>validation · versioning · export]
    DOM[Domain services<br/>academics · admissions · HR · finance ·<br/>procurement · timetable · safeguarding · reports]
    WF[Event-driven workflow engine<br/>server/workflows/]
    AG[Agent runtime — 14 agents<br/>server/agents/]
    TERM[Terminal: parser → validator → router<br/>server/terminal/]
    AI[Model-agnostic AI provider<br/>server/ai/provider.py]
  end

  subgraph Data["Data layer"]
    DB[(Relational DB<br/>SQLite now · PostgreSQL target)]
    AUD[(audit_logs)]
    VER[(record_versions)]
    BK[[Backups / CSV export]]
  end

  Clients --> Edge --> Core
  TERM --> AG
  TERM --> WF
  AG --> WF
  AG --> AI
  WF --> DOM
  RES --> RBAC
  DOM --> RBAC
  AG --> RBAC
  Core --> Data
  AI -. "only when configured, redacted context" .-> EXT[(External LLM API)]
  classDef c fill:#eef,stroke:#88a
```

Key properties:

* **One database, one identity.** `users` is the only identity table. `students`, `guardians` and
  `employees` link to it by `user_id`; no module keeps its own copy of a person.
* **Authorization is server-side.** The SPA hides what you can't use, but every API call is checked
  again by `rbac.py` (role permissions) and `scopes.py` (row-level / attribute rules such as
  "a parent sees only verified children" or "a teacher sees only students they teach").
* **Agents are services with their own scoped tool permissions**, invoked *on behalf of* a user.
  A tool runs only if the *calling user* holds the tool's permission, and data retrieval uses the
  *caller's* scope. Agents never borrow another user's rights.
* **Every consequential action** (writes, approvals, workflow steps, terminal executions, denials)
  is written to `audit_logs`.

## 2. Module dependency diagram

```mermaid
flowchart LR
  IAM[Identity & Access] --> ALL{{all modules}}
  AUD[Audit & Versioning] --> ALL
  WF[Workflow engine] --> ADM & HR & FIN & PROC & SA & ACA
  ADM[Admissions] -->|enrollment.confirmed| REG[Registrar / Student records]
  REG --> SA[Student Affairs]
  REG --> ACA[Academics: placement]
  REG --> FIN[Finance: billing profile + invoice]
  REG --> IT[IT: account provisioning]
  HR[HR & Recruitment] -->|budget check| FIN
  HR -->|contract active| PAY[Payroll profile]
  PAY --> FIN
  HR --> IT
  PROC[Procurement] -->|budget validation / reservation| FIN
  PROC --> INV[Inventory & Assets]
  ACA[Curriculum · LXD · Assessment] --> GB[Gradebook] --> RPT[Reporting]
  ACA --> TT[Timetabling]
  SA --> SG[Safeguarding (restricted)]
  SA -->|intervention| COMM[Communications]
  RPT --> DASH[Dashboards & Terminal]
```

## 7. API architecture

* Style: JSON REST under `/api`, cookie session + `X-CSRF-Token` header for all mutating requests.
* Error envelope: `{"error": {"code": "forbidden", "message": "..."}}` with proper HTTP status.
* Full reference: [`06-API.md`](06-API.md).

| Area | Endpoints |
|---|---|
| Auth | `POST /api/auth/login` · `POST /api/auth/logout` · `GET /api/auth/session` · `POST /api/auth/activate` · `POST /api/auth/password` · `POST /api/auth/mfa/setup` · `POST /api/auth/mfa/enable` |
| Metadata | `GET /api/meta/resources` · `GET /api/meta/nav` · `GET /api/meta/access-matrix` · `GET /api/meta/status` |
| Generic records | `GET/POST /api/r/{resource}` · `GET/PATCH /api/r/{resource}/{id}` · `GET /api/r/{resource}/export.csv` |
| Dashboards & reports | `GET /api/dashboard` · `GET /api/reports/{name}` · `GET /api/search?q=` |
| Academic | `GET /api/academics/curriculum-map` · `GET /api/academics/units/{id}` · `GET /api/academics/gradebook/{ta}` · `POST /api/academics/grades` · `GET/POST /api/academics/attendance/{class}` |
| Workflows | `GET /api/workflows` · `GET /api/workflows/defs` · `POST /api/workflows/start` · `GET /api/workflows/{id}` · `POST /api/workflows/steps/{id}/complete` · `GET /api/tasks` |
| Agents | `GET /api/agents` · `GET /api/agents/{key}` · `POST /api/agents/{key}/run` · `POST /api/agents/{key}/ask` |
| Terminal | `POST /api/terminal` · `POST /api/terminal/confirm` · `GET /api/terminal/commands` · `GET /api/terminal/history` |
| Timetable | `GET /api/timetable` · `POST /api/timetable/generate` (preview / publish) |
| System | `GET /api/notifications` · `POST /api/notifications/read` · `POST /api/system/backup` · `GET /api/system/health` |

## 8. Frontend structure

```
web/
  index.html            semantic shell (header, nav, main, dialog roots)
  css/tokens.css        design tokens (color, type, spacing, radius) + dark mode
  css/app.css           layout, components, responsive rules
  js/app.js             boot, hash router, shell (sidebar, search, notifications)
  js/api.js             fetch wrapper (CSRF, errors, 401 → login)
  js/ui.js              component kit: h(), cards, tables, forms, modals, toasts, charts (SVG)
  js/views/
    login.js            sign-in, MFA, account activation
    dashboard.js        role-specific dashboards (executive, teacher, student, parent, department)
    resource.js         generic list / detail / create / edit for every registered resource
    curriculum.js       curriculum map, unit planner (UbD/UDL/LXD), lesson planner (Gagné)
    gradebook.js        gradebook + attendance taking
    workflows.js        workflow list, instance timeline, step forms, approvals inbox
    agents.js           agent directory + agent console
    terminal.js         command center (history, autocomplete, confirmations, logs)
    timetable.js        weekly timetable, conflict check, generator
    misc.js             reports, notifications, settings/MFA, access matrix, system
```

## 9. Backend structure

```
server/
  app.py              entry point: migrations, seed-on-first-run, HTTP server
  config.py           environment-driven configuration (no secrets in code)
  db.py               connections, PRAGMA foreign_keys, transactions, migration runner
  migrations/*.sql    versioned schema (001 core … 005 workflows & agents)
  http_core.py        request/response, router, static files, security headers
  security.py         PBKDF2 passwords, sessions, CSRF, TOTP, rate limiter
  rbac.py             roles, permissions, role→permission grants
  scopes.py           row-level (ABAC) scope rules
  resources.py        resource registry: fields, validation, read/write scopes
  resource_service.py generic CRUD + versioning + CSV export + audit
  audit.py            audit log writer
  services/           domain logic (academics, admissions, hr, finance, procurement,
                      timetable, reports, safeguarding, notifications, search)
  workflows/          engine.py (state machine + event bus) and definitions.py (A–E + more)
  agents/             registry.py (14 agent specs) and tools.py (agent tool implementations)
  ai/provider.py      model-agnostic provider interface (none / anthropic), redaction
  terminal/           commands.py (registry), nlp.py (intent parser), service.py (validate/route/confirm)
  api.py              route table
  seed.py             clearly-labelled DEMONSTRATION data
tests/                unittest suites for auth, RBAC, workflows A–E, terminal, safeguarding
```

## Production target (port plan)

| Concern | This build | Production target |
|---|---|---|
| Runtime | Python 3.9 stdlib `http.server` (threaded) | Node.js 20 + TypeScript (Fastify/Nest) behind a reverse proxy |
| DB | SQLite with FK enforcement, WAL, migrations | PostgreSQL 16; same table design, `INTEGER` cents, `CHECK`s; add row-level security |
| Frontend | ES modules, no build step | Next.js + TypeScript; reuse the view/component boundaries 1:1 |
| Encryption at rest | not provided by SQLite | PostgreSQL TDE / encrypted volumes + KMS-managed keys |
| TLS | none locally (`127.0.0.1` only) | TLS termination at proxy; `SOS_COOKIE_SECURE=1` |
| Files | text documents in DB | object storage (S3-compatible) with signed URLs |
| Jobs | in-process event bus | durable queue (e.g. BullMQ / pg-boss) with the same event names |
