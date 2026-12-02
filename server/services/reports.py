"""School intelligence: every number here is computed live from the shared database."""
import datetime as dt

from .. import db
from ..resources import RESOURCES
from ..scopes import compile_scope
from .common import current_ay, previous_ay, school_days_back, today, today_s


def scoped_students_sql(ctx):
    """SQL selecting student ids the user may see (permission-aware retrieval)."""
    where, args = compile_scope(ctx, RESOURCES["students"], "read")
    return "SELECT t.id FROM students t WHERE %s" % where, args


def pct(a, b):
    return round(100.0 * a / b, 1) if b else None


# ---------------------------------------------------------------- enrollment & admissions
def enrollment_by_year(conn, ay_id):
    return db.rows(conn, "SELECT y.name AS year_level, y.ordinal, COUNT(e.id) AS students FROM year_levels y "
                         "LEFT JOIN enrollments e ON e.year_level_id=y.id AND e.academic_year_id=? AND e.status IN ('confirmed','completed') "
                         "GROUP BY y.id ORDER BY y.ordinal", (ay_id,))


def enrollment_compare(conn):
    cur, prev = current_ay(conn), previous_ay(conn)
    a = {r["year_level"]: r["students"] for r in enrollment_by_year(conn, cur["id"])}
    b = {r["year_level"]: r["students"] for r in enrollment_by_year(conn, prev["id"])} if prev else {}
    rows = [{"year_level": k, "current": a.get(k, 0), "previous": b.get(k, 0), "change": a.get(k, 0) - b.get(k, 0)} for k in a]
    tc, tp = sum(a.values()), sum(b.values())
    return {"current_year": cur["name"], "previous_year": prev and prev["name"], "rows": rows, "total_current": tc, "total_previous": tp,
            "change_pct": pct(tc - tp, tp)}


def admissions_summary(conn):
    ay = current_ay(conn)
    by_status = {r["status"]: r["n"] for r in db.rows(conn, "SELECT status, COUNT(*) n FROM admission_applications GROUP BY status")}
    decided = sum(by_status.get(s, 0) for s in ("accepted", "offered", "deposit_paid", "enrolled", "rejected"))
    accepted = sum(by_status.get(s, 0) for s in ("accepted", "offered", "deposit_paid", "enrolled"))
    total = sum(by_status.values())
    places = db.rows(conn, "SELECT y.name AS year_level, COALESCE(SUM(c.capacity),0) AS capacity, "
                           "(SELECT COUNT(*) FROM class_enrollments ce JOIN classes c2 ON c2.id=ce.class_id WHERE c2.year_level_id=y.id AND c2.academic_year_id=?) AS enrolled "
                           "FROM year_levels y LEFT JOIN classes c ON c.year_level_id=y.id AND c.academic_year_id=? GROUP BY y.id ORDER BY y.ordinal",
                     (ay["id"], ay["id"]))
    for p in places:
        p["available"] = p["capacity"] - p["enrolled"]
    return {"inquiries": db.scalar(conn, "SELECT COUNT(*) FROM admission_inquiries", (), 0),
            "inquiries_open": db.scalar(conn, "SELECT COUNT(*) FROM admission_inquiries WHERE status IN ('new','contacted')", (), 0),
            "applications": total, "by_status": by_status,
            "pending": sum(by_status.get(s, 0) for s in ("submitted", "documents_verified", "assessment_scheduled", "evaluated", "accepted", "offered", "deposit_paid")),
            "acceptance_rate": pct(accepted, decided), "conversion_rate": pct(by_status.get("enrolled", 0), total), "places": places}


