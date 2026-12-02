"""Command terminal: parse (structured or natural language) → validate → route to agent/workflow → confirm → execute → log.

Action kinds shown to the user:
  read      – read-only query, executes immediately
  draft     – generates a draft (saved only as a draft, never sent/published)
  workflow  – initiates a workflow → ALWAYS requires confirmation
  approval  – completes a high-impact workflow step → ALWAYS requires confirmation
  completed – result of a confirmed action
"""
import datetime as dt
import json
import re
import shlex

from .. import audit, db
from ..agents import tools as T
from ..agents.registry import AGENT_MAP
from ..ai import provider
from ..errors import ApiError
from ..security import new_token, token_hash
from ..workflows import engine
from ..workflows.definitions import MANUAL_START

# words → (agent, tool) | special handler name
COMMANDS = [
    (("help",), "help", "List commands available to you"),
    (("whoami",), "whoami", "Your identity, roles and permissions"),
    (("tasks",), "tasks", "Your outstanding workflow tasks and approvals"),
    (("agents",), "agents", "List AI agents and their status"),
    (("search",), "search", "Search records you can access: /search <text>"),
    (("ask",), "ask", "Ask an agent: /ask <agent> <question>"),
    (("workflow", "status"), "wf_status", "Workflow status: /workflow status <id>"),
    (("workflow", "explain"), "wf_explain", "Explain a workflow and its dependencies: /workflow explain <admission|recruitment|procurement|intervention|payroll>"),
    (("workflow", "list"), "wf_list", "Active workflows you can see"),
    (("approve",), "approve", "Approve a workflow step: /approve <step_id> [comment=...]"),
    (("reject",), "reject", "Reject a workflow step: /reject <step_id> comment=..."),
    (("school", "dashboard"), ("reporting", "school_dashboard"), "School-wide KPIs"),
    (("admissions", "pending"), ("admissions", "pipeline"), "Pending admissions applications"),
    (("admissions", "places"), ("admissions", "places_available"), "Available places by year"),
    (("students", "attendance", "today"), ("student_affairs", "attendance_today"), "Attendance exceptions today [year=]"),
    (("students", "attendance", "patterns"), ("student_affairs", "attendance_patterns"), "Scan attendance patterns (flags for review)"),
    (("students", "declining"), ("academic", "declining_students"), "Students declining across two reporting periods"),
    (("students", "referrals"), ("student_affairs", "open_referrals"), "Open support referrals"),
    (("students", "trend"), ("academic", "student_trend"), "Student trend: student=<id>"),
    (("hr", "recruitment", "status"), ("hr", "recruitment_status"), "Recruitment pipeline"),
    (("hr", "contracts"), ("hr", "contract_alerts"), "Contract & credential expiries"),
    (("hr", "leave"), ("hr", "leave_summary"), "Leave utilisation"),
    (("hr", "job-description"), ("hr", "draft_job_description"), "Draft a job description title=\"...\""),
    (("hr", "staffing-request"), "staffing_request", "Start recruitment: title=\"...\" dept=<code> [salary=] justification=\"...\""),
    (("finance", "payroll", "summary"), ("finance", "payroll_summary"), "Payroll runs and commitments"),
    (("finance", "payroll", "preview"), ("finance", "payroll_preview"), "Preview payroll (no save) [period=YYYY-MM]"),
    (("finance", "payroll", "prepare"), "payroll_prepare", "Start the payroll workflow [period=YYYY-MM]"),
    (("finance", "budgets"), ("finance", "budget_status"), "Budget utilisation"),
    (("finance", "receivables"), ("finance", "receivables"), "Overdue invoices"),
    (("finance", "summary"), ("finance", "finance_summary"), "Revenue, expenses, cash flow"),
    (("procurement", "pending", "approvals"), ("procurement", "pending_approvals"), "Purchase requests awaiting approval"),
    (("procurement", "awaiting-finance"), ("procurement", "awaiting_finance"), "Requests waiting on Finance"),
    (("procurement", "reorder"), ("procurement", "reorder_alerts"), "Low-stock alerts"),
    (("procurement", "suppliers"), ("procurement", "supplier_performance"), "Supplier performance"),
    (("academics", "curriculum-map"), ("academic", "curriculum_map"), "Curriculum map [year= subject=]"),
    (("academics", "gaps"), ("academic", "gap_analysis"), "Intended vs taught vs assessed [year= subject=]"),
    (("academics", "lesson-plans", "incomplete"), ("academic", "incomplete_lessons"), "Incomplete lesson plans this week"),
    (("teacher", "lesson-plan", "generate"), ("lxd", "generate_lesson_plan"), "Draft a lesson: unit=<id> [save=true]"),
    (("teacher", "rubric"), ("teacher", "rubric_draft"), "Draft a rubric: unit=<id>"),
    (("teacher", "feedback"), ("teacher", "feedback_draft"), "Draft feedback: score= max="),
    (("teacher", "differentiate"), ("teacher", "differentiate"), "Tier a task: task=\"...\""),
    (("teacher", "progress"), ("teacher", "progress_summary"), "Progress summary: student=<id>"),
    (("teacher", "parent-message"), ("teacher", "parent_message_draft"), "Parent message draft: student=<id>"),
    (("lxd", "review"), ("lxd", "review_unit"), "LXD-01 audit: unit=<id> | year= subject="),
    (("lxd", "checklist"), ("lxd", "design_checklist"), "LXD-00 design rules & Core Kernel"),
    (("lxd", "audit"), ("lxd", "review_unit"), "LXD-01 audit (Route A): unit=<id> | year= subject="),
    (("lxd", "release"), ("lxd", "release_status"), "Controlled LXD release status & checksums"),
    (("intervention", "raise"), "intervention_raise", "Raise an academic concern: student=<id> concern=\"...\""),
    (("reports", "academic", "performance"), ("reporting", "academic_performance"), "Academic performance [year=]"),
    (("reports", "attendance"), ("reporting", "attendance_report"), "Attendance report [year=] [days=]"),
    (("reports", "enrollment", "compare"), ("reporting", "enrollment_compare"), "Enrollment this year vs last"),
    (("reports", "finance"), ("reporting", "finance_summary"), "Financial summary"),
    (("reports", "hr"), ("reporting", "hr_summary"), "Workforce summary"),
    (("reports", "procurement"), ("reporting", "procurement_summary"), "Procurement summary"),
    (("reports", "workload"), ("reporting", "workload"), "Teacher workload"),
    (("timetable", "conflicts"), ("timetable", "conflicts"), "Timetable conflicts [draft=true]"),
    (("timetable", "load"), ("timetable", "teacher_load"), "Teacher load"),
    (("timetable", "generate"), ("timetable", "generate_preview"), "Generate a draft timetable"),
    (("comms", "draft"), ("communications", "draft_announcement"), "Draft announcement: topic=\"...\" audience="),
    (("comms", "events"), ("communications", "upcoming_events"), "Upcoming events"),
    (("safeguarding", "due"), ("safeguarding", "overdue_actions"), "Case actions due (DSL only)"),
    (("safeguarding", "overview"), ("safeguarding", "case_overview"), "Caseload (DSL only)"),
    (("it", "health"), ("it", "system_health"), "System health & integrations"),
    (("it", "security"), ("it", "security_review"), "Security review"),
    (("it", "pending-accounts"), ("it", "pending_accounts"), "Accounts pending activation"),
    (("audit", "recent"), "audit_recent", "Recent audit log entries"),
    (("student", "progress"), ("student", "my_progress"), "My progress"),
    (("student", "plan"), ("student", "study_plan"), "My study plan"),
    (("student", "reflect"), ("student", "reflection_prompts"), "Reflection prompts"),
]
SPECIAL_PERMS = {"staffing_request": "staffing.request", "payroll_prepare": "finance.payroll.prepare", "intervention_raise": "intervention.raise",
                 "audit_recent": "it.audit.read"}

