"""Applies LXD-01 v1.0 (under release LXD-IMTR-0.1-LOCKED) to a Stratum unit, following OL-03 test routes A/B/C.

What this engine does, deterministically, from data already in Stratum:
  * reports the Core Kernel, scope, candidate Primary Capability, AUTO module suggestions (advisory) and effective
    configuration after the tester's manual ON/OFF overrides, the dependency cascade, the outcome → action → evidence →
    response chain, COVERED / PARTIAL / UNREPRESENTED coverage (Learning, Evidence and — only when MOD-A is active — Assessment),
    Quality Integrity checks, KEEP / REFINE / ADD / REMOVE / VERIFY decisions, the 14 acceptance checks and findings.
What it deliberately does NOT do:
  * change the LXD architecture, rules, modules or defaults;
  * decide anything for the designer (AUTO is advisory; capability is a candidate to confirm; content is VERIFY);
  * report classroom outcomes as measured — planned design, review findings and observed evidence are kept separate;
  * expose learner identities (observed evidence is aggregate only).
Every result is labelled TEST OUTPUT.
"""
import datetime as dt
import json
import re

from .. import db
from ..errors import ApiError
from . import release

TEST_LABEL = "TEST OUTPUT — %s · LXD-01 v1.0 · not an approved LXD version or official resource" % release.RELEASE_CODE

MODULES = [
    ("MOD-D", "Difficulty"), ("MOD-X", "Differentiation"), ("MOD-A", "Assessment"), ("MOD-I", "Iteration"), ("MOD-T", "Transfer"),
    ("MOD-C", "Collaboration"), ("MOD-F", "Failure/Recovery"), ("MOD-E", "Environment"), ("MOD-CC", "Cross-Curricular"),
    ("MOD-LP", "Learning Progression"), ("MOD-ET", "Evidence Trail"), ("MOD-FAC", "Facilitation"),
]
MODULE_NAMES = dict(MODULES)
ROUTES = {
    "A": ("Audit existing resource", ["INTAKE", "CLASSIFY", "FRAME", "SCOPE", "DECOMPOSE", "EXTRACT", "CONFIGURE", "DEPENDENCY CHECK", "EVIDENCE",
                                     "RESPONSE", "DECIDE", "VALIDATE", "PACKAGE", "DEPLOY", "REVIEW"]),
    "B": ("New design", ["INTAKE", "CLASSIFY", "FRAME", "SCOPE", "DECOMPOSE", "CONFIGURE", "DEPENDENCY CHECK", "DESIGN", "EVIDENCE", "RESPONSE",
                         "DECIDE", "VALIDATE", "PACKAGE", "DEPLOY", "REVIEW"]),
    "C": ("Revise reviewed resource", ["REVIEW", "CLASSIFY", "DECOMPOSE", "EXTRACT", "RECONFIGURE", "DIAGNOSE", "REVISE", "EVIDENCE", "RESPONSE",
                                       "DECIDE", "VALIDATE", "PACKAGE", "REDEPLOY"]),
}
MANUAL_STAGES = {"PACKAGE": "Tester selects only the outputs required for deployment.", "DEPLOY": "Tester deploys; classroom follow-up stays PENDING until delivery.",
                 "REVIEW": "Tester records what learners did, evidence produced and where it broke down.", "DESIGN": "Designer builds the experience; the engine reports gaps only.",
                 "REVISE": "Designer revises the resource; the engine never rewrites source material.", "REDEPLOY": "Tester redeploys the revised resource."}
VAGUE = re.compile(r"\b(understand|understanding|learn about|know|knowledge of|appreciate|be aware|become familiar|enjoy)\b", re.I)
OBSERVABLE = {"identify", "explain", "describe", "compare", "classify", "apply", "use", "solve", "calculate", "demonstrate", "analyze", "analyse",
              "investigate", "evaluate", "justify", "critique", "assess", "argue", "design", "create", "construct", "produce", "plan", "compose",
              "predict", "measure", "represent", "model", "perform", "present", "summarize", "summarise", "interpret", "distinguish", "decide"}
BLOOM_ORDER = ["remember", "understand", "apply", "analyze", "evaluate", "create"]
ACCEPTANCE = ["Scope integrity", "Intent and capability", "Experience progression", "Action-to-evidence", "Response", "Outcome coverage",
              "Evidence vs assessment", "Module proportionality", "Inheritance", "Feasibility", "Quality integrity", "Output usefulness",
              "Adaptability", "Test-sample separation"]


def filled(v):
    return bool(v and str(v).strip())


def first_verb(statement):
    s = re.sub(r"^(students|learners|i)\s+(will|can|should)\s+(be able to\s+)?", "", (statement or "").strip().lower())
    return s.split(" ")[0] if s else ""