# ---------------------------------------------------------------- attendance
def attendance_summary(conn, ctx=None, days=10, year_level_id=None):
    dates = [d.isoformat() for d in school_days_back(days)]
    sql = "SELECT a.date, a.status, s.year_level_id FROM attendance_records a JOIN students s ON s.id=a.student_id WHERE a.date >= ? AND a.date <= ?"
    args = [dates[0], dates[-1]]
    if year_level_id:
        sql += " AND s.year_level_id=?"
        args.append(year_level_id)
    if ctx is not None:
        ssql, sargs = scoped_students_sql(ctx)
        sql += " AND a.student_id IN (%s)" % ssql
        args += sargs
    recs = db.rows(conn, sql, args)
    present = sum(1 for r in recs if r["status"] in ("present", "late"))
    by_day = {}
    for r in recs:
        d = by_day.setdefault(r["date"], [0, 0])
        d[1] += 1
        if r["status"] in ("present", "late"):
            d[0] += 1
    by_year = db.rows(conn, "SELECT y.name AS year_level, SUM(a.status IN ('present','late')) AS present, COUNT(a.id) AS records "
                            "FROM attendance_records a JOIN students s ON s.id=a.student_id JOIN year_levels y ON y.id=s.year_level_id "
                            "WHERE a.date >= ? AND a.date <= ? GROUP BY y.id ORDER BY y.ordinal", (dates[0], dates[-1]))
    for y in by_year:
        y["rate"] = pct(y["present"], y["records"])
    return {"from": dates[0], "to": dates[-1], "records": len(recs), "rate": pct(present, len(recs)),
            "absences": sum(1 for r in recs if r["status"] == "absent"), "late": sum(1 for r in recs if r["status"] == "late"),
            "by_day": [{"date": k, "rate": pct(v[0], v[1])} for k, v in sorted(by_day.items())], "by_year": by_year}


def attendance_on(conn, ctx, date=None, year_level_id=None):
    date = date or today_s()
    ssql, sargs = scoped_students_sql(ctx)
    sql = ("SELECT s.id AS student_id, s.first_name || ' ' || s.last_name AS student, y.name AS year_level, c.name AS class, a.status, a.note "
           "FROM attendance_records a JOIN students s ON s.id=a.student_id JOIN year_levels y ON y.id=s.year_level_id JOIN classes c ON c.id=a.class_id "
           "WHERE a.date=? AND a.student_id IN (%s)" % ssql)
    args = [date] + sargs
    if year_level_id:
        sql += " AND s.year_level_id=?"
        args.append(year_level_id)
    rows = db.rows(conn, sql + " ORDER BY a.status, s.last_name", args)
    counts = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return {"date": date, "counts": counts, "rate": pct(counts.get("present", 0) + counts.get("late", 0), len(rows)),
            "exceptions": [r for r in rows if r["status"] != "present"], "recorded": len(rows)}


# ---------------------------------------------------------------- academics
def term_averages(conn, student_ids_sql=None, args=()):
    sql = ("SELECT g.student_id, g.term_id, t.start_date, AVG(100.0 * g.score / a.max_score) AS avg_pct FROM grades g "
           "JOIN assessments a ON a.id=g.assessment_id JOIN terms t ON t.id=g.term_id WHERE a.assessment_type='summative'")
    if student_ids_sql:
        sql += " AND g.student_id IN (%s)" % student_ids_sql
    sql += " GROUP BY g.student_id, g.term_id ORDER BY g.student_id, t.start_date"
    return db.rows(conn, sql, list(args))


def declining_students(conn, ctx, min_drop=3.0):
    """Students whose summative average fell in each of the last two consecutive reporting periods."""
    ssql, sargs = scoped_students_sql(ctx)
    series = {}
    for r in term_averages(conn, ssql, sargs):
        series.setdefault(r["student_id"], []).append(r)
    out = []
    for sid, rs in series.items():
        if len(rs) < 3:
            continue
        a, b, c = rs[-3]["avg_pct"], rs[-2]["avg_pct"], rs[-1]["avg_pct"]
        if a - b >= min_drop and b - c >= min_drop:
            st = db.row(conn, "SELECT s.first_name || ' ' || s.last_name AS name, y.name AS year_level FROM students s JOIN year_levels y ON y.id=s.year_level_id WHERE s.id=?", (sid,))
            out.append({"student_id": sid, "student": st["name"], "year_level": st["year_level"],
                        "period_1": round(a, 1), "period_2": round(b, 1), "period_3": round(c, 1), "total_drop": round(a - c, 1)})
    return sorted(out, key=lambda x: -x["total_drop"])


