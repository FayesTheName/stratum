import json, sys, threading, urllib.request, http.cookiejar
sys.path.insert(0, ".")
from server.http_core import make_server
from server.config import config
pw = open("data/DEMO_CREDENTIALS.local.txt").read().split("account: ")[1].split()[0]
srv = make_server(port=0, quiet=True); port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
def client(user):
    cj = http.cookiejar.CookieJar(); op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj)); st = {}
    def call(method, path, body=None):
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path), method=method, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json", "X-CSRF-Token": st.get("csrf", "")})
        try:
            r = op.open(req); return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")
    s, b = call("POST", "/api/auth/login", {"username": user, "password": pw}); st["csrf"] = b.get("csrf"); assert s == 200, (user, b)
    return call
errs = 0
from server.security import limiter
for user in ["principal", "teacher", "student", "parent", "finance", "superadmin", "safeguarding", "itadmin", "hr", "registrar"]:
    limiter._hits.clear()
    c = client(user)
    for path in ["/api/auth/session", "/api/dashboard", "/api/meta/resources", "/api/tasks", "/api/agents", "/api/workflows", "/api/timetable", "/api/search?q=an"]:
        s, b = c("GET", path)
        if s != 200: errs += 1; print(user, path, s, b)
    _, sess = c("GET", "/api/auth/session")
    for g in sess["nav"]:
        for it in g["items"]:
            if it["route"].startswith("#/r/"):
                s, b = c("GET", "/api/r/" + it["route"][4:])
                if s != 200: errs += 1; print(user, it["route"], s, b)
    if user != "student" and user != "parent":
        for cmd in ["/help", "/school dashboard", "/admissions pending", "Show all procurement requests awaiting finance approval.", "Generate a report of Year 8 attendance.",
                    "Find students whose academic performance has declined across two reporting periods.", "Compare this year's enrollment with last year's.",
                    "Ask the LXD agent to review the alignment of the Year 7 science unit.", "Create a staffing request for an additional science teacher.",
                    "Prepare the payroll preview for this month.", "Which teachers have incomplete lesson plans this week?", "Show me all pending admissions applications."]:
            s, b = c("POST", "/api/terminal", {"input": cmd})
            print("%-12s %-3s %-70s -> %s" % (user, s, cmd[:70], (b.get("interpreted") or "") + " | " + (b.get("title") or b.get("error", {}).get("message", ""))[:70]))
    print(user, "nav groups:", [g["group"] for g in sess["nav"]], "roles:", sess["user"]["roles"])
print("ERRORS", errs)
srv.shutdown()
