"""REST API routes. Every handler re-checks authorisation server-side (the UI is never trusted)."""
import datetime as dt
import sqlite3

from . import audit, db
from .agents import registry as agent_registry
from .agents import tools as agent_tools
from .ai.provider import provider_status
from .config import config
from .errors import ApiError, require
from .http_core import Response, route, session_cookie
from .rbac import PERMISSIONS, ROLES, load_context
from .resource_service import (create_record, describe_record, export_csv, get_record, global_search, hook, list_records,
                               update_record)
from .resources import NAV, PARENT_LABELS, PARENT_NAV, RESOURCES, STUDENT_LABELS, STUDENT_NAV, F
from .scopes import can_create, can_read_any, can_write_any
from .security import (hash_password, iso, limiter, new_token, new_totp_secret, password_problems, token_hash, totp_uri,
                       utcnow, verify_password, verify_totp)
from .services import academics, identity, reports, timetable
from .services.common import current_ay, current_term, next_number, today_s
from .terminal import service as terminal
from .workflows import definitions  # noqa: F401  (registers workflows)
from .workflows import engine


def ctx_of(req):
    return req.ctx


# ================================================================ AUTH
@route("POST", "/api/auth/login", auth=False)
def login(req):
    body = req.json()
    username = (body.get("username") or "").strip()[:80]
    password = body.get("password") or ""
    conn = req.conn
    if not limiter.hit("login:%s:%s" % (req.ip, username.lower()), 8, 300) or not limiter.hit("login-ip:" + req.ip, 40, 300):
        audit.log(conn, None, "auth.login", "user", None, "denied", {"username": username, "reason": "rate_limited"})
        raise ApiError(429, "rate_limited", "Too many sign-in attempts. Wait a few minutes.")
    u = db.row(conn, "SELECT * FROM users WHERE username=?", (username,))
    if u and u["locked_until"] and u["locked_until"] > iso(utcnow()):
        raise ApiError(423, "locked", "Account temporarily locked after repeated failures. Try later or contact IT.")
    if not u or u["status"] != "active" or not verify_password(password, u["password_hash"]):
        if u:
            fails = u["failed_logins"] + 1
            lock = iso(utcnow() + dt.timedelta(minutes=15)) if fails >= 5 else None
            conn.execute("UPDATE users SET failed_logins=?, locked_until=? WHERE id=?", (0 if lock else fails, lock, u["id"]))
        audit.log(conn, None, "auth.login", "user", u and u["id"], "denied", {"username": username})
        raise ApiError(401, "invalid_credentials", "Incorrect username or password, or the account is not active.")
    ctx = load_context(conn, u["id"])
    mfa_ok = False
    if u["mfa_enabled"]:
        if not body.get("mfa_code"):
            raise ApiError(401, "mfa_required", "Enter the 6-digit code from your authenticator app.")
        if not verify_totp(u["mfa_secret"], body.get("mfa_code")):
            audit.log(conn, None, "auth.mfa", "user", u["id"], "denied")
            raise ApiError(401, "mfa_invalid", "Invalid authentication code.")
        mfa_ok = True
    tok = new_token()
    csrf = new_token(16)
    now = utcnow()
    db.insert(conn, "sessions", {"token_hash": token_hash(tok), "user_id": u["id"], "csrf_token": csrf, "mfa_verified": int(mfa_ok),
                                 "created_at": iso(now), "last_seen_at": iso(now), "expires_at": iso(now + dt.timedelta(hours=config.session_absolute_hours)),
                                 "ip": req.ip, "user_agent": (req.headers.get("User-Agent") or "")[:200]})
    conn.execute("UPDATE users SET failed_logins=0, locked_until=NULL, last_login_at=? WHERE id=?", (iso(now), u["id"]))
    audit.log(conn, ctx, "auth.login", "user", u["id"], detail={"mfa": mfa_ok})
    req.set_cookies.append(session_cookie(tok))
    return {"user": ctx.public(), "csrf": csrf, "mfa_setup_recommended": ctx.privileged and not u["mfa_enabled"]}


@route("POST", "/api/auth/logout")
def logout(req):
    req.conn.execute("DELETE FROM sessions WHERE id=?", (req.session["id"],))
    audit.log(req.conn, req.ctx, "auth.logout", "user", req.ctx.user_id)
    req.set_cookies.append(session_cookie("", 0))
    return {"ok": True}


@route("GET", "/api/auth/session", auth=False)
def session_info(req):
    school = db.row(req.conn, "SELECT name, is_demo, currency, jurisdiction FROM schools ORDER BY id LIMIT 1")
    if not req.ctx:
        return {"authenticated": False, "school": school}
    u = db.row(req.conn, "SELECT mfa_enabled FROM users WHERE id=?", (req.ctx.user_id,))
    return {"authenticated": True, "user": req.ctx.public(), "csrf": req.session["csrf_token"], "school": school,
            "mfa_enabled": bool(u["mfa_enabled"]), "nav": build_nav(req.ctx),
            "unread": db.scalar(req.conn, "SELECT COUNT(*) FROM notifications WHERE user_id=? AND read_at IS NULL", (req.ctx.user_id,), 0)}


@route("POST", "/api/auth/activate", auth=False)
def activate(req):
    if not limiter.hit("activate:" + req.ip, 10, 300):
        raise ApiError(429, "rate_limited", "Too many attempts.")
    b = req.json()
    return identity.redeem_token(req.conn, (b.get("token") or "").strip(), b.get("password") or "")


@route("POST", "/api/auth/password")
def change_password(req):
    b = req.json()
    u = db.row(req.conn, "SELECT * FROM users WHERE id=?", (req.ctx.user_id,))
    if not verify_password(b.get("current_password") or "", u["password_hash"]):
        raise ApiError(422, "validation", "Current password is incorrect.", {"fields": {"current_password": "Incorrect"}})
    problems = password_problems(b.get("new_password") or "")
    if problems:
        raise ApiError(422, "validation", "Password " + "; ".join(problems), {"fields": {"new_password": "; ".join(problems)}})
    req.conn.execute("UPDATE users SET password_hash=? WHERE id=?", (hash_password(b["new_password"]), u["id"]))
    req.conn.execute("DELETE FROM sessions WHERE user_id=? AND id<>?", (u["id"], req.session["id"]))
    audit.log(req.conn, req.ctx, "auth.password.change", "user", u["id"])
    return {"ok": True}


@route("POST", "/api/auth/mfa/setup")
def mfa_setup(req):
    secret = new_totp_secret()
    req.conn.execute("UPDATE users SET mfa_secret=?, mfa_enabled=0 WHERE id=?", (secret, req.ctx.user_id))
    audit.log(req.conn, req.ctx, "auth.mfa.setup", "user", req.ctx.user_id)
    return {"secret": secret, "otpauth_uri": totp_uri(secret, req.ctx.username)}