# ------------------------------------------------------------------ data intake
def _load(conn, unit_id):
    u = db.row(conn, "SELECT * FROM units WHERE id=?", (unit_id,))
    if not u:
        raise ApiError(404, "not_found", "Unit not found")
    m = db.row(conn, "SELECT m.*, s.name AS subject, y.name AS year_level, ay.name AS academic_year, t.name AS term_name, t.start_date AS term_start, t.end_date AS term_end "
                     "FROM curriculum_maps m JOIN subjects s ON s.id=m.subject_id JOIN year_levels y ON y.id=m.year_level_id "
                     "JOIN academic_years ay ON ay.id=m.academic_year_id LEFT JOIN terms t ON t.id=? WHERE m.id=?", (u["term_id"], u["curriculum_map_id"]))
    outs = db.rows(conn, "SELECT o.*, cs.code AS standard_code FROM learning_outcomes o LEFT JOIN curriculum_standards cs ON cs.id=o.standard_id WHERE unit_id=? ORDER BY o.id", (unit_id,))
    lessons = db.rows(conn, "SELECT * FROM lessons WHERE unit_id=? ORDER BY planned_date, id", (unit_id,))
    assessments = db.rows(conn, "SELECT a.*, (SELECT COUNT(*) FROM rubric_criteria rc WHERE rc.rubric_id=a.rubric_id) AS criteria FROM assessments a WHERE unit_id=? ORDER BY due_date, id", (unit_id,))
    lo = db.rows(conn, "SELECT lesson_id, outcome_id FROM lesson_outcomes WHERE lesson_id IN (SELECT id FROM lessons WHERE unit_id=?)", (unit_id,))
    ao = db.rows(conn, "SELECT assessment_id, outcome_id FROM assessment_outcomes WHERE assessment_id IN (SELECT id FROM assessments WHERE unit_id=?)", (unit_id,))
    resources = db.rows(conn, "SELECT * FROM resources WHERE unit_id=? OR lesson_id IN (SELECT id FROM lessons WHERE unit_id=?)", (unit_id, unit_id))
    standards = db.rows(conn, "SELECT cs.code FROM unit_standards us JOIN curriculum_standards cs ON cs.id=us.standard_id WHERE us.unit_id=?", (unit_id,))
    ppw = db.scalar(conn, "SELECT AVG(ta.periods_per_week) FROM teaching_assignments ta JOIN classes c ON c.id=ta.class_id "
                          "WHERE ta.subject_id=? AND c.year_level_id=? AND c.academic_year_id=?", (m["subject_id"], m["year_level_id"], m["academic_year_id"]))
    support_needs = db.scalar(conn, "SELECT COUNT(*) FROM students WHERE year_level_id=? AND status='enrolled' AND learning_support_needs IS NOT NULL", (m["year_level_id"],), 0)
    observed = db.row(conn, "SELECT COUNT(g.id) AS grades, ROUND(AVG(100.0*g.score/a.max_score),1) AS avg_pct, COUNT(DISTINCT a.id) AS assessments "
                            "FROM grades g JOIN assessments a ON a.id=g.assessment_id WHERE a.unit_id=? AND g.released=1", (unit_id,))
    return dict(unit=u, map=m, outcomes=outs, lessons=lessons, assessments=assessments, lo=lo, ao=ao, resources=resources,
                standards=standards, periods_per_week=ppw, support_needs=support_needs, observed=observed)


# ------------------------------------------------------------------ AUTO analysis (advisory only)
def auto_modules(d):
    u, outs, assess, lessons = d["unit"], d["outcomes"], d["assessments"], d["lessons"]
    levels = {o["bloom_level"] for o in outs if o["bloom_level"]}
    multi_point = {}
    for x in d["ao"]:
        multi_point[x["outcome_id"]] = multi_point.get(x["outcome_id"], 0) + 1
    sug = {}

    def s(code, state, intensity, reason):
        sug[code] = {"auto": state, "intensity": intensity if state == "ON" else "OFF", "reason": reason}
    s("MOD-A", "ON" if assess else "OFF", "STANDARD", "Unit includes graded assessments that need purpose, criteria and decision rules." if assess else "No assessments are attached.")
    formative = [a for a in assess if a["assessment_type"] in ("formative", "diagnostic")]
    s("MOD-I", "ON" if formative and (filled(u["feedback_strategy"]) or any(filled(l["provide_feedback"]) for l in lessons)) else "OFF", "LIGHT",
      "Formative checkpoints plus a feedback routine could support a genuine second attempt." if formative else "No formative checkpoint to drive a second attempt.")
    s("MOD-X", "ON" if d["support_needs"] or filled(u["differentiation"]) else "OFF", "LIGHT",
      "%d learner(s) in this year level have recorded support needs%s." % (d["support_needs"], "; differentiation is documented" if filled(u["differentiation"]) else "") if d["support_needs"] else
      ("Differentiation is documented in the unit." if filled(u["differentiation"]) else "No signal that access needs vary materially."))
    s("MOD-D", "ON" if len(levels) >= 3 else "OFF", "LIGHT", "Outcomes span %d cognitive levels; challenge may need engineering by variables." % len(levels) if len(levels) >= 3 else "Outcomes do not span a wide challenge range.")
    s("MOD-T", "ON", "LIGHT", "Unit scope profile expects synthesis/transfer beyond immediate practice.")
    s("MOD-LP", "ON" if len(levels) >= 2 and len(outs) >= 2 else "OFF", "LIGHT", "Capability change across stages matters at unit scope." if len(levels) >= 2 else "Single capability level.")
    s("MOD-ET", "ON" if any(v >= 2 for v in multi_point.values()) else "OFF", "LIGHT", "At least one outcome is evidenced at more than one point in time." if any(v >= 2 for v in multi_point.values()) else "No outcome has multiple evidence points.")
    s("MOD-C", "ON" if u["approach"] == "project" else "OFF", "LIGHT", "Project approach implies interdependent work." if u["approach"] == "project" else "No purposeful interdependence signalled.")
    env = d["map"]["subject"] in ("Science", "Physical Education")
    s("MOD-E", "ON" if env else "OFF", "LIGHT", "Lab/practical or movement environment materially affects safety and learning." if env else "Standard classroom conditions.")
    s("MOD-F", "OFF", "OFF", "No predictable failure pathway signalled in the plan (designer may activate).")
    s("MOD-CC", "OFF", "OFF", "No disciplinary relationship recorded. A thematic link is not integration.")
    s("MOD-FAC", "OFF", "OFF", "No teacher moves flagged as materially shaping the experience.")
    return sug


