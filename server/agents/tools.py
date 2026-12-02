"""Agent tools. Each tool runs with the CALLING user's permissions and row scopes (permission-aware retrieval)
and returns a structured result: {title, kind, summary, blocks[]} rendered identically by the terminal and the agent console.

All tools here are deterministic (rule-based). Nothing is presented as model-generated unless an AI provider produced it.
"""
import datetime as dt
import json
import re

from .. import audit, db
from ..errors import ApiError
from ..resource_service import create_record, get_record
from ..resources import RESOURCES
from ..scopes import compile_scope
from ..services import reports, timetable
from ..services.common import current_ay, current_term, money, school_days_back, today, today_s
from ..workflows.definitions import compute_payroll_lines

# ---------------------------------------------------------------- result helpers


def result(title, blocks, summary="", kind="read"):
    return {"title": title, "kind": kind, "summary": summary, "blocks": blocks}


def text(s):
    return {"type": "text", "text": s}


def warn(s):
    return {"type": "warning", "text": s}


def stats(items):
    return {"type": "stats", "items": [{"label": k, "value": v} for k, v in items]}


def table(columns, rows, link=None):
    return {"type": "table", "columns": columns, "rows": rows, "link": link}


def bullet(items, title=None):
    return {"type": "list", "items": items, "title": title}


def draft(title, body):
    return {"type": "draft", "title": title, "body": body}


def chart(title, data, unit=""):
    return {"type": "chart", "title": title, "data": data, "unit": unit}


def link(label, href):
    return {"type": "link", "label": label, "href": href}


def m(c):
    return money(c)


# ---------------------------------------------------------------- argument resolvers
def resolve_year(conn, v):
    if v in (None, ""):
        return None
    s = str(v).lower().replace("year", "").replace("grade", "").strip()
    row = db.row(conn, "SELECT id, name FROM year_levels WHERE CAST(ordinal AS TEXT)=? OR lower(name)=?", (s, str(v).lower()))
    if not row:
        raise ApiError(422, "validation", "Unknown year level '%s'." % v)
    return row


def resolve_subject(conn, v):
    if not v:
        return None
    row = db.row(conn, "SELECT id, name FROM subjects WHERE lower(name) LIKE ? OR lower(code)=? ORDER BY length(name) LIMIT 1",
                 ("%" + str(v).lower() + "%", str(v).lower()))
    if not row:
        raise ApiError(422, "validation", "Unknown subject '%s'." % v)
    return row


def need_any(ctx, perms, what):
    if not any(ctx.can(p) for p in perms):
        raise ApiError(403, "forbidden", "%s requires one of: %s." % (what, ", ".join(perms)))


def _student_in_scope(conn, ctx, sid):
    where, args = compile_scope(ctx, RESOURCES["students"], "read")
    st = db.row(conn, "SELECT t.* FROM students t WHERE t.id=? AND %s" % where, [sid] + args)
    if not st:
        raise ApiError(404, "not_found", "Student not found or not in your scope.")
    return st


# ================================================================ ACADEMIC (AG-01)
def academic_curriculum_map(conn, ctx, a):
    from ..services.academics import curriculum_map
    data = curriculum_map(conn, ctx)
    yl = resolve_year(conn, a.get("year"))
    sub = resolve_subject(conn, a.get("subject"))
    rows = []
    for mp in data["maps"]:
        if yl and mp["year_level"] != yl["name"]:
            continue
        if sub and mp["subject"] != sub["name"]:
            continue
        for u in mp["units"]:
            rows.append([mp["year_level"], mp["subject"], u["term"] or "", u["title"], u["status"], u["outcomes"], u["lessons"], u["assessments"]])
    return result("Curriculum map%s" % (" · " + yl["name"] if yl else ""),
                  [table(["Year", "Subject", "Term", "Unit", "Status", "Outcomes", "Lessons", "Assessments"], rows), link("Open curriculum map", "#/curriculum")],
                  "%d units" % len(rows))


def academic_gap_analysis(conn, ctx, a):
    need_any(ctx, ["academics.plan", "reports.academic"], "Gap analysis")
    ay = current_ay(conn)
    yl = resolve_year(conn, a.get("year"))
    sub = resolve_subject(conn, a.get("subject"))
    sql = ("SELECT u.id, u.title, s.name AS subject, y.name AS year_level, "
           "(SELECT COUNT(*) FROM unit_standards us WHERE us.unit_id=u.id) AS standards, "
           "(SELECT COUNT(*) FROM learning_outcomes o WHERE o.unit_id=u.id) AS outcomes, "
           "(SELECT COUNT(DISTINCT lo.outcome_id) FROM lesson_outcomes lo JOIN lessons l ON l.id=lo.lesson_id WHERE l.unit_id=u.id AND l.status='delivered') AS taught, "
           "(SELECT COUNT(DISTINCT ao.outcome_id) FROM assessment_outcomes ao JOIN assessments x ON x.id=ao.assessment_id WHERE x.unit_id=u.id) AS assessed, "
           "(SELECT COUNT(*) FROM learning_outcomes o WHERE o.unit_id=u.id AND o.standard_id IS NULL) AS unaligned "
           "FROM units u JOIN curriculum_maps m ON m.id=u.curriculum_map_id JOIN subjects s ON s.id=m.subject_id JOIN year_levels y ON y.id=m.year_level_id "
           "WHERE m.academic_year_id=? AND u.status IN ('in_progress','completed','approved')")
    args = [ay["id"]]
    if yl:
        sql += " AND m.year_level_id=?"
        args.append(yl["id"])
    if sub:
        sql += " AND m.subject_id=?"
        args.append(sub["id"])
    rows, gaps = [], 0
    for u in db.rows(conn, sql + " ORDER BY y.ordinal, s.name, u.sequence", args):
        issues = []
        if not u["standards"]:
            issues.append("no standards mapped (intended)")
        if u["unaligned"]:
            issues.append("%d outcome(s) not linked to a standard" % u["unaligned"])
        if u["taught"] < u["outcomes"]:
            issues.append("%d outcome(s) not yet taught" % (u["outcomes"] - u["taught"]))
        if u["assessed"] < u["outcomes"]:
            issues.append("%d outcome(s) never assessed" % (u["outcomes"] - u["assessed"]))
        gaps += 1 if issues else 0
        rows.append([u["year_level"], u["subject"], u["title"], u["outcomes"], u["taught"], u["assessed"], "; ".join(issues) or "aligned ✓"])
    return result("Intended vs taught vs assessed curriculum",
                  [stats([("Units analysed", len(rows)), ("Units with gaps", gaps)]),
                   table(["Year", "Subject", "Unit", "Outcomes (intended)", "Taught", "Assessed", "Gaps"], rows),
                   text("Intended = outcomes & standards in the unit plan; Taught = outcomes linked to delivered lessons; Assessed = outcomes linked to assessments.")],
                  "%d of %d units have alignment gaps" % (gaps, len(rows)))


def academic_incomplete_lessons(conn, ctx, a):
    need_any(ctx, ["academics.plan", "reports.academic"], "Lesson plan review")
    d = reports.incomplete_lesson_plans(conn, ctx)
    return result("Incomplete lesson plans this week (%s)" % d["week"],
                  [table(["Teacher", "Incomplete lessons"], [[t["teacher"], t["incomplete"]] for t in d["teachers"]]),
                   table(["Teacher", "Lesson", "Date", "Status", "Missing Gagné events"],
                         [[l["teacher"], l["title"], l["planned_date"], l["status"], l["missing_events"]] for l in d["lessons"]], link="lessons")],
                  "%d teachers, %d lessons" % (len(d["teachers"]), len(d["lessons"])))


def academic_declining(conn, ctx, a):
    need_any(ctx, ["academics.grade", "reports.academic", "intervention.review"], "Performance decline analysis")
    rows = reports.declining_students(conn, ctx)
    return result("Students declining across two reporting periods",
                  [table(["Student", "Year", "Period 1 %", "Period 2 %", "Period 3 %", "Total drop"],
                         [[r["student"], r["year_level"], r["period_1"], r["period_2"], r["period_3"], r["total_drop"]] for r in rows]),
                   text("Average summative score fell by ≥3 points in each of the last two consecutive reporting periods. "
                        "Consider '/intervention raise' for students who need support. Results include only students you may see.")],
                  "%d student(s)" % len(rows))