# Natural language → structured command. (regex, builder(match, text) -> command string)
NL_RULES = [
    (r"pending (admission|application)s?|admissions? (applications? )?(pending|waiting)", lambda t: "/admissions pending"),
    (r"(available|free) (places|seats)", lambda t: "/admissions places"),
    (r"incomplete lesson plans?|lesson plans? .*incomplete", lambda t: "/academics lesson-plans incomplete"),
    (r"(awaiting|waiting( on| for)?) finance|procurement.*finance approval", lambda t: "/procurement awaiting-finance"),
    (r"(procurement|purchase).*(pending|awaiting) approval|approvals? .*procurement", lambda t: "/procurement pending approvals"),
    (r"payroll preview|preview .*payroll|prepare the payroll preview", lambda t: "/finance payroll preview" + _period(t)),
    (r"(start|run|prepare) (the )?payroll(?! preview)", lambda t: "/finance payroll prepare" + _period(t)),
    (r"payroll summary|payroll commitments?", lambda t: "/finance payroll summary"),
    (r"declin(ed|ing)|(dropp|fall)ing (grades|performance)", lambda t: "/students declining"),
    (r"compare .*enrol+ment|enrol+ment .*(last|previous) year", lambda t: "/reports enrollment compare"),
    (r"attendance report|report of .*attendance|attendance .*report", lambda t: "/reports attendance" + _year(t)),
    (r"attendance (today|for today)|today'?s attendance|who is absent", lambda t: "/students attendance today" + _year(t)),
    (r"attendance pattern", lambda t: "/students attendance patterns"),
    (r"lxd|learning experience|instructional design", lambda t: ("/lxd review" + _year(t) + _subject(t)) if re.search(r"review|align|evaluat|check", t) else "/lxd checklist"),
    (r"(lesson plan|plan a lesson).*(generate|draft|create)|(generate|draft|create).*lesson plan", lambda t: "/teacher lesson-plan generate" + _kv(t, "unit")),
    (r"staffing request|(hire|recruit) (an? )?(additional |new )?.*teacher|request (an? )?(additional |new )?.*(teacher|staff)", lambda t: _staffing(t)),
    (r"recruitment|hiring pipeline|vacanc", lambda t: "/hr recruitment status"),
    (r"(contract|licen[cs]e|credential)s? .*(expir|renew)", lambda t: "/hr contracts"),
    (r"curriculum gap|intended .*taught|alignment gap", lambda t: "/academics gaps" + _year(t) + _subject(t)),
    (r"curriculum map|scope and sequence", lambda t: "/academics curriculum-map" + _year(t) + _subject(t)),
    (r"academic performance|grades by subject|performance report", lambda t: "/reports academic performance" + _year(t)),
    (r"budget", lambda t: "/finance budgets"),
    (r"overdue|receivable|outstanding (fees|balances)", lambda t: "/finance receivables"),
    (r"low stock|reorder|inventory alert", lambda t: "/procurement reorder"),
    (r"timetable conflict|scheduling conflict|double.booked", lambda t: "/timetable conflicts"),
    (r"workload|teaching load", lambda t: "/reports workload"),
    (r"dashboard|how is the school|school overview", lambda t: "/school dashboard"),
    (r"my tasks|outstanding tasks|what do i need to|approvals? (for me|waiting)", lambda t: "/tasks"),
    (r"system health|integration", lambda t: "/it health"),
    (r"security|denied|locked", lambda t: "/it security"),
    (r"upcoming events|calendar", lambda t: "/comms events"),
    (r"(draft|write) (an? )?(announcement|newsletter|notice)", lambda t: '/comms draft topic="%s"' % _after(t, r"(announcement|newsletter|notice)( about| on| for)?")),
    (r"how does .*(admission|recruitment|procurement|intervention|payroll)|explain .*(admission|recruitment|procurement|intervention|payroll)",
     lambda t: "/workflow explain " + re.search(r"(admission|recruitment|procurement|intervention|payroll)", t).group(1)),
]