def effective_config(auto, overrides, accept_auto=False):
    """AUTO recommends; the designer decides. Without a manual decision a module stays OFF (shown as a suggestion),
    unless accept_auto=True is used for an explicitly labelled preview."""
    eff = {}
    for code, name in MODULES:
        a = auto[code]
        o = (overrides or {}).get(code)
        if o and o.get("state") in ("ON", "OFF"):
            eff[code] = {"name": name, "state": o["state"], "source": "MANUAL", "reason": o.get("reason", ""), "auto": a["auto"], "auto_reason": a["reason"],
                         "intensity": o.get("intensity") or (a["intensity"] if o["state"] == "ON" and a["intensity"] != "OFF" else ("LIGHT" if o["state"] == "ON" else "OFF"))}
        elif accept_auto:
            eff[code] = {"name": name, "state": a["auto"], "source": "AUTO (preview — assumed accepted)", "reason": a["reason"], "auto": a["auto"], "auto_reason": a["reason"], "intensity": a["intensity"]}
        else:
            eff[code] = {"name": name, "state": "OFF", "source": "AUTO suggests " + a["auto"] if a["auto"] == "ON" else "AUTO", "reason": a["reason"],
                         "auto": a["auto"], "auto_reason": a["reason"], "intensity": "OFF", "pending_decision": a["auto"] == "ON"}
    return eff