def academic_performance(conn, year_level_id=None, term_id=None):
    sql = ("SELECT sub.name AS subject, y.name AS year_level, ROUND(AVG(100.0 * g.score / a.max_score),1) AS avg_pct, COUNT(g.id) AS grades "
           "FROM grades g JOIN assessments a ON a.id=g.assessment_id JOIN units u ON u.id=a.unit_id JOIN curriculum_maps m ON m.id=u.curriculum_map_id "
           "JOIN subjects sub ON sub.id=m.subject_id JOIN students s ON s.id=g.student_id JOIN year_levels y ON y.id=s.year_level_id WHERE 1=1")
    args = []
    if year_level_id:
        sql += " AND s.year_level_id=?"
        args.append(year_level_id)
    if term_id:
        sql += " AND g.term_id=?"
        args.append(term_id)
    rows = db.rows(conn, sql + " GROUP BY sub.id, y.id ORDER BY y.ordinal, sub.name", args)
    by_subject = db.rows(conn, "SELECT sub.name AS subject, ROUND(AVG(100.0 * g.score / a.max_score),1) AS avg_pct FROM grades g "
                               "JOIN assessments a ON a.id=g.assessment_id JOIN units u ON u.id=a.unit_id JOIN curriculum_maps m ON m.id=u.curriculum_map_id "
                               "JOIN subjects sub ON sub.id=m.subject_id JOIN students s ON s.id=g.student_id WHERE (? IS NULL OR g.term_id=?) "
                               "AND (? IS NULL OR s.year_level_id=?) GROUP BY sub.id ORDER BY sub.name", (term_id, term_id, year_level_id, year_level_id))
    by_term = db.rows(conn, "SELECT t.name || ' ' || ay.name AS term, ROUND(AVG(100.0 * g.score / a.max_score),1) AS avg_pct FROM grades g "
                            "JOIN assessments a ON a.id=g.assessment_id JOIN terms t ON t.id=g.term_id JOIN academic_years ay ON ay.id=t.academic_year_id "
                            "JOIN students s ON s.id=g.student_id WHERE (? IS NULL OR s.year_level_id=?) GROUP BY t.id ORDER BY t.start_date",
                      (year_level_id, year_level_id))
    return {"rows": rows, "by_subject": by_subject, "by_term": by_term}


def assessment_completion(conn):
    """Share of due summative assessments in the current year where every enrolled student has a grade."""
    ay = current_ay(conn)
    rows = db.rows(conn, "SELECT a.id, a.title, m.year_level_id, "
                         "(SELECT COUNT(*) FROM grades g WHERE g.assessment_id=a.id) AS graded, "
                         "(SELECT COUNT(*) FROM students s WHERE s.year_level_id=m.year_level_id AND s.status='enrolled') AS cohort "
                         "FROM assessments a JOIN units u ON u.id=a.unit_id JOIN curriculum_maps m ON m.id=u.curriculum_map_id "
                         "WHERE m.academic_year_id=? AND a.due_date <= ?", (ay["id"], today_s()))
    done = sum(1 for r in rows if r["cohort"] and r["graded"] >= r["cohort"])
    return {"due": len(rows), "complete": done, "rate": pct(done, len(rows)),
            "incomplete": [r for r in rows if r["cohort"] and r["graded"] < r["cohort"]][:20]}


def incomplete_lesson_plans(conn, ctx=None):
    start = today() - dt.timedelta(days=today().weekday())
    end = start + dt.timedelta(days=6)
    gagne = ["gain_attention", "inform_objectives", "recall_prior", "present_content", "guide_learning", "elicit_performance",
             "provide_feedback", "assess_performance", "enhance_transfer"]
    missing_expr = " + ".join("(COALESCE(TRIM(l.%s),'') = '')" % g for g in gagne)
    sql = ("SELECT e.first_name || ' ' || e.last_name AS teacher, l.id AS lesson_id, l.title, l.planned_date, l.status, (%s) AS missing_events "
           "FROM lessons l JOIN teachers t ON t.id=l.author_teacher_id JOIN employees e ON e.id=t.employee_id "
           "WHERE l.planned_date BETWEEN ? AND ? AND (l.status='draft' OR (%s) > 0)" % (missing_expr, missing_expr))
    args = [start.isoformat(), end.isoformat()]
    if ctx is not None and not ctx.has_any(["principal", "vice_principal", "academic_coordinator", "director"]):
        if ctx.has_any(["head_of_department"]) and ctx.department_id:
            sql += " AND e.department_id=?"
            args.append(ctx.department_id)
        else:
            sql += " AND t.id=?"
            args.append(ctx.teacher_id or -1)
    rows = db.rows(conn, sql + " ORDER BY teacher, l.planned_date", args)
    by_teacher = {}
    for r in rows:
        by_teacher.setdefault(r["teacher"], []).append(r)
    return {"week": "%s – %s" % (start.isoformat(), end.isoformat()), "lessons": rows,
            "teachers": [{"teacher": k, "incomplete": len(v)} for k, v in sorted(by_teacher.items())]}