def _year(t):
    m = re.search(r"(?:year|grade)\s*(\d{1,2})", t)
    return " year=%s" % m.group(1) if m else ""


def _subject(t):
    for s in ("science", "mathematics", "math", "english", "humanities", "arts", "physical education", "pe"):
        if re.search(r"\b%s\b" % s, t):
            return " subject=%s" % ("mathematics" if s == "math" else "physical" if s == "pe" else s.split(" ")[0])
    return ""


def _kv(t, k):
    m = re.search(r"%s\s*(?:#|=|id)?\s*(\d+)" % k, t)
    return " %s=%s" % (k, m.group(1)) if m else ""


def _period(t):
    m = re.search(r"(\d{4}-\d{2})", t)
    if m:
        return " period=%s" % m.group(1)
    if "last month" in t:
        d = dt.date.today().replace(day=1) - dt.timedelta(days=1)
        return " period=%s" % d.strftime("%Y-%m")
    return ""


def _after(t, pat):
    m = re.search(pat + r"\s+(.*)$", t)
    return (m.group(m.lastindex) if m else t).strip(" .?!").replace('"', "'")


def _staffing(t):
    sub = _subject(t).replace(" subject=", "")
    title = ("%s Teacher" % sub.capitalize()) if sub else "Teacher"
    dept = {"science": "SCI", "mathematics": "MATH", "english": "ENG", "humanities": "HUM", "arts": "ART", "physical": "PE"}.get(sub, "")
    return '/hr staffing-request title="%s"%s' % (title, (" dept=" + dept) if dept else "")


