# API reference

Base: `/api`. JSON in/out. Session cookie `sos_session` (HttpOnly, SameSite=Strict). Every non-GET request must send
`X-CSRF-Token` (returned by `/api/auth/login` and `/api/auth/session`). Errors: `{"error": {"code", "message", "fields"?}}`.

| Status | Meaning |
|---|---|
| 401 `unauthenticated` / `mfa_required` | sign in (or supply TOTP code) |
| 403 `forbidden` / `csrf` / `mfa_required` | permission, scope, segregation of duties, CSRF |
| 404 `not_found` | also returned for records outside your scope (no existence leaks) |
| 409 `conflict` / `duplicate` / `insufficient_budget` / `match_failed` | business rule blocked the action |
| 422 `validation` | field errors in `error.fields` |
| 423 `locked` | account locked after 5 failed sign-ins (15 min) |
| 428 `confirmation_required` | high-impact action: resend with `_confirm: true` (records) or `confirm: true` (workflows) |
| 429 `rate_limited` | too many requests |

## Auth
| Method | Path | Body | Notes |
|---|---|---|---|
| POST | `/auth/login` | `username, password, mfa_code?` | rate-limited, lockout, audit |
| POST | `/auth/logout` | | |
| GET | `/auth/session` | | user, roles, permissions, nav, csrf, school |
| POST | `/auth/activate` | `token, password` | redeem activation/reset code |
| POST | `/auth/password` | `current_password, new_password` | signs out other sessions |
| POST | `/auth/mfa/setup` · `/auth/mfa/enable` | `code` | TOTP (RFC 6238) |

## Generic records (every module in `server/resources.py`)
| Method | Path | Notes |
|---|---|---|
| GET | `/r/{resource}?q=&f.{field}=&v.{virtual}=&sort=[-]field&page=&per_page=` | scoped list + FK labels |
| GET | `/r/{resource}/{id}` | record, related lists you may read, version history, `can_edit` |
| POST | `/r/{resource}` | validated create; autofilled owner fields; row must fall inside your scope |
| PATCH | `/r/{resource}/{id}` | field-level write roles; `_confirm` for high-impact fields |
| GET | `/r/{resource}/export.csv` | scoped CSV (formula-injection safe), audited |
| GET | `/search?q=` | global search across modules you can read |
| GET | `/meta/resources` · `/meta/access-matrix` · `/meta/status` | form/table metadata, live permission matrix, integrations |

## Workflows
| Method | Path | Notes |
|---|---|---|
| GET | `/workflows?status=&key=` | instances you initiated or can act on + definitions |
| GET | `/workflows/{id}` | steps (with `can_complete` / `blocked_reason`), approvals, events, handovers |
| POST | `/workflows/start` | `{workflow: recruitment|procurement|intervention|payroll, payload}` |
| POST | `/workflows/steps/{id}/complete` | form data; approvals need `decision` + `confirm: true` |
| POST | `/workflows/{id}/cancel` | initiator or leadership |
| GET | `/tasks` · POST `/tasks/onboarding/{id}/done` | my steps & onboarding items |
| POST | `/procurement/requests` | `{title, justification, items[], supplier_id?, budget_category?}` → Workflow C |

## Academics, timetable, operations
`GET /academics/curriculum-map?ay=` · `GET /academics/units/{id}` · `POST /academics/links/{unit_standards|lesson_outcomes|assessment_outcomes}/{id}` ·
`GET /academics/classes` · `GET /academics/gradebook/{teaching_assignment}` · `POST /academics/grades` ·
`GET|POST /academics/attendance/{class}` · `GET /students/{id}/overview` · `GET /timetable?class_id|teacher_id|student_id&status=` ·
`GET /timetable/conflicts` · `POST /timetable/generate {publish, confirm}` · `POST /finance/payments` · `POST /communications/{id}/{submit|approve_send|reject}` ·
`POST /meetings/{id}/book` · `POST /messages/{id}/read` · `GET /directory` · `POST /safeguarding/report` · `GET /students/lookup?q=`

## Dashboards & reports
`GET /dashboard` (role-specific) · `GET /reports/{enrollment|admissions|attendance|academic|declining|assessment_completion|finance|hr|procurement|student_affairs}`

## Agents & terminal
| Method | Path | Notes |
|---|---|---|
| GET | `/agents` · `/agents/{key}` | specs, tools, activity, handovers |
| POST | `/agents/{key}/run` | `{tool, args}` — runs with caller's permissions |
| POST | `/agents/{key}/ask` | `{question}` — routes to a tool; LLM only if configured; student integrity & safeguarding screens |
| POST | `/terminal` | `{input, agent?}` → result `{title, kind, blocks, interpreted?, requires_confirmation?, confirmation_token?}` |
| POST | `/terminal/confirm` | `{token, decline?}` — single-use, user-bound, 5-minute expiry |
| GET | `/terminal/commands` · `/terminal/history` | autocomplete list filtered by permission; your history |

## System
`GET /notifications` · `POST /notifications/read` · `POST /users/{id}/token {purpose}` · `GET|POST /users/{id}/roles` ·
`POST /system/backup` · `GET /system/health` · `GET /health` (unauthenticated liveness)
