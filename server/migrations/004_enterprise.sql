-- 004 Enterprise operations: HR, finance, payroll, procurement, inventory, facilities, IT
-- All money is stored as INTEGER cents.
CREATE TABLE recruitment_applications (
  id INTEGER PRIMARY KEY,
  position_id INTEGER NOT NULL REFERENCES job_positions(id),
  candidate_name TEXT NOT NULL,
  candidate_email TEXT NOT NULL COLLATE NOCASE,
  cv_summary TEXT,
  status TEXT NOT NULL DEFAULT 'received' CHECK (status IN ('received','shortlisted','interview','reference_check','recommended','hired','rejected')),
  interview_at TEXT,
  interview_feedback TEXT,
  score REAL,
  references_verified INTEGER NOT NULL DEFAULT 0,
  credentials_verified INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  UNIQUE (position_id, candidate_email)
);

CREATE TABLE employee_contracts (
  id INTEGER PRIMARY KEY,
  employee_id INTEGER NOT NULL REFERENCES employees(id),
  position_id INTEGER REFERENCES job_positions(id),
  contract_type TEXT NOT NULL DEFAULT 'fixed_term' CHECK (contract_type IN ('fixed_term','permanent','casual')),
  start_date TEXT NOT NULL,
  end_date TEXT,
  annual_salary_cents INTEGER NOT NULL CHECK (annual_salary_cents >= 0),
  allowances_cents INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','issued','active','expired','terminated')),
  issued_by INTEGER REFERENCES users(id),
  issued_at TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX ix_contracts_employee ON employee_contracts(employee_id);

CREATE TABLE employee_credentials (
  id INTEGER PRIMARY KEY,
  employee_id INTEGER NOT NULL REFERENCES employees(id),
  kind TEXT NOT NULL CHECK (kind IN ('degree','teaching_license','certification','background_check','first_aid')),
  name TEXT NOT NULL,
  issuer TEXT,
  issued_on TEXT,
  expires_on TEXT,
  verified INTEGER NOT NULL DEFAULT 0,
  verified_by INTEGER REFERENCES users(id)
);

CREATE TABLE leave_requests (
  id INTEGER PRIMARY KEY,
  employee_id INTEGER NOT NULL REFERENCES employees(id),
  leave_type TEXT NOT NULL CHECK (leave_type IN ('annual','sick','unpaid','professional','parental')),
  start_date TEXT NOT NULL,
  end_date TEXT NOT NULL,
  days REAL NOT NULL CHECK (days > 0),
  reason TEXT,
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected','cancelled')),
  approved_by INTEGER REFERENCES users(id),
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  CHECK (end_date >= start_date)
);

CREATE TABLE performance_reviews (
  id INTEGER PRIMARY KEY,
  employee_id INTEGER NOT NULL REFERENCES employees(id),
  reviewer_employee_id INTEGER REFERENCES employees(id),
  period TEXT NOT NULL,
  rating TEXT CHECK (rating IN ('developing','effective','highly_effective')),
  strengths TEXT,
  development_areas TEXT,
  status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','shared','acknowledged'))
);

CREATE TABLE fee_structures (
  id INTEGER PRIMARY KEY,
  academic_year_id INTEGER NOT NULL REFERENCES academic_years(id),
  year_level_id INTEGER NOT NULL REFERENCES year_levels(id),
  name TEXT NOT NULL,
  amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),
  deposit_cents INTEGER NOT NULL DEFAULT 0,
  frequency TEXT NOT NULL DEFAULT 'term' CHECK (frequency IN ('annual','term')),
  UNIQUE (academic_year_id, year_level_id, name)
);

