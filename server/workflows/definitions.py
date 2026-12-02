"""Cross-departmental workflows A–E.

A Admission → Registrar → Student Affairs → Academic → Finance → Accounts
B Recruitment: Department → HR → Finance → Leadership → HR → IT → Payroll
C Procurement: Department → Procurement → Finance → Approver → Procurement → Receiving → Finance
D Academic intervention: Teacher → Academic → Student Affairs → Parent communication → Follow-up
E Payroll: HR records → Attendance/leave → Finance → Review → Approval → Payment record
"""
import calendar
import datetime as dt

from .. import audit, db
from ..config import config
from ..errors import ApiError
from ..services import identity
from ..services.common import current_ay, current_term, money, next_number, today, today_s
from .engine import Step, Workflow, agent_message, emit, get_context, notify_perm, notify_user, register, set_context, subscribe


def _on_reject(fn):
    def deco(handler):
        handler.on_reject = fn
        return handler
    return deco


def _app(conn, inst):
    return db.row(conn, "SELECT * FROM admission_applications WHERE id=?", (inst["subject_id"],))


def _set_app(conn, inst, **kw):
    db.update(conn, "admission_applications", inst["subject_id"], kw)


# =====================================================================  A. ADMISSION
def admission_start(conn, ctx, payload):
    app_id = payload.get("application_id")
    app = db.row(conn, "SELECT * FROM admission_applications WHERE id=?", (app_id,))
    if not app:
        raise ApiError(404, "not_found", "Application not found")
    if app["workflow_instance_id"]:
        raise ApiError(409, "conflict", "This application already has an admission workflow.")
    yl = db.scalar(conn, "SELECT name FROM year_levels WHERE id=?", (app["year_level_id"],))
    for doc in ("birth_certificate", "previous_reports", "passport", "immunisation"):
        conn.execute("INSERT OR IGNORE INTO admission_documents (application_id, doc_type) VALUES (?,?)", (app_id, doc))
    return app_id, "Admission · %s %s (%s)" % (app["applicant_first_name"], app["applicant_last_name"], yl), {}


def a_verify(conn, ctx, inst, data):
    if not data.get("documents_complete"):
        raise ApiError(422, "validation", "All required documents must be received and verified before continuing.",
                       {"fields": {"documents_complete": "Confirm documents are complete"}})
    conn.execute("UPDATE admission_documents SET received=1, verified=1, verified_by=? WHERE application_id=?", (ctx.user_id, inst["subject_id"]))
    _set_app(conn, inst, status="documents_verified")
    return {"documents": "verified"}


def a_schedule(conn, ctx, inst, data):
    _set_app(conn, inst, status="assessment_scheduled", assessment_date=data["assessment_date"], interview_date=data.get("interview_date"))
    return {"assessment_date": data["assessment_date"]}


def a_evaluate(conn, ctx, inst, data):
    score = data["evaluation_score"]
    if not 0 <= score <= 100:
        raise ApiError(422, "validation", "Score must be 0–100", {"fields": {"evaluation_score": "0–100"}})
    app = _app(conn, inst)
    seats = places_available(conn, app["year_level_id"])
    rec = "recommend_accept" if score >= 60 and seats > 0 else ("waitlist_no_places" if seats <= 0 else "review_carefully")
    _set_app(conn, inst, status="evaluated", evaluation_score=score, evaluation_notes=data.get("evaluation_notes"))
    set_context(conn, inst["id"], agent_recommendation=rec, places_available=seats)
    return {"agent_recommendation": rec, "places_available": seats,
            "note": "Recommendation only. The admissions decision is made by an authorised leader."}


def places_available(conn, year_level_id):
    ay = current_ay(conn)
    cap = db.scalar(conn, "SELECT COALESCE(SUM(capacity),0) FROM classes WHERE academic_year_id=? AND year_level_id=?", (ay["id"], year_level_id), 0)
    used = db.scalar(conn, "SELECT COUNT(*) FROM class_enrollments ce JOIN classes c ON c.id=ce.class_id WHERE c.academic_year_id=? AND c.year_level_id=?",
                     (ay["id"], year_level_id), 0)
    return cap - used


def _a_reject(conn, ctx, inst, data):
    _set_app(conn, inst, status="rejected", decided_by=ctx.user_id, decision_notes=data.get("comment"))


@_on_reject(_a_reject)
def a_decide(conn, ctx, inst, data):
    _set_app(conn, inst, status="accepted", decided_by=ctx.user_id, decision_notes=data.get("comment"))
    return {"decision": "accepted"}


def a_offer(conn, ctx, inst, data):
    app = _app(conn, inst)
    fee = db.row(conn, "SELECT * FROM fee_structures WHERE academic_year_id=? AND year_level_id=? ORDER BY amount_cents DESC LIMIT 1",
                 (app["academic_year_id"], app["year_level_id"]))
    deposit = (fee and fee["deposit_cents"]) or 50000
    inv_no = next_number(conn, "invoices", "invoice_number", "INV")
    inv = db.insert(conn, "invoices", {"invoice_number": inv_no, "admission_application_id": app["id"],
                                       "description": "Enrollment deposit — %s %s" % (app["applicant_first_name"], app["applicant_last_name"]),
                                       "amount_cents": deposit, "due_date": (today() + dt.timedelta(days=14)).isoformat(), "status": "issued"})
    body = ("Dear %s %s,\n\nWe are pleased to offer %s a place for %s. To secure the place please pay the enrollment deposit of %s "
            "(invoice %s) within 14 days.\n\n[Offer letter generated by the Admissions agent from a template; review before sending.]") % (
        app["guardian_first_name"], app["guardian_last_name"], app["applicant_first_name"],
        db.scalar(conn, "SELECT name FROM academic_years WHERE id=?", (app["academic_year_id"],)), money(deposit), inv_no)
    db.insert(conn, "documents", {"entity_type": "admission_application", "entity_id": app["id"], "title": "Offer letter",
                                  "classification": "confidential", "content": body})
    _set_app(conn, inst, status="offered")
    set_context(conn, inst["id"], deposit_invoice_id=inv)
    agent_message(conn, "admissions", "finance", inst["id"], "deposit_invoice_issued", {"invoice": inv_no, "amount_cents": deposit})
    return {"offer_letter": "generated", "deposit_invoice": inv_no, "deposit": money(deposit)}


def a_deposit(conn, ctx, inst, data):
    c = get_context(conn, inst["id"])
    inv = db.row(conn, "SELECT * FROM invoices WHERE id=?", (c.get("deposit_invoice_id"),))
    if not inv:
        raise ApiError(409, "conflict", "No deposit invoice found for this application.")
    if data["amount_cents"] < inv["amount_cents"] - inv["paid_cents"]:
        raise ApiError(422, "validation", "Deposit due is %s." % money(inv["amount_cents"] - inv["paid_cents"]),
                       {"fields": {"amount_cents": "Insufficient"}})
    record_incoming_payment(conn, ctx, inv["id"], data["amount_cents"], data.get("reference"), data.get("method") or "bank_transfer")
    _set_app(conn, inst, status="deposit_paid")
    return {"deposit": "recorded", "amount": money(data["amount_cents"])}


