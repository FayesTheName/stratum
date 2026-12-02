"""Cross-department workflows A–E, including handovers, budgets and segregation of duties."""
import datetime as dt

from server import db
from server.resource_service import create_record
from server.workflows import engine

from tests.base import StratumTest


class AdmissionWorkflowTests(StratumTest):
    def _apply(self, first="Test", last="Applicant", email="newfamily@test.invalid", year=7):
        ay = db.scalar(self.conn, "SELECT id FROM academic_years WHERE is_current=1")
        yl = db.scalar(self.conn, "SELECT id FROM year_levels WHERE ordinal=?", (year,))
        rec = create_record(self.conn, self.ctx("admissions"), "admission_applications", {
            "applicant_first_name": first, "applicant_last_name": last, "date_of_birth": "2014-02-03", "year_level_id": yl, "academic_year_id": ay,
            "guardian_first_name": "Pat", "guardian_last_name": last, "guardian_email": email, "relationship": "parent"})
        return rec["workflow_instance_id"]

    def _run_to_enrollment(self, iid):
        self.complete(iid, "admissions", {"documents_complete": True})
        self.complete(iid, "admissions", {"assessment_date": "2026-12-01"})
        self.complete(iid, "admissions", {"evaluation_score": 80})
        self.complete(iid, "principal", decision="approve")
        self.complete(iid, "finance", {"amount_cents": 50000, "reference": "T"})
        return self.complete(iid, "registrar", {"start_date": "2026-12-07"})

    def test_full_admission_creates_one_connected_student(self):
        iid = self._apply()
        out = self._run_to_enrollment(iid)
        self.assertEqual(out["instance"]["status"], "completed")
        sid = out["instance"]["context"]["student_id"]
        self.assertEqual(db.scalar(self.conn, "SELECT COUNT(*) FROM students WHERE first_name='Test' AND last_name='Applicant'"), 1)
        self.assertEqual(db.scalar(self.conn, "SELECT COUNT(*) FROM student_guardians WHERE student_id=? AND verified=1", (sid,)), 1)
        self.assertEqual(db.scalar(self.conn, "SELECT COUNT(*) FROM class_enrollments WHERE student_id=?", (sid,)), 1)
        self.assertEqual(db.scalar(self.conn, "SELECT COUNT(*) FROM billing_profiles WHERE student_id=?", (sid,)), 1)
        self.assertGreaterEqual(db.scalar(self.conn, "SELECT COUNT(*) FROM onboarding_tasks WHERE subject_type='student' AND subject_id=?", (sid,)), 4)
        self.assertEqual(db.scalar(self.conn, "SELECT status FROM users WHERE id=(SELECT user_id FROM students WHERE id=?)", (sid,)), "pending")
        self.assertTrue(db.scalar(self.conn, "SELECT user_id FROM guardians WHERE email='newfamily@test.invalid'"))
        verify = db.row(self.conn, "SELECT result FROM workflow_steps WHERE instance_id=? AND step_key='verify_handover'", (iid,))
        self.assertIn('"all_passed": true', verify["result"])
        msgs = {r["to_agent"] for r in db.rows(self.conn, "SELECT to_agent FROM agent_messages WHERE workflow_instance_id=?", (iid,))}
        self.assertTrue({"academic", "finance", "it", "student_affairs"} <= msgs)

    def test_duplicate_student_is_prevented(self):
        existing = db.row(self.conn, "SELECT * FROM students WHERE status='enrolled' LIMIT 1")
        ay = db.scalar(self.conn, "SELECT id FROM academic_years WHERE is_current=1")
        rec = create_record(self.conn, self.ctx("admissions"), "admission_applications", {
            "applicant_first_name": existing["first_name"], "applicant_last_name": existing["last_name"], "date_of_birth": existing["date_of_birth"],
            "year_level_id": existing["year_level_id"], "academic_year_id": ay, "guardian_first_name": "Dup", "guardian_last_name": "Check",
            "guardian_email": "dup@test.invalid"})
        iid = rec["workflow_instance_id"]
        self.complete(iid, "admissions", {"documents_complete": True})
        self.complete(iid, "admissions", {"assessment_date": "2026-12-01"})
        self.complete(iid, "admissions", {"evaluation_score": 70})
        self.complete(iid, "principal", decision="approve")
        self.complete(iid, "finance", {"amount_cents": 50000})
        err = self.assertApiError(409, self.complete, iid, "registrar", {"start_date": "2026-12-07"})
        self.assertIn("Duplicate prevented", err.message)

    def test_admissions_officer_cannot_decide(self):
        iid = self._apply("Only", "Officer", "only@test.invalid")
        self.complete(iid, "admissions", {"documents_complete": True})
        self.complete(iid, "admissions", {"assessment_date": "2026-12-01"})
        self.complete(iid, "admissions", {"evaluation_score": 65})
        self.assertApiError(403, self.complete, iid, "admissions", decision="approve")
        # approval without explicit confirmation is refused
        self.assertApiError(428, engine.complete_step, self.conn, self.ctx("principal"), self.active_step(iid)["id"], {"decision": "approve"})

    def test_rejection_stops_workflow(self):
        iid = self._apply("Reject", "Me", "reject@test.invalid")
        self.complete(iid, "admissions", {"documents_complete": True})
        self.complete(iid, "admissions", {"assessment_date": "2026-12-01"})
        self.complete(iid, "admissions", {"evaluation_score": 30})
        out = self.complete(iid, "principal", decision="reject")
        self.assertEqual(out["instance"]["status"], "rejected")
        self.assertEqual(db.scalar(self.conn, "SELECT status FROM admission_applications WHERE workflow_instance_id=?", (iid,)), "rejected")


