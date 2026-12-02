# LXD controlled release in Stratum

Stratum applies the controlled release **LXD-IMTR-0.1-LOCKED** (LXD Controlled Manual Test Kit **v0.1.2**, issued 19 Oct 2026):

| Baseline | Version | Role in Stratum |
|---|---|---|
| LXD-00 | v0.1 | Principles behind the LXD agent's lesson drafts and design rules (`/lxd checklist`) |
| LXD-01 | v1.0 (LOCKED) | Design engine applied by `server/lxd/engine.py`: Core Kernel, scope, Primary Capability, 12 conditional modules, dependency cascade, coverage, Quality Integrity, KEEP/REFINE/ADD/REMOVE/VERIFY |
| OL-03 | v0.5.2 | Test routes A (audit), B (new design), C (revise reviewed resource) |

## Guarantees (from the kit's hard rules)

| Kit rule | How Stratum enforces it |
|---|---|
| Never edit, fork or re-issue the architecture | Release identifiers are constants in `server/lxd/release.py`; the API refuses any change other than distribution settings (403 `locked_release`). |
| Test resources/outputs are test samples | Every engine result carries `TEST OUTPUT — LXD-IMTR-0.1-LOCKED …`; the engine stores no sample as a rule, template or default (acceptance check *Test-sample separation*). |
| AUTO is advisory; overrides need reasons; dependencies checked | In a test run no module is active until the designer switches it ON/OFF (reason required) or explicitly accepts AUTO suggestions (AUTO reason recorded). Dependency cascade re-runs after every change. The quick preview (`/lxd audit`) is labelled “assumes AUTO accepted”. |
| Don't claim classroom outcomes before delivery | Planned design, review findings and observed learner evidence are separate sections; follow-up is `PENDING` unless lessons were delivered *and* results released, and even then results are shown as aggregates, not as measured LXD outcomes. |
| No identifiable learner information | Observed evidence is aggregate only; feedback submissions containing an enrolled student's full name are rejected. |
| Don't rewrite sources silently | Outcomes are reported with their original wording; the engine never edits units, lessons or assessments (it only reports REFINE/ADD/VERIFY). Content is always `VERIFY` (QI-02). |
| One plain-language form per test run | `lxd_feedback.test_run_id` is UNIQUE; five questions; fixed header *“LXD Controlled Manual Test Release - Feedback instrument only - Does not authorise architecture changes”*. |
| Release owner sets destination & window | Only `lxd.release.manage` (Academic Coordinator, Principal) can set the feedback destination and testing window; submissions after the deadline are refused. Stratum does not create an external inbox. |
| Release-owner review order | Review outcomes follow: source defect → operator error → configuration → existing rule → only then repeated structural gap (which requires notes). Reviewing never changes the architecture. |
| Checksums verify integrity, not DRM | Issued SHA-256 values are stored; `Verify local kit files` checks a folder set with `SOS_LXD_KIT_DIR`. The official manual PDF is **not** copied into Stratum or the repository. |

## Using it
1. Release owner: open **Learning → LXD test release**, record ownership, set feedback destination + window, optionally verify kit files.
2. Tester (teacher/HOD/coordinator): choose a unit and route (A recommended first), make module decisions, review coverage, findings and acceptance checks, then complete the five-question form.
3. Release owner: review feedback in order, export CSV for the release register.

Terminal: `/lxd release` · `/lxd audit unit=<id>` (or “Ask the LXD agent to review …”) · `/lxd checklist` · `/teacher lesson-plan generate unit=<id>`.

## Known limits
- The engine reads only what Stratum stores about a unit; resources outside Stratum (PDFs, slides) are not parsed. Content accuracy and answer keys are always left to human VERIFY.
- Primary Capability is a *candidate* derived from the highest-level outcome; the designer must confirm it.
- Module dependency checks use available fields (e.g. rubric attached = criteria present) and are heuristics within LXD-01's rules, not a replacement for the manual.