# ---------------------------------------------------------------- parsing
def parse(raw):
    raw = (raw or "").strip()
    if not raw:
        raise ApiError(400, "empty", "Type a command or a question. Try /help.")
    if len(raw) > 1000:
        raise ApiError(400, "too_long", "Input is too long.")
    interpreted_from_nl = False
    if not raw.startswith("/"):
        low = raw.lower()
        for pat, builder in NL_RULES:
            if re.search(pat, low):
                raw = builder(low)
                interpreted_from_nl = True
                break
        else:
            return {"command": None, "nl": True, "text": raw}
    try:
        tokens = shlex.split(raw[1:])
    except ValueError:   # e.g. apostrophes in free text passed to /ask
        tokens = raw[1:].replace('"', "").split()
    words, args, pos = [], {}, []
    for tok in tokens:
        if "=" in tok and not tok.startswith("="):
            k, v = tok.split("=", 1)
            args[k.lower()] = v
        else:
            words.append(tok.lower())
    best = None
    for spec in COMMANDS:
        n = len(spec[0])
        if tuple(words[:n]) == spec[0] and (best is None or n > len(best[0])):
            best = spec
    if not best:
        return {"command": None, "nl": interpreted_from_nl, "text": raw, "unknown": " ".join(words)}
    pos = words[len(best[0]):]
    original_pos = [t for t in tokens if "=" not in t][len(best[0]):]
    args["_pos"] = original_pos
    args["_text"] = " ".join(original_pos)
    return {"command": best, "nl": interpreted_from_nl, "text": raw, "args": args}


def command_allowed(ctx, target):
    if isinstance(target, tuple):
        return ctx.can("agent." + target[0])
    p = SPECIAL_PERMS.get(target)
    return ctx.can(p) if p else True


def available_commands(ctx):
    return [{"command": "/" + " ".join(c[0]), "description": c[2],
             "agent": c[1][0] if isinstance(c[1], tuple) else None,
             "kind": (T.TOOLS[c[1][0]][c[1][1]].kind if isinstance(c[1], tuple) else
                      ("workflow" if c[1] in ("staffing_request", "payroll_prepare", "intervention_raise") else
                       "approval" if c[1] in ("approve", "reject") else "read"))}
            for c in COMMANDS if command_allowed(ctx, c[1])]


# ---------------------------------------------------------------- execution
def run(conn, ctx, raw, agent_hint=None):
    if not ctx.can("terminal.use"):
        raise ApiError(403, "forbidden", "The command terminal is not available for your role.")
    parsed = parse(raw if raw.strip().startswith("/") or not agent_hint else "/ask %s %s" % (agent_hint, raw))
    interpreted = None
    try:
        if not parsed.get("command"):
            res = _fallback(conn, ctx, parsed)
        else:
            words, target, _ = parsed["command"]
            interpreted = "/" + " ".join(words) + "".join(" %s=%s" % (k, _q(v)) for k, v in parsed["args"].items() if not k.startswith("_")) + \
                          ((" " + parsed["args"]["_text"]) if parsed["args"].get("_text") else "")
            if not command_allowed(ctx, target):
                audit.log(conn, ctx, "terminal.command", "terminal", None, "denied", {"command": interpreted})
                raise ApiError(403, "forbidden", "Your role is not permitted to run '/%s'." % " ".join(words))
            if isinstance(target, tuple):
                res = T.run_tool(conn, ctx, target[0], target[1], parsed["args"], via="terminal")
            else:
                res = SPECIAL[target](conn, ctx, parsed["args"])
        if parsed.get("nl") and interpreted:
            res["interpreted"] = interpreted
        _history(conn, ctx, raw, interpreted, res.get("kind"), "ok")
        return res
    except ApiError as e:
        _history(conn, ctx, raw, interpreted, "error", e.code)
        raise


def _q(v):
    return '"%s"' % v if " " in str(v) else str(v)


def _history(conn, ctx, raw, interpreted, kind, outcome):
    db.insert(conn, "terminal_history", {"user_id": ctx.user_id, "input": raw[:1000], "interpreted": interpreted, "kind": kind, "outcome": outcome})
    audit.log(conn, ctx, "terminal.command", "terminal", None, "success" if outcome == "ok" else "error",
              {"input": raw[:200], "interpreted": interpreted, "kind": kind})


