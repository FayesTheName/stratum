-- 003 School operations: admissions, enrollment, timetable, events, communications, safeguarding
CREATE TABLE admission_inquiries (
  id INTEGER PRIMARY KEY,
  family_name TEXT NOT NULL,
  contact_email TEXT NOT NULL COLLATE NOCASE,
  contact_phone TEXT,
  year_level_id INTEGER REFERENCES year_levels(id),
  source TEXT,
  status TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new','contacted','applied','closed')),
  notes TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE admission_applications (
  id INTEGER PRIMARY KEY,
  application_number TEXT NOT NULL UNIQUE,
  inquiry_id INTEGER REFERENCES admission_inquiries(id),
  applicant_first_name TEXT NOT NULL,
  applicant_last_name TEXT NOT NULL,
  date_of_birth TEXT NOT NULL,
  year_level_id INTEGER NOT NULL REFERENCES year_levels(id),
  academic_year_id INTEGER NOT NULL REFERENCES academic_years(id),
  guardian_first_name TEXT NOT NULL,
  guardian_last_name TEXT NOT NULL,
  guardian_email TEXT NOT NULL COLLATE NOCASE,
  guardian_phone TEXT,
  relationship TEXT NOT NULL DEFAULT 'parent',
  previous_school TEXT,
  learning_support_needs TEXT,
  status TEXT NOT NULL DEFAULT 'submitted' CHECK (status IN
    ('submitted','documents_verified','assessment_scheduled','evaluated','accepted','rejected','offered','deposit_paid','enrolled','withdrawn')),
  assessment_date TEXT,
  evaluation_score REAL,
  evaluation_notes TEXT,
  interview_date TEXT,
  decision_notes TEXT,
  decided_by INTEGER REFERENCES users(id),
  student_id INTEGER REFERENCES students(id),
  workflow_instance_id INTEGER REFERENCES workflow_instances(id),
  submitted_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX ix_app_status ON admission_applications(status);

CREATE TABLE admission_documents (
  id INTEGER PRIMARY KEY,
  application_id INTEGER NOT NULL REFERENCES admission_applications(id) ON DELETE CASCADE,
  doc_type TEXT NOT NULL CHECK (doc_type IN ('birth_certificate','previous_reports','passport','immunisation','photo','other')),
  received INTEGER NOT NULL DEFAULT 0,
  verified INTEGER NOT NULL DEFAULT 0,
  verified_by INTEGER REFERENCES users(id),
  UNIQUE (application_id, doc_type)
);

CREATE TABLE enrollments (
  id INTEGER PRIMARY KEY,
  student_id INTEGER NOT NULL REFERENCES students(id),
  academic_year_id INTEGER NOT NULL REFERENCES academic_years(id),
  year_level_id INTEGER NOT NULL REFERENCES year_levels(id),
  class_id INTEGER REFERENCES classes(id),
  status TEXT NOT NULL DEFAULT 'confirmed' CHECK (status IN ('confirmed','withdrawn','completed')),
  enrolled_on TEXT NOT NULL DEFAULT (date('now')),
  UNIQUE (student_id, academic_year_id)
);

CREATE TABLE onboarding_tasks (
  id INTEGER PRIMARY KEY,
  subject_type TEXT NOT NULL CHECK (subject_type IN ('student','employee')),
  subject_id INTEGER NOT NULL,
  task TEXT NOT NULL,
  owner_role TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','done')),
  due_date TEXT,
  completed_by INTEGER REFERENCES users(id),
  workflow_instance_id INTEGER REFERENCES workflow_instances(id)
);
CREATE INDEX ix_onboarding_subject ON onboarding_tasks(subject_type, subject_id);

CREATE TABLE timetable_periods (
  id INTEGER PRIMARY KEY,
  day_of_week INTEGER NOT NULL CHECK (day_of_week BETWEEN 1 AND 5),
  period_no INTEGER NOT NULL,
  start_time TEXT NOT NULL,
  end_time TEXT NOT NULL,
  UNIQUE (day_of_week, period_no)
);

CREATE TABLE timetable_entries (
  id INTEGER PRIMARY KEY,
  academic_year_id INTEGER NOT NULL REFERENCES academic_years(id),
  teaching_assignment_id INTEGER NOT NULL REFERENCES teaching_assignments(id) ON DELETE CASCADE,
  period_id INTEGER NOT NULL REFERENCES timetable_periods(id),
  room_id INTEGER REFERENCES rooms(id),
  status TEXT NOT NULL DEFAULT 'published' CHECK (status IN ('draft','published')),
  UNIQUE (academic_year_id, period_id, room_id, status)
);
CREATE INDEX ix_tt_period ON timetable_entries(period_id);

CREATE TABLE substitutions (
  id INTEGER PRIMARY KEY,
  timetable_entry_id INTEGER NOT NULL REFERENCES timetable_entries(id),
  date TEXT NOT NULL,
  substitute_teacher_id INTEGER NOT NULL REFERENCES teachers(id),
  reason TEXT,
  arranged_by INTEGER REFERENCES users(id),
  UNIQUE (timetable_entry_id, date)
);

CREATE TABLE school_events (
  id INTEGER PRIMARY KEY,
  title TEXT NOT NULL,
  event_type TEXT NOT NULL DEFAULT 'event' CHECK (event_type IN ('event','exam','holiday','meeting','trip','deadline')),
  starts_at TEXT NOT NULL,
  ends_at TEXT,
  location TEXT,
  audience TEXT NOT NULL DEFAULT 'all' CHECK (audience IN ('all','staff','parents','students')),
  description TEXT,
  created_by INTEGER REFERENCES users(id)
);

CREATE TABLE communications (
  id INTEGER PRIMARY KEY,
  comm_type TEXT NOT NULL CHECK (comm_type IN ('announcement','newsletter','memo','email')),
  audience TEXT NOT NULL CHECK (audience IN ('all','parents','staff','students')),
  title TEXT NOT NULL,
  body TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','pending_approval','approved','sent','rejected')),
  author_user_id INTEGER REFERENCES users(id),
  approved_by INTEGER REFERENCES users(id),
  drafted_by_agent TEXT,
  sent_at TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE messages (
  id INTEGER PRIMARY KEY,
  sender_user_id INTEGER NOT NULL REFERENCES users(id),
  recipient_user_id INTEGER NOT NULL REFERENCES users(id),
  subject TEXT NOT NULL,
  body TEXT NOT NULL,
  student_id INTEGER REFERENCES students(id),
  read_at TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX ix_messages_recipient ON messages(recipient_user_id, read_at);

CREATE TABLE meeting_slots (
  id INTEGER PRIMARY KEY,
  teacher_id INTEGER NOT NULL REFERENCES teachers(id),
  starts_at TEXT NOT NULL,
  duration_min INTEGER NOT NULL DEFAULT 15,
  location TEXT,
  guardian_id INTEGER REFERENCES guardians(id),
  student_id INTEGER REFERENCES students(id),
  status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','booked','cancelled')),
  UNIQUE (teacher_id, starts_at)
);

CREATE TABLE consent_forms (
  id INTEGER PRIMARY KEY,
  title TEXT NOT NULL,
  description TEXT NOT NULL,
  due_date TEXT,
  year_level_id INTEGER REFERENCES year_levels(id),
  created_by INTEGER REFERENCES users(id),
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE consent_responses (
  id INTEGER PRIMARY KEY,
  form_id INTEGER NOT NULL REFERENCES consent_forms(id) ON DELETE CASCADE,
  student_id INTEGER NOT NULL REFERENCES students(id),
  guardian_id INTEGER NOT NULL REFERENCES guardians(id),
  response TEXT NOT NULL CHECK (response IN ('granted','declined')),
  responded_at TEXT NOT NULL DEFAULT (datetime('now')),
  UNIQUE (form_id, student_id)
);

-- Restricted: visible only to safeguarding roles (enforced in scopes.py, audited on every read)
CREATE TABLE safeguarding_cases (
  id INTEGER PRIMARY KEY,
  case_number TEXT NOT NULL UNIQUE,
  student_id INTEGER NOT NULL REFERENCES students(id),
  category TEXT NOT NULL,
  summary TEXT NOT NULL,
  risk_level TEXT NOT NULL DEFAULT 'medium' CHECK (risk_level IN ('low','medium','high','urgent')),
  status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','monitoring','referred_external','closed')),
  reported_by INTEGER REFERENCES users(id),
  assigned_dsl_user_id INTEGER REFERENCES users(id),
  next_action_due TEXT,
  opened_at TEXT NOT NULL DEFAULT (datetime('now')),
  closed_at TEXT,
  closed_by INTEGER REFERENCES users(id),
  closure_rationale TEXT
);

CREATE TABLE safeguarding_notes (
  id INTEGER PRIMARY KEY,
  case_id INTEGER NOT NULL REFERENCES safeguarding_cases(id) ON DELETE CASCADE,
  note TEXT NOT NULL,
  created_by INTEGER REFERENCES users(id),
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE concern_flags (
  id INTEGER PRIMARY KEY,
  student_id INTEGER NOT NULL REFERENCES students(id),
  source TEXT NOT NULL CHECK (source IN ('attendance_pattern','grade_decline','manual')),
  detail TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new','reviewed','dismissed','escalated')),
  created_by_agent TEXT,
  reviewed_by INTEGER REFERENCES users(id),
  window_key TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  UNIQUE (student_id, source, window_key)
);
