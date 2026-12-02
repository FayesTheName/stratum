# Database entity relationship diagram (deliverable 6)

Schema: `server/migrations/001…005.sql` (≈105 tables). Foreign keys are enforced (`PRAGMA foreign_keys=ON`), money is
`INTEGER` cents, statuses are `CHECK`-constrained, and duplicate guards are `UNIQUE` constraints. Below: the core relationships.

```mermaid
erDiagram
  SCHOOLS ||--o{ CAMPUSES : has
  SCHOOLS ||--o{ ACADEMIC_YEARS : has
  ACADEMIC_YEARS ||--o{ TERMS : has
  SCHOOLS ||--o{ DEPARTMENTS : has
  SCHOOLS ||--o{ YEAR_LEVELS : has

  USERS ||--o{ USER_ROLES : has
  ROLES ||--o{ USER_ROLES : grants
  ROLES ||--o{ ROLE_PERMISSIONS : includes
  PERMISSIONS ||--o{ ROLE_PERMISSIONS : in
  USERS ||--o| STUDENTS : "identity of"
  USERS ||--o| GUARDIANS : "identity of"
  USERS ||--o| EMPLOYEES : "identity of"

  STUDENTS ||--o{ STUDENT_GUARDIANS : ""
  GUARDIANS ||--o{ STUDENT_GUARDIANS : "verified link"
  STUDENTS }o--|| YEAR_LEVELS : in
  CLASSES ||--o{ CLASS_ENROLLMENTS : ""
  STUDENTS ||--o{ CLASS_ENROLLMENTS : ""
  STUDENTS ||--o{ ENROLLMENTS : "per academic year"
  ADMISSION_APPLICATIONS |o--o| STUDENTS : "becomes (once)"

  EMPLOYEES ||--o| TEACHERS : "is"
  EMPLOYEES }o--|| DEPARTMENTS : in
  JOB_POSITIONS ||--o{ RECRUITMENT_APPLICATIONS : receives
  EMPLOYEES ||--o{ EMPLOYEE_CONTRACTS : has
  EMPLOYEE_CONTRACTS ||--o| PAYROLL_PROFILES : "derives"
  PAYROLL_RUNS ||--o{ PAYROLL_RECORDS : contains
  EMPLOYEES ||--o{ LEAVE_REQUESTS : requests

  CLASSES ||--o{ TEACHING_ASSIGNMENTS : ""
  SUBJECTS ||--o{ TEACHING_ASSIGNMENTS : ""
  TEACHERS ||--o{ TEACHING_ASSIGNMENTS : teaches
  TEACHING_ASSIGNMENTS ||--o{ TIMETABLE_ENTRIES : scheduled
  TIMETABLE_PERIODS ||--o{ TIMETABLE_ENTRIES : ""
  ROOMS ||--o{ TIMETABLE_ENTRIES : ""

  CURRICULUM_MAPS ||--o{ UNITS : sequences
  UNITS ||--o{ LEARNING_OUTCOMES : intends
  UNITS }o--o{ CURRICULUM_STANDARDS : "unit_standards"
  UNITS ||--o{ LESSONS : ""
  LESSONS }o--o{ LEARNING_OUTCOMES : "lesson_outcomes (taught)"
  UNITS ||--o{ ASSESSMENTS : ""
  ASSESSMENTS }o--o{ LEARNING_OUTCOMES : "assessment_outcomes (assessed)"
  ASSESSMENTS ||--o{ GRADES : ""
  STUDENTS ||--o{ GRADES : ""
  TEACHING_ASSIGNMENTS ||--o{ ASSIGNMENTS : issues
  ASSIGNMENTS ||--o{ SUBMISSIONS : ""
  STUDENTS ||--o{ PORTFOLIO_ENTRIES : curates
  STUDENTS ||--o{ ATTENDANCE_RECORDS : ""
  STUDENTS ||--o{ INTERVENTION_PLANS : ""
  STUDENTS ||--o{ SAFEGUARDING_CASES : "restricted"

  STUDENTS ||--o| BILLING_PROFILES : ""
  GUARDIANS ||--o{ INVOICES : pays
  INVOICES ||--o{ PAYMENTS : ""
  DEPARTMENTS ||--o{ BUDGETS : "per year & category"
  DEPARTMENTS ||--o{ PURCHASE_REQUESTS : raises
  PURCHASE_REQUESTS ||--o{ PURCHASE_REQUEST_ITEMS : ""
  PURCHASE_REQUESTS ||--o| PURCHASE_ORDERS : ""
  PURCHASE_ORDERS ||--o{ GOODS_RECEIPTS : ""
  PURCHASE_ORDERS ||--o{ SUPPLIER_INVOICES : ""
  SUPPLIER_INVOICES ||--o{ PAYMENTS : ""
  PURCHASE_REQUEST_ITEMS }o--o| INVENTORY_ITEMS : restocks

  WORKFLOW_INSTANCES ||--o{ WORKFLOW_STEPS : ""
  WORKFLOW_STEPS ||--o{ WORKFLOW_APPROVALS : ""
  WORKFLOW_INSTANCES ||--o{ WORKFLOW_EVENTS : ""
  AI_AGENTS ||--o{ AI_TASKS : ""
  USERS ||--o{ AUDIT_LOGS : acts
```

## Data ownership & integrity rules

| Entity | Owner (writes) | Duplicate guard / integrity |
|---|---|---|
| `users` | IT Administrator (provisioning), Super Administrator (roles) | `UNIQUE(username)`, `UNIQUE(email)` |
| `students` | Registrar (created only by Admission workflow or registrar) | `UNIQUE(first_name,last_name,date_of_birth)`; `UNIQUE(admission_application_id)`; handover re-checks case-insensitively |
| `guardians` | Registrar; guardian may edit own contact details | `UNIQUE(email)`; reused when a sibling enrolls |
| `student_guardians` | Registrar (verification) | parents see only `verified=1` links |
| `employees`, `employee_contracts` | HR (contracts issued only via Workflow B by the Director) | `UNIQUE(email)`, `UNIQUE(employee_number)` |
| `payroll_profiles`, `payroll_*` | Finance (agent derives profile from active contract) | `UNIQUE(employee_id)`, `UNIQUE(period)`, `UNIQUE(run_id, employee_id)` |
| `budgets` | Finance | `UNIQUE(dept, year, category)`; `CHECK(committed ≥ 0)` |
| `payments` | Finance | `CHECK` exactly one of invoice / supplier invoice / payroll run |
| `grades` | Teaching teacher | `UNIQUE(assessment_id, student_id)`; `released` gates student/parent visibility |
| `attendance_records` | Teacher / Student Affairs | `UNIQUE(student_id, class_id, date)` |
| `safeguarding_cases` | Safeguarding Lead only | reads audited; closure needs confirmation + rationale |
| `audit_logs`, `record_versions` | system only | append-only via code paths |

Indexes cover every high-traffic foreign key (see `CREATE INDEX` statements in migrations).
