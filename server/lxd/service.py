"""LXD manual test runs and plain-language feedback (kit v0.1.2). Feedback is advisory only."""
import datetime as dt
import json

from .. import audit, db
from ..errors import ApiError, require
from ..resource_service import get_record
from . import engine, release


def _run_row(conn, ctx, run_id):
    r = db.row(conn, "SELECT r.*, u.display_name AS tester, un.title AS unit_title FROM lxd_test_runs r JOIN users u ON u.id=r.tester_user_id "
                     "JOIN units un ON un.id=r.unit_id WHERE r.id=?", (run_id,))
    if not r or not (r["tester_user_id"] == ctx.user_id or ctx.can("lxd.release.manage")):
        raise ApiError(404, "not_found", "Test run not found or not accessible.")
    r["module_overrides"] = json.loads(r["module_overrides"] or "{}")
    r["result"] = json.loads(r["result"]) if r["result"] else None
    r["feedback"] = db.row(conn, "SELECT * FROM lxd_feedback WHERE test_run_id=?", (run_id,))
    return r


def start_run(conn, ctx, unit_id, route="A", previous_run_id=None):
    require(ctx, "lxd.test")
    if route not in engine.ROUTES:
        raise ApiError(422, "validation", "Route must be A, B or C.")
    get_record(conn, ctx, "units", unit_id)   # tester must be able to read the unit
    prev = None
    if route == "C":
        prev = db.row(conn, "SELECT * FROM lxd_test_runs WHERE id=? AND unit_id=? AND status='completed'", (previous_run_id, unit_id)) if previous_run_id else \
            db.row(conn, "SELECT * FROM lxd_test_runs WHERE unit_id=? AND status='completed' ORDER BY id DESC LIMIT 1", (unit_id,))
        if not prev:
            raise ApiError(409, "conflict", "Route C revises a previously reviewed resource: complete a Route A or B run for this unit first.")
    rid = release.ensure(conn)
    with db.tx(conn):
        n = db.scalar(conn, "SELECT COUNT(*) FROM lxd_test_runs", (), 0) + 1
        test_id = "LXD-T-%s-%04d" % (dt.date.today().strftime("%Y%m%d"), n)
        result = engine.run_audit(conn, unit_id, route, {}, json.loads(prev["result"]) if prev else None)
        run_id = db.insert(conn, "lxd_test_runs", {"test_id": test_id, "release_id": rid, "route": route, "unit_id": unit_id,
                                                    "previous_run_id": prev and prev["id"], "tester_user_id": ctx.user_id, "result": result,
                                                    "classroom_followup": result["observed"]["status"]})
        db.insert(conn, "ai_tasks", {"agent_key": "lxd", "requested_by_user_id": ctx.user_id, "tool": "lxd_test_run", "input": {"unit_id": unit_id, "route": route},
                                     "output_summary": "%s · route %s · %d findings" % (test_id, route, len(result["findings"])), "status": "completed", "engine": "rules"})
        audit.log(conn, ctx, "lxd.test_run.start", "lxd_test_run", run_id, detail={"route": route, "unit": unit_id}, agent="lxd")
    return _run_row(conn, ctx, run_id)


def set_override(conn, ctx, run_id, module, state, reason, intensity=None):
    r = _run_row(conn, ctx, run_id)
    if r["tester_user_id"] != ctx.user_id:
        raise ApiError(403, "forbidden", "Only the tester can configure their test run.")
    if r["status"] != "in_progress":
        raise ApiError(409, "conflict", "This test run is completed.")
    if module not in engine.MODULE_NAMES:
        raise ApiError(422, "validation", "Unknown module %s." % module)
    ov = r["module_overrides"]
    if state == "AUTO":
        ov.pop(module, None)
    else:
        if state not in ("ON", "OFF"):
            raise ApiError(422, "validation", "State must be AUTO, ON or OFF.")
        if not (reason or "").strip():
            raise ApiError(422, "validation", "Record a short reason for a manual override.", {"fields": {"reason": "Required"}})
        if intensity and intensity not in ("LIGHT", "STANDARD", "ADVANCED"):
            raise ApiError(422, "validation", "Intensity must be LIGHT, STANDARD or ADVANCED.")
        ov[module] = {"state": state, "reason": reason.strip()[:300], "intensity": intensity if state == "ON" else None}
    prev = None
    if r["previous_run_id"]:
        p = db.scalar(conn, "SELECT result FROM lxd_test_runs WHERE id=?", (r["previous_run_id"],))
        prev = json.loads(p) if p else None
    result = engine.run_audit(conn, r["unit_id"], r["route"], ov, prev)
    with db.tx(conn):
        conn.execute("UPDATE lxd_test_runs SET module_overrides=?, result=?, classroom_followup=? WHERE id=?",
                     (json.dumps(ov), json.dumps(result), result["observed"]["status"], run_id))
        audit.log(conn, ctx, "lxd.test_run.override", "lxd_test_run", run_id, detail={"module": module, "state": state, "reason": reason}, agent="lxd")
    return _run_row(conn, ctx, run_id)


def accept_suggestions(conn, ctx, run_id):
    """Explicit designer decision: accept every pending AUTO suggestion, recording the AUTO reason as the override reason."""
    r = _run_row(conn, ctx, run_id)
    pending = (r["result"] or {}).get("pending_module_decisions") or []
    if not pending:
        raise ApiError(409, "conflict", "No AUTO suggestions are awaiting a decision.")
    for code in pending:
        reason = "Accepted AUTO suggestion: " + r["result"]["modules"][code]["auto_reason"]
        r = set_override(conn, ctx, run_id, code, "ON", reason)
    return r