CREATE TABLE billing_profiles (
  id INTEGER PRIMARY KEY,
  student_id INTEGER NOT NULL UNIQUE REFERENCES students(id),
  payer_guardian_id INTEGER NOT NULL REFERENCES guardians(id),
  fee_structure_id INTEGER NOT NULL REFERENCES fee_structures(id),
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE invoices (
  id INTEGER PRIMARY KEY,
  invoice_number TEXT NOT NULL UNIQUE,
  student_id INTEGER REFERENCES students(id),
  guardian_id INTEGER REFERENCES guardians(id),
  admission_application_id INTEGER REFERENCES admission_applications(id),
  description TEXT NOT NULL,
  amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
  paid_cents INTEGER NOT NULL DEFAULT 0 CHECK (paid_cents >= 0),
  due_date TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'issued' CHECK (status IN ('draft','issued','partially_paid','paid','void')),
  issued_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX ix_invoices_student ON invoices(student_id);
CREATE INDEX ix_invoices_guardian ON invoices(guardian_id);

CREATE TABLE budgets (
  id INTEGER PRIMARY KEY,
  department_id INTEGER NOT NULL REFERENCES departments(id),
  academic_year_id INTEGER NOT NULL REFERENCES academic_years(id),
  category TEXT NOT NULL CHECK (category IN ('staffing','operations','resources','capital')),
  allocated_cents INTEGER NOT NULL CHECK (allocated_cents >= 0),
  committed_cents INTEGER NOT NULL DEFAULT 0 CHECK (committed_cents >= 0),
  spent_cents INTEGER NOT NULL DEFAULT 0 CHECK (spent_cents >= 0),
  UNIQUE (department_id, academic_year_id, category)
);

CREATE TABLE payroll_profiles (
  id INTEGER PRIMARY KEY,
  employee_id INTEGER NOT NULL UNIQUE REFERENCES employees(id),
  contract_id INTEGER NOT NULL REFERENCES employee_contracts(id),
  monthly_gross_cents INTEGER NOT NULL CHECK (monthly_gross_cents >= 0),
  allowances_cents INTEGER NOT NULL DEFAULT 0,
  tax_rate_bp INTEGER NOT NULL DEFAULT 1000 CHECK (tax_rate_bp BETWEEN 0 AND 5000),
  social_security_cents INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','suspended')),
  created_by_agent TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE payroll_runs (
  id INTEGER PRIMARY KEY,
  period TEXT NOT NULL UNIQUE,                    -- YYYY-MM
  status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','prepared','reviewed','approved','disbursed','cancelled')),
  total_gross_cents INTEGER NOT NULL DEFAULT 0,
  total_net_cents INTEGER NOT NULL DEFAULT 0,
  employee_count INTEGER NOT NULL DEFAULT 0,
  prepared_by INTEGER REFERENCES users(id), prepared_at TEXT,
  reviewed_by INTEGER REFERENCES users(id), reviewed_at TEXT,
  approved_by INTEGER REFERENCES users(id), approved_at TEXT,
  disbursed_by INTEGER REFERENCES users(id), disbursed_at TEXT,
  workflow_instance_id INTEGER REFERENCES workflow_instances(id)
);

CREATE TABLE payroll_records (
  id INTEGER PRIMARY KEY,
  run_id INTEGER NOT NULL REFERENCES payroll_runs(id) ON DELETE CASCADE,
  employee_id INTEGER NOT NULL REFERENCES employees(id),
  gross_cents INTEGER NOT NULL,
  allowances_cents INTEGER NOT NULL DEFAULT 0,
  unpaid_leave_days REAL NOT NULL DEFAULT 0,
  unpaid_leave_deduction_cents INTEGER NOT NULL DEFAULT 0,
  tax_cents INTEGER NOT NULL DEFAULT 0,
  social_security_cents INTEGER NOT NULL DEFAULT 0,
  net_cents INTEGER NOT NULL,
  UNIQUE (run_id, employee_id)
);

CREATE TABLE suppliers (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE,
  contact_email TEXT,
  phone TEXT,
  category TEXT,
  tax_id TEXT,
  rating REAL CHECK (rating BETWEEN 0 AND 5),
  on_time_delivery_pct REAL,
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','suspended'))
);

CREATE TABLE purchase_requests (
  id INTEGER PRIMARY KEY,
  pr_number TEXT NOT NULL UNIQUE,
  department_id INTEGER NOT NULL REFERENCES departments(id),
  requested_by_user_id INTEGER NOT NULL REFERENCES users(id),
  title TEXT NOT NULL,
  justification TEXT,
  budget_id INTEGER REFERENCES budgets(id),
  supplier_id INTEGER REFERENCES suppliers(id),
  total_cents INTEGER NOT NULL CHECK (total_cents > 0),
  status TEXT NOT NULL DEFAULT 'submitted' CHECK (status IN
    ('submitted','procurement_reviewed','budget_validated','approved','ordered','received','invoice_verified','paid','rejected')),
  workflow_instance_id INTEGER REFERENCES workflow_instances(id),
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE purchase_request_items (
  id INTEGER PRIMARY KEY,
  pr_id INTEGER NOT NULL REFERENCES purchase_requests(id) ON DELETE CASCADE,
  description TEXT NOT NULL,
  quantity INTEGER NOT NULL CHECK (quantity > 0),
  unit_cost_cents INTEGER NOT NULL CHECK (unit_cost_cents >= 0),
  inventory_item_id INTEGER REFERENCES inventory_items(id)
);

CREATE TABLE quotations (
  id INTEGER PRIMARY KEY,
  pr_id INTEGER NOT NULL REFERENCES purchase_requests(id) ON DELETE CASCADE,
  supplier_id INTEGER NOT NULL REFERENCES suppliers(id),
  amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
  valid_until TEXT,
  selected INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE purchase_orders (
  id INTEGER PRIMARY KEY,
  po_number TEXT NOT NULL UNIQUE,
  pr_id INTEGER NOT NULL UNIQUE REFERENCES purchase_requests(id),
  supplier_id INTEGER NOT NULL REFERENCES suppliers(id),
  total_cents INTEGER NOT NULL CHECK (total_cents > 0),
  status TEXT NOT NULL DEFAULT 'issued' CHECK (status IN ('issued','received','closed','cancelled')),
  issued_by INTEGER REFERENCES users(id),
  issued_at TEXT NOT NULL DEFAULT (datetime('now')),
  expected_delivery TEXT
);

CREATE TABLE goods_receipts (
  id INTEGER PRIMARY KEY,
  po_id INTEGER NOT NULL REFERENCES purchase_orders(id),
  received_by INTEGER NOT NULL REFERENCES users(id),
  received_on TEXT NOT NULL DEFAULT (date('now')),
  complete INTEGER NOT NULL DEFAULT 1,
  notes TEXT
);

CREATE TABLE supplier_invoices (
  id INTEGER PRIMARY KEY,
  po_id INTEGER NOT NULL REFERENCES purchase_orders(id),
  supplier_id INTEGER NOT NULL REFERENCES suppliers(id),
  invoice_ref TEXT NOT NULL,
  amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
  status TEXT NOT NULL DEFAULT 'received' CHECK (status IN ('received','matched','mismatch','paid')),
  received_on TEXT NOT NULL DEFAULT (date('now')),
  UNIQUE (supplier_id, invoice_ref)
);

CREATE TABLE payments (
  id INTEGER PRIMARY KEY,
  direction TEXT NOT NULL CHECK (direction IN ('incoming','outgoing')),
  invoice_id INTEGER REFERENCES invoices(id),
  supplier_invoice_id INTEGER REFERENCES supplier_invoices(id),
  payroll_run_id INTEGER REFERENCES payroll_runs(id),
  amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
  method TEXT NOT NULL DEFAULT 'bank_transfer',
  reference TEXT,
  paid_on TEXT NOT NULL DEFAULT (date('now')),
  recorded_by INTEGER REFERENCES users(id),
  note TEXT,
  CHECK ((invoice_id IS NOT NULL) + (supplier_invoice_id IS NOT NULL) + (payroll_run_id IS NOT NULL) = 1)
);
CREATE INDEX ix_payments_invoice ON payments(invoice_id);

CREATE TABLE expenses (
  id INTEGER PRIMARY KEY,
  department_id INTEGER NOT NULL REFERENCES departments(id),
  budget_id INTEGER REFERENCES budgets(id),
  description TEXT NOT NULL,
  amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
  incurred_on TEXT NOT NULL DEFAULT (date('now')),
  source_type TEXT,
  source_id INTEGER,
  recorded_by INTEGER REFERENCES users(id)
);

CREATE TABLE inventory_items (
  id INTEGER PRIMARY KEY,
  sku TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  category TEXT,
  quantity INTEGER NOT NULL DEFAULT 0 CHECK (quantity >= 0),
  reorder_level INTEGER NOT NULL DEFAULT 0,
  unit TEXT NOT NULL DEFAULT 'each',
  room_id INTEGER REFERENCES rooms(id)
);

CREATE TABLE assets (
  id INTEGER PRIMARY KEY,
  asset_tag TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  category TEXT,
  purchase_cost_cents INTEGER,
  acquired_on TEXT,
  status TEXT NOT NULL DEFAULT 'in_service' CHECK (status IN ('in_service','maintenance','retired')),
  assigned_employee_id INTEGER REFERENCES employees(id),
  room_id INTEGER REFERENCES rooms(id),
  po_id INTEGER REFERENCES purchase_orders(id)
);

CREATE TABLE maintenance_requests (
  id INTEGER PRIMARY KEY,
  room_id INTEGER REFERENCES rooms(id),
  title TEXT NOT NULL,
  description TEXT,
  priority TEXT NOT NULL DEFAULT 'normal' CHECK (priority IN ('low','normal','high','urgent')),
  status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','in_progress','done')),
  reported_by INTEGER REFERENCES users(id),
  assigned_employee_id INTEGER REFERENCES employees(id),
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE it_tickets (
  id INTEGER PRIMARY KEY,
  title TEXT NOT NULL,
  description TEXT,
  category TEXT NOT NULL DEFAULT 'support' CHECK (category IN ('support','access_request','incident','security')),
  priority TEXT NOT NULL DEFAULT 'normal' CHECK (priority IN ('low','normal','high','urgent')),
  status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','in_progress','resolved')),
  requester_user_id INTEGER REFERENCES users(id),
  assignee_user_id INTEGER REFERENCES users(id),
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