@route("POST", "/api/auth/mfa/enable")
def mfa_enable(req):
    u = db.row(req.conn, "SELECT mfa_secret FROM users WHERE id=?", (req.ctx.user_id,))
    if not verify_totp(u["mfa_secret"], req.json().get("code")):
        raise ApiError(422, "validation", "That code didn't match. Check your device clock and try again.", {"fields": {"code": "Invalid"}})
    req.conn.execute("UPDATE users SET mfa_enabled=1 WHERE id=?", (req.ctx.user_id,))
    req.conn.execute("UPDATE sessions SET mfa_verified=1 WHERE id=?", (req.session["id"],))
    audit.log(req.conn, req.ctx, "auth.mfa.enable", "user", req.ctx.user_id)
    return {"ok": True}


# ================================================================ META / NAV
PERSONAL_SCOPES = {"own_employee", "own_user", "self", "mine", "own_student", "children", "kids", "fam", "stu", "par", "staff", "teach"}
MY_WORK = [("r:messages", "Messages"), ("r:school_events", "Calendar"), ("r:communications", "Announcements"), ("r:leave_requests", "My leave"),
           ("r:cpd_records", "My professional learning"), ("r:professional_goals", "My goals"), ("r:payroll_records", "My payslips"),
           ("r:employee_contracts", "My contract"), ("r:employee_credentials", "My credentials"), ("r:purchase_requests", "My purchase requests"),
           ("r:it_tickets", "IT help"), ("r:maintenance_requests", "Maintenance requests"), ("r:assets", "My equipment")]


def nav_visible(ctx, r):
    """A module appears in navigation only when the user has a functional (non-personal, non-school-wide) grant for it."""
    for scope, roles in (r.read or {}).items():
        if ctx.has_any(roles) and scope not in PERSONAL_SCOPES and len(roles) < 15:
            return True
    if r.inherit:
        return nav_visible(ctx, RESOURCES[r.inherit[0]])
    return False


def build_nav(ctx):
    def item(key, label=None, route_=None, icon=None, need=None, labels=None, personal=False):
        if key.startswith("r:"):
            r = RESOURCES[key[2:]]
            if not can_read_any(ctx, r) or (not personal and not labels and not nav_visible(ctx, r)):
                return None
            return {"key": key, "label": (labels or {}).get(key, label or r.label), "route": "#/r/" + r.key, "icon": r.icon}
        if need == "staff" and ctx.roles <= {"student", "parent"}:
            return None
        if need == "reports.any" and not any(p.startswith("reports.") or p == "dashboard.executive" for p in ctx.perms):
            return None
        if need in (None, "staff", "reports.any", "timetable.view"):
            return {"key": key, "label": label, "route": route_, "icon": icon}
        if need.startswith("r:"):
            return {"key": key, "label": label, "route": route_, "icon": icon} if can_read_any(ctx, RESOURCES[need[2:]]) and nav_visible(ctx, RESOURCES[need[2:]]) else None
        return {"key": key, "label": label, "route": route_, "icon": icon} if ctx.can(need) else None

    lookup = {}
    for _g, items in NAV:
        for it in items:
            lookup[it[0]] = it
    if ctx.roles and ctx.roles <= {"student", "parent"}:
        keys, labels = (STUDENT_NAV, STUDENT_LABELS) if "student" in ctx.roles else (PARENT_NAV, PARENT_LABELS)
        out = [x for x in (item(k, *lookup[k][1:], labels=labels) for k in keys) if x]
        return [{"group": "My learning" if "student" in ctx.roles else "My family", "items": out}]
    groups = []
    for g, items in NAV:
        out = [x for x in (item(*it) for it in items) if x]
        if g == "Overview":
            groups.append({"group": g, "items": out})
            seen = set()
            mine = []
            for k, lbl in MY_WORK:
                r = RESOURCES[k[2:]]
                if can_read_any(ctx, r) and not nav_visible(ctx, r):
                    mine.append({"key": k, "label": lbl, "route": "#/r/" + r.key, "icon": r.icon})
                elif can_read_any(ctx, r) and k in ("r:messages", "r:school_events", "r:communications"):
                    mine.append({"key": k, "label": lbl, "route": "#/r/" + r.key, "icon": r.icon})
                seen.add(k)
            if mine:
                groups.append({"group": "My work", "items": mine})
            continue
        out = [x for x in out if x["key"] not in ("r:messages", "r:school_events", "r:communications")]
        if out:
            groups.append({"group": g, "items": out})
    return groups


@route("GET", "/api/meta/resources")
def meta_resources(req):
    ctx = req.ctx
    out = {}
    for r in RESOURCES.values():
        if not can_read_any(ctx, r):
            continue
        fields = [f.meta() for f in r.fields if f.roles is None or ctx.has_any(f.roles)]
        for f in fields:
            fo = r.field_map[f["name"]]
            if fo.write_roles and not ctx.has_any(fo.write_roles):
                f["editable"] = False
                f["create"] = False
        out[r.key] = {"key": r.key, "label": r.label, "singular": r.singular, "group": r.group, "icon": r.icon, "desc": r.desc,
                      "fields": fields, "can_create": can_create(ctx, r), "can_write": can_write_any(ctx, r),
                      "virtual_filters": list(r.virtual_filters), "searchable": bool(r.search)}
    return out


@route("GET", "/api/meta/access-matrix")
def access_matrix(req):
    if not (req.ctx.can("it.system") or req.ctx.can("it.audit.read")):
        raise ApiError(403, "forbidden", "Requires IT system access.")
    rows = []
    for r in RESOURCES.values():
        rows.append({"resource": r.label, "group": r.group,
                     "read": {scope: roles for scope, roles in (r.read or {}).items()}, "inherit": r.inherit and r.inherit[0],
                     "write": {scope: roles for scope, roles in (r.write or {}).items()}, "create": r.create, "audited_reads": r.audit_reads})
    perms = [{"code": c, "module": m, "description": d, "high_impact": bool(h), "roles": roles} for c, (m, d, h, roles) in sorted(PERMISSIONS.items())]
    return {"roles": [{"key": k, "name": n, "category": c, "privileged": bool(p), "description": d} for k, n, c, p, d in ROLES],
            "resources": rows, "permissions": perms}


@route("GET", "/api/meta/status")
def meta_status(req):
    return {"ai": provider_status(), "integrations": agent_tools.integrations_status(), "mfa_enforced": config.mfa_enforce,
            "workflows": [w.spec() for w in engine.WORKFLOWS.values()]}


# ================================================================ GENERIC RESOURCES
@route("GET", "/api/r/{res}")
def r_list(req):
    return list_records(req.conn, req.ctx, req.params["res"], req.query)


@route("GET", "/api/r/{res}/export.csv")
def r_export(req):
    csv = export_csv(req.conn, req.ctx, req.params["res"], req.query)
    return Response(csv, 200, "text/csv; charset=utf-8", {"Content-Disposition": 'attachment; filename="%s-%s.csv"' % (req.params["res"], today_s())})


