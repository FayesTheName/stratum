"""Event-driven workflow engine.

* A workflow is an ordered list of steps. Each step is completed either by a human holding the step's
  permission, or automatically by a named agent (``auto=True``) using only coded handlers.
* Approval steps require an explicit ``decision`` plus ``confirm: true``; they are recorded in
  ``workflow_approvals``.
* Segregation of duties: ``distinct_from`` lists earlier steps whose completer may not complete this one;
  the initiator can never approve their own request (``not_initiator=True``).
* Every transition is atomic (one DB transaction), emits a ``workflow_events`` row, notifies the people
  who can act next, and is written to the audit log.
"""
import datetime as dt
import json

from .. import audit, db
from ..errors import ApiError
from ..rbac import SystemContext

WORKFLOWS = {}
SUBSCRIBERS = {}


class Step:
    def __init__(self, key, name, perm=None, role=None, agent=None, approval=False, auto=False, form=None,
                 handler=None, distinct_from=(), not_initiator=False, due_days=3, condition=None, describe=""):
        self.key, self.name, self.perm, self.role, self.agent = key, name, perm, role, agent
        self.approval, self.auto, self.form, self.handler = approval, auto, form or [], handler
        self.distinct_from, self.not_initiator, self.due_days = distinct_from, not_initiator, due_days
        self.condition, self.describe = condition, describe

    def spec(self):
        return {"key": self.key, "name": self.name, "permission": self.perm, "role": self.role, "agent": self.agent,
                "approval": self.approval, "automatic": self.auto, "form": self.form, "describe": self.describe,
                "segregation": list(self.distinct_from) + (["initiator"] if self.not_initiator else [])}


class Workflow:
    def __init__(self, key, name, description, steps, start_perm, on_start, subject_type, letter=None, expected=()):
        self.key, self.name, self.description, self.steps = key, name, description, steps
        self.start_perm, self.on_start, self.subject_type, self.letter = start_perm, on_start, subject_type, letter
        self.expected = expected
        self.step_map = {s.key: s for s in steps}

    def spec(self):
        return {"key": self.key, "name": self.name, "letter": self.letter, "description": self.description,
                "start_permission": self.start_perm, "subject_type": self.subject_type,
                "expected_results": list(self.expected), "steps": [s.spec() for s in self.steps]}


def register(wf):
    WORKFLOWS[wf.key] = wf
    return wf


def subscribe(event_type):
    def deco(fn):
        SUBSCRIBERS.setdefault(event_type, []).append(fn)
        return fn
    return deco


def now():
    return dt.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")


def emit(conn, ctx, instance_id, event_type, payload=None, agent=None):
    db.insert(conn, "workflow_events", {"instance_id": instance_id, "event_type": event_type, "payload": payload or {},
                                        "actor_user_id": getattr(ctx, "user_id", None), "actor_agent": agent})
    for fn in SUBSCRIBERS.get(event_type, []):
        fn(conn, ctx, instance_id, payload or {})


def agent_message(conn, from_agent, to_agent, instance_id, message_type, payload):
    db.insert(conn, "agent_messages", {"from_agent": from_agent, "to_agent": to_agent, "workflow_instance_id": instance_id,
                                       "message_type": message_type, "payload": payload})
    db.insert(conn, "ai_tasks", {"agent_key": to_agent, "requested_by_user_id": None, "tool": message_type,
                                 "input": payload, "output_summary": "Handover from %s agent" % from_agent,
                                 "status": "completed", "engine": "rules", "workflow_instance_id": instance_id})


def get_context(conn, instance_id):
    return json.loads(db.scalar(conn, "SELECT context FROM workflow_instances WHERE id=?", (instance_id,), "{}"))


def set_context(conn, instance_id, **kw):
    c = get_context(conn, instance_id)
    c.update(kw)
    conn.execute("UPDATE workflow_instances SET context=?, updated_at=? WHERE id=?", (json.dumps(c), now(), instance_id))
    return c