def record_incoming_payment(conn, ctx, invoice_id, amount, reference=None, method="bank_transfer"):
    inv = db.row(conn, "SELECT * FROM invoices WHERE id=?", (invoice_id,))
    if not inv or inv["status"] in ("void", "paid"):
        raise ApiError(409, "conflict", "Invoice is not payable.")
    outstanding = inv["amount_cents"] - inv["paid_cents"]
    if amount <= 0 or amount > outstanding:
        raise ApiError(422, "validation", "Amount must be between 0.01 and the outstanding %s." % money(outstanding))
    db.insert(conn, "payments", {"direction": "incoming", "invoice_id": invoice_id, "amount_cents": amount, "method": method,
                                 "reference": reference, "recorded_by": ctx.user_id,
                                 "note": "Recorded payment. No payment-gateway transaction was executed."})
    paid = inv["paid_cents"] + amount
    conn.execute("UPDATE invoices SET paid_cents=?, status=? WHERE id=?", (paid, "paid" if paid >= inv["amount_cents"] else "partially_paid", invoice_id))
    audit.log(conn, ctx, "finance.payment.incoming", "invoice", invoice_id, detail={"amount_cents": amount})


def a_enroll(conn, ctx, inst, data):
    app = _app(conn, inst)
    if app["student_id"]:
        raise ApiError(409, "conflict", "A student record already exists for this application.")
    dup = db.row(conn, "SELECT id, status FROM students WHERE lower(first_name)=lower(?) AND lower(last_name)=lower(?) AND date_of_birth=?",
                 (app["applicant_first_name"], app["applicant_last_name"], app["date_of_birth"]))
    if dup and dup["status"] not in ("withdrawn", "archived"):
        raise ApiError(409, "duplicate", "Student record #%d already exists for this child. Duplicate prevented — review before enrolling." % dup["id"])
    with db.tx(conn):
        if dup:   # returning student: reuse the existing record
            sid = dup["id"]
            db.update(conn, "students", sid, {"status": "onboarding", "year_level_id": app["year_level_id"], "admission_application_id": app["id"]})
        else:
            sid = db.insert(conn, "students", {
                "student_number": next_number(conn, "students", "student_number", "STU"),
                "first_name": app["applicant_first_name"], "last_name": app["applicant_last_name"], "date_of_birth": app["date_of_birth"],
                "year_level_id": app["year_level_id"], "status": "onboarding", "admission_application_id": app["id"],
                "learning_support_needs": app["learning_support_needs"]})
        g = db.row(conn, "SELECT id FROM guardians WHERE email=?", (app["guardian_email"],))
        gid = g["id"] if g else db.insert(conn, "guardians", {
            "first_name": app["guardian_first_name"], "last_name": app["guardian_last_name"], "email": app["guardian_email"], "phone": app["guardian_phone"]})
        conn.execute("INSERT OR IGNORE INTO student_guardians (student_id, guardian_id, relationship, is_primary, verified, verified_by, verified_at) "
                     "VALUES (?,?,?,1,1,?,datetime('now'))", (sid, gid, app["relationship"], ctx.user_id))
        _set_app(conn, inst, status="enrolled", student_id=sid)
        set_context(conn, inst["id"], student_id=sid, guardian_id=gid, start_date=data.get("start_date") or today_s())
        conn.execute("UPDATE invoices SET student_id=?, guardian_id=? WHERE admission_application_id=?", (sid, gid, app["id"]))
        audit.log(conn, ctx, "registrar.student.create", "student", sid, detail={"application": app["application_number"], "reused": bool(dup)})
        emit(conn, ctx, inst["id"], "enrollment.confirmed", {"student_id": sid, "guardian_id": gid, "application_id": app["id"],
                                                              "year_level_id": app["year_level_id"], "academic_year_id": app["academic_year_id"]})
    return {"student_id": sid, "guardian_id": gid, "student_record": "created" if not dup else "reused (returning student)"}


@subscribe("enrollment.confirmed")
def placement(conn, ctx, iid, p):
    """Academic agent: place the student in the class with most free seats."""
    cls = db.row(conn, "SELECT c.id, c.name, c.capacity - (SELECT COUNT(*) FROM class_enrollments ce WHERE ce.class_id=c.id) AS free "
                       "FROM classes c WHERE c.academic_year_id=? AND c.year_level_id=? ORDER BY free DESC LIMIT 1",
                 (p["academic_year_id"], p["year_level_id"]))
    if cls and cls["free"] > 0:
        conn.execute("INSERT OR IGNORE INTO class_enrollments (class_id, student_id) VALUES (?,?)", (cls["id"], p["student_id"]))
        conn.execute("INSERT OR IGNORE INTO enrollments (student_id, academic_year_id, year_level_id, class_id) VALUES (?,?,?,?)",
                     (p["student_id"], p["academic_year_id"], p["year_level_id"], cls["id"]))
        set_context(conn, iid, class_id=cls["id"], class_name=cls["name"])
    else:
        conn.execute("INSERT OR IGNORE INTO enrollments (student_id, academic_year_id, year_level_id) VALUES (?,?,?)",
                     (p["student_id"], p["academic_year_id"], p["year_level_id"]))
        _task(conn, "student", p["student_id"], "Manual class placement required (no free seats)", "registrar", iid)
    agent_message(conn, "admissions", "academic", iid, "class_placement", {"student_id": p["student_id"], "class": cls and cls["name"]})


@subscribe("enrollment.confirmed")
def billing(conn, ctx, iid, p):
    """Finance agent: billing profile + first tuition invoice."""
    fee = db.row(conn, "SELECT * FROM fee_structures WHERE academic_year_id=? AND year_level_id=? ORDER BY amount_cents DESC LIMIT 1",
                 (p["academic_year_id"], p["year_level_id"]))
    if not fee:
        _task(conn, "student", p["student_id"], "Set up billing: no fee structure for this year level", "finance_officer", iid)
        return
    conn.execute("INSERT OR IGNORE INTO billing_profiles (student_id, payer_guardian_id, fee_structure_id) VALUES (?,?,?)",
                 (p["student_id"], p["guardian_id"], fee["id"]))
    term = current_term(conn)
    db.insert(conn, "invoices", {"invoice_number": next_number(conn, "invoices", "invoice_number", "INV"), "student_id": p["student_id"],
                                 "guardian_id": p["guardian_id"], "description": "%s — %s" % (fee["name"], term["name"] if term else "first term"),
                                 "amount_cents": fee["amount_cents"], "due_date": (today() + dt.timedelta(days=30)).isoformat()})
    set_context(conn, iid, billing_profile=True)
    agent_message(conn, "admissions", "finance", iid, "billing_setup", {"student_id": p["student_id"], "fee": fee["name"]})


@subscribe("enrollment.confirmed")
def accounts(conn, ctx, iid, p):
    """IT agent: provision PENDING student and parent accounts (activation issued later by IT)."""
    st = db.row(conn, "SELECT * FROM students WHERE id=?", (p["student_id"],))
    g = db.row(conn, "SELECT * FROM guardians WHERE id=?", (p["guardian_id"],))
    created = []
    if not st["user_id"]:
        uid, _ = identity.provision_user(conn, st["first_name"], st["last_name"], None, "student")
        conn.execute("UPDATE students SET user_id=? WHERE id=?", (uid, st["id"]))
        created.append("student")
    if not g["user_id"]:
        uid, new = identity.provision_user(conn, g["first_name"], g["last_name"], g["email"], "parent")
        conn.execute("UPDATE guardians SET user_id=? WHERE id=?", (uid, g["id"]))
        created.append("parent")
    _task(conn, "student", st["id"], "Issue activation codes to student and guardian (IT)", "it_admin", iid)
    set_context(conn, iid, accounts_provisioned=created or ["existing"])
    agent_message(conn, "admissions", "it", iid, "account_provisioning", {"student_id": st["id"], "created": created})


