-- 002 People and the academic core (curriculum, LXD, assessment, portfolios, attendance, support)
CREATE TABLE year_levels (
  id INTEGER PRIMARY KEY,
  school_id INTEGER NOT NULL REFERENCES schools(id),
  name TEXT NOT NULL,
  ordinal INTEGER NOT NULL,
  UNIQUE (school_id, name),
  UNIQUE (school_id, ordinal)
);

CREATE TABLE job_positions (
  id INTEGER PRIMARY KEY,
  department_id INTEGER NOT NULL REFERENCES departments(id),
  title TEXT NOT NULL,
  description TEXT,
  employment_type TEXT NOT NULL DEFAULT 'full_time' CHECK (employment_type IN ('full_time','part_time','contract')),
  budgeted_salary_cents INTEGER NOT NULL DEFAULT 0 CHECK (budgeted_salary_cents >= 0),
  fte REAL NOT NULL DEFAULT 1.0,
  status TEXT NOT NULL DEFAULT 'filled' CHECK (status IN ('requested','budget_confirmed','approved','open','filled','cancelled')),
  requested_by INTEGER REFERENCES users(id),
  workflow_instance_id INTEGER REFERENCES workflow_instances(id),
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE employees (
  id INTEGER PRIMARY KEY,
  user_id INTEGER UNIQUE REFERENCES users(id),
  employee_number TEXT NOT NULL UNIQUE,
  first_name TEXT NOT NULL,
  last_name TEXT NOT NULL,
  email TEXT NOT NULL UNIQUE COLLATE NOCASE,
  phone TEXT,
  department_id INTEGER REFERENCES departments(id),
  position_id INTEGER REFERENCES job_positions(id),
  job_title TEXT,
  employment_type TEXT NOT NULL DEFAULT 'full_time',
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('onboarding','active','on_leave','resigned','terminated')),
  hire_date TEXT,
  end_date TEXT,
  is_demo INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX ix_employees_dept ON employees(department_id);

CREATE TABLE teachers (
  id INTEGER PRIMARY KEY,
  employee_id INTEGER NOT NULL UNIQUE REFERENCES employees(id),
  specialization TEXT,
  max_periods_per_week INTEGER NOT NULL DEFAULT 24
);

CREATE TABLE students (
  id INTEGER PRIMARY KEY,
  user_id INTEGER UNIQUE REFERENCES users(id),
  student_number TEXT NOT NULL UNIQUE,
  first_name TEXT NOT NULL,
  last_name TEXT NOT NULL,
  preferred_name TEXT,
  date_of_birth TEXT NOT NULL,
  gender TEXT,
  year_level_id INTEGER NOT NULL REFERENCES year_levels(id),
  status TEXT NOT NULL DEFAULT 'enrolled' CHECK (status IN ('onboarding','enrolled','withdrawn','graduated','archived')),
  admission_application_id INTEGER UNIQUE REFERENCES admission_applications(id),
  learning_support_needs TEXT,
  medical_notes TEXT,
  is_demo INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  UNIQUE (first_name, last_name, date_of_birth)          -- duplicate-record guard
);
CREATE INDEX ix_students_year ON students(year_level_id);

CREATE TABLE guardians (
  id INTEGER PRIMARY KEY,
  user_id INTEGER UNIQUE REFERENCES users(id),
  first_name TEXT NOT NULL,
  last_name TEXT NOT NULL,
  email TEXT NOT NULL UNIQUE COLLATE NOCASE,           -- duplicate-record guard
  phone TEXT,
  address TEXT,
  preferred_language TEXT DEFAULT 'en',
  is_demo INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE student_guardians (
  student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
  guardian_id INTEGER NOT NULL REFERENCES guardians(id) ON DELETE CASCADE,
  relationship TEXT NOT NULL DEFAULT 'parent',
  is_primary INTEGER NOT NULL DEFAULT 0,
  can_view_reports INTEGER NOT NULL DEFAULT 1,
  verified INTEGER NOT NULL DEFAULT 0,
  verified_by INTEGER REFERENCES users(id),
  verified_at TEXT,
  PRIMARY KEY (student_id, guardian_id)
);
CREATE INDEX ix_sg_guardian ON student_guardians(guardian_id);

CREATE TABLE rooms (
  id INTEGER PRIMARY KEY,
  campus_id INTEGER NOT NULL REFERENCES campuses(id),
  name TEXT NOT NULL,
  capacity INTEGER NOT NULL DEFAULT 30,
  room_type TEXT NOT NULL DEFAULT 'classroom' CHECK (room_type IN ('classroom','lab','gym','studio','office','library','hall')),
  UNIQUE (campus_id, name)
);

CREATE TABLE classes (
  id INTEGER PRIMARY KEY,
  academic_year_id INTEGER NOT NULL REFERENCES academic_years(id),
  year_level_id INTEGER NOT NULL REFERENCES year_levels(id),
  name TEXT NOT NULL,
  homeroom_teacher_id INTEGER REFERENCES teachers(id),
  room_id INTEGER REFERENCES rooms(id),
  capacity INTEGER NOT NULL DEFAULT 24 CHECK (capacity > 0),
  UNIQUE (academic_year_id, name)
);

CREATE TABLE class_enrollments (
  class_id INTEGER NOT NULL REFERENCES classes(id) ON DELETE CASCADE,
  student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
  start_date TEXT NOT NULL DEFAULT (date('now')),
  PRIMARY KEY (class_id, student_id)
);
CREATE INDEX ix_ce_student ON class_enrollments(student_id);

CREATE TABLE subjects (
  id INTEGER PRIMARY KEY,
  department_id INTEGER NOT NULL REFERENCES departments(id),
  name TEXT NOT NULL UNIQUE,
  code TEXT NOT NULL UNIQUE
);

CREATE TABLE teaching_assignments (
  id INTEGER PRIMARY KEY,
  class_id INTEGER NOT NULL REFERENCES classes(id) ON DELETE CASCADE,
  subject_id INTEGER NOT NULL REFERENCES subjects(id),
  teacher_id INTEGER NOT NULL REFERENCES teachers(id),
  periods_per_week INTEGER NOT NULL DEFAULT 4 CHECK (periods_per_week BETWEEN 1 AND 15),
  UNIQUE (class_id, subject_id)
);
CREATE INDEX ix_ta_teacher ON teaching_assignments(teacher_id);

CREATE TABLE curriculum_standards (
  id INTEGER PRIMARY KEY,
  framework TEXT NOT NULL,
  code TEXT NOT NULL UNIQUE,
  subject_id INTEGER NOT NULL REFERENCES subjects(id),
  year_level_id INTEGER REFERENCES year_levels(id),
  strand TEXT,
  description TEXT NOT NULL
);

CREATE TABLE curriculum_maps (
  id INTEGER PRIMARY KEY,
  subject_id INTEGER NOT NULL REFERENCES subjects(id),
  year_level_id INTEGER NOT NULL REFERENCES year_levels(id),
  academic_year_id INTEGER NOT NULL REFERENCES academic_years(id),
  title TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','published','archived')),
  owner_teacher_id INTEGER REFERENCES teachers(id),
  UNIQUE (subject_id, year_level_id, academic_year_id)
);

CREATE TABLE units (
  id INTEGER PRIMARY KEY,
  curriculum_map_id INTEGER NOT NULL REFERENCES curriculum_maps(id) ON DELETE CASCADE,
  term_id INTEGER REFERENCES terms(id),
  sequence INTEGER NOT NULL DEFAULT 1,
  title TEXT NOT NULL,
  duration_weeks INTEGER NOT NULL DEFAULT 4 CHECK (duration_weeks BETWEEN 1 AND 40),
  approach TEXT NOT NULL DEFAULT 'inquiry' CHECK (approach IN ('inquiry','project','direct','mixed')),
  inquiry_question TEXT,
  enduring_understanding TEXT,
  learner_profile TEXT,
  prior_knowledge TEXT,
  udl_representation TEXT,
  udl_engagement TEXT,
  udl_expression TEXT,
  differentiation TEXT,
  feedback_strategy TEXT,
  reflection TEXT,
  status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','in_review','approved','in_progress','completed')),
  owner_teacher_id INTEGER REFERENCES teachers(id),
  updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX ix_units_map ON units(curriculum_map_id);

CREATE TABLE unit_standards (
  unit_id INTEGER NOT NULL REFERENCES units(id) ON DELETE CASCADE,
  standard_id INTEGER NOT NULL REFERENCES curriculum_standards(id),
  PRIMARY KEY (unit_id, standard_id)
);

CREATE TABLE learning_outcomes (
  id INTEGER PRIMARY KEY,
  unit_id INTEGER NOT NULL REFERENCES units(id) ON DELETE CASCADE,
  statement TEXT NOT NULL,
  bloom_level TEXT CHECK (bloom_level IN ('remember','understand','apply','analyze','evaluate','create')),
  solo_level TEXT CHECK (solo_level IN ('prestructural','unistructural','multistructural','relational','extended_abstract')),
  success_criteria TEXT,
  standard_id INTEGER REFERENCES curriculum_standards(id)
);
CREATE INDEX ix_outcomes_unit ON learning_outcomes(unit_id);

CREATE TABLE lessons (
  id INTEGER PRIMARY KEY,
  unit_id INTEGER NOT NULL REFERENCES units(id) ON DELETE CASCADE,
  teaching_assignment_id INTEGER REFERENCES teaching_assignments(id),
  title TEXT NOT NULL,
  planned_date TEXT,
  duration_min INTEGER NOT NULL DEFAULT 50,
  status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','planned','delivered','cancelled')),
  gain_attention TEXT, inform_objectives TEXT, recall_prior TEXT, present_content TEXT,
  guide_learning TEXT, elicit_performance TEXT, provide_feedback TEXT, assess_performance TEXT,
  enhance_transfer TEXT,
  differentiation TEXT,
  reflection TEXT,
  author_teacher_id INTEGER REFERENCES teachers(id),
  updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX ix_lessons_unit ON lessons(unit_id);
CREATE INDEX ix_lessons_date ON lessons(planned_date);

CREATE TABLE lesson_outcomes (
  lesson_id INTEGER NOT NULL REFERENCES lessons(id) ON DELETE CASCADE,
  outcome_id INTEGER NOT NULL REFERENCES learning_outcomes(id) ON DELETE CASCADE,
  PRIMARY KEY (lesson_id, outcome_id)
);

CREATE TABLE resources (
  id INTEGER PRIMARY KEY,
  unit_id INTEGER REFERENCES units(id) ON DELETE CASCADE,
  lesson_id INTEGER REFERENCES lessons(id) ON DELETE CASCADE,
  title TEXT NOT NULL,
  url TEXT,
  resource_type TEXT NOT NULL DEFAULT 'document',
  udl_tags TEXT,
  accessibility_notes TEXT,
  created_by INTEGER REFERENCES users(id)
);

CREATE TABLE rubrics (
  id INTEGER PRIMARY KEY,
  title TEXT NOT NULL,
  subject_id INTEGER REFERENCES subjects(id),
  levels TEXT NOT NULL DEFAULT '["Beginning","Developing","Proficient","Extending"]',
  created_by INTEGER REFERENCES users(id)
);

CREATE TABLE rubric_criteria (
  id INTEGER PRIMARY KEY,
  rubric_id INTEGER NOT NULL REFERENCES rubrics(id) ON DELETE CASCADE,
  criterion TEXT NOT NULL,
  descriptors TEXT,
  weight REAL NOT NULL DEFAULT 1,
  outcome_id INTEGER REFERENCES learning_outcomes(id)
);

CREATE TABLE assessments (
  id INTEGER PRIMARY KEY,
  unit_id INTEGER NOT NULL REFERENCES units(id) ON DELETE CASCADE,
  title TEXT NOT NULL,
  assessment_type TEXT NOT NULL CHECK (assessment_type IN ('diagnostic','formative','summative')),
  method TEXT,
  max_score REAL NOT NULL DEFAULT 100 CHECK (max_score > 0),
  weight REAL NOT NULL DEFAULT 1,
  rubric_id INTEGER REFERENCES rubrics(id),
  due_date TEXT,
  status TEXT NOT NULL DEFAULT 'planned' CHECK (status IN ('planned','open','marking','released'))
);
CREATE INDEX ix_assessments_unit ON assessments(unit_id);

CREATE TABLE assessment_outcomes (
  assessment_id INTEGER NOT NULL REFERENCES assessments(id) ON DELETE CASCADE,
  outcome_id INTEGER NOT NULL REFERENCES learning_outcomes(id) ON DELETE CASCADE,
  PRIMARY KEY (assessment_id, outcome_id)
);

CREATE TABLE assignments (
  id INTEGER PRIMARY KEY,
  teaching_assignment_id INTEGER NOT NULL REFERENCES teaching_assignments(id),
  assessment_id INTEGER REFERENCES assessments(id),
  title TEXT NOT NULL,
  instructions TEXT,
  kind TEXT NOT NULL DEFAULT 'homework' CHECK (kind IN ('homework','task','assessment')),
  due_date TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'published' CHECK (status IN ('draft','published','closed')),
  created_by INTEGER REFERENCES users(id),
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE submissions (
  id INTEGER PRIMARY KEY,
  assignment_id INTEGER NOT NULL REFERENCES assignments(id) ON DELETE CASCADE,
  student_id INTEGER NOT NULL REFERENCES students(id),
  content TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'submitted' CHECK (status IN ('submitted','late','returned')),
  teacher_feedback TEXT,
  submitted_at TEXT NOT NULL DEFAULT (datetime('now')),
  UNIQUE (assignment_id, student_id)
);

CREATE TABLE grades (
  id INTEGER PRIMARY KEY,
  assessment_id INTEGER NOT NULL REFERENCES assessments(id) ON DELETE CASCADE,
  student_id INTEGER NOT NULL REFERENCES students(id),
  term_id INTEGER NOT NULL REFERENCES terms(id),
  score REAL NOT NULL CHECK (score >= 0),
  feedback TEXT,
  released INTEGER NOT NULL DEFAULT 0 CHECK (released IN (0,1)),
  graded_by INTEGER REFERENCES users(id),
  graded_at TEXT NOT NULL DEFAULT (datetime('now')),
  UNIQUE (assessment_id, student_id)
);
CREATE INDEX ix_grades_student ON grades(student_id, term_id);

CREATE TABLE portfolio_entries (
  id INTEGER PRIMARY KEY,
  student_id INTEGER NOT NULL REFERENCES students(id),
  title TEXT NOT NULL,
  description TEXT,
  evidence_url TEXT,
  outcome_id INTEGER REFERENCES learning_outcomes(id),
  reflection TEXT,
  self_assessment TEXT CHECK (self_assessment IN ('beginning','developing','proficient','extending')),
  teacher_comment TEXT,
  visibility TEXT NOT NULL DEFAULT 'family' CHECK (visibility IN ('private','teacher','family')),
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX ix_portfolio_student ON portfolio_entries(student_id);

CREATE TABLE attendance_records (
  id INTEGER PRIMARY KEY,
  student_id INTEGER NOT NULL REFERENCES students(id),
  class_id INTEGER NOT NULL REFERENCES classes(id),
  date TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('present','absent','late','excused')),
  note TEXT,
  recorded_by INTEGER REFERENCES users(id),
  UNIQUE (student_id, class_id, date)
);
CREATE INDEX ix_attendance_date ON attendance_records(date);

CREATE TABLE behavior_records (
  id INTEGER PRIMARY KEY,
  student_id INTEGER NOT NULL REFERENCES students(id),
  kind TEXT NOT NULL CHECK (kind IN ('positive','observation','concern')),
  description TEXT NOT NULL,
  action_taken TEXT,
  disciplinary_review_required INTEGER NOT NULL DEFAULT 0,
  disciplinary_decision TEXT,
  decided_by INTEGER REFERENCES users(id),
  recorded_by INTEGER REFERENCES users(id),
  date TEXT NOT NULL DEFAULT (date('now'))
);

CREATE TABLE support_referrals (
  id INTEGER PRIMARY KEY,
  student_id INTEGER NOT NULL REFERENCES students(id),
  referral_type TEXT NOT NULL CHECK (referral_type IN ('learning_support','counseling','medical','pastoral')),
  reason TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','in_progress','closed')),
  referred_by INTEGER REFERENCES users(id),
  assigned_employee_id INTEGER REFERENCES employees(id),
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE intervention_plans (
  id INTEGER PRIMARY KEY,
  student_id INTEGER NOT NULL REFERENCES students(id),
  subject_id INTEGER REFERENCES subjects(id),
  concern TEXT NOT NULL,
  evidence TEXT,
  recommendation TEXT,
  owner_employee_id INTEGER REFERENCES employees(id),
  review_date TEXT,
  status TEXT NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed','active','review','closed')),
  workflow_instance_id INTEGER REFERENCES workflow_instances(id),
  created_by INTEGER REFERENCES users(id),
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE intervention_notes (
  id INTEGER PRIMARY KEY,
  plan_id INTEGER NOT NULL REFERENCES intervention_plans(id) ON DELETE CASCADE,
  note TEXT NOT NULL,
  progress TEXT CHECK (progress IN ('no_change','some_progress','good_progress','resolved')),
  created_by INTEGER REFERENCES users(id),
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE health_visits (
  id INTEGER PRIMARY KEY,
  student_id INTEGER NOT NULL REFERENCES students(id),
  visit_at TEXT NOT NULL DEFAULT (datetime('now')),
  reason TEXT NOT NULL,
  action TEXT,
  guardian_notified INTEGER NOT NULL DEFAULT 0,
  recorded_by INTEGER REFERENCES users(id)
);

CREATE TABLE cpd_records (
  id INTEGER PRIMARY KEY,
  employee_id INTEGER NOT NULL REFERENCES employees(id),
  title TEXT NOT NULL,
  provider TEXT,
  hours REAL NOT NULL DEFAULT 1 CHECK (hours > 0),
  completed_on TEXT,
  reflection TEXT
);

CREATE TABLE professional_goals (
  id INTEGER PRIMARY KEY,
  employee_id INTEGER NOT NULL REFERENCES employees(id),
  goal TEXT NOT NULL,
  success_measure TEXT,
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','achieved','deferred')),
  review_date TEXT
);

CREATE TABLE classroom_observations (
  id INTEGER PRIMARY KEY,
  teacher_id INTEGER NOT NULL REFERENCES teachers(id),
  observer_employee_id INTEGER REFERENCES employees(id),
  date TEXT NOT NULL,
  focus TEXT,
  strengths TEXT,
  next_steps TEXT
);