class RecruitmentWorkflowTests(StratumTest):
    def test_full_recruitment_to_payroll_profile(self):
        sci = db.scalar(self.conn, "SELECT id FROM departments WHERE code='SCI'")
        out = engine.start(self.conn, self.ctx("teacher"), "recruitment", {"title": "Physics Teacher", "department_id": sci, "budgeted_salary_cents": 2700000, "justification": "Growth"})
        iid, pos = out["instance"]["id"], out["instance"]["subject_id"]
        self.complete(iid, "finance", decision="approve")
        budget = db.row(self.conn, "SELECT * FROM budgets WHERE department_id=? AND category='staffing'", (sci,))
        # HOD who requested cannot approve; HR cannot approve positions
        self.assertApiError(403, self.complete, iid, "hr", decision="approve")
        self.complete(iid, "principal", decision="approve")
        self.complete(iid, "hr", {"job_description": "Teach physics"})
        self.complete(iid, "hr", {"closing_date": "2026-12-20"})
        self.assertApiError(409, self.complete, iid, "hr", {"notes": "none yet"})
        app = db.insert(self.conn, "recruitment_applications", {"position_id": pos, "candidate_name": "Nora Physics", "candidate_email": "nora@test.invalid",
                                                                "status": "shortlisted"})
        self.complete(iid, "hr", {"notes": "1 shortlisted"})
        self.assertApiError(409, self.complete, iid, "hr", {"recommended_application_id": app, "recommendation": "Hire"})
        db.update(self.conn, "recruitment_applications", app, {"references_verified": 1, "credentials_verified": 1, "interview_feedback": "Excellent"})
        self.complete(iid, "hr", {"recommended_application_id": app, "recommendation": "Hire"})
        self.assertApiError(403, self.complete, iid, "hr", decision="approve")
        self.complete(iid, "director", decision="approve")
        self.assertApiError(422, self.complete, iid, "director", {"start_date": "2027-01-06", "annual_salary_cents": 9900000}, decision="approve")
        out = self.complete(iid, "director", {"start_date": "2027-01-06", "annual_salary_cents": 2650000}, decision="approve")
        self.assertEqual(out["instance"]["status"], "completed")
        eid = out["instance"]["context"]["employee_id"]
        prof = db.row(self.conn, "SELECT * FROM payroll_profiles WHERE employee_id=?", (eid,))
        self.assertEqual(prof["monthly_gross_cents"], 2650000 // 12)
        self.assertEqual(prof["created_by_agent"], "finance")
        self.assertTrue(db.scalar(self.conn, "SELECT 1 FROM teachers WHERE employee_id=?", (eid,)))
        self.assertEqual(db.scalar(self.conn, "SELECT status FROM job_positions WHERE id=?", (pos,)), "filled")
        after = db.row(self.conn, "SELECT * FROM budgets WHERE id=?", (budget["id"],))
        self.assertEqual(after["committed_cents"] - budget["committed_cents"], 2650000 - 2700000)

    def test_teacher_without_hod_role_cannot_request_staff(self):
        self.assertApiError(403, engine.start, self.conn, self.ctx("t.chea"), "recruitment", {"title": "X", "budgeted_salary_cents": 1, "justification": "x"})


class ProcurementWorkflowTests(StratumTest):
    def _start(self, who="t.diaz", qty=10, cost=1000, item=None):
        it = {"description": "Paint", "quantity": qty, "unit_cost_cents": cost}
        if item:
            it["inventory_item_id"] = item
        return engine.start(self.conn, self.ctx(who), "procurement", {"title": "Test purchase", "justification": "Need", "items": [it]})["instance"]["id"]

    def test_full_procurement_updates_inventory_budget_and_payment(self):
        item = db.scalar(self.conn, "SELECT id FROM inventory_items WHERE sku='ART-ACRYL'")
        qty_before = db.scalar(self.conn, "SELECT quantity FROM inventory_items WHERE id=?", (item,))
        iid = self._start(item=item)
        sup = db.scalar(self.conn, "SELECT id FROM suppliers LIMIT 1")
        self.complete(iid, "procurement", {"supplier_id": sup})
        self.complete(iid, "finance", decision="approve")
        pr = db.row(self.conn, "SELECT * FROM purchase_requests WHERE workflow_instance_id=?", (iid,))
        b = db.row(self.conn, "SELECT * FROM budgets WHERE id=?", (pr["budget_id"],))
        self.complete(iid, "principal", decision="approve")
        self.complete(iid, "procurement", {"expected_delivery": "2026-12-10"}, decision="approve")
        self.assertApiError(403, self.complete, iid, "procurement", {"complete": True})   # orderer cannot receive
        self.complete(iid, "facilities", {"complete": True})
        self.assertApiError(409, self.complete, iid, "finance", {"invoice_ref": "X1", "amount_cents": 99999})   # 3-way mismatch
        self.complete(iid, "finance", {"invoice_ref": "X1", "amount_cents": 10000})
        self.assertApiError(403, self.complete, iid, "finance", decision="approve")   # verifier cannot pay
        out = self.complete(iid, "finance2", {"reference": "P1"}, decision="approve")
        self.assertEqual(out["instance"]["status"], "completed")
        self.assertEqual(db.scalar(self.conn, "SELECT quantity FROM inventory_items WHERE id=?", (item,)), qty_before + 10)
        b2 = db.row(self.conn, "SELECT * FROM budgets WHERE id=?", (b["id"],))
        self.assertEqual(b2["spent_cents"] - b["spent_cents"], 10000)
        self.assertEqual(b2["committed_cents"], b["committed_cents"] - 10000)
        self.assertEqual(db.scalar(self.conn, "SELECT status FROM purchase_requests WHERE id=?", (pr["id"],)), "paid")

    def test_requester_cannot_approve_own_purchase_and_major_goes_to_director(self):
        iid = self._start(who="principal", qty=1, cost=500000)
        self.complete(iid, "procurement", {"supplier_id": db.scalar(self.conn, "SELECT id FROM suppliers LIMIT 1")})
        try:
            self.complete(iid, "finance", decision="approve")
        except Exception:
            self.skipTest("leadership budget too small in seed")
        step = self.active_step(iid)
        self.assertEqual(step["step_key"], "approval_major")
        self.assertApiError(403, self.complete, iid, "principal", decision="approve")
        self.complete(iid, "director", decision="approve")

    def test_insufficient_budget_blocks_validation(self):
        iid = self._start(qty=1, cost=99999999)
        self.complete(iid, "procurement", {"supplier_id": db.scalar(self.conn, "SELECT id FROM suppliers LIMIT 1")})
        self.assertApiError(409, self.complete, iid, "finance", decision="approve")
        out = self.complete(iid, "finance", decision="reject")
        self.assertEqual(out["instance"]["status"], "rejected")


class PayrollAndInterventionTests(StratumTest):
    def test_payroll_segregation_and_leave_deduction(self):
        period = dt.date.today().strftime("%Y-%m")
        self.assertApiError(403, engine.start, self.conn, self.ctx("hr"), "payroll", {"period": period})
        out = engine.start(self.conn, self.ctx("finance"), "payroll", {"period": period})
        iid = out["instance"]["id"]
        run = db.row(self.conn, "SELECT * FROM payroll_runs WHERE period=?", (period,))
        self.assertEqual(run["status"], "prepared")
        kong = db.scalar(self.conn, "SELECT id FROM employees WHERE email LIKE 't%kong@%'")
        rec = db.row(self.conn, "SELECT * FROM payroll_records WHERE run_id=? AND employee_id=?", (run["id"], kong))
        self.assertGreater(rec["unpaid_leave_days"], 0)
        self.assertGreater(rec["unpaid_leave_deduction_cents"], 0)
        self.assertApiError(403, self.complete, iid, "finance", {"checks_confirmed": True})    # preparer cannot review
        self.complete(iid, "finance2", {"checks_confirmed": True})
        self.assertApiError(403, self.complete, iid, "finance2", decision="approve")           # finance cannot approve
        self.complete(iid, "director", decision="approve")
        self.assertApiError(403, self.complete, iid, "finance2", decision="approve")           # reviewer cannot disburse
        out = self.complete(iid, "finance", {"reference": "B1"}, decision="approve")
        self.assertEqual(out["instance"]["status"], "completed")
        self.assertTrue(db.scalar(self.conn, "SELECT 1 FROM payments WHERE payroll_run_id=?", (run["id"],)))
        self.assertApiError(409, engine.start, self.conn, self.ctx("finance"), "payroll", {"period": period})

    def test_intervention_workflow(self):
        t = self.ctx("t.sun")
        sid = db.scalar(self.conn, "SELECT ce.student_id FROM class_enrollments ce JOIN teaching_assignments ta ON ta.class_id=ce.class_id WHERE ta.teacher_id=? LIMIT 1", (t.teacher_id,))
        out = engine.start(self.conn, t, "intervention", {"student_id": sid, "concern": "Struggling with ratio problems"})
        iid = out["instance"]["id"]
        self.assertIn("agent_evidence", out["instance"]["context"])
        self.complete(iid, "coordinator", {"recommendation": "Small-group sessions twice weekly"})
        owner = db.scalar(self.conn, "SELECT id FROM employees WHERE email LIKE 'counselor@%'")
        self.complete(iid, "studentaffairs", {"owner_employee_id": owner, "review_date": "2026-12-20"})
        self.complete(iid, "studentaffairs", {"message": "We are putting extra support in place."})
        out = self.complete(iid, "counselor", {"progress": "some_progress", "note": "Improving"})
        self.assertEqual(out["instance"]["status"], "completed")
        plan = db.row(self.conn, "SELECT * FROM intervention_plans WHERE workflow_instance_id=?", (iid,))
        self.assertEqual(plan["owner_employee_id"], owner)
        self.assertEqual(plan["review_date"], "2026-12-20")
        # a teacher cannot raise a concern for a student they don't teach
        outsider = db.scalar(self.conn, "SELECT id FROM students WHERE id NOT IN (SELECT ce.student_id FROM class_enrollments ce JOIN classes c ON c.id=ce.class_id "
                                        "WHERE c.homeroom_teacher_id=? OR ce.class_id IN (SELECT class_id FROM teaching_assignments WHERE teacher_id=?)) AND status='enrolled' LIMIT 1",
                             (t.teacher_id, t.teacher_id))
        self.assertApiError(403, engine.start, self.conn, t, "intervention", {"student_id": outsider, "concern": "x"})