@route("GET", "/api/r/{res}/{id}")
def r_get(req):
    return describe_record(req.conn, req.ctx, req.params["res"], _int(req.params["id"]))


@route("POST", "/api/r/{res}")
def r_create(req):
    return create_record(req.conn, req.ctx, req.params["res"], req.json())


@route("PATCH", "/api/r/{res}/{id}")
def r_update(req):
    return update_record(req.conn, req.ctx, req.params["res"], _int(req.params["id"]), req.json())


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        raise ApiError(400, "bad_id", "Invalid id")


@route("GET", "/api/search")
def search(req):
    return {"q": req.query.get("q", ""), "groups": global_search(req.conn, req.ctx, req.query.get("q"))}


# ---------------------------------------------------------------- resource hooks
@hook("after_create", "admission_applications")
def _app_created(conn, ctx, rid, data):
    conn.execute("UPDATE admission_applications SET application_number=? WHERE id=?", (next_number(conn, "admission_applications", "application_number", "APP"), rid))
    if data.get("inquiry_id"):
        conn.execute("UPDATE admission_inquiries SET status='applied' WHERE id=?", (data["inquiry_id"],))
    engine.start(conn, ctx, "admission", {"application_id": rid}, via="ui")


@hook("before_create", "admission_applications")
def _app_number(conn, ctx, data):
    data["application_number"] = "PENDING-%s" % new_token(6)
    if not data.get("academic_year_id"):
        data["academic_year_id"] = current_ay(conn)["id"]


@hook("before_create", "safeguarding_cases")
def _case_number(conn, ctx, data):
    data["case_number"] = next_number(conn, "safeguarding_cases", "case_number", "SG")
    data["reported_by"] = ctx.user_id


@hook("before_update", "safeguarding_cases")
def _case_close(conn, ctx, rid, existing, changed):
    if changed.get("status") == "closed":
        rationale = changed.get("closure_rationale") or existing.get("closure_rationale")
        if not rationale or len(rationale.strip()) < 20:
            raise ApiError(422, "validation", "Closing a case requires a documented rationale (≥20 characters).", {"fields": {"closure_rationale": "Required"}})
        changed["closed_at"] = iso(utcnow())
        changed["closed_by"] = ctx.user_id


@hook("before_create", "messages")
def _msg_rules(conn, ctx, data):
    rid = data["recipient_user_id"]
    if rid == ctx.user_id:
        raise ApiError(422, "validation", "You cannot message yourself.")
    r_roles = {r["key"] for r in db.rows(conn, "SELECT r.key FROM user_roles ur JOIN roles r ON r.id=ur.role_id WHERE ur.user_id=?", (rid,))}
    if not db.scalar(conn, "SELECT 1 FROM users WHERE id=? AND status='active'", (rid,)):
        raise ApiError(422, "validation", "Recipient account is not active.")
    if ctx.roles <= {"student", "parent"} and (not r_roles or r_roles <= {"student", "parent"}):
        raise ApiError(403, "forbidden", "Students and families can message school staff only.")
    if "student" in ctx.roles and ctx.roles <= {"student"} and not r_roles & {"teacher", "counselor", "student_affairs_officer", "nurse", "librarian"}:
        raise ApiError(403, "forbidden", "Students can message teachers and student-support staff.")


@hook("after_create", "messages")
def _msg_notify(conn, ctx, rid, data):
    engine.notify_user(conn, data["recipient_user_id"], "New message from %s" % ctx.display_name, data["subject"], "#/r/messages/%d" % rid)


@hook("after_create", "support_referrals")
def _referral_notify(conn, ctx, rid, data):
    engine.notify_perm(conn, "intervention.assign", "New %s referral" % data["referral_type"].replace("_", " "), "Referral #%d" % rid, "#/r/support_referrals/%d" % rid)


@hook("after_update", "leave_requests")
def _leave_decided(conn, ctx, rid, existing, changed):
    if changed.get("status") in ("approved", "rejected"):
        lr = db.row(conn, "SELECT l.*, e.user_id FROM leave_requests l JOIN employees e ON e.id=l.employee_id WHERE l.id=?", (rid,))
        if lr["employee_id"] == ctx.employee_id:
            raise ApiError(403, "forbidden", "You cannot decide your own leave request.")
        conn.execute("UPDATE leave_requests SET approved_by=? WHERE id=?", (ctx.user_id, rid))
        engine.notify_user(conn, lr["user_id"], "Leave %s" % changed["status"], "%s → %s" % (lr["start_date"], lr["end_date"]), "#/r/leave_requests/%d" % rid)


@hook("after_create", "invoices")
def _inv_number(conn, ctx, rid, data):
    conn.execute("UPDATE invoices SET invoice_number=? WHERE id=?", (next_number(conn, "invoices", "invoice_number", "INV"), rid))


@hook("before_create", "invoices")
def _inv_tmp(conn, ctx, data):
    data["invoice_number"] = "TMP-" + new_token(6)


@hook("after_update", "behavior_records")
def _discipline(conn, ctx, rid, existing, changed):
    if "disciplinary_decision" in changed:
        conn.execute("UPDATE behavior_records SET decided_by=? WHERE id=?", (ctx.user_id, rid))


# ================================================================ DASHBOARD
@route("GET", "/api/dashboard")
def dashboard(req):
    ctx, conn = req.ctx, req.conn
    out = {"widgets": [], "role_view": None}
    tasks = engine.my_tasks(conn, ctx) if not ctx.roles <= {"student", "parent"} else []
    out["tasks"] = tasks[:8]
    out["announcements"] = list_records(conn, ctx, "communications", {"f.status": "sent", "per_page": 4})["rows"] if can_read_any(ctx, RESOURCES["communications"]) else []
    out["events"] = list_records(conn, ctx, "school_events", {"per_page": 5, "sort": "starts_at"})["rows"] if can_read_any(ctx, RESOURCES["school_events"]) else []
    out["events"] = [e for e in out["events"] if e["starts_at"] >= today_s()][:5]
    if "student" in ctx.roles and ctx.student_id:
        out["role_view"] = "student"
        out["student"] = academics.student_overview(conn, ctx, ctx.student_id)
        out["timetable_today"] = _today_slots(conn, ctx, student_id=ctx.student_id)
    elif "parent" in ctx.roles and ctx.roles <= {"parent", "student"}:
        out["role_view"] = "parent"
        kids = db.rows(conn, "SELECT student_id FROM student_guardians WHERE guardian_id=? AND verified=1", (ctx.guardian_id or -1,))
        out["children"] = [academics.student_overview(conn, ctx, k["student_id"]) for k in kids]
        out["consent_pending"] = db.rows(conn, "SELECT f.id, f.title, f.due_date FROM consent_forms f WHERE (f.due_date IS NULL OR f.due_date >= ?) "
                                               "AND EXISTS (SELECT 1 FROM student_guardians sg WHERE sg.guardian_id=? AND sg.verified=1 AND NOT EXISTS "
                                               "(SELECT 1 FROM consent_responses r WHERE r.form_id=f.id AND r.student_id=sg.student_id))", (today_s(), ctx.guardian_id or -1))
    else:
        if ctx.can("dashboard.executive"):
            out["role_view"] = "executive"
            out["executive"] = executive(conn, ctx)
        if ctx.teacher_id:
            out["role_view"] = out["role_view"] or "teacher"
            out["teacher"] = teacher_view(conn, ctx)
        out["department"] = department_view(conn, ctx)
        out["role_view"] = out["role_view"] or "department"
    out["unread_messages"] = db.scalar(conn, "SELECT COUNT(*) FROM messages WHERE recipient_user_id=? AND read_at IS NULL", (ctx.user_id,), 0)
    return out