def notify_perm(conn, perm, title, body, link, exclude_user=None):
    users = db.rows(conn, "SELECT DISTINCT ur.user_id FROM user_roles ur JOIN role_permissions rp ON rp.role_id = ur.role_id "
                          "JOIN permissions p ON p.id = rp.permission_id JOIN users u ON u.id = ur.user_id "
                          "WHERE p.code = ? AND u.status='active'", (perm,))
    for u in users:
        if u["user_id"] != exclude_user:
            db.insert(conn, "notifications", {"user_id": u["user_id"], "title": title, "body": body, "link": link, "category": "task"})


def notify_user(conn, user_id, title, body, link=None, category="info"):
    if user_id:
        db.insert(conn, "notifications", {"user_id": user_id, "title": title, "body": body, "link": link, "category": category})


# ---------------------------------------------------------------- lifecycle
def start(conn, ctx, key, payload, via="ui"):
    wf = WORKFLOWS.get(key)
    if not wf:
        raise ApiError(404, "not_found", "Unknown workflow %s" % key)
    if wf.start_perm and not ctx.can(wf.start_perm) and not isinstance(ctx, SystemContext):
        audit.log(conn, ctx, "workflow.start", "workflow", None, "denied", {"workflow": key})
        raise ApiError(403, "forbidden", "Starting '%s' requires the '%s' permission." % (wf.name, wf.start_perm))
    with db.tx(conn):
        subject_id, title, context = wf.on_start(conn, ctx, payload or {})
        iid = db.insert(conn, "workflow_instances", {
            "workflow_key": key, "title": title, "subject_type": wf.subject_type, "subject_id": subject_id,
            "initiated_by": ctx.user_id, "initiated_via": via, "context": context or {}})
        for i, s in enumerate(wf.steps):
            db.insert(conn, "workflow_steps", {
                "instance_id": iid, "seq": i + 1, "step_key": s.key, "name": s.name, "owner_role": s.role,
                "agent_key": s.agent, "required_permission": s.perm, "is_approval": int(s.approval), "is_automatic": int(s.auto)})
        _link_subject(conn, wf, subject_id, iid)
        audit.log(conn, ctx, "workflow.start", "workflow", iid, detail={"workflow": key, "via": via, "subject": subject_id})
        emit(conn, ctx, iid, "%s.started" % key, {"subject_id": subject_id})
        _advance(conn, ctx, iid)
    return get_instance(conn, ctx, iid, check=False)


def _link_subject(conn, wf, subject_id, iid):
    table = {"admission_application": "admission_applications", "job_position": "job_positions",
             "purchase_request": "purchase_requests", "payroll_run": "payroll_runs", "intervention_plan": "intervention_plans"}.get(wf.subject_type)
    if table and subject_id:
        conn.execute("UPDATE %s SET workflow_instance_id=? WHERE id=?" % table, (iid, subject_id))


def _advance(conn, ctx, iid):
    """Activate the next pending step; run automatic (agent) steps immediately."""
    inst = db.row(conn, "SELECT * FROM workflow_instances WHERE id=?", (iid,))
    wf = WORKFLOWS[inst["workflow_key"]]
    while True:
        nxt = db.row(conn, "SELECT * FROM workflow_steps WHERE instance_id=? AND status='pending' ORDER BY seq LIMIT 1", (iid,))
        if not nxt:
            conn.execute("UPDATE workflow_instances SET status='completed', current_step_key=NULL, completed_at=?, updated_at=? WHERE id=?",
                         (now(), now(), iid))
            emit(conn, ctx, iid, "%s.completed" % wf.key, {"subject_id": inst["subject_id"]})
            if inst["initiated_by"]:
                notify_user(conn, inst["initiated_by"], "Workflow completed", inst["title"], "#/workflows/%d" % iid, "success")
            return
        s = wf.step_map[nxt["step_key"]]
        if s.condition and not s.condition(conn, inst, get_context(conn, iid)):
            conn.execute("UPDATE workflow_steps SET status='skipped', completed_at=? WHERE id=?", (now(), nxt["id"]))
            continue
        due = (dt.datetime.utcnow() + dt.timedelta(days=s.due_days)).strftime("%Y-%m-%d")
        conn.execute("UPDATE workflow_steps SET status='active', activated_at=?, due_at=? WHERE id=?", (now(), due, nxt["id"]))
        conn.execute("UPDATE workflow_instances SET current_step_key=?, updated_at=? WHERE id=?", (s.key, now(), iid))
        if s.auto:
            sysctx = SystemContext(s.agent, on_behalf_of=ctx.user_id)
            result = s.handler(conn, sysctx, dict(inst, context=get_context(conn, iid)), {}) if s.handler else None
            conn.execute("UPDATE workflow_steps SET status='completed', completed_by_agent=?, completed_at=?, result=? WHERE id=?",
                         (s.agent, now(), json.dumps(result or {}, default=str), nxt["id"]))
            audit.log(conn, ctx, "workflow.step.auto", "workflow_step", nxt["id"], detail={"step": s.key, "result": result}, agent=s.agent)
            emit(conn, sysctx, iid, "%s.%s.completed" % (wf.key, s.key), result or {}, agent=s.agent)
            if isinstance(result, dict) and result.get("reject"):
                _reject(conn, ctx, iid, nxt["id"], result.get("reason"))
                return
            continue
        if s.perm:
            notify_perm(conn, s.perm, "Action needed: %s" % s.name, inst["title"], "#/workflows/%d" % iid)
        return


