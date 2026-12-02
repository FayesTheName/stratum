"""LXD controlled release integration: locked architecture, advisory AUTO, dependencies, separation of planned vs observed, feedback rules."""
import os
import tempfile

from server import db
from server.lxd import engine, release, service

from tests.base import StratumTest


class LxdReleaseTests(StratumTest):
    def unit(self, subject="Science", year=8, seq=1):
        return db.scalar(self.conn, "SELECT u.id FROM units u JOIN curriculum_maps m ON m.id=u.curriculum_map_id JOIN subjects s ON s.id=m.subject_id "
                                    "JOIN academic_years a ON a.id=m.academic_year_id JOIN year_levels y ON y.id=m.year_level_id "
                                    "WHERE a.is_current=1 AND s.name=? AND y.ordinal=? AND u.sequence=?", (subject, year, seq))

    def test_release_registered_and_locked(self):
        r = release.current(self.conn)
        self.assertEqual(r["release_code"], "LXD-IMTR-0.1-LOCKED")
        self.assertEqual(r["status"], "locked")
        self.assertEqual(r["baselines"]["LXD-01"].split(" ")[0], "v1.0")
        self.assertEqual(len(r["files"]), 4)
        # architecture identifiers cannot be changed through Stratum
        self.assertApiError(403, release.configure, self.conn, self.ctx("coordinator"), {"baselines": {"LXD-01": "v2"}})
        self.assertApiError(403, release.configure, self.conn, self.ctx("teacher"), {"feedback_destination": "x"})
        r = release.configure(self.conn, self.ctx("coordinator"), {"feedback_destination": "Stratum LXD queue", "window_start": "2026-12-01", "window_end": "2026-12-31", "claim_ownership": True})
        self.assertTrue(r["distribution_ready"])
        self.assertApiError(422, release.configure, self.conn, self.ctx("coordinator"), {"window_start": "2026-12-31", "window_end": "2026-12-01"})

    def test_checksum_verification(self):
        d = tempfile.mkdtemp()
        with open(os.path.join(d, release.KIT_FILES[3][0]), "w") as f:
            f.write("tampered")
        r = release.verify_files(self.conn, self.ctx("coordinator"), d)
        res = {x["filename"]: x["result"] for x in r["results"]}
        self.assertEqual(res[release.KIT_FILES[3][0]], "mismatch")
        self.assertEqual(res[release.KIT_FILES[0][0]], "missing")
        self.assertFalse(r["all_match"])

    def test_auto_is_advisory_and_overrides_need_reasons(self):
        t = self.ctx("teacher")
        run = service.start_run(self.conn, t, self.unit(), "A")
        r = run["result"]
        self.assertTrue(r["label"].startswith("TEST OUTPUT"))
        self.assertEqual([c for c in r["modules"].values() if c["state"] == "ON"], [], "nothing is activated silently")
        self.assertTrue(r["pending_module_decisions"])
        self.assertApiError(422, service.set_override, self.conn, t, run["id"], "MOD-I", "ON", "")
        run = service.set_override(self.conn, t, run["id"], "MOD-CC", "ON", "Testing the cascade")
        dep = [d for d in run["result"]["dependencies"] if d["module"] == "MOD-CC"][0]
        self.assertEqual(dep["result"], "FAIL", "cross-curricular presence is not integration")
        prop = [a for a in run["result"]["acceptance"] if a["check"] == "Module proportionality"][0]
        self.assertEqual(prop["result"], "PARTIAL", "overdesign test flags a module ON without an AUTO signal")
        run = service.accept_suggestions(self.conn, t, run["id"])
        accepted = [c for c in run["result"]["modules"].values() if c["source"] == "MANUAL" and c["reason"].startswith("Accepted AUTO")]
        self.assertTrue(accepted)
        # others cannot see or configure this run
        self.assertApiError(404, service._run_row, self.conn, self.ctx("t.chea"), run["id"])

    def test_iteration_requires_genuine_second_attempt(self):
        uid = self.unit("Mathematics", 9)
        self.conn.execute("UPDATE units SET feedback_strategy=NULL WHERE id=?", (uid,))
        self.conn.execute("UPDATE lessons SET provide_feedback=NULL WHERE unit_id=?", (uid,))
        r = engine.run_audit(self.conn, uid, "A", {"MOD-I": {"state": "ON", "reason": "test"}})
        dep = [d for d in r["dependencies"] if d["module"] == "MOD-I"][0]
        self.assertEqual(dep["result"], "FAIL")
        self.assertFalse(r["kernel"]["response"])
        self.assertTrue(any(f["location"] == "Unit · Response" and f["priority"] == "MAJOR" for f in r["findings"]))

    def test_original_wording_kept_and_coverage_states(self):
        uid = self.unit()
        r = engine.run_audit(self.conn, uid, "A")
        stored = [o["statement"] for o in db.rows(self.conn, "SELECT statement FROM learning_outcomes WHERE unit_id=? ORDER BY id", (uid,))]
        self.assertEqual([o["original_wording"] for o in r["outcomes"]], stored)
        for c in r["coverage"]:
            self.assertIn(c["learning"], ("COVERED", "PARTIAL", "UNREPRESENTED"))
            self.assertEqual(c["assessment"], "N/A", "assessment coverage only when MOD-A is active")
        self.assertEqual({a["check"] for a in r["acceptance"]}, set(engine.ACCEPTANCE))
        self.assertTrue(all(a["result"] in ("PASS", "PARTIAL", "FAIL", "N/A") for a in r["acceptance"]))

    def test_classroom_followup_pending_without_delivery(self):
        uid = self.unit("English", 7, 2)   # Term 2 draft unit: not delivered
        r = engine.run_audit(self.conn, uid, "B")
        self.assertEqual(r["observed"]["status"], "PENDING")
        self.assertIn("Do not report classroom outcomes", r["observed"]["note"])
        self.assertIn("DESIGN", [s["stage"] for s in r["stages"]])

    def test_route_c_requires_previous_review(self):
        t = self.ctx("teacher")
        uid = self.unit("Science", 9)
        self.assertApiError(409, service.start_run, self.conn, t, uid, "C")
        first = service.start_run(self.conn, t, uid, "A")
        service.complete_run(self.conn, t, first["id"])
        c = service.start_run(self.conn, t, uid, "C")
        self.assertEqual(c["previous_run_id"], first["id"])
        self.assertIn("DIAGNOSE", [s["stage"] for s in c["result"]["stages"]])

    def test_feedback_one_per_run_no_learner_names_and_review_order(self):
        t = self.ctx("teacher")
        run = service.start_run(self.conn, t, self.unit("Science", 8), "A")
        answers = {"q1_problem": "Stage names were unclear", "q2_where": "CONFIGURE", "q3_why": "Slowed the audit", "q4_suggestion": "Add an example", "q5_development": "Guidance on intensity"}
        name = db.scalar(self.conn, "SELECT first_name || ' ' || last_name FROM students LIMIT 1")
        self.assertApiError(422, service.submit_feedback, self.conn, t, run["id"], dict(answers, q1_problem="%s struggled with the task" % name))
        self.assertApiError(422, service.submit_feedback, self.conn, t, run["id"], dict(answers, q3_why=""))
        f = service.submit_feedback(self.conn, t, run["id"], answers)
        self.assertEqual(f["test_id"], run["test_id"])
        self.assertApiError(409, service.submit_feedback, self.conn, t, run["id"], answers)
        self.assertApiError(403, service.review_feedback, self.conn, t, f["id"], "operator_error", "")
        self.assertApiError(422, service.review_feedback, self.conn, self.ctx("coordinator"), f["id"], "repeated_structural_gap", "short")
        r = service.review_feedback(self.conn, self.ctx("coordinator"), f["id"], "mapping_configuration_fix", "Clarify via configuration guidance")
        self.assertEqual(r["status"], "reviewed")
        self.assertEqual([x["id"] for x in service.list_feedback(self.conn, self.ctx("t.chea"))], [], "testers see only their own feedback")

    def test_lesson_draft_time_arithmetic_and_terminal(self):
        from server.agents import tools
        from server.terminal import service as term
        r = tools.run_tool(self.conn, self.ctx("teacher"), "lxd", "generate_lesson_plan", {"unit": self.unit(), "minutes": "47"})
        mins = [row[5] for row in r["blocks"][1]["rows"]]
        self.assertEqual(sum(mins), 47)
        res = term.run(self.conn, self.ctx("teacher"), "/lxd release")
        self.assertIn("LXD-IMTR-0.1-LOCKED", res["title"])
        res = term.run(self.conn, self.ctx("teacher"), "Ask the LXD agent to review the alignment of the Year 7 science unit.")
        self.assertIn("LXD-01 audit", res["title"])