def complete_run(conn, ctx, run_id):
    r = _run_row(conn, ctx, run_id)
    if r["tester_user_id"] != ctx.user_id:
        raise ApiError(403, "forbidden", "Only the tester can complete their test run.")
    conn.execute("UPDATE lxd_test_runs SET status='completed', completed_at=datetime('now') WHERE id=?", (run_id,))
    audit.log(conn, ctx, "lxd.test_run.complete", "lxd_test_run", run_id)
    return _run_row(conn, ctx, run_id)


def list_runs(conn, ctx):
    require(ctx, "lxd.test")
    where = "" if ctx.can("lxd.release.manage") else " WHERE r.tester_user_id=%d" % ctx.user_id
    return db.rows(conn, "SELECT r.id, r.test_id, r.route, r.status, r.classroom_followup, r.created_at, r.completed_at, u.display_name AS tester, un.title AS unit_title, "
                         "(SELECT COUNT(*) FROM lxd_feedback f WHERE f.test_run_id=r.id) AS has_feedback FROM lxd_test_runs r JOIN users u ON u.id=r.tester_user_id "
                         "JOIN units un ON un.id=r.unit_id%s ORDER BY r.id DESC" % where)


FEEDBACK_FIELDS = ("q1_problem", "q2_where", "q3_why", "q4_suggestion", "q5_development")


def submit_feedback(conn, ctx, run_id, data):
    r = _run_row(conn, ctx, run_id)
    if r["tester_user_id"] != ctx.user_id:
        raise ApiError(403, "forbidden", "Feedback is completed by the tester who ran the test.")
    if r["feedback"]:
        raise ApiError(409, "duplicate", "One feedback form per test run — this run already has one.")
    rel = release.current(conn)
    today = dt.date.today().isoformat()
    if rel["window_end"] and today > rel["window_end"]:
        raise ApiError(409, "window_closed", "The testing window closed on %s." % rel["window_end"])
    errors = {k: "Answer in your own words" for k in FEEDBACK_FIELDS if len((data.get(k) or "").strip()) < 3}
    if errors:
        raise ApiError(422, "validation", "Please answer all five questions.", {"fields": errors})
    text = " ".join((data.get(k) or "") for k in FEEDBACK_FIELDS + ("attachment_note",)).lower()
    names = [r["n"] for r in db.rows(conn, "SELECT lower(first_name || ' ' || last_name) AS n FROM students")]
    hits = [k for k in FEEDBACK_FIELDS + ("attachment_note",) if any(n in (data.get(k) or "").lower() for n in names)] if any(n in text for n in names) else []
    if hits:
        raise ApiError(422, "identifiable_learner", "Remove identifiable learner information (a student's name appears). Use anonymised examples, e.g. 'Learner A'.",
                       {"fields": {k: "Contains a learner's name" for k in hits}})
    fid = db.insert(conn, "lxd_feedback", {
        "test_run_id": run_id, "release_id": r["release_id"], "tester_user_id": ctx.user_id, "role_label": (data.get("role_label") or "")[:80] or None,
        "form_date": today, "resource_tested": "%s (unit #%d, route %s)" % (r["unit_title"], r["unit_id"], r["route"]), "test_id": r["test_id"],
        **{k: data[k].strip()[:4000] for k in FEEDBACK_FIELDS}, "attachment_note": (data.get("attachment_note") or "")[:1000] or None})
    if r["status"] != "completed":
        conn.execute("UPDATE lxd_test_runs SET status='completed', completed_at=datetime('now') WHERE id=?", (run_id,))
    audit.log(conn, ctx, "lxd.feedback.submit", "lxd_feedback", fid)
    from ..workflows.engine import notify_perm
    notify_perm(conn, "lxd.release.manage", "LXD test feedback received", r["test_id"], "#/lxd/feedback", exclude_user=ctx.user_id)
    return db.row(conn, "SELECT * FROM lxd_feedback WHERE id=?", (fid,))


def review_feedback(conn, ctx, fid, outcome, notes, status="reviewed"):
    require(ctx, "lxd.release.manage")
    if outcome not in dict(release.REVIEW_ORDER):
        raise ApiError(422, "validation", "Choose a review outcome following the release-owner review order.")
    if status not in ("under_review", "reviewed"):
        raise ApiError(422, "validation", "Invalid status.")
    if outcome == "repeated_structural_gap" and len((notes or "").strip()) < 20:
        raise ApiError(422, "validation", "A possible architecture gap needs notes showing rules, modules, configuration and guidance were ruled out.", {"fields": {"owner_notes": "Required"}})
    f = db.row(conn, "SELECT * FROM lxd_feedback WHERE id=?", (fid,))
    if not f:
        raise ApiError(404, "not_found", "Feedback not found")
    conn.execute("UPDATE lxd_feedback SET review_outcome=?, owner_notes=?, status=?, reviewed_by=? WHERE id=?", (outcome, notes, status, ctx.user_id, fid))
    audit.log(conn, ctx, "lxd.feedback.review", "lxd_feedback", fid, detail={"outcome": outcome})
    return db.row(conn, "SELECT * FROM lxd_feedback WHERE id=?", (fid,))


def list_feedback(conn, ctx):
    require(ctx, "lxd.test")
    where = "" if ctx.can("lxd.release.manage") else " WHERE f.tester_user_id=%d" % ctx.user_id
    return db.rows(conn, "SELECT f.*, u.display_name AS tester FROM lxd_feedback f JOIN users u ON u.id=f.tester_user_id%s ORDER BY f.id DESC" % where)