def student_trend(conn, student_id, subject_id=None):
    rs = db.rows(conn, "SELECT t.name || ' ' || ay.name AS period, ROUND(AVG(100.0*g.score/a.max_score),1) AS avg FROM grades g "
                       "JOIN assessments a ON a.id=g.assessment_id JOIN terms t ON t.id=g.term_id JOIN academic_years ay ON ay.id=t.academic_year_id "
                       "JOIN units u ON u.id=a.unit_id JOIN curriculum_maps mp ON mp.id=u.curriculum_map_id "
                       "WHERE g.student_id=? AND (? IS NULL OR mp.subject_id=?) GROUP BY t.id ORDER BY t.start_date", (student_id, subject_id, subject_id))
    att = db.row(conn, "SELECT SUM(status IN ('present','late')) p, COUNT(*) n FROM attendance_records WHERE student_id=? AND date >= ?",
                 (student_id, (today() - dt.timedelta(days=30)).isoformat()))
    rate = round(100.0 * (att["p"] or 0) / att["n"], 1) if att["n"] else None
    summary = "Grade trend: %s. Attendance (30 days): %s." % (" → ".join("%s %s%%" % (r["period"], r["avg"]) for r in rs) or "no grades yet",
                                                               "%s%%" % rate if rate is not None else "n/a")
    return {"series": rs, "attendance_rate_30d": rate, "summary": summary}


def academic_student_trend(conn, ctx, a):
    st = _student_in_scope(conn, ctx, int(a.get("student") or a.get("student_id") or 0))
    sub = resolve_subject(conn, a.get("subject"))
    t = student_trend(conn, st["id"], sub and sub["id"])
    return result("Trend · %s %s" % (st["first_name"], st["last_name"]),
                  [chart("Average %", [{"label": r["period"], "value": r["avg"]} for r in t["series"]], "%"), text(t["summary"])], t["summary"])


# ================================================================ LXD (AG-02) — applies LXD-00 v0.1 / LXD-01 v1.0 under LXD-IMTR-0.1-LOCKED
GAGNE = ["gain_attention", "inform_objectives", "recall_prior", "present_content", "guide_learning", "elicit_performance",
         "provide_feedback", "assess_performance", "enhance_transfer"]


def _verb(statement):
    s = re.sub(r"^(students|learners|i)\s+(will|can|should)\s+(be able to\s+)?", "", statement.strip().lower())
    return s.split(" ")[0] if s else ""


def _unit_for(conn, ctx, a):
    if a.get("unit") or a.get("unit_id"):
        return get_record(conn, ctx, "units", int(a.get("unit") or a.get("unit_id")))
    yl, sub = resolve_year(conn, a.get("year")), resolve_subject(conn, a.get("subject"))
    if not (yl and sub):
        raise ApiError(422, "validation", "Specify unit=<id>, or year=<n> and subject=<name>.")
    u = db.row(conn, "SELECT u.id FROM units u JOIN curriculum_maps mp ON mp.id=u.curriculum_map_id JOIN academic_years ay ON ay.id=mp.academic_year_id "
                     "WHERE ay.is_current=1 AND mp.year_level_id=? AND mp.subject_id=? ORDER BY (u.status='in_progress') DESC, u.sequence LIMIT 1", (yl["id"], sub["id"]))
    if not u:
        raise ApiError(404, "not_found", "No current unit for %s %s." % (yl["name"], sub["name"]))
    return get_record(conn, ctx, "units", u["id"])


def audit_blocks(r):
    """Render an LXD-01 audit result as result blocks (shared by the terminal, agent console and unit planner)."""
    cnt = lambda k: sum(1 for x in r["decisions"] if x["decision"] == k)
    acc = {k: sum(1 for x in r["acceptance"] if x["result"] == k) for k in ("PASS", "PARTIAL", "FAIL", "N/A")}
    cap = r["primary_capability"]
    blocks = [warn(r["label"]),
              stats([("Scope", r["scope"]), ("Architecture", r["preview"]["class"]), ("Acceptance", "%d pass · %d partial · %d fail" % (acc["PASS"], acc["PARTIAL"], acc["FAIL"])),
                     ("Decisions", "%d keep · %d refine · %d add · %d verify" % (cnt("KEEP"), cnt("REFINE"), cnt("ADD"), cnt("VERIFY"))),
                     ("Classroom follow-up", r["observed"]["status"])]),
              text("Candidate Primary Capability (designer to confirm): %s + %s + %s" % (cap["action"], cap["quality"], cap["context"]) if cap else "No Primary Capability could be derived — define one (Action + Quality + Context)."),
              table(["Core Kernel", "Present"], [[k.replace("_", " / ").capitalize(), "✓" if v else "✗"] for k, v in r["kernel"].items()]),
              table(["Module", "Effective", "Source", "Reason"], [[c["name"], c["state"] + ("" if c["state"] == "OFF" else " · " + c["intensity"]), c["source"], c["reason"]] for c in r["modules"].values()]),
              table(["Outcome (original wording)", "Learning", "Evidence", "Assessment"], [[c["outcome"], c["learning"], c["evidence"], c["assessment"]] for c in r["coverage"]]),
              table(["Acceptance check", "Result", "Reason"], [[x["check"], x["result"], x["reason"]] for x in r["acceptance"]]),
              table(["Priority", "Location", "Observed", "Type", "Proposed response"], [[f["priority"], f["location"], f["observed"], f["type"], f["proposed_response"]] for f in r["findings"]]),
              text(r["observed"]["note"])]
    return blocks


def lxd_review_unit(conn, ctx, a):
    need_any(ctx, ["academics.plan", "reports.academic"], "LXD audit")
    from ..lxd import engine as lxd_engine
    u = _unit_for(conn, ctx, a)
    r = lxd_engine.run_audit(conn, u["id"], (a.get("route") or "A").upper() if (a.get("route") or "A").upper() in ("A", "B") else "A", accept_auto=True)
    db.insert(conn, "ai_tasks", {"agent_key": "lxd", "requested_by_user_id": ctx.user_id, "tool": "review_unit", "input": {"unit_id": u["id"]},
                                 "output_summary": "%d findings; %s" % (len(r["findings"]), r["preview"]["class"]), "status": "completed", "engine": "rules"})
    blocks = audit_blocks(r)
    blocks.insert(1, warn("Quick preview assumes every AUTO suggestion is accepted. In a controlled test run, AUTO only suggests — the designer switches each module ON or OFF with a reason."))
    if ctx.can("lxd.test"):
        blocks.append(link("Record this as a controlled manual test run (Route A)", "#/lxd?unit=%d" % u["id"]))
    return result("LXD-01 audit · %s" % u["title"], blocks, "%d findings · %s" % (len(r["findings"]), r["preview"]["class"]))