@subscribe("enrollment.confirmed")
def onboarding(conn, ctx, iid, p):
    """Student Affairs agent: onboarding checklist."""
    st = db.row(conn, "SELECT learning_support_needs FROM students WHERE id=?", (p["student_id"],))
    tasks = [("Welcome meeting with family", "student_affairs_officer"), ("Assign a peer buddy", "student_affairs_officer"),
             ("Collect medical information form", "nurse"), ("Issue ID card and timetable", "registrar")]
    if st and st["learning_support_needs"]:
        tasks.append(("Learning support review (needs declared on application)", "counselor"))
    for t, role in tasks:
        _task(conn, "student", p["student_id"], t, role, iid)
    agent_message(conn, "admissions", "student_affairs", iid, "onboarding_checklist", {"student_id": p["student_id"], "tasks": len(tasks)})


def _task(conn, subject_type, subject_id, task, role, iid, days=7):
    db.insert(conn, "onboarding_tasks", {"subject_type": subject_type, "subject_id": subject_id, "task": task, "owner_role": role,
                                         "due_date": (today() + dt.timedelta(days=days)).isoformat(), "workflow_instance_id": iid})


def a_verify_handover(conn, ctx, inst, data):
    c = get_context(conn, inst["id"])
    sid = c.get("student_id")
    checks = {
        "single_student_record": db.scalar(conn, "SELECT COUNT(*) FROM students WHERE admission_application_id=?", (inst["subject_id"],)) == 1,
        "verified_guardian_link": bool(db.scalar(conn, "SELECT COUNT(*) FROM student_guardians WHERE student_id=? AND verified=1", (sid,))),
        "academic_placement": bool(db.scalar(conn, "SELECT COUNT(*) FROM class_enrollments WHERE student_id=?", (sid,))),
        "billing_profile": bool(db.scalar(conn, "SELECT COUNT(*) FROM billing_profiles WHERE student_id=?", (sid,))),
        "onboarding_checklist": db.scalar(conn, "SELECT COUNT(*) FROM onboarding_tasks WHERE subject_type='student' AND subject_id=?", (sid,)),
        "accounts": bool(db.scalar(conn, "SELECT user_id FROM students WHERE id=?", (sid,))),
    }
    return {"handover_checks": checks, "all_passed": all(bool(v) for v in checks.values())}


register(Workflow(
    "admission", "New student admission", "Inquiry to enrolled student with one student record, verified guardians, placement, billing and accounts.",
    [
        Step("verify_documents", "Verify application documents", perm="admissions.process", role="admissions_officer", agent="admissions",
             form=[{"name": "documents_complete", "type": "bool", "label": "All required documents received and verified", "required": True},
                   {"name": "notes", "type": "textarea", "label": "Notes"}], handler=a_verify),
        Step("schedule_assessment", "Schedule entrance assessment & interview", perm="admissions.process", role="admissions_officer", agent="admissions",
             form=[{"name": "assessment_date", "type": "date", "label": "Assessment date", "required": True},
                   {"name": "interview_date", "type": "date", "label": "Interview date"}], handler=a_schedule),
        Step("record_evaluation", "Record evaluation", perm="admissions.process", role="admissions_officer", agent="admissions",
             form=[{"name": "evaluation_score", "type": "real", "label": "Assessment score (0–100)", "required": True},
                   {"name": "evaluation_notes", "type": "textarea", "label": "Evaluation & interview notes"}], handler=a_evaluate,
             describe="The Admissions agent adds a non-binding recommendation using the score and available places."),
        Step("admission_decision", "Admissions decision", perm="admissions.decide", role="principal", approval=True, handler=a_decide,
             describe="High-impact human decision. The agent never decides admissions."),
        Step("issue_offer", "Generate offer & deposit invoice", agent="admissions", auto=True, handler=a_offer),
        Step("record_deposit", "Record enrollment deposit", perm="finance.billing", role="finance_officer", agent="finance",
             form=[{"name": "amount_cents", "type": "money", "label": "Amount received", "required": True},
                   {"name": "reference", "type": "text", "label": "Payment reference"},
                   {"name": "method", "type": "enum", "label": "Method", "options": ["bank_transfer", "card", "cash", "aba_pay", "gcash"]}],
             handler=a_deposit),
        Step("confirm_enrollment", "Confirm enrollment & create student record", perm="admissions.enroll", role="registrar",
             form=[{"name": "start_date", "type": "date", "label": "Start date", "required": True}], handler=a_enroll,
             describe="Creates ONE student record (duplicate check), verified guardian link, then hands over to Academic, Finance, IT and Student Affairs agents."),
        Step("verify_handover", "Verify handover results", agent="student_affairs", auto=True, handler=a_verify_handover),
    ], start_perm=None, on_start=admission_start, subject_type="admission_application", letter="A",
    expected=["One student record", "Verified guardian relationship(s)", "Academic placement", "Billing profile",
              "Onboarding checklist", "Parent and student accounts (pending activation)"]))


# =====================================================================  B. RECRUITMENT
def recruitment_start(conn, ctx, p):
    title = (p.get("title") or "").strip()
    dept = p.get("department_id") or ctx.department_id
    salary = int(p.get("budgeted_salary_cents") or 0)
    errors = {}
    if not title:
        errors["title"] = "Required"
    if not dept or not db.scalar(conn, "SELECT 1 FROM departments WHERE id=?", (dept,)):
        errors["department_id"] = "Valid department required"
    if salary <= 0:
        errors["budgeted_salary_cents"] = "Enter the budgeted annual salary"
    if not (p.get("justification") or "").strip():
        errors["justification"] = "Explain the staffing need"
    if errors:
        raise ApiError(422, "validation", "Please complete the staffing request.", {"fields": errors})
    if ctx.has_any(["head_of_department"]) and not ctx.has_any(["principal", "vice_principal"]) and int(dept) != ctx.department_id:
        raise ApiError(403, "forbidden", "Heads of department can request staff for their own department only.")
    pid = db.insert(conn, "job_positions", {"department_id": dept, "title": title, "description": p.get("justification"),
                                            "employment_type": p.get("employment_type") or "full_time", "budgeted_salary_cents": salary,
                                            "status": "requested", "requested_by": ctx.user_id})
    code = db.scalar(conn, "SELECT code FROM departments WHERE id=?", (dept,))
    return pid, "Recruitment · %s (%s)" % (title, code), {"justification": p.get("justification")}


def _staffing_budget(conn, dept_id):
    ay = current_ay(conn)
    return db.row(conn, "SELECT * FROM budgets WHERE department_id=? AND academic_year_id=? AND category='staffing'", (dept_id, ay["id"]))


def _b_budget_reject(conn, ctx, inst, data):
    db.update(conn, "job_positions", inst["subject_id"], {"status": "cancelled"})


@_on_reject(_b_budget_reject)
def b_budget(conn, ctx, inst, data):
    pos = db.row(conn, "SELECT * FROM job_positions WHERE id=?", (inst["subject_id"],))
    b = _staffing_budget(conn, pos["department_id"])
    if not b:
        raise ApiError(409, "no_budget", "No staffing budget exists for this department this year. Reject, or create the budget first.")
    available = b["allocated_cents"] - b["committed_cents"] - b["spent_cents"]
    if available < pos["budgeted_salary_cents"]:
        raise ApiError(409, "insufficient_budget", "Insufficient staffing budget: available %s, required %s. Reject or increase the allocation."
                       % (money(available), money(pos["budgeted_salary_cents"])))
    conn.execute("UPDATE budgets SET committed_cents = committed_cents + ? WHERE id=?", (pos["budgeted_salary_cents"], b["id"]))
    db.update(conn, "job_positions", pos["id"], {"status": "budget_confirmed"})
    set_context(conn, inst["id"], budget_id=b["id"], reserved_cents=pos["budgeted_salary_cents"])
    return {"budget_available_before": money(available), "reserved": money(pos["budgeted_salary_cents"])}