def _reject(conn, ctx, iid, step_id, reason):
    conn.execute("UPDATE workflow_steps SET status='skipped' WHERE instance_id=? AND status='pending'", (iid,))
    conn.execute("UPDATE workflow_instances SET status='rejected', updated_at=?, completed_at=? WHERE id=?", (now(), now(), iid))
    inst = db.row(conn, "SELECT * FROM workflow_instances WHERE id=?", (iid,))
    emit(conn, ctx, iid, "%s.rejected" % inst["workflow_key"], {"reason": reason, "step_id": step_id})
    if inst["initiated_by"]:
        notify_user(conn, inst["initiated_by"], "Workflow not approved", "%s — %s" % (inst["title"], reason or ""), "#/workflows/%d" % iid, "warning")


def check_can_complete(conn, ctx, step):
    """Return None if ctx may complete the step, else a human-readable reason."""
    if step["status"] != "active":
        return "This step is not active (status: %s)." % step["status"]
    if step["is_automatic"]:
        return "This step is performed automatically by the %s agent." % step["agent_key"]
    if step["required_permission"] and not ctx.can(step["required_permission"]):
        return "Requires the '%s' permission." % step["required_permission"]
    inst = db.row(conn, "SELECT * FROM workflow_instances WHERE id=?", (step["instance_id"],))
    s = WORKFLOWS[inst["workflow_key"]].step_map[step["step_key"]]
    if s.not_initiator and inst["initiated_by"] == ctx.user_id:
        return "Segregation of duties: you initiated this request and cannot approve it."
    for prior in s.distinct_from:
        who = db.scalar(conn, "SELECT completed_by FROM workflow_steps WHERE instance_id=? AND step_key=?", (inst["id"], prior))
        if who and who == ctx.user_id:
            return "Segregation of duties: you completed '%s' and cannot also complete this step." % prior
    return None