def _today_slots(conn, ctx, **kw):
    wv = timetable.week_view(conn, ctx, **kw)
    dow = dt.date.today().isoweekday()
    pmap = {p["id"]: p for p in wv["periods"]}
    slots = [dict(e, start=pmap[e["period_id"]]["start_time"], end=pmap[e["period_id"]]["end_time"], period=pmap[e["period_id"]]["period_no"])
             for e in wv["entries"] if pmap[e["period_id"]]["day_of_week"] == dow]
    return sorted(slots, key=lambda s: s["period"])


def executive(conn, ctx):
    e = reports.enrollment_compare(conn)
    data = {"enrollment": e, "admissions": reports.admissions_summary(conn), "attendance": reports.attendance_summary(conn, None, 10),
            "academic": reports.academic_performance(conn), "assessment_completion": reports.assessment_completion(conn),
            "interventions": reports.intervention_trends(conn), "declining": len(reports.declining_students(conn, ctx)),
            "student_affairs": reports.student_affairs_summary(conn)}
    if ctx.can("reports.finance"):
        data["finance"] = reports.finance_summary(conn)
    if ctx.can("reports.hr"):
        data["hr"] = reports.hr_summary(conn)
    if ctx.can("reports.operations"):
        data["procurement"] = reports.procurement_summary(conn)
    return data


def teacher_view(conn, ctx):
    classes = academics.my_classes(conn, ctx)
    pending = db.rows(conn, "SELECT a.id, a.title, a.due_date, COUNT(s.id) AS submissions, SUM(s.teacher_feedback IS NULL) AS unmarked FROM assignments a "
                            "JOIN teaching_assignments ta ON ta.id=a.teaching_assignment_id LEFT JOIN submissions s ON s.assignment_id=a.id "
                            "WHERE ta.teacher_id=? GROUP BY a.id HAVING unmarked > 0 ORDER BY a.due_date LIMIT 8", (ctx.teacher_id,))
    upcoming = db.rows(conn, "SELECT id, title, planned_date, status FROM lessons WHERE author_teacher_id=? AND planned_date >= ? ORDER BY planned_date LIMIT 6",
                       (ctx.teacher_id, today_s()))
    concerns = db.rows(conn, "SELECT f.id, s.first_name || ' ' || s.last_name AS student, f.detail FROM concern_flags f JOIN students s ON s.id=f.student_id "
                             "WHERE f.status='new' AND f.student_id IN (SELECT ce.student_id FROM class_enrollments ce JOIN classes c ON c.id=ce.class_id WHERE c.homeroom_teacher_id=?) LIMIT 6",
                       (ctx.teacher_id,))
    att_classes = academics.attendance_classes(conn, ctx)
    taken = {r["class_id"] for r in db.rows(conn, "SELECT DISTINCT class_id FROM attendance_records WHERE date=?", (today_s(),))}
    return {"classes": classes, "timetable_today": _today_slots(conn, ctx), "pending_marking": pending, "upcoming_lessons": upcoming,
            "homeroom_concerns": concerns, "attendance_todo": [c for c in att_classes if c["id"] not in taken],
            "incomplete_lessons": len(reports.incomplete_lesson_plans(conn, ctx)["lessons"])}


def department_view(conn, ctx):
    cards = []
    if ctx.can("admissions.process") or ctx.can("admissions.enroll"):
        s = reports.admissions_summary(conn)
        cards.append({"title": "Admissions", "link": "#/r/admission_applications", "stats": [["Pending applications", s["pending"]], ["Open inquiries", s["inquiries_open"]], ["Conversion", "%s%%" % s["conversion_rate"]]]})
    if ctx.can("hr.recruit"):
        h = reports.hr_summary(conn)
        cards.append({"title": "People", "link": "#/r/job_positions", "stats": [["Headcount", h["headcount"]], ["Open requisitions", len(h["pipeline"])], ["Pending leave", h["pending_leave"]], ["Expiring contracts (90d)", len(h["contracts_expiring"])]]})
    if ctx.can("finance.billing"):
        f = reports.finance_summary(conn)
        cards.append({"title": "Finance", "link": "#/r/invoices", "stats": [["Receivables", f["receivables_cents"], "money"], ["Overdue", f["overdue_cents"], "money"], ["Collection rate", "%s%%" % f["collection_rate"]]]})
    if ctx.can("procurement.review") or ctx.can("inventory.receive"):
        p = reports.procurement_summary(conn)
        cards.append({"title": "Procurement", "link": "#/r/purchase_requests", "stats": [["Pending requests", p["pending"]], ["Deliveries outstanding", len(p["outstanding_deliveries"])], ["Stock alerts", len(p["inventory_alerts"])]]})
    if ctx.can("intervention.assign"):
        s = reports.student_affairs_summary(conn)
        at = reports.attendance_summary(conn, None, 10)
        cards.append({"title": "Student affairs", "link": "#/r/concern_flags", "stats": [["New concern flags", s["flags_new"]], ["Attendance (10d)", "%s%%" % at["rate"]], ["Behavior concerns (30d)", s["behavior_concerns_30d"]]]})
    if ctx.can("safeguarding.manage"):
        cards.append({"title": "Safeguarding (restricted)", "link": "#/r/safeguarding_cases", "stats": [
            ["Open cases", db.scalar(conn, "SELECT COUNT(*) FROM safeguarding_cases WHERE status<>'closed'", (), 0)],
            ["Actions due ≤3 days", db.scalar(conn, "SELECT COUNT(*) FROM safeguarding_cases WHERE status<>'closed' AND next_action_due <= date('now','+3 days')", (), 0)]]})
    if ctx.can("it.system"):
        cards.append({"title": "IT & systems", "link": "#/system", "stats": [
            ["Pending accounts", db.scalar(conn, "SELECT COUNT(*) FROM users WHERE status='pending'", (), 0)],
            ["Open tickets", db.scalar(conn, "SELECT COUNT(*) FROM it_tickets WHERE status<>'resolved'", (), 0)],
            ["Denied actions (24h)", db.scalar(conn, "SELECT COUNT(*) FROM audit_logs WHERE outcome='denied' AND at >= strftime('%Y-%m-%dT%H:%M:%fZ','now','-1 day')", (), 0)]]})
    if ctx.can("timetable.manage"):
        c = timetable.conflicts(conn)
        cards.append({"title": "Timetable", "link": "#/timetable/builder", "stats": [["Scheduled periods", c["entries"]], ["Conflicts", len(c["conflicts"])]]})
    if ctx.has_any(["facilities_manager", "maintenance"]):
        cards.append({"title": "Facilities", "link": "#/r/maintenance_requests", "stats": [["Open maintenance", db.scalar(conn, "SELECT COUNT(*) FROM maintenance_requests WHERE status<>'done'", (), 0)]]})
    if ctx.has_any(["librarian"]):
        cards.append({"title": "Library", "link": "#/r/resources", "stats": [["Learning resources", db.scalar(conn, "SELECT COUNT(*) FROM resources", (), 0)]]})
    if ctx.has_any(["nurse"]):
        cards.append({"title": "Health office", "link": "#/r/health_visits", "stats": [["Visits today", db.scalar(conn, "SELECT COUNT(*) FROM health_visits WHERE date(visit_at)=?", (today_s(),), 0)]]})
    return cards