def lxd_generate_lesson_plan(conn, ctx, a):
    """Draft one lesson-scope experience following LXD-00 (experience before explanation; action creates evidence;
    feedback changes the next action) and LXD-01 (each activity: learner action, learning function, evidence, response, time).
    Time arithmetic is validated. Output is a DRAFT for the teacher; it is never saved unless save=true."""
    need_any(ctx, ["academics.plan"], "Lesson drafting")
    u = _unit_for(conn, ctx, a)
    outs = db.rows(conn, "SELECT * FROM learning_outcomes WHERE unit_id=? ORDER BY id", (u["id"],))
    if a.get("outcome"):
        outs = [o for o in outs if str(o["id"]) == str(a["outcome"])] or outs
    focus = outs[:1]
    if not focus:
        raise ApiError(409, "conflict", "The unit has no learning outcomes yet — define the intended capability first (LXD-01 stage 03–04).")
    o = focus[0]
    q = u["inquiry_question"] or u["title"]
    block = int(a.get("minutes") or 50)
    plan = [  # (stage, learner action, learning function, evidence type, response, minutes)
        ("Encounter", "Respond to a provocation linked to '%s' — predict and justify in pairs." % q, "activate / discover", "SAY", "Teacher notes predictions to revisit later.", 6),
        ("Notice", "Compare predictions with a short demonstration or source; name what surprised them.", "distinguish", "SAY / THINK", "Targeted question surfaces the gap the lesson will close.", 6),
        ("Build", "Work through one worked example, then a faded example, toward: %s" % o["statement"], "model / practise", "DO", "Check-in at each step; scaffold available on request.", 12),
        ("Apply", "Attempt a task that requires: %s" % o["statement"], "apply", "DO / MAKE", "Hinge question decides who extends and who gets a scaffold.", 12),
        ("Revise", "Use feedback against the success criteria (%s) to make a second attempt." % (o["success_criteria"] or "co-constructed criteria"), "iterate", "MAKE", "Feedback names what to change in the next attempt.", 8),
        ("Reflect & transfer", "Explain where this capability could be used beyond today's task.", "reflect / transfer", "THINK", "Exit response decides the next lesson's starting point.", 6),
    ]
    total = sum(p[5] for p in plan)
    scale = block / float(total)
    mins = [max(3, int(round(p[5] * scale))) for p in plan]
    mins[-1] += block - sum(mins)                # arithmetic validation: activities must equal the block exactly
    assert sum(mins) == block
    rows = [[p[0], p[1], p[2], p[3], p[4], mins[i]] for i, p in enumerate(plan)]
    body = "\n".join("%s (%d min) — %s [function: %s; evidence: %s; response: %s]" % (r[0], r[5], r[1], r[2], r[3], r[4]) for r in rows)
    body += "\n\nTime check: %s = %d min (allocated block %d min) ✓" % (" + ".join(str(m) for m in mins), sum(mins), block)
    title = a.get("title") or "%s — %s" % (u["title"], o["statement"][:50])
    blocks = [text("DRAFT for teacher review. Structure follows LXD-00 (experience before explanation, action → evidence → feedback → revision → reflection → transfer) "
                   "and LXD-01 (each activity has a learner action, learning function, evidence and response). Subject content is VERIFY — the agent does not judge it."),
              table(["Stage", "Learner action", "Function", "Evidence", "Response", "Min"], rows), draft(title, body)]
    if str(a.get("save", "")).lower() in ("1", "true", "yes"):
        data = {"unit_id": u["id"], "title": title, "status": "draft", "planned_date": a.get("date") or None, "duration_min": block,
                "gain_attention": rows[0][1], "inform_objectives": "Learning intention: %s" % o["statement"], "recall_prior": rows[1][1], "present_content": rows[2][1],
                "guide_learning": rows[2][4], "elicit_performance": rows[3][1], "provide_feedback": rows[4][1] + " " + rows[4][4],
                "assess_performance": rows[3][4], "enhance_transfer": rows[5][1], "reflection": None,
                "differentiation": u["differentiation"] or "Support: worked example & scaffold. Challenge: justify an alternative approach."}
        rec = create_record(conn, ctx, "lessons", data)
        conn.execute("INSERT OR IGNORE INTO lesson_outcomes (lesson_id, outcome_id) VALUES (?,?)", (rec["id"], o["id"]))
        blocks.append(link("Saved as draft lesson #%d — open to edit" % rec["id"], "#/r/lessons/%d" % rec["id"]))
    db.insert(conn, "ai_tasks", {"agent_key": "lxd", "requested_by_user_id": ctx.user_id, "tool": "generate_lesson_plan", "input": {"unit_id": u["id"]},
                                 "output_summary": title, "status": "completed", "engine": "rules"})
    return result("Lesson draft · %s" % u["title"], blocks, "Draft for teacher review", kind="draft")


def lxd_design_checklist(conn, ctx, a):
    return result("LXD-00 design rules & LXD-01 Core Kernel", [
        bullet(["Design for the learner before the resource.", "Start with capability, not activities.", "Require meaningful learner action.",
                "Make important learning visible through evidence.", "Use feedback to change the next action.", "Build in opportunities for revision.",
                "Use reflection to make learning conscious.", "Treat transfer as part of the design, not an assumption.", "Change difficulty through controllable variables.",
                "Differentiate through support, complexity and independence.", "Give every activity a learning function.", "Give every resource a job.",
                "Use technology only when it improves the learning experience.", "Design for realistic environments and constraints.",
                "Design for failure and recovery.", "Protect the learner's meaningful experience when time or resources are reduced."], "LXD-00 design rules"),
        table(["Question", "Core Kernel component"], [["Why?", "Intent"], ["Who?", "Learner"], ["What?", "Capability"], ["Through what?", "Experience"],
                                                       ["Do what?", "Learner Action"], ["Prove how?", "Evidence"], ["Then what?", "Response"], ["Can we?", "Feasibility / Validity / Safety"]]),
        text("Select what is needed. Activate what matters. Keep what is necessary. Produce only what is required. (LXD-01 v1.0, under %s)" % "LXD-IMTR-0.1-LOCKED")])


def lxd_release_status(conn, ctx, a):
    need_any(ctx, ["lxd.test"], "LXD release status")
    from ..lxd import release as rel
    r = rel.current(conn)
    return result("Controlled release · %s" % r["release_code"], [
        warn("LOCKED. Stratum applies this release; it cannot modify LXD-00, LXD-01 or OL-03. Feedback is advisory and does not authorise changes."),
        table(["Baseline", "Version"], [[k, v] for k, v in r["baselines"].items()]),
        stats([("Kit", r["kit_version"]), ("Issued", r["issued_on"]), ("Feedback destination", r["feedback_destination"] or "NOT SET"),
               ("Testing window", "%s → %s" % (r["window_start"] or "?", r["window_end"] or "?"))]),
        table(["File", "SHA-256 (issued)", "Last verification"], [[f["filename"], f["sha256"][:16] + "…", f["last_verified_result"] or "not verified"] for f in r["files"]]),
        link("Open the LXD test release hub", "#/lxd")])


# ================================================================ TEACHER ASSISTANT (AG-03)
LEVELS = ["Beginning", "Developing", "Proficient", "Extending"]


def teacher_rubric_draft(conn, ctx, a):
    need_any(ctx, ["academics.plan"], "Rubric drafting")
    u = _unit_for(conn, ctx, a)
    outs = db.rows(conn, "SELECT * FROM learning_outcomes WHERE unit_id=?", (u["id"],))
    rows = []
    for o in outs:
        st = o["statement"]
        rows.append([st[:70], "With support, begins to %s; key ideas incomplete or inaccurate." % _verb(st),
                     "Partially %s; some accuracy, limited explanation." % (_verb(st) + "s" if _verb(st) else "meets"),
                     "Independently and accurately meets: %s" % st[:60],
                     "Meets the outcome and transfers it to a new context, justifying choices."])
    return result("Rubric draft · %s" % u["title"],
                  [text("Criteria are drafted from the unit's outcomes on a four-level scale. Edit descriptors to match your success criteria."),
                   table(["Criterion"] + LEVELS, rows)], "%d criteria" % len(rows), kind="draft")


def teacher_feedback_draft(conn, ctx, a):
    try:
        score, mx = float(a.get("score")), float(a.get("max") or 100)
    except (TypeError, ValueError):
        raise ApiError(422, "validation", "Provide score=<n> and max=<n>.")
    p = 100 * score / mx
    band = "extending" if p >= 85 else "proficient" if p >= 70 else "developing" if p >= 50 else "beginning"
    strength = a.get("strength") or {"extending": "your reasoning is precise and well justified", "proficient": "you applied the key ideas accurately",
                                     "developing": "you have the core idea in place", "beginning": "you made a start and showed effort"}[band]
    nxt = a.get("next") or {"extending": "try applying this to an unfamiliar problem and evaluate two approaches",
                            "proficient": "strengthen your explanation by linking each step to the success criteria",
                            "developing": "revisit the worked example and complete two practice items with the checklist",
                            "beginning": "let's meet briefly to rebuild the first step together using the scaffold"}[band]
    body = "What went well: %s.\nNext step: %s.\nReflection question: What will you do differently next time, and why?" % (strength, nxt)
    return result("Feedback draft (%s, %.0f%%)" % (band, p), [draft("Feedback", body), text("Edit before releasing. Feedback is most effective when students act on it.")],
                  band, kind="draft")


def teacher_differentiate(conn, ctx, a):
    task = (a.get("task") or a.get("_text") or "").strip()
    if not task:
        raise ApiError(422, "validation", "Provide task=\"...\" to differentiate.")
    return result("Differentiated versions", [table(["Tier", "Task", "Scaffolds / challenge"], [
        ["Support", task, "Chunked steps, worked example, sentence starters, vocabulary bank, partner check-in"],
        ["Core", task, "Success-criteria checklist; choose response mode (written, oral, visual)"],
        ["Extension", task + " — then evaluate an alternative approach and justify which is better", "Transfer to a new context; create a question for peers"],
    ]), text("Tiers share the same learning outcome (equity of goal, variety of path).")], kind="draft")


