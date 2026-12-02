# Changelog

## 0.2.0 — 2026-12-02 · LXD controlled release integration

### Added
- **LXD-IMTR-0.1-LOCKED** registered as a locked release (LXD-00 v0.1, LXD-01 v1.0, OL-03 v0.5.2; kit v0.1.2) with issued SHA-256 checksums and local-copy verification (`SOS_LXD_KIT_DIR`). Migration `006_lxd_release.sql`.
- LXD-01 audit engine (`server/lxd/engine.py`): OL-03 routes A/B/C, Core Kernel, scope, candidate Primary Capability, advisory AUTO modules with reasoned manual overrides, dependency cascade, COVERED/PARTIAL/UNREPRESENTED coverage, outcome → action → evidence → response chain, Quality Integrity (incl. timing arithmetic), five validation checks, 14 acceptance checks, findings with type/priority, deployment preview and draft Final Design Contract.
- Controlled manual test runs, the plain-language feedback form v0.2 (one per run, fixed header, learner-name guard) and a release-owner review queue following the kit's review order; CSV export.
- Permissions `lxd.test` and `lxd.release.manage`; terminal `/lxd release`, `/lxd audit`.
- 9 new tests (45 total).

### Changed
- LXD agent (AG-02) now applies the released architecture; the earlier home-grown “10 considerations” review was removed.
- LXD lesson drafts follow LXD-00/LXD-01 (experience before explanation; action, function, evidence, response per activity) with validated time arithmetic.

## 0.1.0 — 2026-12-02 (first working build)

### Added
- **Foundation:** zero-dependency Python HTTP server, SQLite schema (5 migrations, ≈105 tables) with enforced foreign keys,
  CHECK constraints and duplicate guards; migration runner; demo seed driven through the real workflow engine.
- **Security:** PBKDF2 passwords, HttpOnly/SameSite sessions with idle & absolute expiry, CSRF tokens, strict CSP,
  rate limiting, account lockout, TOTP MFA, activation/reset codes, audit log of actions and denials, version history.
- **Access control:** 26 roles, ~60 named permissions, per-role row scopes (teaching, children, own, department, custom),
  field-level restrictions, audited reads for safeguarding, role-specific navigation, live access matrix.
- **Generic records:** 70+ modules with validated forms, search, filters, sorting, pagination, CSV export and related lists.
- **Academic:** curriculum map, LXD unit planner (UbD stages, UDL, alignment matrix of outcomes × lessons × assessments),
  Gagné lesson planner, assessments, rubrics, gradebook with release control, attendance taking, portfolios, submissions.
- **Workflows A–E:** admission → onboarding handover; recruitment → contract → accounts & payroll profile; procurement with
  budget reservation, thresholds, 3-way match; academic intervention; payroll with three-person segregation.
- **Agents:** 14 agent specifications and 50+ rule-based tools; inter-agent handovers; attendance pattern scanning;
  LXD unit review (10 considerations) and lesson drafting; student integrity guard and safeguarding disclosure alert.
- **Terminal:** structured and natural-language commands, autocomplete, history, confirmation tokens for workflow/approval
  actions, action-kind labelling, execution log.
- **Dashboards:** executive, teacher, student, parent and department views; reports page; SVG charts; dark mode; responsive.
- **Tests:** 36 automated tests (access control, workflows, terminal, agents, HTTP security).
- **Docs:** architecture, generated agent & permission matrices, workflows, ERD, API, roadmap/status.

### Changed
- Product named **Stratum** (was a working title).
- Navigation narrowed per role; personal records grouped under “My work”.

### Known limitations
- Built on Python/SQLite because Node.js/PostgreSQL were unavailable on the build machine; port plan documented.
- External integrations (AI provider, email/SMS, payments, banks, e-signature, SSO) are interfaces only.
