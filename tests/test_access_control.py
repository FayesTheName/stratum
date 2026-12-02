"""Role-based + attribute-based access control, field restrictions, privilege safety."""
from server import db
from server.resource_service import create_record, get_record, list_records, update_record
from server.services import identity

from tests.base import StratumTest


class AccessControlTests(StratumTest):
    def test_parent_sees_only_verified_children(self):
        p = self.ctx("parent")
        rows = list_records(self.conn, p, "students", {})["rows"]
        kids = {r["student_id"] for r in db.rows(self.conn, "SELECT student_id FROM student_guardians WHERE guardian_id=? AND verified=1", (p.guardian_id,))}
        self.assertEqual({r["id"] for r in rows}, kids)
        other = db.scalar(self.conn, "SELECT id FROM students WHERE id NOT IN (%s) LIMIT 1" % ",".join(map(str, kids)))
        self.assertApiError(404, get_record, self.conn, p, "students", other)
        # invoices and attendance are also scoped
        for res in ("invoices", "attendance_records", "grades"):
            for r in list_records(self.conn, p, res, {"per_page": 500})["rows"]:
                self.assertIn(r["student_id"], kids, res)

    def test_student_sees_only_own_released_grades(self):
        s = self.ctx("student")
        sid = s.student_id
        db.insert(self.conn, "grades", {"assessment_id": db.scalar(self.conn, "SELECT id FROM assessments WHERE status='planned' LIMIT 1"),
                                        "student_id": sid, "term_id": db.scalar(self.conn, "SELECT id FROM terms LIMIT 1"), "score": 50, "released": 0})
        rows = list_records(self.conn, s, "grades", {"per_page": 500})["rows"]
        self.assertTrue(rows)
        self.assertTrue(all(r["student_id"] == sid and r["released"] for r in rows))

    def test_teacher_scope_limited_to_taught_students(self):
        t = self.ctx("t.diaz")   # arts teacher teaches all classes; use a narrower teacher
        t = self.ctx("t.sun")
        visible = {r["id"] for r in list_records(self.conn, t, "students", {"per_page": 500})["rows"]}
        taught = {r["student_id"] for r in db.rows(self.conn, "SELECT ce.student_id FROM class_enrollments ce JOIN classes c ON c.id=ce.class_id "
                                                               "WHERE c.homeroom_teacher_id=? OR ce.class_id IN (SELECT class_id FROM teaching_assignments WHERE teacher_id=?)",
                                                   (t.teacher_id, t.teacher_id))}
        self.assertEqual(visible, taught)
        outsider = db.scalar(self.conn, "SELECT id FROM students WHERE status='enrolled' AND id NOT IN (%s) LIMIT 1" % ",".join(map(str, taught)))
        cls = db.scalar(self.conn, "SELECT class_id FROM class_enrollments WHERE student_id=?", (outsider,))
        # cannot write attendance for a student outside scope
        self.assertApiError(422, create_record, self.conn, t, "attendance_records", {"date": "2026-11-02", "student_id": outsider, "class_id": cls, "status": "absent"})

    def test_safeguarding_restricted_even_from_super_admin_and_principal(self):
        for u in ("superadmin", "principal", "director", "teacher", "it" + "admin"):
            self.assertApiError(403, list_records, self.conn, self.ctx(u), "safeguarding_cases", {})
        rows = list_records(self.conn, self.ctx("safeguarding"), "safeguarding_cases", {})["rows"]
        self.assertTrue(rows)
        n = db.scalar(self.conn, "SELECT COUNT(*) FROM audit_logs WHERE entity_type='safeguarding_cases' AND outcome='success'")
        self.assertGreaterEqual(n, 1, "safeguarding reads are audited")

    def test_safeguarding_case_closure_needs_confirmation_and_rationale(self):
        dsl = self.ctx("safeguarding")
        cid = db.scalar(self.conn, "SELECT id FROM safeguarding_cases WHERE status<>'closed' LIMIT 1")
        self.assertApiError(428, update_record, self.conn, dsl, "safeguarding_cases", cid, {"status": "closed"})
        self.assertApiError(422, update_record, self.conn, dsl, "safeguarding_cases", cid, {"status": "closed", "_confirm": True})
        r = update_record(self.conn, dsl, "safeguarding_cases", cid, {"status": "closed", "closure_rationale": "Multi-agency review completed; plan in place.", "_confirm": True})
        self.assertEqual(r["status"], "closed")

    def test_field_level_restriction_medical_notes(self):
        sid = db.scalar(self.conn, "SELECT id FROM students WHERE medical_notes IS NOT NULL LIMIT 1")
        self.assertNotIn("medical_notes", get_record(self.conn, self.ctx("registrar"), "students", sid))
        self.assertIn("medical_notes", get_record(self.conn, self.ctx("nurse"), "students", sid))

    def test_hr_cannot_touch_payroll(self):
        hr = self.ctx("hr")
        self.assertFalse(hr.can("finance.payroll.prepare"))
        self.assertApiError(403, list_records, self.conn, hr, "payroll_runs", {})
        pid = db.scalar(self.conn, "SELECT id FROM payroll_profiles LIMIT 1")
        self.assertApiError(403, update_record, self.conn, hr, "payroll_profiles", pid, {"tax_rate_bp": 0})

    def test_disciplinary_decision_requires_leader_and_confirmation(self):
        bid = db.scalar(self.conn, "SELECT id FROM behavior_records LIMIT 1")
        self.assertApiError(422, update_record, self.conn, self.ctx("studentaffairs"), "behavior_records", bid, {"disciplinary_decision": "Suspension"})
        self.assertApiError(428, update_record, self.conn, self.ctx("principal"), "behavior_records", bid, {"disciplinary_decision": "Restorative meeting"})
        r = update_record(self.conn, self.ctx("principal"), "behavior_records", bid, {"disciplinary_decision": "Restorative meeting", "_confirm": True})
        self.assertEqual(r["disciplinary_decision"], "Restorative meeting")

    def test_privilege_changes(self):
        target = db.scalar(self.conn, "SELECT id FROM users WHERE username='librarian'")
        self.assertApiError(403, identity.change_roles, self.conn, self.ctx("itadmin"), target, ["it_admin"], True)
        sa = self.ctx("superadmin")
        self.assertApiError(403, identity.change_roles, self.conn, sa, sa.user_id, ["director"], True)
        self.assertApiError(428, identity.change_roles, self.conn, sa, target, ["librarian", "teacher"], False)
        identity.change_roles(self.conn, sa, target, ["librarian", "teacher"], True)
        self.assertIn("teacher", self.ctx("librarian").roles)
        # agents may never grant privileged roles
        self.assertApiError(403, identity.provision_user, self.conn, "X", "Y", "x@y.invalid", "finance_officer")

    def test_denials_are_audited(self):
        before = db.scalar(self.conn, "SELECT COUNT(*) FROM audit_logs WHERE outcome='denied'")
        try:
            list_records(self.conn, self.ctx("student"), "payroll_records", {})
        except Exception:
            pass
        self.assertGreater(db.scalar(self.conn, "SELECT COUNT(*) FROM audit_logs WHERE outcome='denied'"), before)

    def test_navigation_is_role_specific(self):
        from server.api import build_nav
        labels = lambda u: {i["label"] for g in build_nav(self.ctx(u)) for i in g["items"]}
        self.assertNotIn("Payroll runs", labels("teacher"))
        self.assertNotIn("Safeguarding cases", labels("superadmin"))
        self.assertIn("Safeguarding cases", labels("safeguarding"))
        self.assertIn("My children", labels("parent"))
        self.assertNotIn("Command terminal", labels("parent"))