def complete_step(conn, ctx, step_id, data, via="ui"):
    step = db.row(conn, "SELECT * FROM workflow_steps WHERE id=?", (step_id,))
    if not step:
        raise ApiError(404, "not_found", "Step not found")
    reason = check_can_complete(conn, ctx, step)
    if reason:
        audit.log(conn, ctx, "workflow.step.complete", "workflow_step", step_id, "denied", {"reason": reason})
        raise ApiError(403, "forbidden", reason)
    inst = db.row(conn, "SELECT * FROM workflow_instances WHERE id=?", (step["instance_id"],))
    wf = WORKFLOWS[inst["workflow_key"]]
    s = wf.step_map[step["step_key"]]
    data = dict(data or {})
    decision = None
    if s.approval:
        decision = data.get("decision")
        if decision not in ("approve", "reject"):
            raise ApiError(422, "validation", "Choose approve or reject.", {"fields": {"decision": "Required"}})
        if data.get("confirm") is not True:
            raise ApiError(428, "confirmation_required",
                           "'%s' is a high-impact decision. Explicit confirmation is required." % s.name)
    clean = _validate_form(s, data)
    with db.tx(conn):
        result = None
        if s.handler and decision != "reject":
            result = s.handler(conn, ctx, dict(inst, context=get_context(conn, inst["id"])), clean)
        if decision:
            db.insert(conn, "workflow_approvals", {"step_id": step_id, "approver_user_id": ctx.user_id,
                                                   "decision": "approved" if decision == "approve" else "rejected",
                                                   "comment": data.get("comment")})
        status = "rejected" if decision == "reject" else "completed"
        conn.execute("UPDATE workflow_steps SET status=?, completed_by=?, completed_at=?, data=?, result=? WHERE id=?",
                     (status, ctx.user_id, now(), json.dumps(clean, default=str), json.dumps(result or {}, default=str), step_id))
        audit.log(conn, ctx, "workflow.step.%s" % status, "workflow_step", step_id,
                  detail={"workflow": wf.key, "step": s.key, "decision": decision, "via": via})
        emit(conn, ctx, inst["id"], "%s.%s.%s" % (wf.key, s.key, status), {"data": clean, "result": result})
        if decision == "reject":
            if s.handler and getattr(s.handler, "on_reject", None):
                s.handler.on_reject(conn, ctx, inst, clean)
            _reject(conn, ctx, inst["id"], step_id, data.get("comment") or "Rejected at '%s'" % s.name)
        elif isinstance(result, dict) and result.get("reject"):
            _reject(conn, ctx, inst["id"], step_id, result.get("reason"))
        else:
            _advance(conn, ctx, inst["id"])
    return get_instance(conn, ctx, inst["id"], check=False)


def _validate_form(s, data):
    out, errors = {}, {}
    for f in s.form:
        v = data.get(f["name"])
        if v in (None, "") and f.get("required"):
            errors[f["name"]] = "Required"
            continue
        if v in (None, ""):
            continue
        t = f.get("type", "text")
        try:
            if t in ("int", "money"):
                v = int(v)
            elif t == "real":
                v = float(v)
            elif t == "bool":
                v = v in (True, "true", "1", 1, "on")
            elif t == "enum" and v not in f["options"]:
                raise ValueError("Choose one of %s" % ", ".join(f["options"]))
            elif t == "date":
                dt.date.fromisoformat(str(v)[:10])
                v = str(v)[:10]
            elif t in ("text", "textarea"):
                v = str(v)[:5000]
        except (TypeError, ValueError) as e:
            errors[f["name"]] = str(e) or "Invalid value"
            continue
        out[f["name"]] = v
    for k in ("decision", "comment"):
        if k in data:
            out[k] = data[k]
    if errors:
        raise ApiError(422, "validation", "Please correct the highlighted fields.", {"fields": errors})
    return out


def cancel(conn, ctx, iid, reason):
    inst = db.row(conn, "SELECT * FROM workflow_instances WHERE id=?", (iid,))
    if not inst or inst["status"] != "active":
        raise ApiError(409, "conflict", "Only active workflows can be cancelled.")
    if inst["initiated_by"] != ctx.user_id and not ctx.has_any(["director", "principal"]):
        raise ApiError(403, "forbidden", "Only the initiator or school leadership can cancel a workflow.")
    with db.tx(conn):
        conn.execute("UPDATE workflow_steps SET status='skipped' WHERE instance_id=? AND status IN ('pending','active')", (iid,))
        conn.execute("UPDATE workflow_instances SET status='cancelled', updated_at=?, completed_at=? WHERE id=?", (now(), now(), iid))
        audit.log(conn, ctx, "workflow.cancel", "workflow", iid, detail={"reason": reason})
        emit(conn, ctx, iid, "%s.cancelled" % inst["workflow_key"], {"reason": reason})