def teacher_progress_summary(conn, ctx, a):
    st = _student_in_scope(conn, ctx, int(a.get("student") or a.get("student_id") or 0))
    t = student_trend(conn, st["id"])
    recent = db.rows(conn, "SELECT a.title, g.score, a.max_score FROM grades g JOIN assessments a ON a.id=g.assessment_id WHERE g.student_id=? ORDER BY g.graded_at DESC LIMIT 5", (st["id"],))
    body = "%s %s — %s\nRecent: %s" % (st["first_name"], st["last_name"], t["summary"],
                                      "; ".join("%s %.0f/%.0f" % (r["title"], r["score"], r["max_score"]) for r in recent) or "none")
    return result("Progress summary · %s %s" % (st["first_name"], st["last_name"]), [draft("Summary", body)], t["summary"], kind="draft")


def teacher_parent_message_draft(conn, ctx, a):
    st = _student_in_scope(conn, ctx, int(a.get("student") or a.get("student_id") or 0))
    topic = a.get("topic") or "learning progress"
    t = student_trend(conn, st["id"])
    body = ("Dear family of %s,\n\nI'm writing about %s's %s. %s\n\nIn class we will continue to support %s by …\n"
            "At home, you could help by …\n\nI'd welcome a conversation — please book a meeting slot in the parent portal.\n\nKind regards,\n%s") % (
        st["first_name"], st["first_name"], topic, t["summary"], st["first_name"], ctx.display_name)
    return result("Parent message draft", [draft("Message", body), text("Not sent. Review, personalise and send from Messages.")], kind="draft")


# ================================================================ STUDENT (AG-04)
INTEGRITY = re.compile(r"\b(write|do|finish|complete|answer)\b.*\b(my|the)\b.*\b(essay|homework|assignment|test|exam|quiz|task)\b|give me the answers?", re.I)


def student_my_progress(conn, ctx, a):
    if not ctx.student_id:
        raise ApiError(403, "forbidden", "Student account required.")
    from ..services.academics import student_overview
    o = student_overview(conn, ctx, ctx.student_id)
    return result("My progress", [stats([("Attendance", "%s%%" % o["attendance"]["rate"] if o["attendance"]["rate"] is not None else "—"),
                                         ("Upcoming tasks", len(o["upcoming_tasks"]))]),
                                  table(["Subject", "Assessment", "Score", "Feedback"],
                                        [[g["subject"], g["title"], "%g/%g" % (g["score"], g["max_score"]), g["feedback"] or ""] for g in o["recent_feedback"]])])


def student_study_plan(conn, ctx, a):
    if not ctx.student_id:
        raise ApiError(403, "forbidden", "Student account required.")
    from ..services.academics import student_overview
    o = student_overview(conn, ctx, ctx.student_id)
    items = ["%s — %s (due %s): plan 2 short sessions; check the success criteria first." % (t["subject"], t["title"], t["due_date"]) for t in o["upcoming_tasks"]]
    return result("My study plan", [bullet(items or ["No upcoming tasks — review your feedback and set one learning goal."]),
                                    text("Spaced practice: short sessions across several days beat one long session.")])


def student_reflection_prompts(conn, ctx, a):
    return result("Reflection prompts", [bullet([
        "What did I learn this week that I could explain to someone else?",
        "Which success criterion am I most confident about? Which one is still tricky?",
        "What strategy helped me when I was stuck?", "What feedback did I get, and what did I do with it?",
        "What is one goal for next week, and how will I know I've reached it?"])])


def student_practice(conn, ctx, a):
    topic = (a.get("topic") or a.get("_text") or "").strip()
    res = db.rows(conn, "SELECT r.title, r.url FROM resources r JOIN units u ON u.id=r.unit_id JOIN curriculum_maps mp ON mp.id=u.curriculum_map_id "
                        "WHERE mp.status='published' AND mp.year_level_id=(SELECT year_level_id FROM students WHERE id=?) AND (r.title LIKE ? OR u.title LIKE ?) LIMIT 5",
                  (ctx.student_id or -1, "%" + topic + "%", "%" + topic + "%"))
    from ..ai.provider import provider_status
    blocks = [warn("Personalised practice questions need an AI provider, which is not configured (%s)." % provider_status()["status"]),
              bullet(["Retrieval: write down everything you remember about %s, then check your notes." % (topic or "the topic"),
                      "Self-explain: explain each step of a worked example in your own words.",
                      "Make three questions a teacher might ask, then answer them without notes."], "Try these strategies now")]
    if res:
        blocks.append(table(["Resource", "Link"], [[r["title"], r["url"] or ""] for r in res]))
    return result("Practice · %s" % (topic or "general"), blocks)


def student_explain(conn, ctx, a):
    from ..ai.provider import provider_status
    return result("Explain a concept", [warn("Concept explanations require an AI provider (status: %s). Ask your teacher, or use the resources on your units." % provider_status()["status"])])


# ================================================================ ADMISSIONS (AG-05)
def admissions_pipeline(conn, ctx, a):
    need_any(ctx, ["admissions.process", "admissions.decide", "admissions.enroll", "reports.enrollment"], "Admissions pipeline")
    rows = db.rows(conn, "SELECT a.id, a.application_number, a.applicant_first_name || ' ' || a.applicant_last_name AS applicant, y.name AS year_level, a.status, "
                         "(SELECT s.name FROM workflow_steps s WHERE s.instance_id=a.workflow_instance_id AND s.status='active') AS next_step, a.workflow_instance_id "
                         "FROM admission_applications a JOIN year_levels y ON y.id=a.year_level_id "
                         "WHERE a.status NOT IN ('enrolled','rejected','withdrawn') ORDER BY a.submitted_at")
    s = reports.admissions_summary(conn)
    return result("Pending admissions applications",
                  [stats([("Pending", len(rows)), ("Acceptance rate", "%s%%" % s["acceptance_rate"]), ("Conversion", "%s%%" % s["conversion_rate"])]),
                   table(["App #", "Applicant", "Year", "Status", "Next step"], [[r["application_number"], r["applicant"], r["year_level"], r["status"], r["next_step"] or "—"] for r in rows],
                         link="admission_applications")], "%d pending" % len(rows))


def admissions_places(conn, ctx, a):
    need_any(ctx, ["admissions.process", "reports.enrollment", "admissions.decide"], "Places available")
    s = reports.admissions_summary(conn)
    return result("Available places", [table(["Year", "Capacity", "Enrolled", "Available"], [[p["year_level"], p["capacity"], p["enrolled"], p["available"]] for p in s["places"]])])


def reporting_enrollment_compare(conn, ctx, a):
    need_any(ctx, ["reports.enrollment", "dashboard.executive"], "Enrollment comparison")
    d = reports.enrollment_compare(conn)
    return result("Enrollment · %s vs %s" % (d["current_year"], d["previous_year"]),
                  [stats([(d["current_year"], d["total_current"]), (d["previous_year"] or "Previous", d["total_previous"]), ("Change", "%s%%" % d["change_pct"])]),
                   table(["Year level", d["current_year"], d["previous_year"] or "Previous", "Change"], [[r["year_level"], r["current"], r["previous"], r["change"]] for r in d["rows"]]),
                   chart("Enrollment by year (current)", [{"label": r["year_level"], "value": r["current"]} for r in d["rows"]])],
                  "%d vs %d (%s%%)" % (d["total_current"], d["total_previous"], d["change_pct"]))


# ================================================================ STUDENT AFFAIRS (AG-06)
def sa_attendance_today(conn, ctx, a):
    need_any(ctx, ["attendance.take", "reports.academic", "intervention.assign"], "Attendance")
    yl = resolve_year(conn, a.get("year"))
    d = reports.attendance_on(conn, ctx, a.get("date"), yl and yl["id"])
    return result("Attendance · %s%s" % (d["date"], " · " + yl["name"] if yl else ""),
                  [stats([("Recorded", d["recorded"]), ("Present rate", "%s%%" % d["rate"] if d["rate"] is not None else "—")] + [(k.capitalize(), v) for k, v in d["counts"].items()]),
                   table(["Student", "Year", "Class", "Status", "Note"], [[r["student"], r["year_level"], r["class"], r["status"], r["note"] or ""] for r in d["exceptions"]])],
                  "%s records" % d["recorded"])