def _fallback(conn, ctx, parsed):
    if parsed.get("unknown"):
        msg = "Unknown command '/%s'." % parsed["unknown"]
    else:
        msg = "I couldn't map that request to an action I can perform."
    return T.result("Not understood", [T.warn(msg), T.text("Natural-language understanding here is rule-based (no AI model configured). "
                                                           "Try phrases like 'pending admissions', 'Year 8 attendance report', or type /help."),
                                       T.bullet([c["command"] + " — " + c["description"] for c in available_commands(ctx)[:12]], "Some commands you can use")])


# ---------------------------------------------------------------- confirmations
def _pending(conn, ctx, action, summary, details):
    tok = new_token(18)
    db.insert(conn, "pending_confirmations", {"token_hash": token_hash(tok), "user_id": ctx.user_id, "action": action, "summary": summary,
                                              "expires_at": (dt.datetime.utcnow() + dt.timedelta(minutes=5)).strftime("%Y-%m-%d %H:%M:%S")})
    audit.log(conn, ctx, "terminal.confirmation.requested", "terminal", None, "pending", {"action": action.get("type"), "summary": summary})
    return {"title": "Confirmation required", "kind": action["kind"], "summary": summary, "requires_confirmation": True,
            "confirmation_token": tok, "expires_in_seconds": 300,
            "blocks": [T.warn("This is a %s action and will not run until you confirm." % ("high-impact approval" if action["kind"] == "approval" else "workflow-initiating")),
                       T.table(["Field", "Value"], [[k, v] for k, v in details])]}


def confirm(conn, ctx, token, decline=False):
    rec = db.row(conn, "SELECT * FROM pending_confirmations WHERE token_hash=? AND user_id=? AND used_at IS NULL AND expires_at > datetime('now')",
                 (token_hash(token or ""), ctx.user_id))
    if not rec:
        raise ApiError(400, "invalid_confirmation", "This confirmation has expired or was already used.")
    conn.execute("UPDATE pending_confirmations SET used_at=datetime('now') WHERE id=?", (rec["id"],))
    action = json.loads(rec["action"])
    if decline:
        audit.log(conn, ctx, "terminal.confirmation.declined", "terminal", None, detail={"summary": rec["summary"]})
        _history(conn, ctx, "[declined] " + rec["summary"], None, "cancelled", "ok")
        return T.result("Cancelled", [T.text("Nothing was changed.")], kind="completed")
    if action["type"] == "workflow_start":
        out = engine.start(conn, ctx, action["key"], action["payload"], via="terminal")
        inst = out["instance"]
        res = T.result("Workflow started · %s" % inst["title"], [T.text("Workflow #%d is now active." % inst["id"]),
                                                                  T.table(["Step", "Status"], [[s["name"], s["status"]] for s in out["steps"]]),
                                                                  T.link("Open workflow #%d" % inst["id"], "#/workflows/%d" % inst["id"])], kind="completed")
    elif action["type"] == "step_complete":
        out = engine.complete_step(conn, ctx, action["step_id"], action["data"], via="terminal")
        inst = out["instance"]
        res = T.result("Step %s · %s" % ("approved" if action["data"].get("decision") == "approve" else "recorded", inst["title"]),
                       [T.text("Workflow status: %s; current step: %s" % (inst["status"], inst["current_step_key"] or "—")),
                        T.link("Open workflow #%d" % inst["id"], "#/workflows/%d" % inst["id"])], kind="completed")
    else:
        raise ApiError(400, "invalid_action", "Unknown action")
    _history(conn, ctx, "[confirmed] " + rec["summary"], None, "completed", "ok")
    return res


# ---------------------------------------------------------------- special handlers
def h_help(conn, ctx, a):
    cmds = available_commands(ctx)
    return T.result("Commands available to you (%d)" % len(cmds), [T.table(["Command", "Kind", "Description"], [[c["command"], c["kind"], c["description"]] for c in cmds]),
                                                                   T.text("You can also type plain English, e.g. 'Show me all pending admissions applications'. "
                                                                          "Workflow-initiating and approval actions always ask for confirmation.")])


def h_whoami(conn, ctx, a):
    return T.result(ctx.display_name, [T.table(["", ""], [["Username", ctx.username], ["Roles", ", ".join(sorted(ctx.roles))],
                                                          ["Privileged", "yes" if ctx.privileged else "no"], ["Permissions", len(ctx.perms)]]),
                                       T.bullet(sorted(ctx.perms), "Permissions")])