def intervention_trends(conn):
    return db.rows(conn, "SELECT status, COUNT(*) AS n FROM intervention_plans GROUP BY status ORDER BY status")


# ---------------------------------------------------------------- HR
def hr_summary(conn):
    by_status = {r["status"]: r["n"] for r in db.rows(conn, "SELECT status, COUNT(*) n FROM employees GROUP BY status")}
    headcount = sum(v for k, v in by_status.items() if k in ("active", "onboarding", "on_leave"))
    year_ago = (today() - dt.timedelta(days=365)).isoformat()
    leavers = db.scalar(conn, "SELECT COUNT(*) FROM employees WHERE status IN ('resigned','terminated') AND end_date >= ?", (year_ago,), 0)
    ay = current_ay(conn)
    leave = db.rows(conn, "SELECT leave_type, SUM(days) AS days FROM leave_requests WHERE status='approved' AND start_date >= ? GROUP BY leave_type", (ay["start_date"],))
    pipeline = db.rows(conn, "SELECT p.id, p.title, d.code AS department, p.status, "
                             "(SELECT COUNT(*) FROM recruitment_applications r WHERE r.position_id=p.id) AS applicants, "
                             "(SELECT name FROM workflow_steps s WHERE s.instance_id=p.workflow_instance_id AND s.status='active') AS current_step "
                             "FROM job_positions p JOIN departments d ON d.id=p.department_id WHERE p.status NOT IN ('filled','cancelled') ORDER BY p.created_at DESC")
    soon = (today() + dt.timedelta(days=90)).isoformat()
    expiring = db.rows(conn, "SELECT e.first_name || ' ' || e.last_name AS employee, c.end_date, c.contract_type FROM employee_contracts c "
                             "JOIN employees e ON e.id=c.employee_id WHERE c.status='active' AND c.end_date IS NOT NULL AND c.end_date <= ? ORDER BY c.end_date", (soon,))
    cred = db.rows(conn, "SELECT e.first_name || ' ' || e.last_name AS employee, k.name, k.expires_on FROM employee_credentials k "
                         "JOIN employees e ON e.id=k.employee_id WHERE k.expires_on IS NOT NULL AND k.expires_on <= ? ORDER BY k.expires_on", (soon,))
    payroll_monthly = db.scalar(conn, "SELECT SUM(p.monthly_gross_cents + p.allowances_cents) FROM payroll_profiles p JOIN employees e ON e.id=p.employee_id "
                                      "WHERE p.status='active' AND e.status IN ('active','onboarding','on_leave')", (), 0)
    return {"headcount": headcount, "by_status": by_status, "turnover_pct": pct(leavers, headcount + leavers), "leavers_12m": leavers,
            "leave_days": leave, "pipeline": pipeline, "contracts_expiring": expiring, "credentials_expiring": cred,
            "payroll_monthly_commitment_cents": payroll_monthly,
            "pending_leave": db.scalar(conn, "SELECT COUNT(*) FROM leave_requests WHERE status='pending'", (), 0)}