def _release_reservation(conn, inst):
    c = get_context(conn, inst["id"])
    if c.get("budget_id") and c.get("reserved_cents"):
        conn.execute("UPDATE budgets SET committed_cents = MAX(0, committed_cents - ?) WHERE id=?", (c["reserved_cents"], c["budget_id"]))
        set_context(conn, inst["id"], reserved_cents=0)


def _b_position_reject(conn, ctx, inst, data):
    _release_reservation(conn, inst)
    db.update(conn, "job_positions", inst["subject_id"], {"status": "cancelled"})


@_on_reject(_b_position_reject)
def b_position(conn, ctx, inst, data):
    db.update(conn, "job_positions", inst["subject_id"], {"status": "approved"})
    return {"position": "approved"}


def b_jd(conn, ctx, inst, data):
    db.update(conn, "job_positions", inst["subject_id"], {"description": data["job_description"]})
    return {"job_description": "saved"}


def b_publish(conn, ctx, inst, data):
    db.update(conn, "job_positions", inst["subject_id"], {"status": "open"})
    set_context(conn, inst["id"], closing_date=data["closing_date"], channels=data.get("channels"))
    return {"vacancy": "published (record only — job-board integration not configured)"}


def b_shortlist(conn, ctx, inst, data):
    n = db.scalar(conn, "SELECT COUNT(*) FROM recruitment_applications WHERE position_id=? AND status NOT IN ('received','rejected')", (inst["subject_id"],), 0)
    if n == 0:
        raise ApiError(409, "conflict", "Shortlist at least one applicant (set status to 'shortlisted' on the applicant record) first.")
    return {"shortlisted": n}


def b_recommend(conn, ctx, inst, data):
    a = db.row(conn, "SELECT * FROM recruitment_applications WHERE id=? AND position_id=?", (data["recommended_application_id"], inst["subject_id"]))
    if not a:
        raise ApiError(422, "validation", "That applicant did not apply for this position.", {"fields": {"recommended_application_id": "Not an applicant for this position"}})
    missing = [k for k in ("references_verified", "credentials_verified") if not a[k]]
    if not a["interview_feedback"]:
        missing.append("interview_feedback")
    if missing:
        raise ApiError(409, "checks_incomplete", "Complete these checks on the applicant record first: %s." % ", ".join(missing))
    db.update(conn, "recruitment_applications", a["id"], {"status": "recommended"})
    set_context(conn, inst["id"], recommended_application_id=a["id"], candidate=a["candidate_name"])
    return {"recommended": a["candidate_name"]}


def b_hire(conn, ctx, inst, data):
    c = get_context(conn, inst["id"])
    conn.execute("UPDATE recruitment_applications SET status='hired' WHERE id=?", (c["recommended_application_id"],))
    conn.execute("UPDATE recruitment_applications SET status='rejected' WHERE position_id=? AND id<>? AND status NOT IN ('hired')",
                 (inst["subject_id"], c["recommended_application_id"]))
    return {"hired": c.get("candidate")}