def h_tasks(conn, ctx, a):
    tasks = engine.my_tasks(conn, ctx)
    ob = db.rows(conn, "SELECT task, due_date, subject_type, subject_id FROM onboarding_tasks WHERE status='open' AND owner_role IN (%s) ORDER BY due_date LIMIT 20"
                 % ",".join("?" * max(len(ctx.roles), 1)), list(ctx.roles) or [""])
    return T.result("Your outstanding tasks", [
        T.table(["Step #", "Workflow", "Step", "Approval", "Due", "Note"],
                [[t["id"], t["title"], t["name"], "yes" if t["is_approval"] else "", t["due_at"] or "", t["blocked_reason"] or "ready"] for t in tasks]),
        T.table(["Onboarding task", "Due", "For"], [[o["task"], o["due_date"], "%s #%s" % (o["subject_type"], o["subject_id"])] for o in ob]),
        T.text("Approve with /approve <step#>; open #/tasks for forms.")], "%d workflow tasks" % len(tasks))


def h_agents(conn, ctx, a):
    rows = [[x["code"], x["name"], x["implementation"].replace("_", " "), "yes" if ctx.can("agent." + x["key"]) else "no"] for x in AGENT_MAP.values()]
    return T.result("AI agents", [T.table(["Code", "Agent", "Implementation", "You can use"], rows), T.text(provider.provider_status()["detail"])])


def h_search(conn, ctx, a):
    from ..resource_service import global_search
    q = a.get("_text") or a.get("q") or ""
    groups = global_search(conn, ctx, q)
    rows = [[g["label"], i["label"], "#/r/%s/%s" % (g["resource"], i["id"])] for g in groups for i in g["items"]]
    return T.result("Search: %s" % q, [T.table(["Type", "Record", "Link"], rows)], "%d groups" % len(groups))


def h_ask(conn, ctx, a):
    pos = a.get("_pos") or []
    if not pos:
        raise ApiError(422, "validation", "Usage: /ask <agent> <question>")
    key = pos[0].lower().replace("-", "_")
    key = {"sa": "student_affairs", "comms": "communications", "ops": "timetable", "reports": "reporting"}.get(key, key)
    if key not in AGENT_MAP:
        raise ApiError(404, "not_found", "Unknown agent '%s'. Try /agents." % pos[0])
    if not ctx.can("agent." + key):
        raise ApiError(403, "forbidden", "Your role cannot use the %s." % AGENT_MAP[key]["name"])
    question = " ".join(pos[1:]) or a.get("q", "")
    return ask(conn, ctx, key, question)


def ask(conn, ctx, key, question):
    q = (question or "").strip()
    if key == "student" and T.INTEGRITY.search(q):
        audit.log(conn, ctx, "agent.integrity_guard", "agent", None, detail={"agent": key}, agent=key)
        return T.result("Let's learn it together", [T.text("I can't complete graded work for you, but I can help you do it yourself: "
                                                           "let's break the task into steps, check the success criteria, and practise with a similar example."),
                                                    T.bullet(["What is the task asking you to show?", "Which success criterion feels hardest?", "What do you already know that could help?"])])
    parsed = parse(q) if q else {"command": None}
    if parsed.get("command") and isinstance(parsed["command"][1], tuple) and parsed["command"][1][0] == key:
        res = T.run_tool(conn, ctx, key, parsed["command"][1][1], parsed["args"], via="agent-ask")
        res["interpreted"] = "/" + " ".join(parsed["command"][0])
        return res
    # Map free text to one of this agent's tools by keyword
    for tool_name, tool in T.TOOLS[key].items():
        if any(w in q.lower() for w in tool_name.split("_") if len(w) > 3):
            args = parse("/x " + " ".join(re.findall(r"\w+=\S+", q)))
            res = T.run_tool(conn, ctx, key, tool_name, dict(parsed.get("args") or {}, **{k: v for k, v in (args.get("args") or {}).items()},
                                                             _text=q, year=_year(q.lower()).replace(" year=", "") or None,
                                                             subject=_subject(q.lower()).replace(" subject=", "") or None,
                                                             unit=_kv(q.lower(), "unit").replace(" unit=", "") or None), via="agent-ask")
            res["interpreted"] = "%s.%s" % (key, tool_name)
            return res
    st = provider.provider_status()
    if st["status"] == "configured":
        agent = AGENT_MAP[key]
        system = ("You are the %s of a school operating system. Purpose: %s Limits: %s. Never invent school data; you have NO database access in this "
                  "mode—give general professional guidance only and tell the user which system command retrieves real data." % (agent["name"], agent["purpose"], "; ".join(agent["limits"])))
        if key == "student":
            system += " The user is a school student: be age-appropriate, encourage thinking, never complete graded work, and advise talking to a trusted adult about any safety concern."
        try:
            answer = provider.complete(system, provider.redact(q))
            db.insert(conn, "ai_tasks", {"agent_key": key, "requested_by_user_id": ctx.user_id, "tool": "ask", "input": {"q": q[:200]},
                                         "output_summary": answer[:200], "status": "completed", "engine": "llm"})
            return T.result("%s" % agent["name"], [T.text(answer), T.text("Generated by an AI model with no access to school records. Verify before acting.")], kind="draft")
        except provider.ProviderError as e:
            return T.result("AI provider error", [T.warn(str(e))])
    tools_list = ["/ask %s %s — %s" % (key, n.replace("_", " "), t.desc) for n, t in T.TOOLS[key].items()]
    return T.result(AGENT_MAP[key]["name"], [T.warn("No AI model is configured, so open-ended questions can't be answered. This agent's rule-based tools:"),
                                             T.bullet(tools_list)])


