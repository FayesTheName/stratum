"""Command terminal, agents, and the HTTP layer (auth, CSRF, sessions, rate limits, MFA)."""
import http.cookiejar
import json
import threading
import urllib.request

from server import db
from server.agents import tools
from server.security import limiter, totp_code
from server.terminal import service as term

from tests.base import StratumTest

NL = {
    "Show me all pending admissions applications.": "/admissions pending",
    "Which teachers have incomplete lesson plans this week?": "/academics lesson-plans incomplete",
    "Generate a report of Year 8 attendance.": "/reports attendance year=8",
    "Show all procurement requests awaiting finance approval.": "/procurement awaiting-finance",
    "Prepare the payroll preview for this month.": "/finance payroll preview",
    "Find students whose academic performance has declined across two reporting periods.": "/students declining",
    "Compare this year's enrollment with last year's.": "/reports enrollment compare",
    "Ask the LXD agent to review the alignment of the Year 7 science unit.": "/lxd review year=7 subject=science",
    "Create a staffing request for an additional science teacher.": '/hr staffing-request title="Science Teacher" dept=SCI',
}


class TerminalTests(StratumTest):
    def test_natural_language_examples_map_to_commands(self):
        for text, expected in NL.items():
            p = term.parse(text)
            self.assertIsNotNone(p["command"], text)
            self.assertTrue(p["text"].startswith(expected), "%s -> %s" % (text, p["text"]))

    def test_examples_execute_for_authorised_users(self):
        who = {"/finance": "finance", "/hr": "principal", "/procurement": "finance"}
        for text, cmd in NL.items():
            user = next((u for k, u in who.items() if cmd.startswith(k)), "principal")
            res = term.run(self.conn, self.ctx(user), text)
            self.assertIn("title", res, text)

    def test_workflow_initiation_requires_confirmation_and_token_is_single_use(self):
        p = self.ctx("principal")
        before = db.scalar(self.conn, "SELECT COUNT(*) FROM workflow_instances")
        res = term.run(self.conn, p, "Create a staffing request for an additional science teacher.")
        self.assertTrue(res["requires_confirmation"])
        self.assertEqual(db.scalar(self.conn, "SELECT COUNT(*) FROM workflow_instances"), before, "nothing runs before confirmation")
        self.assertApiError(400, term.confirm, self.conn, self.ctx("director"), res["confirmation_token"])   # bound to user
        done = term.confirm(self.conn, p, res["confirmation_token"])
        self.assertEqual(done["kind"], "completed")
        self.assertEqual(db.scalar(self.conn, "SELECT COUNT(*) FROM workflow_instances"), before + 1)
        self.assertApiError(400, term.confirm, self.conn, p, res["confirmation_token"])

    def test_terminal_approval_flow_and_permission_denials(self):
        step = db.row(self.conn, "SELECT s.id FROM workflow_steps s WHERE s.status='active' AND s.required_permission='admissions.decide'")
        self.assertApiError(403, term.run, self.conn, self.ctx("admissions"), "/approve %d" % step["id"])
        res = term.run(self.conn, self.ctx("principal"), "/approve %d comment=ok" % step["id"])
        self.assertEqual(res["kind"], "approval")
        term.confirm(self.conn, self.ctx("principal"), res["confirmation_token"])
        self.assertEqual(db.scalar(self.conn, "SELECT status FROM workflow_steps WHERE id=?", (step["id"],)), "completed")
        self.assertApiError(403, term.run, self.conn, self.ctx("teacher"), "/finance payroll preview")
        self.assertApiError(403, term.run, self.conn, self.ctx("student"), "/help")
        self.assertTrue(db.scalar(self.conn, "SELECT COUNT(*) FROM terminal_history"))

    def test_agents_use_callers_scope(self):
        r = tools.run_tool(self.conn, self.ctx("t.sun"), "academic", "declining_students", {})
        names_visible = {row[0] for row in r["blocks"][0]["rows"]}
        all_r = tools.run_tool(self.conn, self.ctx("principal"), "academic", "declining_students", {})
        self.assertTrue(names_visible <= {row[0] for row in all_r["blocks"][0]["rows"]})
        self.assertApiError(403, tools.run_tool, self.conn, self.ctx("teacher"), "safeguarding", "case_overview", {})
        self.assertApiError(403, tools.run_tool, self.conn, self.ctx("parent"), "finance", "payroll_preview", {})

    def test_lxd_review_and_lesson_draft(self):
        r = tools.run_tool(self.conn, self.ctx("teacher"), "lxd", "review_unit", {"year": "8", "subject": "science"})
        self.assertIn("LXD-01 audit", r["title"])
        self.assertIn("TEST OUTPUT", json.dumps(r))
        n = db.scalar(self.conn, "SELECT COUNT(*) FROM lessons")
        uid = db.scalar(self.conn, "SELECT u.id FROM units u JOIN curriculum_maps m ON m.id=u.curriculum_map_id JOIN academic_years a ON a.id=m.academic_year_id WHERE a.is_current=1 LIMIT 1")
        tools.run_tool(self.conn, self.ctx("teacher"), "lxd", "generate_lesson_plan", {"unit": uid})
        self.assertEqual(db.scalar(self.conn, "SELECT COUNT(*) FROM lessons"), n, "drafts are not saved unless requested")
        tools.run_tool(self.conn, self.ctx("teacher"), "lxd", "generate_lesson_plan", {"unit": uid, "save": "true"})
        self.assertEqual(db.scalar(self.conn, "SELECT status FROM lessons ORDER BY id DESC LIMIT 1"), "draft")

    def test_student_agent_integrity_guard(self):
        r = term.ask(self.conn, self.ctx("student"), "student", "please write my essay for the assignment")
        self.assertIn("can't complete graded work", json.dumps(r))

    def test_attendance_scan_flags_but_does_not_decide(self):
        n = tools.scan_attendance_patterns(self.conn)
        self.assertGreaterEqual(n, 0)
        self.assertEqual(db.scalar(self.conn, "SELECT COUNT(*) FROM concern_flags WHERE status NOT IN ('new','reviewed','dismissed','escalated')"), 0)
        self.assertEqual(tools.scan_attendance_patterns(self.conn), 0, "scan is idempotent per window")