@route("GET", "/api/reports/{name}")
def report(req):
    ctx, conn, n = req.ctx, req.conn, req.params["name"]
    yl = agent_tools.resolve_year(conn, req.query.get("year"))
    spec = {"enrollment": ("reports.enrollment", lambda: reports.enrollment_compare(conn)),
            "admissions": ("reports.enrollment", lambda: reports.admissions_summary(conn)),
            "attendance": ("reports.academic", lambda: reports.attendance_summary(conn, None, int(req.query.get("days") or 10), yl and yl["id"])),
            "academic": ("reports.academic", lambda: reports.academic_performance(conn, yl and yl["id"])),
            "declining": ("reports.academic", lambda: reports.declining_students(conn, ctx)),
            "assessment_completion": ("reports.academic", lambda: reports.assessment_completion(conn)),
            "finance": ("reports.finance", lambda: reports.finance_summary(conn)),
            "hr": ("reports.hr", lambda: reports.hr_summary(conn)),
            "procurement": ("reports.operations", lambda: reports.procurement_summary(conn)),
            "student_affairs": ("reports.academic", lambda: reports.student_affairs_summary(conn))}
    if n not in spec:
        raise ApiError(404, "not_found", "Unknown report")
    perm, fn = spec[n]
    if not (ctx.can(perm) or ctx.can("dashboard.executive") and perm != "reports.finance" and perm != "reports.hr"):
        raise ApiError(403, "forbidden", "This report requires '%s'." % perm)
    audit.log(conn, ctx, "report.view", "report", None, detail={"report": n})
    return fn()


# ================================================================ ACADEMICS
@route("GET", "/api/academics/curriculum-map")
def cmap(req):
    return academics.curriculum_map(req.conn, req.ctx, req.query.get("ay") and _int(req.query["ay"]))


@route("GET", "/api/academics/units/{id}")
def unit(req):
    return academics.unit_detail(req.conn, req.ctx, _int(req.params["id"]))


@route("POST", "/api/academics/links/{kind}/{id}")
def links(req):
    return academics.set_links(req.conn, req.ctx, req.params["kind"], _int(req.params["id"]), req.json().get("ids"))


@route("GET", "/api/academics/classes")
def my_classes(req):
    return {"classes": academics.my_classes(req.conn, req.ctx), "attendance_classes": academics.attendance_classes(req.conn, req.ctx)}


@route("GET", "/api/academics/gradebook/{ta}")
def gradebook(req):
    return academics.gradebook(req.conn, req.ctx, _int(req.params["ta"]))


@route("POST", "/api/academics/grades")
def save_grades(req):
    b = req.json()
    return academics.save_grades(req.conn, req.ctx, _int(b.get("assessment_id")), _int(b.get("teaching_assignment_id")), b.get("entries") or [], bool(b.get("release")))


@route("GET", "/api/academics/attendance/{cls}")
def att_sheet(req):
    return academics.attendance_sheet(req.conn, req.ctx, _int(req.params["cls"]), req.query.get("date"))


@route("POST", "/api/academics/attendance/{cls}")
def att_save(req):
    b = req.json()
    return academics.save_attendance(req.conn, req.ctx, _int(req.params["cls"]), b.get("date") or today_s(), b.get("entries") or [])


@route("GET", "/api/students/{id}/overview")
def student_overview(req):
    return academics.student_overview(req.conn, req.ctx, _int(req.params["id"]))


# ================================================================ TIMETABLE
@route("GET", "/api/timetable")
def tt(req):
    q = req.query
    return timetable.week_view(req.conn, req.ctx, class_id=q.get("class_id") and _int(q["class_id"]), teacher_id=q.get("teacher_id") and _int(q["teacher_id"]),
                               student_id=q.get("student_id") and _int(q["student_id"]), status=q.get("status") if q.get("status") in ("draft", "published") else "published")


@route("GET", "/api/timetable/conflicts")
def tt_conf(req):
    require(req.ctx, "timetable.manage")
    return timetable.conflicts(req.conn, req.query.get("status") or "published")


@route("POST", "/api/timetable/generate")
def tt_gen(req):
    b = req.json()
    if b.get("publish") and b.get("confirm") is not True:
        raise ApiError(428, "confirmation_required", "Publishing replaces the live timetable for everyone. Confirm to proceed.")
    return timetable.generate(req.conn, req.ctx, publish=bool(b.get("publish")))


# ================================================================ WORKFLOWS
@route("GET", "/api/workflows")
def wf_list(req):
    return {"instances": engine.list_instances(req.conn, req.ctx, req.query.get("status"), req.query.get("key")),
            "definitions": [w.spec() for w in engine.WORKFLOWS.values()], "manual_start": sorted(definitions.MANUAL_START)}


@route("GET", "/api/workflows/{id}")
def wf_get(req):
    return engine.get_instance(req.conn, req.ctx, _int(req.params["id"]))


@route("POST", "/api/workflows/start")
def wf_start(req):
    b = req.json()
    key = b.get("workflow")
    if key not in definitions.MANUAL_START:
        raise ApiError(400, "not_startable", "This workflow starts automatically from its source record.")
    return engine.start(req.conn, req.ctx, key, b.get("payload") or {}, via="ui")


@route("POST", "/api/workflows/steps/{id}/complete")
def wf_complete(req):
    return engine.complete_step(req.conn, req.ctx, _int(req.params["id"]), req.json())


@route("POST", "/api/workflows/{id}/cancel")
def wf_cancel(req):
    engine.cancel(req.conn, req.ctx, _int(req.params["id"]), req.json().get("reason"))
    return {"ok": True}