def sa_attendance_patterns(conn, ctx, a):
    need_any(ctx, ["intervention.assign", "safeguarding.manage"], "Attendance pattern scan")
    n = scan_attendance_patterns(conn, agent="student_affairs")
    flags = db.rows(conn, "SELECT f.id, s.first_name || ' ' || s.last_name AS student, f.detail, f.status, f.created_at FROM concern_flags f "
                          "JOIN students s ON s.id=f.student_id WHERE f.source='attendance_pattern' AND f.status='new' ORDER BY f.created_at DESC")
    return result("Attendance patterns flagged for human review",
                  [stats([("New flags this scan", n), ("Open flags", len(flags))]),
                   table(["Flag", "Student", "Pattern", "Status"], [[f["id"], f["student"], f["detail"], f["status"]] for f in flags], link="concern_flags"),
                   text("Flags are prompts for staff review. The agent does not decide on welfare or safeguarding outcomes.")])


def scan_attendance_patterns(conn, agent="student_affairs", threshold=3, window=10):
    days = school_days_back(window)
    start, end = days[0].isoformat(), days[-1].isoformat()
    key = "%s:%s" % (start, end)
    rows = db.rows(conn, "SELECT student_id, SUM(status='absent') AS absent, SUM(status='late') AS late FROM attendance_records "
                         "WHERE date BETWEEN ? AND ? GROUP BY student_id HAVING absent >= ? OR late >= ?", (start, end, threshold, threshold + 2))
    created = 0
    for r in rows:
        detail = "%d absences, %d late arrivals in the last %d school days" % (r["absent"], r["late"], window)
        cur = conn.execute("INSERT OR IGNORE INTO concern_flags (student_id, source, detail, created_by_agent, window_key) VALUES (?,?,?,?,?)",
                           (r["student_id"], "attendance_pattern", detail, agent, key))
        created += cur.rowcount
    if created:
        from ..workflows.engine import notify_perm
        notify_perm(conn, "intervention.assign", "%d new attendance flag(s)" % created, "Review in Students → Concern flags", "#/r/concern_flags")
    audit.log(conn, None, "agent.scan.attendance", "concern_flags", None, detail={"created": created, "window": key}, agent=agent)
    return created


def sa_open_referrals(conn, ctx, a):
    need_any(ctx, ["intervention.assign", "intervention.review"], "Referrals")
    rows = db.rows(conn, "SELECT r.id, s.first_name || ' ' || s.last_name AS student, r.referral_type, r.status, r.created_at FROM support_referrals r "
                         "JOIN students s ON s.id=r.student_id WHERE r.status<>'closed' ORDER BY r.created_at")
    return result("Open support referrals", [table(["#", "Student", "Type", "Status", "Opened"], [[r["id"], r["student"], r["referral_type"], r["status"], r["created_at"][:10]] for r in rows], link="support_referrals")])


# ================================================================ HR (AG-07)
def hr_recruitment_status(conn, ctx, a):
    need_any(ctx, ["hr.recruit", "reports.hr", "staffing.request"], "Recruitment status")
    s = reports.hr_summary(conn)
    pipe = s["pipeline"]
    if not ctx.can("hr.recruit") and not ctx.can("reports.hr"):
        dept = db.scalar(conn, "SELECT code FROM departments WHERE id=?", (ctx.department_id,))
        pipe = [p for p in pipe if p["department"] == dept]
    return result("Recruitment pipeline", [stats([("Open requisitions", len(pipe)), ("Headcount", s["headcount"]), ("Pending leave", s["pending_leave"])]),
                                           table(["Position", "Dept", "Status", "Applicants", "Current step"],
                                                 [[p["title"], p["department"], p["status"], p["applicants"], p["current_step"] or "—"] for p in pipe], link="job_positions")])


def hr_contract_alerts(conn, ctx, a):
    need_any(ctx, ["hr.recruit", "reports.hr"], "Contract alerts")
    s = reports.hr_summary(conn)
    return result("Contract & credential expiry (90 days)",
                  [table(["Employee", "Contract ends", "Type"], [[c["employee"], c["end_date"], c["contract_type"]] for c in s["contracts_expiring"]]),
                   table(["Employee", "Credential", "Expires"], [[c["employee"], c["name"], c["expires_on"]] for c in s["credentials_expiring"]])])


def hr_leave_summary(conn, ctx, a):
    need_any(ctx, ["hr.leave.approve", "reports.hr"], "Leave summary")
    s = reports.hr_summary(conn)
    return result("Leave utilisation (this academic year)", [table(["Type", "Days approved"], [[l["leave_type"], l["days"]] for l in s["leave_days"]]),
                                                            stats([("Pending requests", s["pending_leave"])])])


def hr_draft_job_description(conn, ctx, a):
    need_any(ctx, ["hr.recruit", "staffing.request"], "Job description drafting")
    title = a.get("title") or a.get("_text") or "Teacher"
    body = ("%s\n\nPurpose: Deliver high-quality, inclusive learning experiences aligned to the school's curriculum and LXD principles.\n\n"
            "Key responsibilities:\n• Plan units and lessons using backward design and UDL\n• Assess learning and provide actionable feedback\n"
            "• Maintain accurate records (attendance, grades, portfolios)\n• Collaborate with colleagues and communicate with families\n"
            "• Uphold safeguarding and child-protection policy\n\nRequirements:\n• Relevant degree and teaching qualification/licence\n"
            "• Satisfactory background check and references\n• Commitment to professional learning\n\n[Template draft — adapt to local labour law and the position.]") % title
    return result("Job description draft", [draft(title, body)], kind="draft")


# ================================================================ FINANCE (AG-08)
def finance_payroll_preview(conn, ctx, a):
    need_any(ctx, ["finance.payroll.prepare", "finance.payroll.approve"], "Payroll preview")
    period = a.get("period") or today().strftime("%Y-%m")
    lines, exc = compute_payroll_lines(conn, period)
    gross = sum(l["gross_cents"] + l["allowances_cents"] for l in lines)
    net = sum(l["net_cents"] for l in lines)
    blocks = [text("PREVIEW ONLY — nothing is saved. Start the payroll workflow to prepare, review, approve and record payment."),
              stats([("Employees", len(lines)), ("Total gross", m(gross)), ("Total net", m(net)), ("Exceptions", len(exc))]),
              table(["Employee", "Gross", "Unpaid leave days", "Deduction", "Tax", "Net"],
                    [[l["name"], m(l["gross_cents"] + l["allowances_cents"]), l["unpaid_leave_days"], m(l["unpaid_leave_deduction_cents"]), m(l["tax_cents"]), m(l["net_cents"])] for l in lines])]
    if exc:
        blocks.append(bullet(exc, "Exceptions"))
    return result("Payroll preview · %s" % period, blocks, "%d employees, net %s" % (len(lines), m(net)))


def finance_payroll_summary(conn, ctx, a):
    need_any(ctx, ["finance.payroll.prepare", "finance.payroll.approve", "reports.finance"], "Payroll summary")
    runs = db.rows(conn, "SELECT period, status, employee_count, total_gross_cents, total_net_cents FROM payroll_runs ORDER BY period DESC LIMIT 6")
    s = reports.hr_summary(conn)
    return result("Payroll summary", [stats([("Monthly commitment", m(s["payroll_monthly_commitment_cents"]))]),
                                      table(["Period", "Status", "Employees", "Gross", "Net"], [[r["period"], r["status"], r["employee_count"], m(r["total_gross_cents"]), m(r["total_net_cents"])] for r in runs], link="payroll_runs")])


def finance_budget_status(conn, ctx, a):
    need_any(ctx, ["reports.finance", "finance.budget.validate"], "Budget status")
    s = reports.finance_summary(conn)
    return result("Departmental budget utilisation", [table(["Department", "Allocated", "Committed", "Spent", "Utilisation"],
                                                            [[b["department"], m(b["allocated"]), m(b["committed"]), m(b["spent"]), "%s%%" % b["utilisation_pct"]] for b in s["budgets"]], link="budgets"),
                                                      chart("Utilisation %", [{"label": b["code"], "value": b["utilisation_pct"] or 0} for b in s["budgets"]], "%")])