def h_wf_status(conn, ctx, a):
    pos = a.get("_pos") or []
    if not pos or not pos[0].isdigit():
        raise ApiError(422, "validation", "Usage: /workflow status <id>")
    d = engine.get_instance(conn, ctx, int(pos[0]))
    i = d["instance"]
    return T.result("Workflow #%d · %s" % (i["id"], i["title"]),
                    [T.stats([("Status", i["status"]), ("Current step", i["current_step_key"] or "—"), ("Started by", i["initiated_by_name"] or "system")]),
                     T.table(["#", "Step", "Owner", "Status", "Completed by", "When"],
                             [[s["id"], s["name"], s["agent_key"] and ("agent:" + s["agent_key"]) if s["is_automatic"] else s["owner_role"], s["status"],
                               s["completed_by_name"] or s["completed_by_agent"] or "", (s["completed_at"] or "")[:16]] for s in d["steps"]]),
                     T.link("Open workflow", "#/workflows/%d" % i["id"])])


def h_wf_explain(conn, ctx, a):
    key = (a.get("_pos") or [""])[0]
    wf = engine.WORKFLOWS.get(key)
    if not wf:
        raise ApiError(422, "validation", "Choose one of: %s" % ", ".join(engine.WORKFLOWS))
    rows = []
    for i, s in enumerate(wf.steps):
        who = ("agent:" + s.agent + " (automatic)") if s.auto else (s.role or "") + (" via " + s.agent + " agent" if s.agent else "")
        rows.append([i + 1, s.name, who, s.perm or "—", "yes" if s.approval else "", ", ".join(list(s.distinct_from) + (["≠ initiator"] if s.not_initiator else []))])
    return T.result("Workflow %s · %s" % (wf.letter or "", wf.name), [T.text(wf.description),
                                                                      T.table(["#", "Step", "Performed by", "Permission", "Approval", "Segregation"], rows),
                                                                      T.bullet(list(wf.expected), "Expected results")])


def h_wf_list(conn, ctx, a):
    rows = engine.list_instances(conn, ctx, status="active", limit=30)
    return T.result("Active workflows", [T.table(["#", "Workflow", "Title", "Active step", "Updated"], [[r["id"], r["workflow_key"], r["title"], r["active_step"] or "", r["updated_at"][:16]] for r in rows])])


def _step_action(conn, ctx, a, decision):
    pos = a.get("_pos") or []
    if not pos or not pos[0].isdigit():
        raise ApiError(422, "validation", "Usage: /%s <step_id> [comment=...]" % decision)
    step = db.row(conn, "SELECT s.*, w.title FROM workflow_steps s JOIN workflow_instances w ON w.id=s.instance_id WHERE s.id=?", (int(pos[0]),))
    if not step:
        raise ApiError(404, "not_found", "Step not found")
    reason = engine.check_can_complete(conn, ctx, step)
    if reason:
        raise ApiError(403, "forbidden", reason)
    if not step["is_approval"]:
        raise ApiError(422, "validation", "Step '%s' is not an approval; complete it from the workflow page (it needs a form)." % step["name"])
    if decision == "reject" and not a.get("comment"):
        raise ApiError(422, "validation", "Give a reason: /reject <step_id> comment=\"...\"")
    data = {"decision": decision, "comment": a.get("comment"), "confirm": True}
    for k, v in a.items():
        if not k.startswith("_") and k not in data:
            data[k] = v
    return _pending(conn, ctx, {"type": "step_complete", "kind": "approval", "step_id": step["id"], "data": data},
                    "%s '%s' — %s" % (decision.capitalize(), step["name"], step["title"]),
                    [("Workflow", step["title"]), ("Step", step["name"]), ("Decision", decision), ("Comment", a.get("comment") or "")])