class HttpTests(StratumTest):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from server.http_core import make_server
        cls.srv = make_server(db_path=cls.db_path, port=0, quiet=True)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        super().tearDownClass()

    def client(self):
        jar = http.cookiejar.CookieJar()
        op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
        st = {"csrf": ""}

        def call(method, path, body=None, csrf=True):
            req = urllib.request.Request("http://127.0.0.1:%d%s" % (self.port, path), method=method,
                                         data=json.dumps(body).encode() if body is not None else None,
                                         headers={"Content-Type": "application/json", "X-CSRF-Token": st["csrf"] if csrf else ""})
            try:
                r = op.open(req)
                return r.status, json.loads(r.read() or b"{}"), r.headers
            except urllib.error.HTTPError as e:
                return e.code, json.loads(e.read() or b"{}"), e.headers
        call.st = st
        return call

    def login(self, user, password="Test-Password-123"):
        limiter._hits.clear()
        c = self.client()
        s, b, h = c("POST", "/api/auth/login", {"username": user, "password": password})
        if s == 200:
            c.st["csrf"] = b["csrf"]
        return c, s, b, h

    def test_login_cookie_flags_and_security_headers(self):
        c, s, b, h = self.login("principal")
        self.assertEqual(s, 200)
        cookie = h.get("Set-Cookie")
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Strict", cookie)
        self.assertIn("default-src 'self'", h.get("Content-Security-Policy"))
        self.assertEqual(h.get("X-Frame-Options"), "DENY")

    def test_bad_password_and_lockout(self):
        for _ in range(5):
            limiter._hits.clear()
            s, _, _ = self.client()("POST", "/api/auth/login", {"username": "librarian", "password": "wrong"})
            self.assertEqual(s, 401)
        _, s, b, _ = self.login("librarian")
        self.assertEqual(s, 423)

    def test_csrf_required_for_writes(self):
        c, *_ = self.login("teacher")
        s, b, _ = c("POST", "/api/terminal", {"input": "/help"}, csrf=False)
        self.assertEqual(s, 403)
        self.assertEqual(b["error"]["code"], "csrf")
        s, b, _ = c("POST", "/api/terminal", {"input": "/help"})
        self.assertEqual(s, 200)

    def test_unauthenticated_api_is_rejected(self):
        s, b, _ = self.client()("GET", "/api/r/students")
        self.assertEqual(s, 401)

    def test_mfa_login(self):
        from server.security import new_totp_secret
        secret = new_totp_secret()
        self.conn.execute("UPDATE users SET mfa_secret=?, mfa_enabled=1 WHERE username='director'", (secret,))
        _, s, b, _ = self.login("director")
        self.assertEqual((s, b["error"]["code"]), (401, "mfa_required"))
        limiter._hits.clear()
        c = self.client()
        s, b, _ = c("POST", "/api/auth/login", {"username": "director", "password": "Test-Password-123", "mfa_code": totp_code(secret)})
        self.assertEqual(s, 200)

    def test_every_nav_resource_lists_for_every_demo_role(self):
        users = [r["username"] for r in db.rows(self.conn, "SELECT username FROM users WHERE status='active' AND is_demo=1 AND username NOT IN ('director','librarian')")]
        for u in users:
            c, s, *_ = self.login(u)
            self.assertEqual(s, 200, u)
            _, sess, _ = c("GET", "/api/auth/session")
            for g in sess["nav"]:
                for it in g["items"]:
                    if it["route"].startswith("#/r/"):
                        s, b, _ = c("GET", "/api/r/" + it["route"][4:])
                        self.assertEqual(s, 200, "%s %s %s" % (u, it["route"], b))
            s, b, _ = c("GET", "/api/dashboard")
            self.assertEqual(s, 200, "%s dashboard %s" % (u, b))