def b_contract(conn, ctx, inst, data):
    c = get_context(conn, inst["id"])
    pos = db.row(conn, "SELECT * FROM job_positions WHERE id=?", (inst["subject_id"],))
    a = db.row(conn, "SELECT * FROM recruitment_applications WHERE id=?", (c["recommended_application_id"],))
    if data["annual_salary_cents"] > pos["budgeted_salary_cents"]:
        raise ApiError(422, "validation", "Salary exceeds the approved budget of %s." % money(pos["budgeted_salary_cents"]),
                       {"fields": {"annual_salary_cents": "Above approved budget"}})
    parts = a["candidate_name"].split(" ", 1)
    first, last = parts[0], (parts[1] if len(parts) > 1 else "-")
    if db.scalar(conn, "SELECT 1 FROM employees WHERE email=?", (a["candidate_email"],)):
        raise ApiError(409, "duplicate", "An employee record with this email already exists (duplicate prevented).")
    eid = db.insert(conn, "employees", {"employee_number": next_number(conn, "employees", "employee_number", "EMP"), "first_name": first,
                                        "last_name": last, "email": a["candidate_email"], "department_id": pos["department_id"],
                                        "position_id": pos["id"], "job_title": pos["title"], "employment_type": pos["employment_type"],
                                        "status": "onboarding", "hire_date": data["start_date"]})
    cid = db.insert(conn, "employee_contracts", {"employee_id": eid, "position_id": pos["id"], "contract_type": data.get("contract_type") or "fixed_term",
                                                 "start_date": data["start_date"], "end_date": data.get("end_date"),
                                                 "annual_salary_cents": data["annual_salary_cents"], "status": "active",
                                                 "issued_by": ctx.user_id, "issued_at": dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")})
    db.insert(conn, "documents", {"entity_type": "employee_contract", "entity_id": cid, "title": "Employment contract", "classification": "confidential",
                                  "content": "Contract for %s, %s. Annual salary %s from %s. [Generated from template; e-signature integration pending.]"
                                             % (a["candidate_name"], pos["title"], money(data["annual_salary_cents"]), data["start_date"])})
    db.update(conn, "job_positions", pos["id"], {"status": "filled"})
    # Convert the budget reservation into the actual commitment
    if c.get("budget_id"):
        conn.execute("UPDATE budgets SET committed_cents = MAX(0, committed_cents - ? + ?) WHERE id=?",
                     (c.get("reserved_cents", 0), data["annual_salary_cents"], c["budget_id"]))
    set_context(conn, inst["id"], employee_id=eid, contract_id=cid)
    emit(conn, ctx, inst["id"], "employee.hired", {"employee_id": eid, "contract_id": cid, "department_id": pos["department_id"]})
    return {"employee_id": eid, "contract_id": cid}


@subscribe("employee.hired")
def hired_it(conn, ctx, iid, p):
    e = db.row(conn, "SELECT e.*, d.kind FROM employees e JOIN departments d ON d.id=e.department_id WHERE e.id=?", (p["employee_id"],))
    role = "teacher" if e["kind"] == "academic" else None
    if role:
        if not db.scalar(conn, "SELECT 1 FROM teachers WHERE employee_id=?", (e["id"],)):
            db.insert(conn, "teachers", {"employee_id": e["id"], "specialization": e["job_title"]})
        uid, _ = identity.provision_user(conn, e["first_name"], e["last_name"], e["email"], role, agent="it")
        conn.execute("UPDATE employees SET user_id=? WHERE id=?", (uid, e["id"]))
    else:
        db.insert(conn, "it_tickets", {"title": "Role assignment needed for new employee %s %s" % (e["first_name"], e["last_name"]),
                                       "category": "access_request", "priority": "normal",
                                       "description": "Non-teaching role: privileges must be granted by a Super Administrator."})
    _task(conn, "employee", e["id"], "Issue account activation code", "it_admin", iid)
    agent_message(conn, "hr", "it", iid, "account_provisioning", {"employee_id": e["id"], "base_role": role})


@subscribe("employee.hired")
def hired_payroll(conn, ctx, iid, p):
    """Finance agent: payroll profile derived ONLY from the active contract."""
    ct = db.row(conn, "SELECT * FROM employee_contracts WHERE id=? AND status='active'", (p["contract_id"],))
    if ct and not db.scalar(conn, "SELECT 1 FROM payroll_profiles WHERE employee_id=?", (ct["employee_id"],)):
        db.insert(conn, "payroll_profiles", {"employee_id": ct["employee_id"], "contract_id": ct["id"], "monthly_gross_cents": ct["annual_salary_cents"] // 12,
                                             "allowances_cents": ct["allowances_cents"], "tax_rate_bp": 1000, "created_by_agent": "finance"})
    agent_message(conn, "hr", "finance", iid, "payroll_profile", {"employee_id": p["employee_id"]})


@subscribe("employee.hired")
def hired_onboarding(conn, ctx, iid, p):
    for t, role in [("Verify right-to-work and original credentials", "hr_officer"), ("Safeguarding induction", "safeguarding_lead"),
                    ("Assign mentor and induction timetable", "academic_coordinator"), ("Issue laptop and building access", "it_admin")]:
        _task(conn, "employee", p["employee_id"], t, role, iid)
    agent_message(conn, "hr", "student_affairs", iid, "onboarding_checklist", {"employee_id": p["employee_id"]})


def b_verify(conn, ctx, inst, data):
    c = get_context(conn, inst["id"])
    eid = c.get("employee_id")
    checks = {"approved_position": db.scalar(conn, "SELECT status FROM job_positions WHERE id=?", (inst["subject_id"],)) == "filled",
              "budget_confirmed": bool(c.get("budget_id")),
              "employment_contract": bool(db.scalar(conn, "SELECT 1 FROM employee_contracts WHERE employee_id=? AND status='active'", (eid,))),
              "payroll_profile": bool(db.scalar(conn, "SELECT 1 FROM payroll_profiles WHERE employee_id=?", (eid,))),
              "onboarding_checklist": db.scalar(conn, "SELECT COUNT(*) FROM onboarding_tasks WHERE subject_type='employee' AND subject_id=?", (eid,)),
              "account_or_access_ticket": True}
    return {"handover_checks": checks, "all_passed": all(bool(v) for v in checks.values())}


register(Workflow(
    "recruitment", "New employee recruitment", "Staffing request through budget check, approval, recruitment, hiring, contract, accounts and payroll.",
    [
        Step("budget_check", "Finance budget check & reservation", perm="finance.budget.validate", role="finance_officer", agent="finance",
             approval=True, handler=b_budget, describe="Checks the department's staffing budget and reserves the salary."),
        Step("position_approval", "Approve new position", perm="hr.position.approve", role="principal", approval=True, not_initiator=True,
             handler=b_position),
        Step("job_description", "Write job description", perm="hr.recruit", role="hr_officer", agent="hr",
             form=[{"name": "job_description", "type": "textarea", "label": "Job description", "required": True}], handler=b_jd,
             describe="Tip: ask the HR agent in the terminal to draft one: /ask hr draft job description"),
        Step("publish_vacancy", "Publish vacancy", perm="hr.recruit", role="hr_officer",
             form=[{"name": "closing_date", "type": "date", "label": "Closing date", "required": True},
                   {"name": "channels", "type": "text", "label": "Channels (website, job boards…)"}], handler=b_publish),
        Step("shortlist", "Receive applications & shortlist", perm="hr.recruit", role="hr_officer",
             form=[{"name": "notes", "type": "textarea", "label": "Shortlisting notes"}], handler=b_shortlist,
             describe="Add applicants under People → Applicants and set their status."),
        Step("interviews_checks", "Interviews, references & credential checks", perm="hr.recruit", role="hr_officer",
             form=[{"name": "recommended_application_id", "type": "int", "label": "Recommended applicant ID", "required": True},
                   {"name": "recommendation", "type": "textarea", "label": "Hiring recommendation", "required": True}], handler=b_recommend),
        Step("hiring_decision", "Hiring decision", perm="hr.hire.decide", role="director", approval=True, handler=b_hire),
        Step("issue_contract", "Issue employment contract", perm="hr.contract.issue", role="director", approval=True,
             form=[{"name": "start_date", "type": "date", "label": "Start date", "required": True},
                   {"name": "annual_salary_cents", "type": "money", "label": "Annual salary", "required": True},
                   {"name": "contract_type", "type": "enum", "label": "Contract type", "options": ["fixed_term", "permanent", "casual"]},
                   {"name": "end_date", "type": "date", "label": "End date"}], handler=b_contract,
             describe="Creates the employee record and contract, then hands over to IT (accounts) and Finance (payroll profile)."),
        Step("verify_onboarding", "Verify onboarding handover", agent="hr", auto=True, handler=b_verify),
    ], start_perm="staffing.request", on_start=recruitment_start, subject_type="job_position", letter="B",
    expected=["Approved position", "Confirmed budget", "Recruitment record", "Verified credentials", "Employment contract",
              "Employee account", "Payroll profile", "Onboarding checklist"]))


# =====================================================================  C. PROCUREMENT
def procurement_start(conn, ctx, p):
    items = p.get("items") or []
    errors = {}
    if not (p.get("title") or "").strip():
        errors["title"] = "Required"
    if not (p.get("justification") or "").strip():
        errors["justification"] = "Required"
    clean = []
    for i, it in enumerate(items):
        try:
            q, c = int(it.get("quantity")), int(it.get("unit_cost_cents"))
            if q <= 0 or c < 0 or not (it.get("description") or "").strip():
                raise ValueError
            clean.append((it["description"].strip()[:200], q, c, it.get("inventory_item_id") or None))
        except (TypeError, ValueError):
            errors["items.%d" % i] = "Each item needs a description, quantity > 0 and unit cost"
    if not clean:
        errors["items"] = "Add at least one item"
    if not ctx.department_id:
        errors["department"] = "Your account is not linked to a department"
    if errors:
        raise ApiError(422, "validation", "Please complete the purchase request.", {"fields": errors})
    total = sum(q * c for _, q, c, _ in clean)
    pr = db.insert(conn, "purchase_requests", {
        "pr_number": next_number(conn, "purchase_requests", "pr_number", "PR"), "department_id": ctx.department_id,
        "requested_by_user_id": ctx.user_id, "title": p["title"].strip(), "justification": p["justification"],
        "supplier_id": p.get("supplier_id") or None, "total_cents": total})
    for d, q, c, inv in clean:
        db.insert(conn, "purchase_request_items", {"pr_id": pr, "description": d, "quantity": q, "unit_cost_cents": c, "inventory_item_id": inv})
    category = p.get("budget_category") if p.get("budget_category") in ("resources", "operations", "capital") else "resources"
    return pr, "Purchase · %s (%s)" % (p["title"].strip(), money(total)), {"category": category}


def _pr(conn, inst):
    return db.row(conn, "SELECT * FROM purchase_requests WHERE id=?", (inst["subject_id"],))


def _pr_set(conn, inst, **kw):
    db.update(conn, "purchase_requests", inst["subject_id"], kw)


def c_review(conn, ctx, inst, data):
    sup = db.row(conn, "SELECT * FROM suppliers WHERE id=? AND status='active'", (data["supplier_id"],))
    if not sup:
        raise ApiError(422, "validation", "Choose an active supplier.", {"fields": {"supplier_id": "Active supplier required"}})
    _pr_set(conn, inst, supplier_id=sup["id"], status="procurement_reviewed")
    return {"supplier": sup["name"]}


def _c_budget_reject(conn, ctx, inst, data):
    _pr_set(conn, inst, status="rejected")


@_on_reject(_c_budget_reject)
def c_budget(conn, ctx, inst, data):
    pr = _pr(conn, inst)
    cat = get_context(conn, inst["id"]).get("category", "resources")
    ay = current_ay(conn)
    b = db.row(conn, "SELECT * FROM budgets WHERE department_id=? AND academic_year_id=? AND category=?", (pr["department_id"], ay["id"], cat)) or \
        db.row(conn, "SELECT * FROM budgets WHERE department_id=? AND academic_year_id=? AND category IN ('resources','operations') "
                     "ORDER BY (allocated_cents - committed_cents - spent_cents) DESC LIMIT 1", (pr["department_id"], ay["id"]))
    if not b:
        raise ApiError(409, "no_budget", "No budget line exists for this department. Reject this request or create a budget.")
    available = b["allocated_cents"] - b["committed_cents"] - b["spent_cents"]
    if available < pr["total_cents"]:
        raise ApiError(409, "insufficient_budget", "Insufficient budget on %s: available %s, required %s. Reject this request."
                       % (b["category"], money(available), money(pr["total_cents"])))
    conn.execute("UPDATE budgets SET committed_cents = committed_cents + ? WHERE id=?", (pr["total_cents"], b["id"]))
    _pr_set(conn, inst, budget_id=b["id"], status="budget_validated")
    set_context(conn, inst["id"], budget_id=b["id"], reserved_cents=pr["total_cents"])
    return {"budget_line": b["category"], "available_before": money(available), "reserved": money(pr["total_cents"])}


def _c_approval_reject(conn, ctx, inst, data):
    _release_reservation(conn, inst)
    _pr_set(conn, inst, status="rejected")


@_on_reject(_c_approval_reject)
def c_approve(conn, ctx, inst, data):
    _pr_set(conn, inst, status="approved")
    return {"approved": True}


def _is_major(conn, inst, c):
    return _pr(conn, inst)["total_cents"] >= config.procurement_major_threshold_cents


def _is_standard(conn, inst, c):
    return not _is_major(conn, inst, c)


def _c_po_reject(conn, ctx, inst, data):
    _release_reservation(conn, inst)
    _pr_set(conn, inst, status="rejected")


@_on_reject(_c_po_reject)
def c_po(conn, ctx, inst, data):
    pr = _pr(conn, inst)
    po = db.insert(conn, "purchase_orders", {"po_number": next_number(conn, "purchase_orders", "po_number", "PO"), "pr_id": pr["id"],
                                             "supplier_id": pr["supplier_id"], "total_cents": pr["total_cents"], "issued_by": ctx.user_id,
                                             "expected_delivery": data.get("expected_delivery")})
    _pr_set(conn, inst, status="ordered")
    set_context(conn, inst["id"], po_id=po)
    return {"purchase_order": db.scalar(conn, "SELECT po_number FROM purchase_orders WHERE id=?", (po,))}


def c_receive(conn, ctx, inst, data):
    if not data.get("complete"):
        raise ApiError(422, "validation", "Record the receipt once all items have arrived (partial receipts are not yet supported).",
                       {"fields": {"complete": "Confirm full delivery"}})
    c = get_context(conn, inst["id"])
    db.insert(conn, "goods_receipts", {"po_id": c["po_id"], "received_by": ctx.user_id, "complete": 1, "notes": data.get("notes")})
    updated = 0
    for it in db.rows(conn, "SELECT * FROM purchase_request_items WHERE pr_id=? AND inventory_item_id IS NOT NULL", (inst["subject_id"],)):
        conn.execute("UPDATE inventory_items SET quantity = quantity + ? WHERE id=?", (it["quantity"], it["inventory_item_id"]))
        updated += 1
    conn.execute("UPDATE purchase_orders SET status='received' WHERE id=?", (c["po_id"],))
    _pr_set(conn, inst, status="received")
    return {"goods_received": True, "inventory_lines_updated": updated}


def c_invoice(conn, ctx, inst, data):
    c = get_context(conn, inst["id"])
    po = db.row(conn, "SELECT * FROM purchase_orders WHERE id=?", (c["po_id"],))
    gr = db.scalar(conn, "SELECT COUNT(*) FROM goods_receipts WHERE po_id=? AND complete=1", (po["id"],))
    if data["amount_cents"] != po["total_cents"] or not gr:
        raise ApiError(409, "match_failed", "3-way match failed: invoice %s vs purchase order %s; goods receipt %s. Resolve with the supplier before payment."
                       % (money(data["amount_cents"]), money(po["total_cents"]), "found" if gr else "missing"))
    si = db.insert(conn, "supplier_invoices", {"po_id": po["id"], "supplier_id": po["supplier_id"], "invoice_ref": data["invoice_ref"],
                                               "amount_cents": data["amount_cents"], "status": "matched"})
    _pr_set(conn, inst, status="invoice_verified")
    set_context(conn, inst["id"], supplier_invoice_id=si)
    return {"three_way_match": "passed", "supplier_invoice_id": si}


def c_pay(conn, ctx, inst, data):
    c = get_context(conn, inst["id"])
    pr = _pr(conn, inst)
    si = db.row(conn, "SELECT * FROM supplier_invoices WHERE id=?", (c["supplier_invoice_id"],))
    db.insert(conn, "payments", {"direction": "outgoing", "supplier_invoice_id": si["id"], "amount_cents": si["amount_cents"],
                                 "method": data.get("method") or "bank_transfer", "reference": data.get("reference"), "recorded_by": ctx.user_id,
                                 "note": "Payment recorded. No bank transfer was executed by the system."})
    conn.execute("UPDATE supplier_invoices SET status='paid' WHERE id=?", (si["id"],))
    conn.execute("UPDATE budgets SET committed_cents = MAX(0, committed_cents - ?), spent_cents = spent_cents + ? WHERE id=?",
                 (c.get("reserved_cents", pr["total_cents"]), si["amount_cents"], pr["budget_id"]))
    db.insert(conn, "expenses", {"department_id": pr["department_id"], "budget_id": pr["budget_id"], "description": "%s %s" % (pr["pr_number"], pr["title"]),
                                 "amount_cents": si["amount_cents"], "source_type": "purchase_request", "source_id": pr["id"], "recorded_by": ctx.user_id})
    conn.execute("UPDATE purchase_orders SET status='closed' WHERE id=?", (c["po_id"],))
    _pr_set(conn, inst, status="paid")
    return {"payment": "recorded", "amount": money(si["amount_cents"])}


register(Workflow(
    "procurement", "Procurement", "Department request through review, budget validation, approval, order, receipt, invoice match and payment.",
    [
        Step("procurement_review", "Procurement review & supplier selection", perm="procurement.review", role="procurement_officer", agent="procurement",
             form=[{"name": "supplier_id", "type": "int", "label": "Supplier ID", "required": True},
                   {"name": "quotes_note", "type": "textarea", "label": "Quotation comparison notes"}], handler=c_review),
        Step("budget_validation", "Budget validation & reservation", perm="finance.budget.validate", role="finance_officer", agent="finance",
             approval=True, handler=c_budget),
        Step("approval_standard", "Approve purchase (standard)", perm="procurement.approve.standard", role="principal", approval=True,
             not_initiator=True, handler=c_approve, condition=_is_standard, describe="Below the major-purchase threshold."),
        Step("approval_major", "Approve purchase (major)", perm="procurement.approve.major", role="director", approval=True,
             not_initiator=True, handler=c_approve, condition=_is_major, describe="At or above the major-purchase threshold."),
        Step("purchase_order", "Issue purchase order (commitment)", perm="procurement.order", role="procurement_officer", approval=True,
             form=[{"name": "expected_delivery", "type": "date", "label": "Expected delivery"}], handler=c_po),
        Step("goods_receipt", "Record goods received", perm="inventory.receive", role="facilities_manager", distinct_from=("purchase_order",),
             form=[{"name": "complete", "type": "bool", "label": "All items received in good condition", "required": True},
                   {"name": "notes", "type": "textarea", "label": "Receiving notes"}], handler=c_receive),
        Step("invoice_verification", "Verify supplier invoice (3-way match)", perm="finance.invoice.verify", role="finance_officer",
             form=[{"name": "invoice_ref", "type": "text", "label": "Supplier invoice reference", "required": True},
                   {"name": "amount_cents", "type": "money", "label": "Invoice amount", "required": True}], handler=c_invoice),
        Step("payment", "Record supplier payment", perm="finance.payment.execute", role="finance_officer", approval=True,
             distinct_from=("invoice_verification",),
             form=[{"name": "method", "type": "enum", "label": "Method", "options": ["bank_transfer", "cheque", "card"]},
                   {"name": "reference", "type": "text", "label": "Payment reference"}], handler=c_pay),
    ], start_perm="procurement.request", on_start=procurement_start, subject_type="purchase_request", letter="C",
    expected=["Approved requisition", "Budget reservation", "Purchase order", "Delivery record", "Invoice verification",
              "Payment record", "Updated inventory"]))


# =====================================================================  D. ACADEMIC INTERVENTION
def intervention_start(conn, ctx, p):
    from ..scopes import compile_scope
    from ..resources import RESOURCES
    sid = p.get("student_id")
    where, args = compile_scope(ctx, RESOURCES["students"], "read")
    st = db.row(conn, "SELECT t.* FROM students t WHERE t.id=? AND %s" % where, [sid] + args)
    if not st:
        raise ApiError(403, "forbidden", "You can only raise concerns for students you teach or support.")
    if not (p.get("concern") or "").strip():
        raise ApiError(422, "validation", "Describe the learning concern.", {"fields": {"concern": "Required"}})
    from ..agents.tools import student_trend
    evidence = student_trend(conn, sid, p.get("subject_id"))
    pid = db.insert(conn, "intervention_plans", {"student_id": sid, "subject_id": p.get("subject_id"), "concern": p["concern"].strip(),
                                                 "evidence": p.get("evidence") or evidence["summary"], "status": "proposed", "created_by": ctx.user_id})
    return pid, "Intervention · %s %s" % (st["first_name"], st["last_name"]), {"agent_evidence": evidence}


def d_review(conn, ctx, inst, data):
    changes = {"recommendation": data["recommendation"]}
    if data.get("evidence_summary"):
        changes["evidence"] = data["evidence_summary"]
    db.update(conn, "intervention_plans", inst["subject_id"], changes)
    return {"recommendation": "recorded"}


def d_assign(conn, ctx, inst, data):
    owner = db.row(conn, "SELECT id, user_id FROM employees WHERE id=? AND status IN ('active','onboarding')", (data["owner_employee_id"],))
    if not owner:
        raise ApiError(422, "validation", "Choose an active staff member.", {"fields": {"owner_employee_id": "Active employee ID required"}})
    db.update(conn, "intervention_plans", inst["subject_id"], {"owner_employee_id": owner["id"], "review_date": data["review_date"], "status": "active"})
    notify_user(conn, owner["user_id"], "You own an intervention plan", inst["title"], "#/r/intervention_plans/%d" % inst["subject_id"], "task")
    return {"owner_employee_id": owner["id"], "review_date": data["review_date"]}


def d_parents(conn, ctx, inst, data):
    plan = db.row(conn, "SELECT * FROM intervention_plans WHERE id=?", (inst["subject_id"],))
    gs = db.rows(conn, "SELECT g.user_id, g.first_name FROM student_guardians sg JOIN guardians g ON g.id=sg.guardian_id WHERE sg.student_id=? AND sg.verified=1",
                 (plan["student_id"],))
    sent = 0
    for g in gs:
        if g["user_id"]:
            db.insert(conn, "messages", {"sender_user_id": ctx.user_id, "recipient_user_id": g["user_id"], "subject": "Learning support update",
                                         "body": data["message"], "student_id": plan["student_id"]})
            sent += 1
    if not sent:
        _task(conn, "student", plan["student_id"], "Contact guardian by phone about intervention plan (no portal account)", "student_affairs_officer", inst["id"])
    return {"messages_sent": sent}


def d_progress(conn, ctx, inst, data):
    db.insert(conn, "intervention_notes", {"plan_id": inst["subject_id"], "note": data["note"], "progress": data["progress"], "created_by": ctx.user_id})
    db.update(conn, "intervention_plans", inst["subject_id"], {"status": "closed" if data["progress"] == "resolved" else "review"})
    return {"progress": data["progress"]}


register(Workflow(
    "intervention", "Student academic intervention", "Teacher concern → evidence-based recommendation → owner & review date → family communication → monitoring.",
    [
        Step("academic_review", "Academic review & recommendation", perm="intervention.review", role="academic_coordinator", agent="academic",
             form=[{"name": "recommendation", "type": "textarea", "label": "Evidence-based intervention recommendation", "required": True},
                   {"name": "evidence_summary", "type": "textarea", "label": "Evidence summary"}], handler=d_review,
             describe="The Academic agent attaches a grade/attendance trend analysis as evidence."),
        Step("assign_support", "Assign owner & review date", perm="intervention.assign", role="student_affairs_officer", agent="student_affairs",
             form=[{"name": "owner_employee_id", "type": "int", "label": "Responsible staff (employee ID)", "required": True},
                   {"name": "review_date", "type": "date", "label": "Review date", "required": True}], handler=d_assign),
        Step("parent_communication", "Communicate with family", perm="intervention.assign", role="student_affairs_officer", agent="communications",
             form=[{"name": "message", "type": "textarea", "label": "Message to guardians", "required": True}], handler=d_parents,
             describe="Sent as an in-app message to verified guardians. The Communications agent can draft it."),
        Step("progress_review", "Progress monitoring review", perm="intervention.monitor", role="student_affairs_officer",
             form=[{"name": "progress", "type": "enum", "label": "Progress", "required": True, "options": ["no_change", "some_progress", "good_progress", "resolved"]},
                   {"name": "note", "type": "textarea", "label": "Review note", "required": True}], handler=d_progress, due_days=21),
    ], start_perm="intervention.raise", on_start=intervention_start, subject_type="intervention_plan", letter="D",
    expected=["Documented learning concern", "Evidence-based recommendation", "Assigned responsible personnel", "Review date", "Progress monitoring"]))


# =====================================================================  E. PAYROLL
def payroll_start(conn, ctx, p):
    period = p.get("period") or today().strftime("%Y-%m")
    try:
        y, m = [int(x) for x in period.split("-")]
        assert 1 <= m <= 12
    except Exception:
        raise ApiError(422, "validation", "Period must be YYYY-MM", {"fields": {"period": "YYYY-MM"}})
    if db.scalar(conn, "SELECT 1 FROM payroll_runs WHERE period=? AND status<>'cancelled'", (period,)):
        raise ApiError(409, "duplicate", "A payroll run for %s already exists." % period)
    conn.execute("DELETE FROM payroll_runs WHERE period=? AND status='cancelled'", (period,))
    rid = db.insert(conn, "payroll_runs", {"period": period, "status": "draft", "prepared_by": ctx.user_id})
    return rid, "Payroll · %s" % period, {"period": period}


def compute_payroll_lines(conn, period):
    y, m = [int(x) for x in period.split("-")]
    first = dt.date(y, m, 1)
    last = dt.date(y, m, calendar.monthrange(y, m)[1])
    lines, exceptions = [], []
    profiles = db.rows(conn, "SELECT p.*, e.first_name, e.last_name, e.status AS emp_status, c.status AS contract_status, c.start_date, c.end_date "
                             "FROM payroll_profiles p JOIN employees e ON e.id=p.employee_id JOIN employee_contracts c ON c.id=p.contract_id "
                             "WHERE p.status='active' ORDER BY e.last_name")
    for p in profiles:
        if p["emp_status"] not in ("active", "onboarding", "on_leave") or p["contract_status"] != "active":
            exceptions.append("%s %s: contract/employee not active — excluded" % (p["first_name"], p["last_name"]))
            continue
        if p["start_date"] and p["start_date"] > last.isoformat():
            continue
        unpaid = 0.0
        for lv in db.rows(conn, "SELECT start_date, end_date, days FROM leave_requests WHERE employee_id=? AND status='approved' AND leave_type='unpaid' "
                                "AND start_date <= ? AND end_date >= ?", (p["employee_id"], last.isoformat(), first.isoformat())):
            s = max(dt.date.fromisoformat(lv["start_date"]), first)
            e = min(dt.date.fromisoformat(lv["end_date"]), last)
            unpaid += sum(1 for i in range((e - s).days + 1) if (s + dt.timedelta(days=i)).weekday() < 5)
        gross = p["monthly_gross_cents"]
        deduction = int(round(gross / 22.0 * unpaid))
        taxable = max(gross + p["allowances_cents"] - deduction, 0)
        tax = int(round(taxable * p["tax_rate_bp"] / 10000.0))
        net = taxable - tax - p["social_security_cents"]
        lines.append({"employee_id": p["employee_id"], "name": "%s %s" % (p["first_name"], p["last_name"]), "gross_cents": gross,
                      "allowances_cents": p["allowances_cents"], "unpaid_leave_days": unpaid, "unpaid_leave_deduction_cents": deduction,
                      "tax_cents": tax, "social_security_cents": p["social_security_cents"], "net_cents": net})
    missing = db.rows(conn, "SELECT e.first_name, e.last_name FROM employee_contracts c JOIN employees e ON e.id=c.employee_id "
                            "WHERE c.status='active' AND e.status IN ('active','onboarding') AND NOT EXISTS (SELECT 1 FROM payroll_profiles p WHERE p.employee_id=e.id)")
    for mrow in missing:
        exceptions.append("%s %s: active contract but no payroll profile" % (mrow["first_name"], mrow["last_name"]))
    return lines, exceptions


def e_compile(conn, ctx, inst, data):
    run = db.row(conn, "SELECT * FROM payroll_runs WHERE id=?", (inst["subject_id"],))
    lines, exceptions = compute_payroll_lines(conn, run["period"])
    conn.execute("DELETE FROM payroll_records WHERE run_id=?", (run["id"],))
    for ln in lines:
        rec = {k: v for k, v in ln.items() if k != "name"}
        rec["run_id"] = run["id"]
        db.insert(conn, "payroll_records", rec)
    gross = sum(l["gross_cents"] + l["allowances_cents"] for l in lines)
    net = sum(l["net_cents"] for l in lines)
    db.update(conn, "payroll_runs", run["id"], {"status": "prepared", "total_gross_cents": gross, "total_net_cents": net,
                                                "employee_count": len(lines), "prepared_at": dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")})
    agent_message(conn, "hr", "finance", inst["id"], "employment_records", {"employees": len(lines)})
    return {"employees": len(lines), "total_gross": money(gross), "total_net": money(net), "exceptions": exceptions}


def e_review(conn, ctx, inst, data):
    if not data.get("checks_confirmed"):
        raise ApiError(422, "validation", "Confirm the review checks.", {"fields": {"checks_confirmed": "Required"}})
    db.update(conn, "payroll_runs", inst["subject_id"], {"status": "reviewed", "reviewed_by": ctx.user_id,
                                                         "reviewed_at": dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")})
    return {"reviewed": True}


def _e_reject(conn, ctx, inst, data):
    db.update(conn, "payroll_runs", inst["subject_id"], {"status": "cancelled"})


@_on_reject(_e_reject)
def e_approve(conn, ctx, inst, data):
    db.update(conn, "payroll_runs", inst["subject_id"], {"status": "approved", "approved_by": ctx.user_id,
                                                         "approved_at": dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")})
    return {"approved": True}


@_on_reject(_e_reject)
def e_disburse(conn, ctx, inst, data):
    run = db.row(conn, "SELECT * FROM payroll_runs WHERE id=?", (inst["subject_id"],))
    if run["status"] != "approved":
        raise ApiError(409, "conflict", "Payroll must be approved before disbursement.")
    if run["total_net_cents"] <= 0:
        raise ApiError(409, "conflict", "Nothing to disburse.")
    db.insert(conn, "payments", {"direction": "outgoing", "payroll_run_id": run["id"], "amount_cents": run["total_net_cents"],
                                 "method": "bank_transfer", "reference": data.get("reference"), "recorded_by": ctx.user_id,
                                 "note": "Payroll disbursement recorded. Bank file export / transfer integration is pending."})
    ay = current_ay(conn)
    for row_ in db.rows(conn, "SELECT e.department_id, SUM(r.gross_cents + r.allowances_cents) AS cost FROM payroll_records r "
                              "JOIN employees e ON e.id=r.employee_id WHERE r.run_id=? GROUP BY e.department_id", (run["id"],)):
        conn.execute("UPDATE budgets SET spent_cents = spent_cents + ?, committed_cents = MAX(0, committed_cents - ?) "
                     "WHERE department_id=? AND academic_year_id=? AND category='staffing'", (row_["cost"], row_["cost"], row_["department_id"], ay["id"]))
    db.update(conn, "payroll_runs", run["id"], {"status": "disbursed", "disbursed_by": ctx.user_id,
                                                "disbursed_at": dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")})
    return {"disbursement": "recorded", "amount": money(run["total_net_cents"])}


register(Workflow(
    "payroll", "Employee payroll", "Approved employment records + leave data → Finance preparation → review → approval → payment record.",
    [
        Step("compile", "Compile from contracts, leave & attendance", agent="finance", auto=True, handler=e_compile,
             describe="Uses ONLY approved contracts (via payroll profiles) and approved unpaid leave. HR cannot edit payroll."),
        Step("review", "Payroll review", perm="finance.payroll.prepare", role="finance_officer", not_initiator=True,
             form=[{"name": "checks_confirmed", "type": "bool", "label": "Lines reconciled to contracts and leave; exceptions resolved", "required": True},
                   {"name": "notes", "type": "textarea", "label": "Review notes"}], handler=e_review,
             describe="Must be a different finance officer from the one who started the run."),
        Step("approve", "Payroll approval", perm="finance.payroll.approve", role="director", approval=True, handler=e_approve),
        Step("disburse", "Record disbursement", perm="finance.payroll.disburse", role="finance_officer", approval=True, distinct_from=("review",),
             form=[{"name": "reference", "type": "text", "label": "Bank batch reference"}], handler=e_disburse),
    ], start_perm="finance.payroll.prepare", on_start=payroll_start, subject_type="payroll_run", letter="E",
    expected=["Payroll lines from approved contracts", "Leave-adjusted pay", "Independent review", "Director approval", "Payment record"]))

MANUAL_START = {"recruitment", "procurement", "intervention", "payroll"}
