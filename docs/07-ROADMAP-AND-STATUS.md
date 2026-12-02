# Development roadmap & implementation status (deliverable 10)

Legend: ✅ implemented & tested · 🟡 implemented, limited · 🧪 interface only (needs external service/credential) · ⏳ pending

## Phase status

| Phase | Scope | Status |
|---|---|---|
| 1 Foundation | Architecture, schema (≈105 tables, 5 migrations), auth, 26 roles, ~60 permissions, row scopes, design system, nav, dashboards, terminal | ✅ |
| 2 Academic platform | Student/teacher/parent portals, curriculum maps, unit planner (UbD/UDL/Gagné), lessons, assessments, rubrics, gradebook, portfolios, submissions | ✅ |
| 3 School administration | Admissions (Workflow A), student affairs, attendance, interventions (D), timetabling, communications, reporting | ✅ |
| 4 Enterprise operations | HR & recruitment (B), contracts, leave, finance, billing, budgets, payroll (E), procurement (C), inventory, assets | ✅ |
| 5 AI agent ecosystem | 14 agents with specs, 50+ tools, handovers, approvals, terminal integration | 🟡 rule-based; LLM interface 🧪 |
| 6 Intelligence | KPI dashboards, trends, decline detection, workload, conflict detection | 🟡 descriptive analytics; predictive models ⏳ |

## Feature status matrix

| Area | Feature | Status | Notes |
|---|---|---|---|
| Identity | Sign-in, sessions, CSRF, lockout, rate limits | ✅ | PBKDF2-SHA256 310k |
| Identity | TOTP MFA | ✅ | enforcement for privileged roles via `SOS_MFA_ENFORCE=1` |
| Identity | Activation / password reset codes | ✅ | delivered out-of-band; email delivery 🧪 |
| Identity | SSO (Google/Microsoft) | ⏳ | |
| Access | RBAC + ABAC scopes, field restrictions, audited reads | ✅ | tested |
| Access | Segregation of duties | ✅ | tested in workflows B, C, E and communications |
| Data | Migrations, FKs, constraints, version history, CSV export, backups | ✅ | SQLite online backup API |
| Data | PostgreSQL | ⏳ | schema portable; see port plan in 01-ARCHITECTURE |
| Data | Encryption at rest | ⏳ | deployment responsibility (encrypted volume / TDE) |
| Data | File/document uploads | 🟡 | text documents (offer letters, contracts) stored; binary upload & object storage ⏳ |
| Workflows | A Admission, B Recruitment, C Procurement, D Intervention, E Payroll | ✅ | end-to-end tests |
| Workflows | Leave approval, communications approval | ✅ | simple approvals outside engine |
| Workflows | Exit clearance, contract renewal, termination | ⏳ | data model ready |
| Agents | Academic, LXD, Teacher, Admissions, Student Affairs, HR, Finance, Procurement, Timetable, Comms, Safeguarding, Reporting, IT | 🟡 | deterministic tools on live data; honest labelling |
| Agents | Student Learning agent explanations / practice generation | 🧪 | needs AI provider; integrity & safeguarding screens ✅ |
| Agents | Anthropic provider | 🧪 | implemented, never called without key; untested here |
| Agents | RAG over school documents | ⏳ | retrieval is permission-aware SQL today |
| LXD | Controlled release LXD-IMTR-0.1-LOCKED: audit engine, test runs (A/B/C), feedback & review | ✅ | rule-based heuristics within LXD-01; content VERIFY is human |
| Terminal | Structured + NL commands, autocomplete, history, confirmations, logs, agent routing | ✅ | NL parser is rule-based |
| Finance | Billing, invoices, recorded payments, budgets, reservations | ✅ | |
| Finance | Payment gateways (ABA PayWay, GCash, cards), bank payroll file | 🧪 | payments are records only |
| Finance | Financial statements (P&L, balance sheet), forecasting | ⏳ | cash-flow & budget variance ✅ |
| Comms | In-app messages, announcements with approval, notifications | ✅ | email/SMS 🧪 |
| Timetable | Generator, conflict detection, publish gate, substitutions | ✅ | exam scheduling via events 🟡 |
| Compliance | Configurable frameworks (KH, PH DPA, GDPR), retention policies | 🟡 | configuration records; automated retention jobs ⏳ |
| UX | Responsive, dark mode, keyboard navigation, ARIA labels | ✅ | formal WCAG audit ⏳ |

## Next iterations (recommended order)
1. Port to Node.js/TypeScript + PostgreSQL (keep API contract; add row-level security as defence in depth).
2. Connect AI provider; add RAG over curriculum documents with per-user retrieval filters; evaluation harness for agent outputs.
3. Email/SMS delivery + notification preferences enforcement.
4. Payment gateway & bank file integrations (with reconciliation), e-signature for contracts.
5. Exit clearance & contract renewal workflows; report cards; exam timetabling.
6. Predictive early-warning model (attendance + grades) with fairness review before use.