# ---------------------------------------------------------------- finance
def finance_summary(conn):
    ay = current_ay(conn)
    start = ay["start_date"]
    revenue = db.scalar(conn, "SELECT SUM(amount_cents) FROM payments WHERE direction='incoming' AND paid_on >= ?", (start,), 0)
    outgoing = db.scalar(conn, "SELECT SUM(amount_cents) FROM payments WHERE direction='outgoing' AND paid_on >= ?", (start,), 0)
    payroll = db.scalar(conn, "SELECT SUM(amount_cents) FROM payments WHERE payroll_run_id IS NOT NULL AND paid_on >= ?", (start,), 0)
    invoiced = db.scalar(conn, "SELECT SUM(amount_cents) FROM invoices WHERE status<>'void' AND issued_at >= ?", (start,), 0)
    collected = db.scalar(conn, "SELECT SUM(paid_cents) FROM invoices WHERE status<>'void' AND issued_at >= ?", (start,), 0)
    outstanding = db.scalar(conn, "SELECT SUM(amount_cents - paid_cents) FROM invoices WHERE status IN ('issued','partially_paid')", (), 0)
    overdue = db.scalar(conn, "SELECT SUM(amount_cents - paid_cents) FROM invoices WHERE status IN ('issued','partially_paid') AND due_date < ?", (today_s(),), 0)
    budgets = db.rows(conn, "SELECT d.name AS department, d.code, SUM(b.allocated_cents) AS allocated, SUM(b.committed_cents) AS committed, "
                            "SUM(b.spent_cents) AS spent FROM budgets b JOIN departments d ON d.id=b.department_id WHERE b.academic_year_id=? "
                            "GROUP BY d.id ORDER BY d.name", (ay["id"],))
    for b in budgets:
        b["utilisation_pct"] = pct(b["committed"] + b["spent"], b["allocated"])
    cash = db.rows(conn, "SELECT substr(paid_on,1,7) AS month, SUM(CASE WHEN direction='incoming' THEN amount_cents ELSE 0 END) AS cash_in, "
                         "SUM(CASE WHEN direction='outgoing' THEN amount_cents ELSE 0 END) AS cash_out FROM payments WHERE paid_on >= ? "
                         "GROUP BY month ORDER BY month", (start,))
    return {"academic_year": ay["name"], "revenue_cents": revenue, "expenses_cents": outgoing, "payroll_cents": payroll,
            "invoiced_cents": invoiced, "collected_cents": collected, "collection_rate": pct(collected, invoiced),
            "receivables_cents": outstanding, "overdue_cents": overdue, "budgets": budgets, "cash_flow": cash,
            "net_cash_cents": revenue - outgoing}


# ---------------------------------------------------------------- procurement
def procurement_summary(conn):
    by_status = {r["status"]: r["n"] for r in db.rows(conn, "SELECT status, COUNT(*) n FROM purchase_requests GROUP BY status")}
    awaiting_finance = db.rows(conn, "SELECT pr.id, pr.pr_number, pr.title, pr.total_cents, d.code AS department, s.name AS step, pr.workflow_instance_id "
                                     "FROM purchase_requests pr JOIN departments d ON d.id=pr.department_id "
                                     "JOIN workflow_steps s ON s.instance_id=pr.workflow_instance_id AND s.status='active' "
                                     "WHERE s.required_permission IN ('finance.budget.validate','finance.invoice.verify','finance.payment.execute') ORDER BY pr.created_at")
    pending_approvals = db.rows(conn, "SELECT pr.id, pr.pr_number, pr.title, pr.total_cents, d.code AS department, s.name AS step, s.required_permission, pr.workflow_instance_id "
                                      "FROM purchase_requests pr JOIN departments d ON d.id=pr.department_id "
                                      "JOIN workflow_steps s ON s.instance_id=pr.workflow_instance_id AND s.status='active' WHERE s.is_approval=1 ORDER BY pr.created_at")
    outstanding = db.rows(conn, "SELECT po.po_number, s.name AS supplier, po.total_cents, po.expected_delivery FROM purchase_orders po "
                                "JOIN suppliers s ON s.id=po.supplier_id WHERE po.status='issued' ORDER BY po.expected_delivery")
    low = db.rows(conn, "SELECT sku, name, quantity, reorder_level FROM inventory_items WHERE quantity <= reorder_level ORDER BY name")
    suppliers = db.rows(conn, "SELECT name, rating, on_time_delivery_pct FROM suppliers WHERE status='active' ORDER BY rating DESC LIMIT 8")
    return {"by_status": by_status, "pending": sum(v for k, v in by_status.items() if k not in ("paid", "rejected")),
            "awaiting_finance": awaiting_finance, "pending_approvals": pending_approvals, "approved_orders": by_status.get("ordered", 0),
            "outstanding_deliveries": outstanding, "inventory_alerts": low, "suppliers": suppliers}


# ---------------------------------------------------------------- student affairs
def student_affairs_summary(conn):
    return {"flags_new": db.scalar(conn, "SELECT COUNT(*) FROM concern_flags WHERE status='new'", (), 0),
            "flags_by_source": db.rows(conn, "SELECT source, COUNT(*) n FROM concern_flags WHERE status IN ('new','escalated') GROUP BY source"),
            "referrals_open": db.rows(conn, "SELECT referral_type, COUNT(*) n FROM support_referrals WHERE status<>'closed' GROUP BY referral_type"),
            "interventions": intervention_trends(conn),
            "behavior_concerns_30d": db.scalar(conn, "SELECT COUNT(*) FROM behavior_records WHERE kind='concern' AND date >= ?",
                                               ((today() - dt.timedelta(days=30)).isoformat(),), 0)}