def finance_receivables(conn, ctx, a):
    need_any(ctx, ["finance.billing", "reports.finance"], "Receivables")
    rows = db.rows(conn, "SELECT i.invoice_number, s.first_name || ' ' || s.last_name AS student, i.amount_cents - i.paid_cents AS due, i.due_date FROM invoices i "
                         "LEFT JOIN students s ON s.id=i.student_id WHERE i.status IN ('issued','partially_paid') AND i.due_date < ? ORDER BY i.due_date", (today_s(),))
    s = reports.finance_summary(conn)
    return result("Outstanding receivables", [stats([("Outstanding", m(s["receivables_cents"])), ("Overdue", m(s["overdue_cents"])), ("Collection rate", "%s%%" % s["collection_rate"])]),
                                              table(["Invoice", "Student", "Due", "Due date"], [[r["invoice_number"], r["student"] or "—", m(r["due"]), r["due_date"]] for r in rows], link="invoices")])


def reporting_finance_summary(conn, ctx, a):
    need_any(ctx, ["reports.finance"], "Financial summary")
    s = reports.finance_summary(conn)
    return result("Financial summary · %s" % s["academic_year"],
                  [stats([("Revenue", m(s["revenue_cents"])), ("Expenses", m(s["expenses_cents"])), ("Payroll", m(s["payroll_cents"])),
                          ("Receivables", m(s["receivables_cents"])), ("Net cash", m(s["net_cash_cents"]))]),
                   table(["Month", "Cash in", "Cash out"], [[c["month"], m(c["cash_in"]), m(c["cash_out"])] for c in s["cash_flow"]])])


# ================================================================ PROCUREMENT (AG-09)
def procurement_pending_approvals(conn, ctx, a):
    need_any(ctx, ["procurement.review", "procurement.approve.standard", "procurement.approve.major", "reports.operations", "finance.budget.validate"], "Procurement approvals")
    s = reports.procurement_summary(conn)
    return result("Procurement approvals pending", [table(["PR", "Title", "Dept", "Amount", "Waiting on"],
                                                          [[r["pr_number"], r["title"], r["department"], m(r["total_cents"]), r["step"]] for r in s["pending_approvals"]], link="purchase_requests")],
                  "%d pending" % len(s["pending_approvals"]))


def procurement_awaiting_finance(conn, ctx, a):
    need_any(ctx, ["procurement.review", "reports.operations", "finance.budget.validate", "reports.finance"], "Procurement status")
    s = reports.procurement_summary(conn)
    return result("Requests awaiting Finance", [table(["PR", "Title", "Dept", "Amount", "Finance step"],
                                                      [[r["pr_number"], r["title"], r["department"], m(r["total_cents"]), r["step"]] for r in s["awaiting_finance"]], link="purchase_requests")],
                  "%d awaiting finance" % len(s["awaiting_finance"]))


def procurement_reorder_alerts(conn, ctx, a):
    s = reports.procurement_summary(conn)
    return result("Inventory reorder alerts", [table(["SKU", "Item", "Qty", "Reorder level"], [[i["sku"], i["name"], i["quantity"], i["reorder_level"]] for i in s["inventory_alerts"]], link="inventory_items")])


def procurement_supplier_performance(conn, ctx, a):
    need_any(ctx, ["procurement.review", "reports.operations"], "Supplier performance")
    s = reports.procurement_summary(conn)
    return result("Supplier performance", [table(["Supplier", "Rating", "On-time %"], [[x["name"], x["rating"], x["on_time_delivery_pct"]] for x in s["suppliers"]], link="suppliers")])


def reporting_procurement_summary(conn, ctx, a):
    need_any(ctx, ["reports.operations"], "Procurement report")
    s = reports.procurement_summary(conn)
    return result("Procurement & inventory", [stats([("Pending requests", s["pending"]), ("Approved orders", s["approved_orders"]),
                                                     ("Outstanding deliveries", len(s["outstanding_deliveries"])), ("Inventory alerts", len(s["inventory_alerts"]))]),
                                              table(["Status", "Requests"], [[k, v] for k, v in s["by_status"].items()])])


# ================================================================ TIMETABLE (AG-10)
def tt_conflicts(conn, ctx, a):
    d = timetable.conflicts(conn, "draft" if a.get("draft") else "published")
    return result("Timetable conflict check (%s)" % d["status"], [stats([("Entries", d["entries"]), ("Conflicts", len(d["conflicts"]))]),
                                                                   table(["Type", "Detail"], [[c["type"], c["detail"]] for c in d["conflicts"]])],
                  "%d conflicts" % len(d["conflicts"]))


def tt_teacher_load(conn, ctx, a):
    d = timetable.conflicts(conn)
    return result("Teacher load (periods/week)", [table(["Teacher", "Periods", "Max"], [[l["teacher"], l["periods"], l["max_periods_per_week"]] for l in d["loads"]]),
                                                  chart("Periods per week", [{"label": l["teacher"].split(" ")[-1], "value": l["periods"]} for l in d["loads"]])])


def tt_generate_preview(conn, ctx, a):
    d = timetable.generate(conn, ctx, publish=False)
    return result("Timetable draft generated", [stats([("Placed", d["placed"]), ("Unplaced", len(d["unplaced"])), ("Conflicts", len(d["conflicts"]))]),
                                                table(["Type", "Detail"], [[c["type"], c["detail"]] for c in d["conflicts"]]),
                                                link("Review and publish in the timetable builder", "#/timetable/builder")], kind="draft")


# ================================================================ COMMUNICATIONS (AG-11)
def comms_draft_announcement(conn, ctx, a):
    need_any(ctx, ["comms.draft"], "Drafting communications")
    topic = (a.get("topic") or a.get("_text") or "").strip()
    if not topic:
        raise ApiError(422, "validation", "Provide topic=\"...\".")
    audience = a.get("audience") if a.get("audience") in ("all", "parents", "staff", "students") else "parents"
    body = ("Dear %s,\n\n%s\n\nKey details:\n• What: %s\n• When: [date/time]\n• Where: [location]\n• Action needed: [if any]\n\n"
            "Thank you for your continued partnership.\n\n[Drafted by the Communications agent from a template — review before submitting for approval.]") % (
        {"parents": "Families", "staff": "Colleagues", "students": "Students", "all": "School community"}[audience], topic.capitalize() + ".", topic)
    rec = create_record(conn, ctx, "communications", {"title": topic[:120].capitalize(), "comm_type": "announcement", "audience": audience, "body": body})
    conn.execute("UPDATE communications SET drafted_by_agent='communications' WHERE id=?", (rec["id"],))
    return result("Announcement draft saved", [draft(rec["title"], body), link("Open draft #%d (submit for approval from there)" % rec["id"], "#/r/communications/%d" % rec["id"])],
                  "Draft #%d" % rec["id"], kind="draft")


def comms_upcoming_events(conn, ctx, a):
    rows = db.rows(conn, "SELECT title, event_type, starts_at, location FROM school_events WHERE starts_at >= ? ORDER BY starts_at LIMIT 10", (today_s(),))
    return result("Upcoming events", [table(["Event", "Type", "When", "Where"], [[r["title"], r["event_type"], r["starts_at"], r["location"] or ""] for r in rows], link="school_events")])


# ================================================================ SAFEGUARDING (AG-12)
def sg_overdue(conn, ctx, a):
    need_any(ctx, ["safeguarding.manage"], "Safeguarding overview")
    rows = db.rows(conn, "SELECT case_number, risk_level, status, next_action_due FROM safeguarding_cases WHERE status<>'closed' AND next_action_due <= ? ORDER BY next_action_due",
                   ((today() + dt.timedelta(days=3)).isoformat(),))
    audit.log(conn, ctx, "safeguarding.overview", "safeguarding_cases", None, detail={"rows": len(rows)}, agent="safeguarding")
    return result("Safeguarding actions due ≤3 days", [table(["Case", "Risk", "Status", "Next action due"], [[r["case_number"], r["risk_level"], r["status"], r["next_action_due"]] for r in rows], link="safeguarding_cases"),
                                                        text("The agent tracks deadlines only. It never assesses safety, closes cases or makes disciplinary decisions.")])


def sg_case_overview(conn, ctx, a):
    need_any(ctx, ["safeguarding.manage"], "Safeguarding overview")
    rows = db.rows(conn, "SELECT risk_level, status, COUNT(*) n FROM safeguarding_cases GROUP BY risk_level, status ORDER BY risk_level")
    audit.log(conn, ctx, "safeguarding.overview", "safeguarding_cases", None, agent="safeguarding")
    return result("Safeguarding caseload", [table(["Risk", "Status", "Cases"], [[r["risk_level"], r["status"], r["n"]] for r in rows])])


