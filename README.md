# Stratum — integrated, LXD-driven School Operating System

One platform for teaching & learning, curriculum design, families, admissions, people, finance, procurement and
student welfare — connected by an event-driven workflow engine, 14 permission-aware departmental agents and a
command terminal.

> **Demonstration data.** The seeded school, people and figures are fictional and labelled as such in the UI.

## Run it

Requirements: Python 3.9+ (standard library only — no packages to install).

```bash
python3 run.py
```

Open http://127.0.0.1:8710. On first run the database is created, migrated and seeded, and a random demo password
is written to `data/DEMO_CREDENTIALS.local.txt` (usernames are listed there and on the sign-in page). Set
`SOS_DEMO_PASSWORD` before first run to choose it yourself. Reset the demo by deleting the `data/` folder.

Tests:

```bash
python3 -m unittest discover -s tests -t .
```

Regenerate the agent & permission matrices after changing code:

```bash
python3 tools/gen_docs.py
```

## Try these as different roles
| Sign in as | Try |
|---|---|
| `principal` | Dashboard → My tasks → approve the pending admission decision; terminal: “Compare this year's enrollment with last year's.” |
| `teacher` (Head of Science) | Attendance to take, gradebook, Curriculum map → a unit → **LXD review** / **Draft a lesson** |
| `finance` then `finance2`, `director` | Payroll: Nov run awaits Director approval; start December (unpaid leave deducted) — reviewer must differ |
| `procurement`, `facilities`, `finance2` | Purchase requests at every stage; receiving must be a different person from the PO issuer |
| `registrar`, `finance` | Admission at “record deposit” → “confirm enrollment” → watch the agent handovers |
| `parent` / `student` | Family portal with two children / personal learning dashboard and learning assistant |
| `safeguarding` | Restricted cases (invisible even to Super Admin), closure requires confirmation + rationale |
| `teacher` / `coordinator` | **Learning → LXD test release**: run a controlled LXD-01 audit (Route A), decide modules, submit the 5-question feedback form; the coordinator reviews it as release owner |
| `superadmin` | Access matrix, role changes (confirmed, audited, cannot self-escalate) |

## Configuration (environment)
| Variable | Default | Purpose |
|---|---|---|
| `SOS_HOST` / `SOS_PORT` | 127.0.0.1 / 8710 | bind address |
| `SOS_DATA_DIR`, `SOS_DB_PATH`, `SOS_BACKUP_DIR` | `./data` | storage |
| `SOS_MFA_ENFORCE` | 0 | require TOTP for privileged roles |
| `SOS_COOKIE_SECURE` | 0 | set 1 behind HTTPS |
| `SOS_SESSION_IDLE_MIN` / `SOS_SESSION_ABS_HOURS` | 30 / 12 | session lifetime |
| `SOS_PROCUREMENT_MAJOR_CENTS` | 200000 | Director-approval threshold |
| `SOS_AI_PROVIDER`, `ANTHROPIC_API_KEY`, `SOS_AI_MODEL` | none | optional LLM for free-text agent answers |
| `SOS_LXD_KIT_DIR` | — | folder holding the release owner's LXD kit files, for checksum verification |
| `SOS_SEED_DEMO` | 1 | seed demonstration data on an empty database |

## Documentation
1. [Architecture, module dependencies, API, frontend & backend structure](docs/01-ARCHITECTURE.md)
2. [Agent responsibility matrix](docs/02-AGENTS.md) (generated)
3. [Role & permission matrix](docs/03-ROLES-PERMISSIONS.md) (generated)
4. [Cross-department workflows](docs/04-WORKFLOWS.md)
5. [Data model / ERD](docs/05-DATA-MODEL.md)
6. [API reference](docs/06-API.md)
7. [Roadmap & implemented / mocked / pending status](docs/07-ROADMAP-AND-STATUS.md)
8. [LXD controlled release (LXD-IMTR-0.1-LOCKED)](docs/08-LXD-CONTROLLED-RELEASE.md)
9. [Changelog](CHANGELOG.md)

## What is real vs. not (summary)
* **Real:** database, relationships, permissions, workflows, approvals, segregation of duties, audit, dashboards, reports, terminal, timetable generator, all forms and buttons.
* **Rule-based, not AI:** all 14 agents run deterministic tools over live data. Natural-language understanding in the terminal is pattern-based.
* **Not connected:** AI model (unless configured), email/SMS, payment gateways, banks, e-signature, SSO, object storage. Payments are **recorded**, never executed.
