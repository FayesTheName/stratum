-- 006 LXD controlled release integration (LXD-IMTR-0.1-LOCKED).
-- Stratum APPLIES the locked architecture; nothing here can modify LXD-00, LXD-01 or OL-03.
CREATE TABLE lxd_releases (
  id INTEGER PRIMARY KEY,
  release_code TEXT NOT NULL UNIQUE,
  title TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'locked' CHECK (status IN ('locked','superseded')),
  baselines TEXT NOT NULL,                 -- JSON: {"LXD-00": "v0.1", ...}
  kit_version TEXT NOT NULL,
  issued_on TEXT NOT NULL,
  feedback_destination TEXT,               -- set by the release owner before distribution
  window_start TEXT,
  window_end TEXT,
  release_owner_user_id INTEGER REFERENCES users(id),
  notes TEXT
);

CREATE TABLE lxd_release_files (
  id INTEGER PRIMARY KEY,
  release_id INTEGER NOT NULL REFERENCES lxd_releases(id) ON DELETE CASCADE,
  filename TEXT NOT NULL,
  purpose TEXT NOT NULL,
  sha256 TEXT NOT NULL,
  last_verified_at TEXT,
  last_verified_result TEXT CHECK (last_verified_result IN ('match','mismatch','missing')),
  UNIQUE (release_id, filename)
);

CREATE TABLE lxd_test_runs (
  id INTEGER PRIMARY KEY,
  test_id TEXT NOT NULL UNIQUE,
  release_id INTEGER NOT NULL REFERENCES lxd_releases(id),
  route TEXT NOT NULL CHECK (route IN ('A','B','C')),
  unit_id INTEGER NOT NULL REFERENCES units(id),
  previous_run_id INTEGER REFERENCES lxd_test_runs(id),
  tester_user_id INTEGER NOT NULL REFERENCES users(id),
  status TEXT NOT NULL DEFAULT 'in_progress' CHECK (status IN ('in_progress','completed')),
  module_overrides TEXT NOT NULL DEFAULT '{}',   -- JSON {module: {"state": "ON"|"OFF", "reason": "..."}}
  result TEXT,                                    -- JSON snapshot of the engine output (TEST OUTPUT)
  classroom_followup TEXT NOT NULL DEFAULT 'PENDING' CHECK (classroom_followup IN ('PENDING','EVIDENCE_AVAILABLE')),
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  completed_at TEXT
);
CREATE INDEX ix_lxd_runs_tester ON lxd_test_runs(tester_user_id);

CREATE TABLE lxd_feedback (
  id INTEGER PRIMARY KEY,
  test_run_id INTEGER NOT NULL UNIQUE REFERENCES lxd_test_runs(id),   -- one form per test run
  release_id INTEGER NOT NULL REFERENCES lxd_releases(id),
  tester_user_id INTEGER NOT NULL REFERENCES users(id),
  role_label TEXT,
  form_date TEXT NOT NULL,
  resource_tested TEXT NOT NULL,
  test_id TEXT NOT NULL,
  q1_problem TEXT NOT NULL,
  q2_where TEXT NOT NULL,
  q3_why TEXT NOT NULL,
  q4_suggestion TEXT NOT NULL,
  q5_development TEXT NOT NULL,
  attachment_note TEXT,
  status TEXT NOT NULL DEFAULT 'submitted' CHECK (status IN ('submitted','under_review','reviewed')),
  review_outcome TEXT CHECK (review_outcome IN ('source_resource_defect','operator_error','mapping_configuration_fix','covered_by_existing_rule','repeated_structural_gap','no_action')),
  owner_notes TEXT,
  reviewed_by INTEGER REFERENCES users(id),
  submitted_at TEXT NOT NULL DEFAULT (datetime('now'))
);