def h_staffing(conn, ctx, a):
    title = a.get("title") or a.get("_text")
    dept_code = (a.get("dept") or "").upper()
    dept = db.row(conn, "SELECT id, code, name FROM departments WHERE code=?", (dept_code,)) if dept_code else \
        db.row(conn, "SELECT id, code, name FROM departments WHERE id=?", (ctx.department_id,))
    if not title or not dept:
        raise ApiError(422, "validation", "Usage: /hr staffing-request title=\"Science Teacher\" dept=SCI [salary=24000] justification=\"...\"")
    if a.get("salary"):
        salary = int(float(a["salary"]) * 100)
        note = "as entered"
    else:
        salary = int(db.scalar(conn, "SELECT AVG(c.annual_salary_cents) FROM employee_contracts c JOIN employees e ON e.id=c.employee_id "
                                     "WHERE c.status='active' AND e.department_id=?", (dept["id"],), 0) or 2400000)
        note = "ESTIMATE from the department's average active salary — pass salary= to override"
    justification = a.get("justification") or "Additional %s capacity requested via terminal by %s." % (title, ctx.display_name)
    payload = {"title": title, "department_id": dept["id"], "budgeted_salary_cents": salary, "justification": justification}
    return _pending(conn, ctx, {"type": "workflow_start", "kind": "workflow", "key": "recruitment", "payload": payload},
                    "Start recruitment: %s (%s)" % (title, dept["code"]),
                    [("Workflow", "B · New employee recruitment"), ("Position", title), ("Department", dept["name"]),
                     ("Budgeted annual salary", "%s (%s)" % (T.m(salary), note)), ("Justification", justification),
                     ("Next", "Finance budget check → Principal/Director approval → HR")])


def h_payroll(conn, ctx, a):
    period = a.get("period") or dt.date.today().strftime("%Y-%m")
    return _pending(conn, ctx, {"type": "workflow_start", "kind": "workflow", "key": "payroll", "payload": {"period": period}},
                    "Start payroll for %s" % period, [("Workflow", "E · Employee payroll"), ("Period", period),
                                                      ("Next", "Finance agent compiles → second finance officer reviews → Director approves → disbursement recorded")])


def h_intervention(conn, ctx, a):
    sid = a.get("student")
    if not sid or not str(sid).isdigit() or not a.get("concern"):
        raise ApiError(422, "validation", "Usage: /intervention raise student=<id> concern=\"...\" [subject=]")
    st = T._student_in_scope(conn, ctx, int(sid))
    sub = T.resolve_subject(conn, a.get("subject"))
    return _pending(conn, ctx, {"type": "workflow_start", "kind": "workflow", "key": "intervention",
                                "payload": {"student_id": st["id"], "concern": a["concern"], "subject_id": sub and sub["id"]}},
                    "Raise intervention for %s %s" % (st["first_name"], st["last_name"]),
                    [("Workflow", "D · Academic intervention"), ("Student", "%s %s" % (st["first_name"], st["last_name"])), ("Concern", a["concern"])])


def h_audit(conn, ctx, a):
    rows = db.rows(conn, "SELECT a.at, u.username, a.actor_agent, a.action, a.entity_type, a.entity_id, a.outcome FROM audit_logs a LEFT JOIN users u ON u.id=a.actor_user_id ORDER BY a.id DESC LIMIT 30")
    return T.result("Recent audit log", [T.table(["At", "User", "Agent", "Action", "Entity", "#", "Outcome"],
                                                 [[r["at"][:19], r["username"] or "", r["actor_agent"] or "", r["action"], r["entity_type"] or "", r["entity_id"] or "", r["outcome"]] for r in rows], link="audit_logs")])


SPECIAL = {"help": h_help, "whoami": h_whoami, "tasks": h_tasks, "agents": h_agents, "search": h_search, "ask": h_ask,
           "wf_status": h_wf_status, "wf_explain": h_wf_explain, "wf_list": h_wf_list,
           "approve": lambda c, x, a: _step_action(c, x, a, "approve"), "reject": lambda c, x, a: _step_action(c, x, a, "reject"),
           "staffing_request": h_staffing, "payroll_prepare": h_payroll, "intervention_raise": h_intervention, "audit_recent": h_audit}