@route("GET", "/api/tasks")
def tasks(req):
    ctx = req.ctx
    ob = db.rows(req.conn, "SELECT * FROM onboarding_tasks WHERE status='open' AND owner_role IN (%s) ORDER BY due_date LIMIT 50" % ",".join("?" * max(len(ctx.roles), 1)),
                 list(ctx.roles) or [""])
    return {"workflow_steps": engine.my_tasks(req.conn, ctx), "onboarding": ob}


@route("POST", "/api/tasks/onboarding/{id}/done")
def onboarding_done(req):
    t = db.row(req.conn, "SELECT * FROM onboarding_tasks WHERE id=?", (_int(req.params["id"]),))
    if not t or t["owner_role"] not in req.ctx.roles:
        raise ApiError(403, "forbidden", "This task belongs to another role.")
    req.conn.execute("UPDATE onboarding_tasks SET status='done', completed_by=? WHERE id=?", (req.ctx.user_id, t["id"]))
    audit.log(req.conn, req.ctx, "onboarding.done", "onboarding_task", t["id"])
    return {"ok": True}


# ================================================================ AGENTS & TERMINAL
@route("GET", "/api/agents")
def agents(req):
    out = []
    for a in agent_registry.AGENTS:
        d = dict(a)
        d["can_use"] = req.ctx.can("agent." + a["key"])
        d["tools_detail"] = [{"name": n, "desc": t.desc, "args": t.args, "kind": t.kind} for n, t in agent_tools.TOOLS[a["key"]].items()]
        d["stats"] = agent_registry.agent_stats(req.conn, a["key"])
        out.append(d)
    return {"agents": out, "ai": provider_status()}


@route("GET", "/api/agents/{key}")
def agent(req):
    a = agent_registry.AGENT_MAP.get(req.params["key"])
    if not a:
        raise ApiError(404, "not_found", "Unknown agent")
    d = dict(a, can_use=req.ctx.can("agent." + a["key"]), stats=agent_registry.agent_stats(req.conn, a["key"]))
    d["tools_detail"] = [{"name": n, "desc": t.desc, "args": t.args, "kind": t.kind} for n, t in agent_tools.TOOLS[a["key"]].items()]
    mine = "" if req.ctx.has_any(["it_admin", "super_admin", "director"]) else " AND requested_by_user_id=%d" % req.ctx.user_id
    d["recent"] = db.rows(req.conn, "SELECT t.created_at, t.tool, t.status, t.engine, t.output_summary FROM ai_tasks t WHERE agent_key=?%s ORDER BY id DESC LIMIT 15" % mine, (a["key"],))
    d["handovers"] = db.rows(req.conn, "SELECT from_agent, to_agent, message_type, workflow_instance_id, created_at FROM agent_messages WHERE from_agent=? OR to_agent=? ORDER BY id DESC LIMIT 10", (a["key"], a["key"]))
    return d


@route("POST", "/api/agents/{key}/run")
def agent_run(req):
    b = req.json()
    return agent_tools.run_tool(req.conn, req.ctx, req.params["key"], b.get("tool"), b.get("args") or {})


@route("POST", "/api/agents/{key}/ask")
def agent_ask(req):
    key = req.params["key"]
    if key not in agent_registry.AGENT_MAP:
        raise ApiError(404, "not_found", "Unknown agent")
    if not req.ctx.can("agent." + key):
        raise ApiError(403, "forbidden", "Your role cannot use this agent.")
    if not limiter.hit("ask:%d" % req.ctx.user_id, 30, 60):
        raise ApiError(429, "rate_limited", "Too many questions; wait a minute.")
    q = (req.json().get("question") or "")[:1000]
    if key == "student" and _safeguarding_screen(req.conn, req.ctx, q):
        return agent_tools.result("You're not alone", [agent_tools.text(
            "Thank you for telling me. You deserve to be safe. A trusted adult at school (the safeguarding lead) has been alerted so they can help you. "
            "If you are in danger right now, tell a teacher or call your local emergency number.")])
    return terminal.ask(req.conn, req.ctx, key, q)


DISCLOSURE = ("hurt me", "hits me", "abuse", "kill myself", "suicide", "self harm", "self-harm", "unsafe at home", "touching me", "scared to go home")


def _safeguarding_screen(conn, ctx, text):
    low = text.lower()
    if any(p in low for p in DISCLOSURE):
        engine.notify_perm(conn, "safeguarding.manage", "URGENT: possible disclosure via learning assistant",
                           "A student message matched safeguarding keywords. Review with the student promptly.", "#/r/safeguarding_cases")
        audit.log(conn, ctx, "safeguarding.auto_alert", "student", ctx.student_id, detail={"source": "student_agent"}, agent="safeguarding")
        return True
    return False


@route("POST", "/api/terminal")
def term_run(req):
    b = req.json()
    if not limiter.hit("term:%d" % req.ctx.user_id, 60, 60):
        raise ApiError(429, "rate_limited", "Too many commands; wait a moment.")
    return terminal.run(req.conn, req.ctx, b.get("input") or "", b.get("agent"))


@route("POST", "/api/terminal/confirm")
def term_confirm(req):
    b = req.json()
    return terminal.confirm(req.conn, req.ctx, b.get("token"), decline=bool(b.get("decline")))


@route("GET", "/api/terminal/commands")
def term_cmds(req):
    if not req.ctx.can("terminal.use"):
        raise ApiError(403, "forbidden", "Terminal not available for your role.")
    return {"commands": terminal.available_commands(req.ctx), "agents": [{"key": a["key"], "name": a["name"]} for a in agent_registry.AGENTS if req.ctx.can("agent." + a["key"])]}


@route("GET", "/api/terminal/history")
def term_hist(req):
    return {"history": db.rows(req.conn, "SELECT input, interpreted, kind, outcome, created_at FROM terminal_history WHERE user_id=? ORDER BY id DESC LIMIT 100", (req.ctx.user_id,))}


# ================================================================ DOMAIN ACTIONS
@route("POST", "/api/procurement/requests")
def pr_create(req):
    return engine.start(req.conn, req.ctx, "procurement", req.json(), via="ui")


@route("POST", "/api/finance/payments")
def record_payment(req):
    require(req.ctx, "finance.billing")
    b = req.json()
    with db.tx(req.conn):
        definitions.record_incoming_payment(req.conn, req.ctx, _int(b.get("invoice_id")), _int(b.get("amount_cents")), b.get("reference"), b.get("method") or "bank_transfer")
    return {"ok": True}


