-- 005 Workflow engine, AI agents, terminal
CREATE TABLE workflow_instances (
  id INTEGER PRIMARY KEY,
  workflow_key TEXT NOT NULL,
  title TEXT NOT NULL,
  subject_type TEXT,
  subject_id INTEGER,
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','completed','rejected','cancelled')),
  current_step_key TEXT,
  initiated_by INTEGER REFERENCES users(id),
  initiated_via TEXT NOT NULL DEFAULT 'ui' CHECK (initiated_via IN ('ui','terminal','agent','event','seed')),
  context TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  completed_at TEXT
);
CREATE INDEX ix_wf_status ON workflow_instances(workflow_key, status);
CREATE INDEX ix_wf_subject ON workflow_instances(subject_type, subject_id);

CREATE TABLE workflow_steps (
  id INTEGER PRIMARY KEY,
  instance_id INTEGER NOT NULL REFERENCES workflow_instances(id) ON DELETE CASCADE,
  seq INTEGER NOT NULL,
  step_key TEXT NOT NULL,
  name TEXT NOT NULL,
  owner_role TEXT,
  agent_key TEXT,
  required_permission TEXT,
  is_approval INTEGER NOT NULL DEFAULT 0,
  is_automatic INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','active','completed','rejected','skipped')),
  data TEXT NOT NULL DEFAULT '{}',
  result TEXT,
  completed_by INTEGER REFERENCES users(id),
  completed_by_agent TEXT,
  activated_at TEXT,
  completed_at TEXT,
  due_at TEXT,
  UNIQUE (instance_id, seq)
);
CREATE INDEX ix_wfs_active ON workflow_steps(status, required_permission);

CREATE TABLE workflow_approvals (
  id INTEGER PRIMARY KEY,
  step_id INTEGER NOT NULL REFERENCES workflow_steps(id) ON DELETE CASCADE,
  approver_user_id INTEGER NOT NULL REFERENCES users(id),
  decision TEXT NOT NULL CHECK (decision IN ('approved','rejected')),
  comment TEXT,
  decided_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

CREATE TABLE workflow_events (
  id INTEGER PRIMARY KEY,
  instance_id INTEGER REFERENCES workflow_instances(id) ON DELETE CASCADE,
  event_type TEXT NOT NULL,
  payload TEXT NOT NULL DEFAULT '{}',
  actor_user_id INTEGER REFERENCES users(id),
  actor_agent TEXT,
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX ix_wfe_instance ON workflow_events(instance_id);

CREATE TABLE ai_agents (
  id INTEGER PRIMARY KEY,
  key TEXT NOT NULL UNIQUE,
  code TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  purpose TEXT NOT NULL,
  implementation TEXT NOT NULL CHECK (implementation IN ('rule_based','rule_based_llm_optional','llm_required')),
  spec TEXT NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE ai_tasks (
  id INTEGER PRIMARY KEY,
  agent_key TEXT NOT NULL REFERENCES ai_agents(key),
  requested_by_user_id INTEGER REFERENCES users(id),
  tool TEXT NOT NULL,
  input TEXT NOT NULL DEFAULT '{}',
  output_summary TEXT,
  status TEXT NOT NULL CHECK (status IN ('completed','failed','denied','needs_approval')),
  engine TEXT NOT NULL DEFAULT 'rules' CHECK (engine IN ('rules','llm')),
  workflow_instance_id INTEGER REFERENCES workflow_instances(id),
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX ix_ai_tasks_agent ON ai_tasks(agent_key, created_at);

CREATE TABLE agent_messages (
  id INTEGER PRIMARY KEY,
  from_agent TEXT NOT NULL,
  to_agent TEXT NOT NULL,
  workflow_instance_id INTEGER REFERENCES workflow_instances(id),
  message_type TEXT NOT NULL,
  payload TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE TABLE terminal_history (
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id),
  input TEXT NOT NULL,
  interpreted TEXT,
  kind TEXT,
  outcome TEXT,
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);
CREATE INDEX ix_term_user ON terminal_history(user_id, id);

CREATE TABLE pending_confirmations (
  id INTEGER PRIMARY KEY,
  token_hash TEXT NOT NULL UNIQUE,
  user_id INTEGER NOT NULL REFERENCES users(id),
  action TEXT NOT NULL,
  summary TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  used_at TEXT
);