# ---------------------------------------------------------------- reads
def can_view_instance(conn, ctx, inst):
    if inst["initiated_by"] == ctx.user_id:
        return True
    wf = WORKFLOWS.get(inst["workflow_key"])
    perms = {s.perm for s in wf.steps if s.perm} | ({wf.start_perm} if wf.start_perm else set())
    extra = {"admission": {"reports.enrollment"}, "procurement": {"reports.operations"}, "recruitment": {"reports.hr"},
             "payroll": {"reports.finance"}, "intervention": {"reports.academic"}}.get(wf.key, set())
    return bool(ctx.perms & (perms | extra))


def get_instance(conn, ctx, iid, check=True):
    inst = db.row(conn, "SELECT w.*, u.display_name AS initiated_by_name FROM workflow_instances w LEFT JOIN users u ON u.id = w.initiated_by WHERE w.id=?", (iid,))
    if not inst:
        raise ApiError(404, "not_found", "Workflow not found")
    if check and not can_view_instance(conn, ctx, inst):
        raise ApiError(404, "not_found", "Workflow not found or not accessible.")
    wf = WORKFLOWS[inst["workflow_key"]]
    inst["context"] = json.loads(inst["context"] or "{}")
    steps = db.rows(conn, "SELECT s.*, u.display_name AS completed_by_name FROM workflow_steps s LEFT JOIN users u ON u.id = s.completed_by "
                          "WHERE instance_id=? ORDER BY seq", (iid,))
    for st in steps:
        st["data"] = json.loads(st["data"] or "{}")
        st["result"] = json.loads(st["result"] or "{}") if st["result"] else None
        spec = wf.step_map[st["step_key"]]
        st["form"] = spec.form
        st["describe"] = spec.describe
        st["blocked_reason"] = check_can_complete(conn, ctx, st) if st["status"] == "active" else None
        st["can_complete"] = st["status"] == "active" and st["blocked_reason"] is None
        st["approvals"] = db.rows(conn, "SELECT a.decision, a.comment, a.decided_at, u.display_name AS approver FROM workflow_approvals a "
                                        "JOIN users u ON u.id=a.approver_user_id WHERE step_id=?", (st["id"],))
    events = db.rows(conn, "SELECT e.event_type, e.created_at, e.actor_agent, u.display_name AS actor FROM workflow_events e "
                           "LEFT JOIN users u ON u.id = e.actor_user_id WHERE instance_id=? ORDER BY e.id", (iid,))
    messages = db.rows(conn, "SELECT from_agent, to_agent, message_type, created_at FROM agent_messages WHERE workflow_instance_id=? ORDER BY id", (iid,))
    inst["workflow"] = {"name": wf.name, "letter": wf.letter, "description": wf.description, "expected": list(wf.expected)}
    return {"instance": inst, "steps": steps, "events": events, "agent_messages": messages}


def list_instances(conn, ctx, status=None, key=None, limit=100):
    sql = "SELECT w.*, u.display_name AS initiated_by_name, (SELECT name FROM workflow_steps s WHERE s.instance_id=w.id AND s.status='active') AS active_step FROM workflow_instances w LEFT JOIN users u ON u.id=w.initiated_by WHERE 1=1"
    args = []
    if status:
        sql += " AND w.status=?"
        args.append(status)
    if key:
        sql += " AND w.workflow_key=?"
        args.append(key)
    sql += " ORDER BY w.updated_at DESC, w.id DESC LIMIT 400"
    out = [i for i in db.rows(conn, sql, args) if can_view_instance(conn, ctx, i)]
    return out[:limit]


def my_tasks(conn, ctx):
    """Active human steps the user can complete now (including approvals)."""
    perms = list(ctx.perms)
    if not perms:
        return []
    q = ",".join("?" * len(perms))
    steps = db.rows(conn, "SELECT s.*, w.title, w.workflow_key, w.initiated_by FROM workflow_steps s JOIN workflow_instances w ON w.id = s.instance_id "
                          "WHERE s.status='active' AND s.is_automatic=0 AND w.status='active' AND s.required_permission IN (%s) "
                          "ORDER BY s.due_at, s.id" % q, perms)
    out = []
    for st in steps:
        reason = check_can_complete(conn, ctx, st)
        st["blocked_reason"] = reason
        st["workflow_name"] = WORKFLOWS[st["workflow_key"]].name
        out.append(st)
    return out