@route("POST", "/api/communications/{id}/{action}")
def comm_action(req):
    ctx, conn, cid, action = req.ctx, req.conn, _int(req.params["id"]), req.params["action"]
    c = db.row(conn, "SELECT * FROM communications WHERE id=?", (cid,))
    if not c:
        raise ApiError(404, "not_found", "Communication not found")
    if action == "submit":
        if c["author_user_id"] != ctx.user_id or c["status"] not in ("draft", "rejected"):
            raise ApiError(403, "forbidden", "Only the author can submit a draft.")
        conn.execute("UPDATE communications SET status='pending_approval' WHERE id=?", (cid,))
        engine.notify_perm(conn, "comms.approve", "Communication awaiting approval", c["title"], "#/r/communications/%d" % cid, exclude_user=ctx.user_id)
    elif action in ("approve_send", "reject"):
        require(ctx, "comms.approve")
        if c["status"] != "pending_approval":
            raise ApiError(409, "conflict", "Only communications pending approval can be decided.")
        if c["author_user_id"] == ctx.user_id:
            raise ApiError(403, "forbidden", "Segregation of duties: you cannot approve your own communication.")
        if action == "reject":
            conn.execute("UPDATE communications SET status='rejected', approved_by=? WHERE id=?", (ctx.user_id, cid))
        else:
            conn.execute("UPDATE communications SET status='sent', approved_by=?, sent_at=datetime('now') WHERE id=?", (ctx.user_id, cid))
            _fanout(conn, c)
    else:
        raise ApiError(404, "not_found", "Unknown action")
    audit.log(conn, ctx, "communications." + action, "communication", cid)
    return get_record(conn, ctx, "communications", cid)


def _fanout(conn, c):
    roles = {"parents": ["parent"], "students": ["student"], "staff": [r[0] for r in ROLES if r[0] not in ("student", "parent")],
             "all": [r[0] for r in ROLES]}[c["audience"]]
    users = db.rows(conn, "SELECT DISTINCT ur.user_id FROM user_roles ur JOIN roles r ON r.id=ur.role_id JOIN users u ON u.id=ur.user_id "
                          "WHERE u.status='active' AND r.key IN (%s)" % ",".join("?" * len(roles)), roles)
    for u in users:
        db.insert(conn, "notifications", {"user_id": u["user_id"], "title": c["title"], "body": c["body"][:200], "link": "#/r/communications/%d" % c["id"], "category": "announcement"})


@route("POST", "/api/meetings/{id}/book")
def book_meeting(req):
    ctx, conn = req.ctx, req.conn
    if not ctx.guardian_id:
        raise ApiError(403, "forbidden", "Only guardians can book meetings.")
    sid = _int(req.json().get("student_id"))
    if not db.scalar(conn, "SELECT 1 FROM student_guardians WHERE guardian_id=? AND student_id=? AND verified=1", (ctx.guardian_id, sid)):
        raise ApiError(403, "forbidden", "Not your child.")
    cur = conn.execute("UPDATE meeting_slots SET guardian_id=?, student_id=?, status='booked' WHERE id=? AND status='open'", (ctx.guardian_id, sid, _int(req.params["id"])))
    if not cur.rowcount:
        raise ApiError(409, "conflict", "That slot is no longer available.")
    t = db.row(conn, "SELECT e.user_id FROM meeting_slots m JOIN teachers t ON t.id=m.teacher_id JOIN employees e ON e.id=t.employee_id WHERE m.id=?", (_int(req.params["id"]),))
    engine.notify_user(conn, t["user_id"], "Meeting booked", "A family booked a parent–teacher meeting.", "#/r/meeting_slots/%s" % req.params["id"])
    audit.log(conn, ctx, "meeting.book", "meeting_slot", _int(req.params["id"]))
    return {"ok": True}


@route("POST", "/api/messages/{id}/read")
def msg_read(req):
    req.conn.execute("UPDATE messages SET read_at=datetime('now') WHERE id=? AND recipient_user_id=? AND read_at IS NULL", (_int(req.params["id"]), req.ctx.user_id))
    return {"ok": True}


@route("GET", "/api/directory")
def directory(req):
    """Message recipients the user may contact (minimal fields)."""
    ctx, conn = req.ctx, req.conn
    if ctx.roles <= {"student", "parent"}:
        sql = ("SELECT DISTINCT u.id, u.display_name, GROUP_CONCAT(DISTINCT r.name) AS roles FROM users u JOIN user_roles ur ON ur.user_id=u.id JOIN roles r ON r.id=ur.role_id "
               "WHERE u.status='active' AND r.key IN ('teacher','counselor','student_affairs_officer','nurse','librarian','principal','registrar','finance_officer') GROUP BY u.id ORDER BY u.display_name")
        return {"people": db.rows(conn, sql)}
    return {"people": db.rows(conn, "SELECT u.id, u.display_name, GROUP_CONCAT(DISTINCT r.name) AS roles FROM users u JOIN user_roles ur ON ur.user_id=u.id "
                                    "JOIN roles r ON r.id=ur.role_id WHERE u.status='active' GROUP BY u.id ORDER BY u.display_name")}


@route("POST", "/api/safeguarding/report")
def sg_report(req):
    ctx, conn = req.ctx, req.conn
    require(ctx, "safeguarding.report")
    b = req.json()
    sid, summary = b.get("student_id"), (b.get("summary") or "").strip()
    if not sid or len(summary) < 10:
        raise ApiError(422, "validation", "Choose the student and describe what you saw or heard (facts, words used, date/time).",
                       {"fields": {"summary": "Required (≥10 characters)"}})
    if not db.scalar(conn, "SELECT 1 FROM students WHERE id=?", (_int(sid),)):
        raise ApiError(422, "validation", "Unknown student")
    risk = b.get("risk_level") if b.get("risk_level") in ("low", "medium", "high", "urgent") else "medium"
    with db.tx(conn):
        cid = db.insert(conn, "safeguarding_cases", {"case_number": next_number(conn, "safeguarding_cases", "case_number", "SG"), "student_id": _int(sid),
                                                     "category": (b.get("category") or "concern")[:80], "summary": summary[:5000], "risk_level": risk,
                                                     "reported_by": ctx.user_id, "next_action_due": (dt.date.today() + dt.timedelta(days=1 if risk in ("high", "urgent") else 3)).isoformat()})
        engine.notify_perm(conn, "safeguarding.manage", ("URGENT " if risk in ("high", "urgent") else "") + "Safeguarding concern reported",
                           "A new concern needs review.", "#/r/safeguarding_cases/%d" % cid)
        audit.log(conn, ctx, "safeguarding.report", "safeguarding_case", cid, detail={"risk": risk}, agent="safeguarding")
    return {"ok": True, "message": "Thank you. Your concern was recorded and the Safeguarding Lead has been notified. You will not see the case record — this protects the student's privacy."}