# ------------------------------------------------------------------ main audit
def run_audit(conn, unit_id, route="A", overrides=None, previous=None, accept_auto=False):
    d = _load(conn, unit_id)
    u, m, outs, lessons, assess = d["unit"], d["map"], d["outcomes"], d["lessons"], d["assessments"]
    live_lessons = [l for l in lessons if l["status"] != "cancelled"]
    lo_by_out, ao_by_out = {}, {}
    for x in d["lo"]:
        lo_by_out.setdefault(x["outcome_id"], set()).add(x["lesson_id"])
    for x in d["ao"]:
        ao_by_out.setdefault(x["outcome_id"], set()).add(x["assessment_id"])
    lesson_map = {l["id"]: l for l in lessons}
    assess_map = {a["id"]: a for a in assess}
    auto = auto_modules(d)
    cfg = effective_config(auto, overrides, accept_auto)
    on = lambda code: cfg[code]["state"] == "ON"
    decisions, findings, stages = [], [], {}

    def decide(component, state, note):
        decisions.append({"component": component, "decision": state, "note": note})

    def finding(location, observed, evidence, impact, ftype, response, priority):
        findings.append({"location": location, "observed": observed, "evidence": evidence, "impact": impact, "type": ftype,
                         "proposed_response": response, "repeatability": "Deterministic — reproduces on re-run with the same data", "priority": priority})

    # INTAKE
    intake = {"subject": m["subject"], "year_level": m["year_level"], "academic_year": m["academic_year"], "term": m["term_name"],
              "learners": u["learner_profile"] or "[not recorded — designer to supply]", "prior_knowledge": u["prior_knowledge"] or "[not recorded]",
              "existing_resources": len(d["resources"]), "lessons": len(live_lessons), "assessments": len(assess),
              "fixed": "Curriculum standards mapped: %s" % (", ".join(s["code"] for s in d["standards"]) or "none"),
              "problem": "Audit the existing unit plan against LXD-01" if route == "A" else ("Design support for a new unit" if route == "B" else "Revise a previously reviewed unit")}
    stages["INTAKE"] = "Context recorded from the unit, curriculum map and class data."

    # SCOPE (by learning dependency, smallest that fits)
    scope = "Unit" if len(outs) >= 2 and (len(live_lessons) >= 2 or len(assess) >= 2) else ("Lesson" if len(live_lessons) <= 1 else "Sequence")
    stages["SCOPE"] = "Primary scope: %s (chosen by learning dependency, not duration)." % scope

    # CLASSIFY components IN / ADJACENT / OUT
    linked_lessons = {lid for s in lo_by_out.values() for lid in s}
    linked_assess = {aid for s in ao_by_out.values() for aid in s}
    components = []
    for l in lessons:
        components.append({"component": "Lesson: " + l["title"], "class": "OUT" if l["status"] == "cancelled" else ("IN" if l["id"] in linked_lessons else "ADJACENT")})
    for a in assess:
        components.append({"component": "Assessment: " + a["title"], "class": "IN" if a["id"] in linked_assess else "ADJACENT"})
    for r in d["resources"]:
        components.append({"component": "Resource: " + r["title"], "class": "IN" if r["unit_id"] == u["id"] else "ADJACENT"})
    stages["CLASSIFY"] = "%d components classified IN/ADJACENT/OUT." % len(components)

    # FRAME — intent & capability
    intent_text = u["enduring_understanding"] or u["inquiry_question"] or ""
    intent_vague = bool(VAGUE.search(intent_text)) and not any(v in intent_text.lower() for v in OBSERVABLE)
    top = sorted(outs, key=lambda o: BLOOM_ORDER.index(o["bloom_level"]) if o["bloom_level"] in BLOOM_ORDER else -1)
    cand = None
    if top:
        t = top[-1]
        verb = first_verb(t["statement"])
        cand = {"action": verb or "[action]", "quality": (t["success_criteria"] or "[quality — designer to define]"), "context": u["title"],
                "source_outcome": t["statement"], "status": "CANDIDATE — designer must confirm (VERIFY)"}
    decide("Intent", "REFINE" if (intent_vague or not intent_text) else "KEEP",
           "Intent is not observable (%s)." % ("missing" if not intent_text else "uses vague verbs") if (intent_vague or not intent_text) else "Intent states a meaningful capability change.")
    if not intent_text or intent_vague:
        finding("Unit · Stage 1 intent", "Intent is %s." % ("missing" if not intent_text else "phrased with vague verbs"), intent_text or "(blank)",
                "Capability cannot be observed, so evidence cannot be aligned.", "source defect", "REFINE intent into an observable capability (Action + Quality + Context).", "MODERATE")
    stages["FRAME"] = "Intent %s; one candidate Primary Capability proposed for the designer to confirm." % ("needs refinement" if intent_vague or not intent_text else "is observable")

    # DECOMPOSE / EXTRACT — outcomes with original wording
    extracted = [{"id": o["id"], "original_wording": o["statement"], "bloom": o["bloom_level"], "standard": o["standard_code"]} for o in outs]
    for o in outs:
        verb = first_verb(o["statement"])
        if VAGUE.search(o["statement"]) and verb not in OBSERVABLE:
            decide("Outcome: " + o["statement"][:60], "REFINE", "Not observable as written; keep the original wording on record and refine.")
            finding("Outcome #%d" % o["id"], "Outcome is not observable as written.", o["statement"], "No learner action can prove it.", "source defect",
                    "REFINE wording with an observable action; do not silently rewrite the source.", "MODERATE")
        else:
            decide("Outcome: " + o["statement"][:60], "KEEP", "Observable action '%s'." % verb)
    stages["DECOMPOSE"] = stages["EXTRACT"] = "%d outcomes extracted with original wording." % len(outs)

    # CONFIGURE / DEPENDENCY CHECK
    deps = []

    def dep(code, ok, msg):
        deps.append({"module": code, "name": MODULE_NAMES[code], "result": "PASS" if ok else "FAIL", "detail": msg})
        if not ok:
            finding("Configuration · %s" % MODULE_NAMES[code], "%s is ON but a required dependency is missing." % MODULE_NAMES[code], msg,
                    "The module cannot function as configured.", "configuration", "Supply the dependency or switch the module OFF with a reason.", "MAJOR")
    has_response = filled(u["feedback_strategy"]) or any(filled(l["provide_feedback"]) for l in live_lessons)
    if on("MOD-I"):
        second = any(len(v) >= 2 for v in ao_by_out.values()) or any(re.search(r"revis|second attempt|redraft|retry", (l["provide_feedback"] or "") + (l["elicit_performance"] or ""), re.I) for l in live_lessons)
        dep("MOD-I", has_response and second, "Response %s; genuine second attempt %s." % ("present" if has_response else "missing", "present" if second else "missing — feedback alone is not iteration"))
    if on("MOD-A"):
        no_criteria = [a["title"] for a in assess if not a["rubric_id"]]
        dep("MOD-A", bool(assess) and not no_criteria and all(a["assessment_type"] for a in assess),
            "Purpose set on all assessments; criteria/decision rules %s." % ("missing for: " + "; ".join(no_criteria[:3]) if no_criteria else "attached"))
    if on("MOD-X"):
        dep("MOD-X", filled(u["differentiation"]), "Differentiation (support/complexity/independence) %s; capability target must stay the same." % ("documented" if filled(u["differentiation"]) else "not documented"))
    if on("MOD-ET"):
        dep("MOD-ET", any(len(v) >= 2 for v in ao_by_out.values()), "Evidence points across time per outcome: %s." % (max([len(v) for v in ao_by_out.values()] or [0])))
    if on("MOD-T"):
        tr = any(filled(l["enhance_transfer"]) for l in live_lessons) or any(o["bloom_level"] in ("evaluate", "create") and o["id"] in ao_by_out for o in outs)
        dep("MOD-T", tr, "Context beyond practice and evidence of reuse %s." % ("identified" if tr else "not identified"))
    if on("MOD-C"):
        indiv = any(a["assessment_type"] == "summative" for a in assess)
        dep("MOD-C", indiv, "Individual evidence within collaboration %s." % ("preserved via individual summative task" if indiv else "not preserved"))
    if on("MOD-E"):
        dep("MOD-E", filled(u["udl_engagement"]) or filled(u["differentiation"]), "Environment/safety conditions must be stated in the plan (VERIFY lab/practical safety).")
    if on("MOD-CC"):
        dep("MOD-CC", False, "Integration type, discipline contributions, shared learner action and integration-created evidence are not specified.")
    if on("MOD-F"):
        dep("MOD-F", any(re.search(r"misconception|if .* struggl|recover|reteach", (l["guide_learning"] or "") + (l["differentiation"] or ""), re.I) for l in live_lessons),
            "Failure signal → recovery action → re-entry condition.")
    if on("MOD-LP"):
        dep("MOD-LP", len({o["bloom_level"] for o in outs}) >= 2, "Progression stages across outcomes.")
    if on("MOD-FAC"):
        dep("MOD-FAC", any(filled(l["guide_learning"]) for l in live_lessons), "Teacher moves (prompts, questioning, pacing) documented.")
    for code, c in cfg.items():
        if c["source"] == "MANUAL" and not filled(c["reason"]):
            finding("Configuration · %s" % c["name"], "Manual override recorded without a reason.", "%s set %s" % (code, c["state"]), "Overrides must be explainable.",
                    "operator error", "Record a short reason for the override.", "MINOR")
    pending = [c["name"] for c in cfg.values() if c.get("pending_decision")]
    stages["CONFIGURE" if route != "C" else "RECONFIGURE"] = "AUTO suggestions are advisory; %d manual decision(s) recorded%s." % (
        sum(1 for c in cfg.values() if c["source"] == "MANUAL"), "; awaiting designer decision on: " + ", ".join(pending) if pending else "")
    stages["DEPENDENCY CHECK"] = "%d dependency check(s): %d failed." % (len(deps), sum(1 for x in deps if x["result"] == "FAIL"))

    # EVIDENCE / RESPONSE — coverage and chain per outcome
    coverage, chains = [], []
    for o in outs:
        ls = [lesson_map[i] for i in lo_by_out.get(o["id"], set()) if i in lesson_map and lesson_map[i]["status"] != "cancelled"]
        aa = [assess_map[i] for i in ao_by_out.get(o["id"], set()) if i in assess_map]
        action = [l for l in ls if filled(l["elicit_performance"]) or filled(l["guide_learning"])]
        lesson_evidence = [l for l in ls if filled(l["assess_performance"])]
        response = [l for l in ls if filled(l["provide_feedback"])] or (["unit feedback strategy"] if filled(u["feedback_strategy"]) else [])
        learning = "COVERED" if action else ("PARTIAL" if ls else "UNREPRESENTED")
        evidence = ("COVERED" if response else "PARTIAL") if (aa or lesson_evidence) else "UNREPRESENTED"
        if on("MOD-A"):
            summ = [a for a in aa if a["assessment_type"] == "summative"]
            assessment = "COVERED" if any(a["rubric_id"] for a in summ) else ("PARTIAL" if aa else "UNREPRESENTED")
        else:
            assessment = "N/A"
        coverage.append({"outcome": o["statement"], "learning": learning, "evidence": evidence, "assessment": assessment})
        chains.append({"outcome": o["statement"], "action": action[0]["elicit_performance"] if action else None,
                       "evidence": (aa[0]["title"] if aa else (lesson_evidence[0]["assess_performance"] if lesson_evidence else None)),
                       "response": (response[0]["provide_feedback"] if response and isinstance(response[0], dict) else (u["feedback_strategy"] if response else None))})
        for kind, val in (("Learning", learning), ("Evidence", evidence)):
            if val == "UNREPRESENTED":
                finding("Outcome #%d · %s coverage" % (o["id"], kind), "%s coverage is UNREPRESENTED." % kind, o["statement"],
                        "Intended learning is not %s." % ("experienced through learner action" if kind == "Learning" else "made visible through evidence"),
                        "source defect", "ADD %s for this outcome." % ("a learner action (lesson activity)" if kind == "Learning" else "an evidence point"), "MAJOR")
        if assessment == "UNREPRESENTED":
            finding("Outcome #%d · Assessment coverage" % o["id"], "Assessment is active but this outcome is never assessed.", o["statement"],
                    "Assessment decisions cannot cover the outcome.", "source defect", "ADD or map an assessment, or justify why assessment is not required.", "MODERATE")
    if not has_response:
        decide("Response", "ADD", "No response mechanism (feedback, questioning, correction) is planned.")
        finding("Unit · Response", "No response mechanism is planned.", "feedback_strategy and lesson feedback fields are empty",
                "Evidence cannot change the next action — Core Kernel fails.", "source defect", "ADD a response that changes the learner's next action.", "MAJOR")
    else:
        decide("Response", "KEEP", "Response mechanism present.")
    stages["EVIDENCE"] = "Coverage computed for %d outcomes (Learning, Evidence%s)." % (len(outs), ", Assessment" if on("MOD-A") else "")
    stages["RESPONSE"] = "Response %s." % ("present" if has_response else "missing")

    # Lessons, assessments, resources → decisions
    for l in live_lessons:
        events = sum(1 for k in ("gain_attention", "inform_objectives", "recall_prior", "present_content", "guide_learning", "elicit_performance",
                                 "provide_feedback", "assess_performance", "enhance_transfer") if filled(l[k]))
        if l["id"] not in linked_lessons:
            decide("Lesson: " + l["title"], "VERIFY", "Not linked to any outcome — confirm its learning function before keeping (never removed automatically).")
        elif not filled(l["elicit_performance"]) or not filled(l["provide_feedback"]):
            decide("Lesson: " + l["title"], "REFINE", "Learner action or response is not explicit (%d/9 planning fields)." % events)
        else:
            decide("Lesson: " + l["title"], "KEEP", "Learner action, evidence and response are explicit.")
    for a in assess:
        if a["id"] not in linked_assess:
            decide("Assessment: " + a["title"], "VERIFY", "Not mapped to any outcome.")
        elif on("MOD-A") and not a["rubric_id"]:
            decide("Assessment: " + a["title"], "REFINE", "Criteria / decision rule missing.")
        else:
            decide("Assessment: " + a["title"], "KEEP", "Mapped to outcomes%s." % (" with criteria" if a["rubric_id"] else ""))
    for r in d["resources"]:
        decide("Resource: " + r["title"], "KEEP" if filled(r["accessibility_notes"]) else "REFINE",
               "Has a job (%s)%s." % (r["resource_type"], "" if filled(r["accessibility_notes"]) else "; accessibility notes missing"))
        if not filled(r["accessibility_notes"]):
            finding("Resource · %s" % r["title"], "No accessibility notes.", r["title"], "Some learners may be unable to access it.", "source defect",
                    "REFINE: add accessibility notes or an alternative format.", "MINOR")

    # QUALITY INTEGRITY (QI-01..04) & timing arithmetic
    period = 50
    available = round((d["periods_per_week"] or 0) * (u["duration_weeks"] or 0) * period)
    planned = sum(l["duration_min"] or 0 for l in live_lessons)
    qi = [
        {"check": "QI-01 Logical", "result": "PASS" if all(o["id"] in lo_by_out or o["id"] in ao_by_out for o in outs) and outs else "PARTIAL",
         "detail": "Outcome ↔ experience ↔ evidence links checked."},
        {"check": "QI-02 Content", "result": "VERIFY", "detail": "Subject content, terminology and examples require human verification; the engine does not judge content."},
        {"check": "QI-03 Assessment", "result": "PASS" if all(a["max_score"] and a["max_score"] > 0 for a in assess) and not [a for a in assess if a["rubric_id"] and not a["criteria"]] else "FAIL",
         "detail": "Max scores valid; rubrics have criteria. Answer keys/marking must be checked by the designer (VERIFY)."},
        {"check": "QI-04 Production (timing arithmetic)", "result": "PASS" if planned <= available or not available else "FAIL",
         "detail": "Planned lesson time %d min vs available %d min (%.1f periods/week × %d weeks × %d min)." % (planned, available, d["periods_per_week"] or 0, u["duration_weeks"] or 0, period)},
    ]
    out_of_term = [a["title"] for a in assess if a["due_date"] and m["term_start"] and not (m["term_start"] <= a["due_date"] <= (m["term_end"] or "9999"))]
    if out_of_term:
        qi.append({"check": "QI-04 Production (dates)", "result": "FAIL", "detail": "Due outside the unit's term: " + "; ".join(out_of_term)})
    for q in qi:
        if q["result"] == "FAIL":
            finding("Quality integrity · %s" % q["check"], q["detail"], q["check"], "A polished plan can still be wrong; this blocks deployment readiness.", "validation", "VERIFY and correct.", "MAJOR")
    if planned and available and planned < available * 0.25:
        qi.append({"check": "QI-04 Production (coverage of time)", "result": "VERIFY", "detail": "Only %d of %d available minutes are planned — remaining lessons not yet designed." % (planned, available)})

    # Validation (five mandatory checks)
    learning_ok = all(c["learning"] != "UNREPRESENTED" for c in coverage) and coverage
    evidence_ok = all(c["evidence"] != "UNREPRESENTED" for c in coverage) and coverage
    validation = [
        {"check": "Learning validity", "result": "PASS" if learning_ok else "FAIL"},
        {"check": "Evidence validity", "result": "PASS" if evidence_ok else "FAIL"},
        {"check": "Experience coherence", "result": "PASS" if learning_ok and evidence_ok and has_response else "PARTIAL"},
        {"check": "Feasibility", "result": "PASS" if planned <= available or not available else "FAIL"},
        {"check": "Safety / developmental validity", "result": "VERIFY" if on("MOD-E") else "PASS",
         "detail": "Practical environment — confirm safety conditions." if on("MOD-E") else ""},
    ]

    # Acceptance checks (PASS / PARTIAL / FAIL / N/A)
    n_on = sum(1 for c in cfg.values() if c["state"] == "ON")
    manual_on_without_signal = [c["name"] for c in cfg.values() if c["source"] == "MANUAL" and c["state"] == "ON" and c["auto"] == "OFF"]
    bloom_seq = [BLOOM_ORDER.index(o["bloom_level"]) for l in live_lessons for o in outs if o["id"] in {x["outcome_id"] for x in d["lo"] if x["lesson_id"] == l["id"]} and o["bloom_level"] in BLOOM_ORDER]
    statuses = [c[k] for c in coverage for k in ("learning", "evidence")]
    acc = {
        "Scope integrity": ("PASS", "One primary scope (%s); %d IN, %d ADJACENT, %d OUT." % (scope, *[sum(1 for c in components if c["class"] == k) for k in ("IN", "ADJACENT", "OUT")])),
        "Intent and capability": ("PASS" if intent_text and not intent_vague and cand else "PARTIAL", "Candidate capability requires designer confirmation." if cand else "No outcomes to derive a capability."),
        "Experience progression": (("PASS" if bloom_seq == sorted(bloom_seq) else "PARTIAL") if len(live_lessons) >= 2 else "FAIL" if not live_lessons else "N/A",
                                   "Lesson sequence %s by cognitive demand." % ("rises" if bloom_seq == sorted(bloom_seq) else "does not consistently rise") if len(live_lessons) >= 2 else "Fewer than two lessons designed."),
        "Action-to-evidence": ("PASS" if all(ch["action"] and ch["evidence"] for ch in chains) and chains else ("PARTIAL" if any(ch["action"] and ch["evidence"] for ch in chains) else "FAIL"),
                               "%d of %d outcomes have both a learner action and evidence." % (sum(1 for ch in chains if ch["action"] and ch["evidence"]), len(chains))),
        "Response": ("PASS" if has_response else "FAIL", "Response mechanism %s." % ("present" if has_response else "missing")),
        "Outcome coverage": ("PASS" if statuses and all(s == "COVERED" for s in statuses) else ("FAIL" if "UNREPRESENTED" in statuses else "PARTIAL"),
                             "%d COVERED · %d PARTIAL · %d UNREPRESENTED (Learning + Evidence)." % (statuses.count("COVERED"), statuses.count("PARTIAL"), statuses.count("UNREPRESENTED"))),
        "Evidence vs assessment": ("PASS" if any(filled(l["assess_performance"]) for l in live_lessons) else ("PARTIAL" if assess else "FAIL"),
                                   "Evidence comes from lesson actions as well as assessments." if any(filled(l["assess_performance"]) for l in live_lessons) else "Evidence relies only on assessments (assessment ≠ evidence)."),
        "Module proportionality": ("PASS" if not manual_on_without_signal else "PARTIAL", "%d module(s) active%s." % (n_on, "; overdesign test: " + ", ".join(manual_on_without_signal) + " ON without an AUTO signal" if manual_on_without_signal else "")),
        "Inheritance": ("PASS" if any(x["decision"] == "KEEP" for x in decisions) else "PARTIAL", "%d components kept as adequate." % sum(1 for x in decisions if x["decision"] == "KEEP")),
        "Feasibility": ("PASS" if planned <= available or not available else "FAIL", "Timing arithmetic: %d ≤ %d minutes." % (planned, available)),
        "Quality integrity": ("FAIL" if any(q["result"] == "FAIL" for q in qi) else "PARTIAL", "Content and answer keys always need human VERIFY."),
        "Output usefulness": ("N/A", "Judged by the tester after using the outputs."),
        "Adaptability": ("PASS" if filled(u["differentiation"]) else ("PARTIAL" if filled(u["udl_expression"]) else "FAIL"),
                         "Differentiation %s; UDL expression options %s." % ("documented" if filled(u["differentiation"]) else "not documented", "documented" if filled(u["udl_expression"]) else "not documented")),
        "Test-sample separation": ("PASS", "Engine applies rules to this unit only; no test sample is stored as a rule, template or default. Output is labelled TEST OUTPUT."),
    }
    acceptance = [{"check": k, "result": acc[k][0], "reason": acc[k][1]} for k in ACCEPTANCE]

    # Observed evidence — kept separate, aggregate only
    obs = d["observed"] or {}
    delivered = sum(1 for l in live_lessons if l["status"] == "delivered")
    followup = "EVIDENCE_AVAILABLE" if (obs.get("grades") and delivered) else "PENDING"
    observed = {"status": followup, "delivered_lessons": delivered, "released_grades": obs.get("grades") or 0, "assessments_with_results": obs.get("assessments") or 0,
                "average_pct": obs.get("avg_pct"), "note": "Aggregate and anonymised. Recorded results are not interpreted as measured outcomes of the LXD design — the tester reviews them manually."
                if followup == "EVIDENCE_AVAILABLE" else "Classroom follow-up PENDING: the resource has not been delivered with recorded evidence. Do not report classroom outcomes."}

    # Deployment preview & contract
    klass = "MINIMAL" if n_on <= 1 else ("MODERATE" if n_on <= 4 else "COMPLEX")
    active = [c["name"] for c in cfg.values() if c["state"] == "ON"]
    rejected = [c["name"] for c in cfg.values() if c["state"] == "OFF" and c["auto"] == "ON" and c["source"] == "MANUAL"]
    awaiting = [c["name"] for c in cfg.values() if c.get("pending_decision")]
    preview = {"class": klass, "scope": scope, "primary_capability": cand, "active_modules": active, "considered_rejected": rejected, "awaiting_decision": awaiting,
               "evidence_expectations": "DO / SAY / MAKE / THINK evidence tied to each outcome", "unresolved_risks": [f["observed"] for f in findings if f["priority"] in ("BLOCKER", "MAJOR")][:6]}
    contract = ("For %s learners in %s %s, we intend to develop %s.\nThe learner will experience %s.\nThe learner will %s.\n"
                "We will know learning is occurring through %s.\nThat evidence will trigger %s.\nThe design activates %s because %s.\n"
                "The architecture remains at %s because that is the minimum required.\nThe design has passed %s checks.\n"
                "The deployment will produce only [required outputs — tester to select].") % (
        m["year_level"], m["subject"], "(%s)" % m["term_name"] if m["term_name"] else "",
        "%s + %s + %s [CANDIDATE — confirm]" % (cand["action"], cand["quality"], cand["context"]) if cand else "[Primary Capability — designer to define]",
        u["inquiry_question"] or "[experience spine — designer to define]",
        "; ".join(sorted({(ch["action"] or "").strip() for ch in chains if ch["action"]}))[:240] or "[observable actions — not yet planned]",
        "; ".join(sorted({ch["evidence"] for ch in chains if ch["evidence"]}))[:240] or "[evidence — not yet planned]",
        (u["feedback_strategy"] or "[response — not yet planned]"),
        ", ".join(active) or "no conditional modules", "; ".join("%s: %s" % (c["name"], c["reason"]) for c in cfg.values() if c["state"] == "ON")[:400] or "—",
        klass, ", ".join(v["check"].lower() for v in validation if v["result"] == "PASS") or "no")

    for st in ROUTES[route][1]:
        stages.setdefault(st, MANUAL_STAGES.get(st, "Recorded."))
    stages["DECIDE"] = "%d KEEP · %d REFINE · %d ADD · %d REMOVE · %d VERIFY." % tuple(sum(1 for x in decisions if x["decision"] == k) for k in ("KEEP", "REFINE", "ADD", "REMOVE", "VERIFY"))
    stages["VALIDATE"] = "5 validation checks and 14 acceptance checks recorded."
    if route == "C" and previous:
        prev_acc = {a["check"]: a["result"] for a in previous.get("acceptance", [])}
        changes = [{"check": a["check"], "before": prev_acc.get(a["check"]), "after": a["result"]} for a in acceptance if prev_acc.get(a["check"]) != a["result"]]
        stages["REVIEW"] = "Previous run reviewed."
        stages["DIAGNOSE"] = "%d acceptance check(s) changed since the previous run." % len(changes)
    else:
        changes = []
    pri = {"BLOCKER": 0, "MAJOR": 1, "MODERATE": 2, "MINOR": 3, "IDEA": 4}
    return {"label": TEST_LABEL, "release": release.RELEASE_CODE, "baselines": release.RELEASE["baselines"], "route": route, "route_name": ROUTES[route][0],
            "unit": {"id": u["id"], "title": u["title"], "subject": m["subject"], "year_level": m["year_level"], "status": u["status"]},
            "generated_at": dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"),
            "stages": [{"stage": s, "note": stages[s], "manual": s in MANUAL_STAGES} for s in ROUTES[route][1]],
            "intake": intake, "scope": scope, "components": components, "intent": intent_text, "primary_capability": cand,
            "outcomes": extracted, "modules": cfg, "dependencies": deps, "coverage": coverage, "chains": chains, "decisions": decisions,
            "quality_integrity": qi, "validation": validation, "acceptance": acceptance,
            "pending_module_decisions": [code for code, c in cfg.items() if c.get("pending_decision")],
            "findings": sorted(findings, key=lambda f: pri[f["priority"]]), "observed": observed, "preview": preview, "contract": contract, "changes": changes,
            "kernel": {"intent": bool(intent_text), "learner": filled(u["learner_profile"]), "capability": bool(cand), "experience": bool(live_lessons),
                       "action": any(ch["action"] for ch in chains), "evidence": any(ch["evidence"] for ch in chains), "response": has_response,
                       "feasibility_validity_safety": planned <= available or not available}}