# ================================================================ REPORTING (AG-13)
def reporting_school_dashboard(conn, ctx, a):
    need_any(ctx, ["dashboard.executive", "reports.academic", "reports.finance", "reports.hr", "reports.operations", "reports.enrollment"], "School dashboard")
    blocks = []
    if ctx.can("reports.enrollment") or ctx.can("dashboard.executive"):
        e = reports.enrollment_compare(conn)
        s = reports.admissions_summary(conn)
        blocks.append(stats([("Enrolled", e["total_current"]), ("vs last year", "%s%%" % e["change_pct"]), ("Applications pending", s["pending"])]))
    if ctx.can("reports.academic") or ctx.can("dashboard.executive"):
        at = reports.attendance_summary(conn, None, 10)
        ac = reports.assessment_completion(conn)
        blocks.append(stats([("Attendance (10 days)", "%s%%" % at["rate"]), ("Assessment completion", "%s%%" % ac["rate"]),
                             ("Declining students", len(reports.declining_students(conn, ctx)))]))
    if ctx.can("reports.finance"):
        f = reports.finance_summary(conn)
        blocks.append(stats([("Revenue YTD", m(f["revenue_cents"])), ("Receivables", m(f["receivables_cents"])), ("Collection", "%s%%" % f["collection_rate"])]))
    if ctx.can("reports.hr"):
        h = reports.hr_summary(conn)
        blocks.append(stats([("Headcount", h["headcount"]), ("Open requisitions", len(h["pipeline"])), ("Turnover 12m", "%s%%" % h["turnover_pct"])]))
    if ctx.can("reports.operations"):
        p = reports.procurement_summary(conn)
        blocks.append(stats([("Purchase requests pending", p["pending"]), ("Deliveries outstanding", len(p["outstanding_deliveries"])), ("Stock alerts", len(p["inventory_alerts"]))]))
    blocks.append(link("Open the dashboard", "#/dashboard"))
    return result("School dashboard", blocks)


def reporting_academic_performance(conn, ctx, a):
    need_any(ctx, ["reports.academic"], "Academic performance report")
    yl = resolve_year(conn, a.get("year"))
    d = reports.academic_performance(conn, yl and yl["id"])
    return result("Academic performance%s" % (" · " + yl["name"] if yl else ""),
                  [chart("Average % by subject", [{"label": r["subject"], "value": r["avg_pct"]} for r in d["by_subject"]], "%"),
                   chart("Average % by reporting period", [{"label": r["term"], "value": r["avg_pct"]} for r in d["by_term"]], "%"),
                   table(["Year", "Subject", "Average %", "Grades"], [[r["year_level"], r["subject"], r["avg_pct"], r["grades"]] for r in d["rows"]])])


def reporting_attendance(conn, ctx, a):
    need_any(ctx, ["reports.academic", "attendance.take"], "Attendance report")
    yl = resolve_year(conn, a.get("year"))
    d = reports.attendance_summary(conn, ctx if not ctx.can("reports.academic") else None, int(a.get("days") or 10), yl and yl["id"])
    return result("Attendance report%s (%s → %s)" % (" · " + yl["name"] if yl else "", d["from"], d["to"]),
                  [stats([("Attendance rate", "%s%%" % d["rate"]), ("Absences", d["absences"]), ("Late", d["late"]), ("Records", d["records"])]),
                   chart("Daily attendance %", [{"label": x["date"][5:], "value": x["rate"]} for x in d["by_day"]], "%"),
                   table(["Year", "Rate %", "Records"], [[y["year_level"], y["rate"], y["records"]] for y in d["by_year"]])],
                  "%s%% attendance" % d["rate"])


def reporting_hr_summary(conn, ctx, a):
    need_any(ctx, ["reports.hr"], "HR report")
    s = reports.hr_summary(conn)
    return result("Workforce summary", [stats([("Headcount", s["headcount"]), ("Turnover 12m", "%s%%" % s["turnover_pct"]),
                                               ("Payroll commitment / month", m(s["payroll_monthly_commitment_cents"])), ("Contracts expiring (90d)", len(s["contracts_expiring"]))]),
                                        table(["Status", "Employees"], [[k, v] for k, v in s["by_status"].items()])])


def reporting_workload(conn, ctx, a):
    need_any(ctx, ["reports.academic", "reports.hr", "timetable.manage"], "Teacher workload report")
    rows = db.rows(conn, "SELECT e.first_name || ' ' || e.last_name AS teacher, COUNT(DISTINCT ta.class_id) AS classes, SUM(ta.periods_per_week) AS periods, t.max_periods_per_week AS max, "
                         "(SELECT COUNT(*) FROM lessons l WHERE l.author_teacher_id=t.id AND l.status='draft') AS draft_lessons "
                         "FROM teachers t JOIN employees e ON e.id=t.employee_id LEFT JOIN teaching_assignments ta ON ta.teacher_id=t.id GROUP BY t.id ORDER BY periods DESC")
    return result("Teacher workload", [table(["Teacher", "Classes", "Periods/week", "Max", "Draft lessons"], [[r["teacher"], r["classes"], r["periods"], r["max"], r["draft_lessons"]] for r in rows])])


# ================================================================ IT (AG-14)
def it_system_health(conn, ctx, a):
    need_any(ctx, ["it.system"], "System health")
    from ..ai.provider import provider_status
    from ..config import config
    import os
    size = os.path.getsize(config.db_path) if os.path.exists(config.db_path) else 0
    backups = sorted(config.backup_dir.glob("*.db")) if config.backup_dir.exists() else []
    integ = integrations_status()
    return result("System health", [stats([("Database", "%.1f MB" % (size / 1e6)), ("Users", db.scalar(conn, "SELECT COUNT(*) FROM users")),
                                           ("Active sessions", db.scalar(conn, "SELECT COUNT(*) FROM sessions WHERE expires_at > datetime('now')")),
                                           ("Last backup", backups[-1].name if backups else "none")]),
                                    table(["Integration", "Status", "Configuration"], [[i["name"], i["status"], i["config"]] for i in integ]),
                                    text("AI provider: %s" % provider_status()["detail"])])


def integrations_status():
    from ..ai.provider import provider_status
    p = provider_status()
    return [{"name": "AI model provider", "status": p["status"], "config": "SOS_AI_PROVIDER=anthropic + ANTHROPIC_API_KEY"},
            {"name": "Email / SMS delivery", "status": "not configured", "config": "Interface pending: SMTP or provider credentials required"},
            {"name": "Payment gateway (ABA PayWay, GCash, cards)", "status": "not configured", "config": "Payments are RECORDED only; no money moves"},
            {"name": "Bank payroll file export", "status": "not configured", "config": "Pending bank format specification"},
            {"name": "E-signature (contracts)", "status": "not configured", "config": "Pending provider selection"},
            {"name": "Identity provider (SSO / Google / Microsoft)", "status": "not configured", "config": "Local accounts + TOTP MFA in use"},
            {"name": "Object storage for documents", "status": "not configured", "config": "Text documents stored in DB"}]


def it_security_review(conn, ctx, a):
    need_any(ctx, ["it.audit.read"], "Security review")
    denials = db.rows(conn, "SELECT u.username, COUNT(*) n FROM audit_logs a LEFT JOIN users u ON u.id=a.actor_user_id WHERE a.outcome='denied' AND a.at >= strftime('%Y-%m-%dT%H:%M:%fZ','now','-1 day') GROUP BY a.actor_user_id ORDER BY n DESC LIMIT 10")
    nomfa = db.rows(conn, "SELECT DISTINCT u.username FROM users u JOIN user_roles ur ON ur.user_id=u.id JOIN roles r ON r.id=ur.role_id WHERE r.is_privileged=1 AND u.mfa_enabled=0 AND u.status='active'")
    locked = db.rows(conn, "SELECT username, locked_until FROM users WHERE locked_until > datetime('now')")
    return result("Security review (24h)", [table(["User", "Denied actions"], [[d["username"] or "anonymous", d["n"]] for d in denials]),
                                            bullet([n["username"] for n in nomfa] or ["All privileged users have MFA"], "Privileged accounts without MFA"),
                                            bullet(["%s until %s" % (l["username"], l["locked_until"]) for l in locked] or ["None"], "Locked accounts")])