@route("GET", "/api/students/lookup")
def student_lookup(req):
    """Minimal student lookup for staff forms (e.g. reporting a concern). Names + year only."""
    if req.ctx.roles <= {"student", "parent"}:
        raise ApiError(403, "forbidden", "Not available")
    q = "%" + (req.query.get("q") or "") + "%"
    return {"students": db.rows(req.conn, "SELECT s.id, s.first_name || ' ' || s.last_name AS name, y.name AS year_level FROM students s JOIN year_levels y ON y.id=s.year_level_id "
                                          "WHERE s.status IN ('enrolled','onboarding') AND (s.first_name || ' ' || s.last_name) LIKE ? ORDER BY s.last_name LIMIT 20", (q,))}


# ================================================================ NOTIFICATIONS & SYSTEM
@route("GET", "/api/notifications")
def notifications(req):
    return {"items": db.rows(req.conn, "SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 50", (req.ctx.user_id,))}


@route("POST", "/api/notifications/read")
def notifications_read(req):
    req.conn.execute("UPDATE notifications SET read_at=datetime('now') WHERE user_id=? AND read_at IS NULL", (req.ctx.user_id,))
    return {"ok": True}


@route("POST", "/api/users/{id}/token")
def user_token(req):
    purpose = req.json().get("purpose") if req.json().get("purpose") in ("activation", "reset") else "activation"
    return identity.issue_token(req.conn, req.ctx, _int(req.params["id"]), purpose)


@route("GET", "/api/users/{id}/roles")
def user_roles(req):
    require(req.ctx, "it.users.manage")
    return {"roles": [r["key"] for r in db.rows(req.conn, "SELECT r.key FROM user_roles ur JOIN roles r ON r.id=ur.role_id WHERE ur.user_id=?", (_int(req.params["id"]),))],
            "all_roles": [{"key": k, "name": n, "privileged": bool(p)} for k, n, _c, p, _d in ROLES], "can_change": req.ctx.can("it.privileges.change")}


@route("POST", "/api/users/{id}/roles")
def user_roles_set(req):
    b = req.json()
    return identity.change_roles(req.conn, req.ctx, _int(req.params["id"]), b.get("roles") or [], b.get("confirm") is True)


@route("POST", "/api/system/backup")
def backup(req):
    require(req.ctx, "it.backup")
    config.backup_dir.mkdir(parents=True, exist_ok=True)
    name = "stratum-%s.db" % dt.datetime.utcnow().strftime("%Y%m%d-%H%M%S")
    dest = sqlite3.connect(str(config.backup_dir / name))
    req.conn.backup(dest)
    dest.close()
    audit.log(req.conn, req.ctx, "system.backup", detail={"file": name})
    return {"ok": True, "file": name, "note": "Backup written to the server's backup directory. Encrypt and copy off-site in production."}


@route("GET", "/api/system/health")
def health(req):
    require(req.ctx, "it.system")
    return agent_tools.it_system_health(req.conn, req.ctx, {})


@route("GET", "/api/health", auth=False)
def ping(req):
    return {"ok": True, "time": iso(utcnow())}


# ================================================================ LXD CONTROLLED RELEASE (LXD-IMTR-0.1-LOCKED)
from .lxd import release as lxd_release, service as lxd_service, engine as lxd_engine  # noqa: E402


@route("GET", "/api/lxd/release")
def lxd_release_get(req):
    require(req.ctx, "lxd.test")
    r = lxd_release.current(req.conn)
    r["feedback_header"] = lxd_release.FEEDBACK_HEADER
    r["review_order"] = [{"key": k, "label": l} for k, l in lxd_release.REVIEW_ORDER]
    r["routes"] = {k: {"name": v[0], "stages": v[1]} for k, v in lxd_engine.ROUTES.items()}
    r["can_manage"] = req.ctx.can("lxd.release.manage")
    return r


@route("POST", "/api/lxd/release")
def lxd_release_set(req):
    return lxd_release.configure(req.conn, req.ctx, req.json())


@route("POST", "/api/lxd/release/verify")
def lxd_release_verify(req):
    return lxd_release.verify_files(req.conn, req.ctx)


@route("GET", "/api/lxd/runs")
def lxd_runs(req):
    return {"runs": lxd_service.list_runs(req.conn, req.ctx)}


@route("POST", "/api/lxd/runs")
def lxd_run_start(req):
    b = req.json()
    return lxd_service.start_run(req.conn, req.ctx, _int(b.get("unit_id")), (b.get("route") or "A").upper(), b.get("previous_run_id"))


@route("GET", "/api/lxd/runs/{id}")
def lxd_run_get(req):
    return lxd_service._run_row(req.conn, req.ctx, _int(req.params["id"]))


@route("POST", "/api/lxd/runs/{id}/override")
def lxd_run_override(req):
    b = req.json()
    return lxd_service.set_override(req.conn, req.ctx, _int(req.params["id"]), b.get("module"), b.get("state"), b.get("reason"), b.get("intensity"))


@route("POST", "/api/lxd/runs/{id}/complete")
def lxd_run_complete(req):
    return lxd_service.complete_run(req.conn, req.ctx, _int(req.params["id"]))


@route("POST", "/api/lxd/runs/{id}/feedback")
def lxd_feedback_submit(req):
    return lxd_service.submit_feedback(req.conn, req.ctx, _int(req.params["id"]), req.json())


@route("GET", "/api/lxd/feedback")
def lxd_feedback_list(req):
    return {"feedback": lxd_service.list_feedback(req.conn, req.ctx), "review_order": [{"key": k, "label": l} for k, l in lxd_release.REVIEW_ORDER],
            "can_manage": req.ctx.can("lxd.release.manage")}


@route("POST", "/api/lxd/feedback/{id}/review")
def lxd_feedback_review(req):
    b = req.json()
    return lxd_service.review_feedback(req.conn, req.ctx, _int(req.params["id"]), b.get("review_outcome"), b.get("owner_notes"), b.get("status") or "reviewed")


@route("GET", "/api/lxd/feedback/export.csv")
def lxd_feedback_export(req):
    import csv
    import io
    require(req.ctx, "lxd.release.manage")
    rows = lxd_service.list_feedback(req.conn, req.ctx)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([lxd_release.FEEDBACK_HEADER])
    cols = ["test_id", "form_date", "role_label", "resource_tested", "q1_problem", "q2_where", "q3_why", "q4_suggestion", "q5_development", "attachment_note", "status", "review_outcome", "owner_notes"]
    w.writerow(cols)
    for r in rows:
        w.writerow([("'" + str(r[c])) if isinstance(r[c], str) and r[c][:1] in "=+-@" else r[c] for c in cols])
    audit.log(req.conn, req.ctx, "lxd.feedback.export", "lxd_feedback", None, detail={"rows": len(rows)})
    return Response(buf.getvalue(), 200, "text/csv; charset=utf-8", {"Content-Disposition": 'attachment; filename="lxd-feedback-%s.csv"' % today_s()})


@route("POST", "/api/lxd/runs/{id}/accept-auto")
def lxd_run_accept(req):
    return lxd_service.accept_suggestions(req.conn, req.ctx, _int(req.params["id"]))