def it_pending_accounts(conn, ctx, a):
    need_any(ctx, ["it.users.manage"], "Pending accounts")
    rows = db.rows(conn, "SELECT u.id, u.username, u.display_name, GROUP_CONCAT(r.key) AS roles, u.created_at FROM users u LEFT JOIN user_roles ur ON ur.user_id=u.id "
                         "LEFT JOIN roles r ON r.id=ur.role_id WHERE u.status='pending' GROUP BY u.id ORDER BY u.created_at DESC")
    return result("Accounts pending activation", [table(["#", "Username", "Name", "Roles", "Created"], [[r["id"], r["username"], r["display_name"], r["roles"], r["created_at"][:10]] for r in rows], link="users")])


# ================================================================ registry
class Tool:
    def __init__(self, fn, desc, args="", kind="read"):
        self.fn, self.desc, self.args, self.kind = fn, desc, args, kind


TOOLS = {
    "academic": {"curriculum_map": Tool(academic_curriculum_map, "Curriculum map (filter year/subject)", "year= subject="),
                 "gap_analysis": Tool(academic_gap_analysis, "Intended vs taught vs assessed gaps", "year= subject="),
                 "incomplete_lessons": Tool(academic_incomplete_lessons, "Teachers with incomplete lesson plans this week"),
                 "declining_students": Tool(academic_declining, "Students declining across two reporting periods"),
                 "student_trend": Tool(academic_student_trend, "One student's grade & attendance trend", "student=<id> subject=")},
    "lxd": {"review_unit": Tool(lxd_review_unit, "LXD-01 audit (Route A): kernel, modules, dependencies, coverage, acceptance checks, findings", "unit=<id> | year= subject="),
            "generate_lesson_plan": Tool(lxd_generate_lesson_plan, "Draft one LXD-structured lesson (action, function, evidence, response, validated timing)", "unit=<id> [minutes=50] [save=true] [date=]", "draft"),
            "design_checklist": Tool(lxd_design_checklist, "LXD-00 design rules and LXD-01 Core Kernel"),
            "release_status": Tool(lxd_release_status, "Controlled release, baselines, checksums, feedback window")},
    "teacher": {"rubric_draft": Tool(teacher_rubric_draft, "Draft a rubric from unit outcomes", "unit=<id>", "draft"),
                "feedback_draft": Tool(teacher_feedback_draft, "Draft feedback for a score", "score= max= [strength=] [next=]", "draft"),
                "differentiate": Tool(teacher_differentiate, "Tiered versions of a task", "task=\"...\"", "draft"),
                "progress_summary": Tool(teacher_progress_summary, "Progress summary for a student you teach", "student=<id>", "draft"),
                "parent_message_draft": Tool(teacher_parent_message_draft, "Draft a message to a family", "student=<id> [topic=]", "draft")},
    "student": {"my_progress": Tool(student_my_progress, "My grades, feedback and attendance"),
                "study_plan": Tool(student_study_plan, "A plan for my upcoming tasks"),
                "reflection_prompts": Tool(student_reflection_prompts, "Reflection questions"),
                "practice": Tool(student_practice, "Practice on a topic (AI provider needed for generated questions)", "topic="),
                "explain": Tool(student_explain, "Explain a concept (AI provider needed)", "topic=")},
    "admissions": {"pipeline": Tool(admissions_pipeline, "Pending applications and next steps"),
                   "places_available": Tool(admissions_places, "Capacity and available places"),
                   "enrollment_compare": Tool(reporting_enrollment_compare, "This year vs last year")},
    "student_affairs": {"attendance_today": Tool(sa_attendance_today, "Today's attendance exceptions", "year= date="),
                        "attendance_patterns": Tool(sa_attendance_patterns, "Scan & flag attendance patterns for review"),
                        "open_referrals": Tool(sa_open_referrals, "Open support referrals")},
    "hr": {"recruitment_status": Tool(hr_recruitment_status, "Recruitment pipeline"),
           "contract_alerts": Tool(hr_contract_alerts, "Contracts and credentials expiring"),
           "leave_summary": Tool(hr_leave_summary, "Leave utilisation"),
           "draft_job_description": Tool(hr_draft_job_description, "Draft a job description", "title=", "draft")},
    "finance": {"payroll_preview": Tool(finance_payroll_preview, "Preview payroll for a period (no save)", "period=YYYY-MM"),
                "payroll_summary": Tool(finance_payroll_summary, "Recent payroll runs"),
                "budget_status": Tool(finance_budget_status, "Budget utilisation by department"),
                "receivables": Tool(finance_receivables, "Overdue invoices"),
                "finance_summary": Tool(reporting_finance_summary, "Revenue, expenses, cash flow")},
    "procurement": {"pending_approvals": Tool(procurement_pending_approvals, "Requests awaiting approval"),
                    "awaiting_finance": Tool(procurement_awaiting_finance, "Requests waiting on Finance"),
                    "reorder_alerts": Tool(procurement_reorder_alerts, "Low stock"),
                    "supplier_performance": Tool(procurement_supplier_performance, "Supplier ratings")},
    "timetable": {"conflicts": Tool(tt_conflicts, "Detect scheduling conflicts", "[draft=true]"),
                  "teacher_load": Tool(tt_teacher_load, "Periods per teacher"),
                  "generate_preview": Tool(tt_generate_preview, "Generate a draft timetable (not published)", "", "draft")},
    "communications": {"draft_announcement": Tool(comms_draft_announcement, "Draft an announcement (saved as draft)", "topic= audience=", "draft"),
                       "upcoming_events": Tool(comms_upcoming_events, "Upcoming calendar events")},
    "safeguarding": {"overdue_actions": Tool(sg_overdue, "Case actions due soon (DSL only)"),
                     "case_overview": Tool(sg_case_overview, "Caseload by risk & status (DSL only)")},
    "reporting": {"school_dashboard": Tool(reporting_school_dashboard, "School-wide KPIs"),
                  "academic_performance": Tool(reporting_academic_performance, "Performance by subject/period", "year="),
                  "attendance_report": Tool(reporting_attendance, "Attendance report", "year= days="),
                  "enrollment_compare": Tool(reporting_enrollment_compare, "Enrollment year on year"),
                  "finance_summary": Tool(reporting_finance_summary, "Financial summary"),
                  "hr_summary": Tool(reporting_hr_summary, "Workforce summary"),
                  "procurement_summary": Tool(reporting_procurement_summary, "Procurement summary"),
                  "workload": Tool(reporting_workload, "Teacher workload")},
    "it": {"system_health": Tool(it_system_health, "Database, sessions, backups, integrations"),
           "security_review": Tool(it_security_review, "Denied actions, MFA gaps, lockouts"),
           "pending_accounts": Tool(it_pending_accounts, "Accounts awaiting activation")},
}


def run_tool(conn, ctx, agent_key, tool, args, via="ui"):
    if agent_key not in TOOLS or tool not in TOOLS[agent_key]:
        raise ApiError(404, "not_found", "Unknown tool %s.%s" % (agent_key, tool))
    perm = "agent." + agent_key
    if not ctx.can(perm):
        db.insert(conn, "ai_tasks", {"agent_key": agent_key, "requested_by_user_id": ctx.user_id, "tool": tool, "input": args,
                                     "status": "denied", "output_summary": "missing " + perm})
        audit.log(conn, ctx, "agent.tool", "agent", None, "denied", {"agent": agent_key, "tool": tool}, agent=agent_key)
        raise ApiError(403, "forbidden", "Your role cannot use the %s agent." % agent_key.replace("_", " "))
    t = TOOLS[agent_key][tool]
    try:
        res = t.fn(conn, ctx, args or {})
    except ApiError as e:
        db.insert(conn, "ai_tasks", {"agent_key": agent_key, "requested_by_user_id": ctx.user_id, "tool": tool, "input": args,
                                     "status": "denied" if e.status == 403 else "failed", "output_summary": e.message[:200]})
        audit.log(conn, ctx, "agent.tool", "agent", None, "denied" if e.status == 403 else "error", {"agent": agent_key, "tool": tool, "error": e.message[:200]}, agent=agent_key)
        raise
    if tool not in ("review_unit", "generate_lesson_plan"):
        db.insert(conn, "ai_tasks", {"agent_key": agent_key, "requested_by_user_id": ctx.user_id, "tool": tool, "input": args,
                                     "status": "completed", "output_summary": (res.get("summary") or res.get("title"))[:200], "engine": "rules"})
    audit.log(conn, ctx, "agent.tool", "agent", None, detail={"agent": agent_key, "tool": tool, "via": via}, agent=agent_key)
    res.setdefault("agent", agent_key)
    res["engine"] = "rule-based (deterministic, live data)"
    return res
