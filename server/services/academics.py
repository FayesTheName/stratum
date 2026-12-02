"""Curriculum maps, unit alignment, gradebook and attendance taking."""
from .. import audit, db
from ..errors import ApiError, require
from ..resource_service import get_record
from ..resources import RESOURCES
from ..scopes import TAUGHT_STUDENTS, can_read_any, compile_scope
from .common import current_ay, current_term, today_s


def curriculum_map(conn, ctx, ay_id=None):
    r = RESOURCES["curriculum_maps"]
    if not can_read_any(ctx, r):
        raise ApiError(403, "forbidden", "No access to curriculum maps.")
    ay_id = ay_id or current_ay(conn)["id"]
    where, args = compile_scope(ctx, r, "read")
    maps = db.rows(conn, "SELECT t.*, s.name AS subject, y.name AS year_level, y.ordinal FROM curriculum_maps t JOIN subjects s ON s.id=t.subject_id "
                         "JOIN year_levels y ON y.id=t.year_level_id WHERE t.academic_year_id=? AND %s ORDER BY y.ordinal, s.name" % where, [ay_id] + args)
    ids = [m["id"] for m in maps] or [0]
    q = ",".join("?" * len(ids))
    units = db.rows(conn, "SELECT u.id, u.curriculum_map_id, u.title, u.sequence, u.status, u.approach, u.duration_weeks, te.name AS term, "
                          "(SELECT COUNT(*) FROM learning_outcomes o WHERE o.unit_id=u.id) AS outcomes, "
                          "(SELECT COUNT(*) FROM lessons l WHERE l.unit_id=u.id) AS lessons, "
                          "(SELECT COUNT(*) FROM assessments a WHERE a.unit_id=u.id) AS assessments, "
                          "(SELECT COUNT(*) FROM unit_standards us WHERE us.unit_id=u.id) AS standards "
                          "FROM units u LEFT JOIN terms te ON te.id=u.term_id WHERE u.curriculum_map_id IN (%s) ORDER BY u.sequence" % q, ids)
    by_map = {}
    for u in units:
        by_map.setdefault(u["curriculum_map_id"], []).append(u)
    for m in maps:
        m["units"] = by_map.get(m["id"], [])
    years = sorted({(m["ordinal"], m["year_level"]) for m in maps})
    subjects = sorted({m["subject"] for m in maps})
    return {"academic_year_id": ay_id, "years": [y[1] for y in years], "subjects": subjects, "maps": maps,
            "academic_years": db.rows(conn, "SELECT id, name FROM academic_years ORDER BY start_date DESC")}


def unit_detail(conn, ctx, unit_id):
    unit = get_record(conn, ctx, "units", unit_id)
    m = db.row(conn, "SELECT m.*, s.name AS subject, y.name AS year_level FROM curriculum_maps m JOIN subjects s ON s.id=m.subject_id "
                     "JOIN year_levels y ON y.id=m.year_level_id WHERE m.id=?", (unit["curriculum_map_id"],))
    outcomes = db.rows(conn, "SELECT o.*, cs.code AS standard_code FROM learning_outcomes o LEFT JOIN curriculum_standards cs ON cs.id=o.standard_id "
                             "WHERE unit_id=? ORDER BY o.id", (unit_id,))
    staff = ctx.has_any([r for r in ctx.roles if r not in ("student", "parent")])
    lessons = db.rows(conn, "SELECT id, title, planned_date, status FROM lessons WHERE unit_id=? ORDER BY planned_date", (unit_id,)) if staff else []
    assessments = db.rows(conn, "SELECT id, title, assessment_type, method, due_date, max_score, status FROM assessments WHERE unit_id=? ORDER BY due_date", (unit_id,))
    lo = db.rows(conn, "SELECT lesson_id, outcome_id FROM lesson_outcomes WHERE outcome_id IN (SELECT id FROM learning_outcomes WHERE unit_id=?)", (unit_id,))
    ao = db.rows(conn, "SELECT assessment_id, outcome_id FROM assessment_outcomes WHERE outcome_id IN (SELECT id FROM learning_outcomes WHERE unit_id=?)", (unit_id,))
    standards = db.rows(conn, "SELECT cs.id, cs.code, cs.description, cs.strand FROM unit_standards us JOIN curriculum_standards cs ON cs.id=us.standard_id WHERE us.unit_id=?", (unit_id,))
    available_standards = db.rows(conn, "SELECT id, code, description FROM curriculum_standards WHERE subject_id=? AND (year_level_id IS NULL OR year_level_id=?) ORDER BY code",
                                  (m["subject_id"], m["year_level_id"])) if staff else []
    resources = db.rows(conn, "SELECT id, title, url, resource_type, udl_tags FROM resources WHERE unit_id=?", (unit_id,))
    can_edit = ctx.can("academics.plan")
    return {"unit": unit, "map": m, "outcomes": outcomes, "lessons": lessons, "assessments": assessments, "standards": standards,
            "available_standards": available_standards, "lesson_outcomes": lo, "assessment_outcomes": ao, "resources": resources, "can_edit": can_edit}


def set_links(conn, ctx, kind, owner_id, ids):
    """kind: unit_standards | lesson_outcomes | assessment_outcomes."""
    require(ctx, "academics.plan")
    spec = {"unit_standards": ("units", "unit_id", "standard_id", "unit_id"),
            "lesson_outcomes": ("lessons", "lesson_id", "outcome_id", None),
            "assessment_outcomes": ("assessments", "assessment_id", "outcome_id", None)}
    if kind not in spec:
        raise ApiError(404, "not_found", "Unknown link type")
    res, owner_col, target_col, _ = spec[kind]
    rec = get_record(conn, ctx, res, owner_id, mode="write")
    ids = [int(i) for i in ids or []]
    if target_col == "outcome_id":
        unit_id = rec["unit_id"]
        valid = {r["id"] for r in db.rows(conn, "SELECT id FROM learning_outcomes WHERE unit_id=?", (unit_id,))}
        if not set(ids) <= valid:
            raise ApiError(422, "validation", "Outcomes must belong to the same unit.")
    with db.tx(conn):
        conn.execute("DELETE FROM %s WHERE %s=?" % (kind, owner_col), (owner_id,))
        for i in ids:
            conn.execute("INSERT INTO %s (%s, %s) VALUES (?,?)" % (kind, owner_col, target_col), (owner_id, i))
        audit.log(conn, ctx, "academics.links", kind, owner_id, detail={"ids": ids})
    return {"ok": True, "count": len(ids)}


# ---------------------------------------------------------------- gradebook
def _teaching_assignment(conn, ctx, ta_id):
    ta = db.row(conn, "SELECT ta.*, c.name AS class, c.year_level_id, c.academic_year_id, s.name AS subject FROM teaching_assignments ta "
                      "JOIN classes c ON c.id=ta.class_id JOIN subjects s ON s.id=ta.subject_id WHERE ta.id=?", (ta_id,))
    if not ta:
        raise ApiError(404, "not_found", "Class not found")
    if not (ctx.teacher_id == ta["teacher_id"] or ctx.has_any(["academic_coordinator", "head_of_department", "principal"])):
        raise ApiError(403, "forbidden", "You do not teach this class.")
    return ta


def my_classes(conn, ctx):
    if ctx.teacher_id and not ctx.has_any(["academic_coordinator", "principal"]):
        where, args = "ta.teacher_id=?", [ctx.teacher_id]
    elif ctx.has_any(["academic_coordinator", "principal", "head_of_department"]):
        where, args = "1=1", []
    else:
        return []
    ay = current_ay(conn)
    return db.rows(conn, "SELECT ta.id, c.id AS class_id, c.name AS class, s.name AS subject, e.first_name || ' ' || e.last_name AS teacher FROM teaching_assignments ta "
                         "JOIN classes c ON c.id=ta.class_id JOIN subjects s ON s.id=ta.subject_id JOIN teachers t ON t.id=ta.teacher_id "
                         "JOIN employees e ON e.id=t.employee_id WHERE c.academic_year_id=? AND %s ORDER BY c.name, s.name" % where, [ay["id"]] + args)


def gradebook(conn, ctx, ta_id):
    require(ctx, "academics.grade")
    ta = _teaching_assignment(conn, ctx, ta_id)
    students = db.rows(conn, "SELECT s.id, s.first_name, s.last_name FROM class_enrollments ce JOIN students s ON s.id=ce.student_id "
                             "WHERE ce.class_id=? AND s.status IN ('enrolled','onboarding') ORDER BY s.last_name, s.first_name", (ta["class_id"],))
    assessments = db.rows(conn, "SELECT a.id, a.title, a.assessment_type, a.max_score, a.due_date, a.status FROM assessments a JOIN units u ON u.id=a.unit_id "
                                "JOIN curriculum_maps m ON m.id=u.curriculum_map_id WHERE m.subject_id=? AND m.year_level_id=? AND m.academic_year_id=? "
                                "ORDER BY a.due_date", (ta["subject_id"], ta["year_level_id"], ta["academic_year_id"]))
    ids = [a["id"] for a in assessments] or [0]
    sids = [s["id"] for s in students] or [0]
    grades = db.rows(conn, "SELECT id, assessment_id, student_id, score, feedback, released FROM grades WHERE assessment_id IN (%s) AND student_id IN (%s)"
                     % (",".join("?" * len(ids)), ",".join("?" * len(sids))), ids + sids)
    return {"teaching_assignment": ta, "students": students, "assessments": assessments, "grades": grades, "term": current_term(conn)}


def save_grades(conn, ctx, assessment_id, ta_id, entries, release=False):
    require(ctx, "academics.grade")
    ta = _teaching_assignment(conn, ctx, ta_id)
    a = db.row(conn, "SELECT a.*, m.subject_id, m.year_level_id FROM assessments a JOIN units u ON u.id=a.unit_id JOIN curriculum_maps m ON m.id=u.curriculum_map_id WHERE a.id=?", (assessment_id,))
    if not a or a["subject_id"] != ta["subject_id"] or a["year_level_id"] != ta["year_level_id"]:
        raise ApiError(422, "validation", "Assessment does not belong to this class's subject.")
    roster = {r["student_id"] for r in db.rows(conn, "SELECT student_id FROM class_enrollments WHERE class_id=?", (ta["class_id"],))}
    term = current_term(conn)
    errors, saved = {}, 0
    for e in entries:
        sid = int(e.get("student_id"))
        if sid not in roster:
            errors[str(sid)] = "Not in this class"
            continue
        if e.get("score") in (None, ""):
            continue
        try:
            score = float(e["score"])
        except ValueError:
            errors[str(sid)] = "Score must be a number"
            continue
        if score < 0 or score > a["max_score"]:
            errors[str(sid)] = "Score must be between 0 and %g" % a["max_score"]
    if errors:
        raise ApiError(422, "validation", "Some scores are invalid.", {"fields": errors})
    with db.tx(conn):
        for e in entries:
            if e.get("score") in (None, ""):
                continue
            conn.execute("INSERT INTO grades (assessment_id, student_id, term_id, score, feedback, released, graded_by) VALUES (?,?,?,?,?,?,?) "
                         "ON CONFLICT(assessment_id, student_id) DO UPDATE SET score=excluded.score, feedback=excluded.feedback, "
                         "released=MAX(grades.released, excluded.released), graded_by=excluded.graded_by, graded_at=datetime('now')",
                         (assessment_id, int(e["student_id"]), term["id"], float(e["score"]), (e.get("feedback") or None), 1 if release else 0, ctx.user_id))
            saved += 1
        if release:
            conn.execute("UPDATE grades SET released=1 WHERE assessment_id=? AND student_id IN (SELECT student_id FROM class_enrollments WHERE class_id=?)",
                         (assessment_id, ta["class_id"]))
        audit.log(conn, ctx, "academics.grades.save", "assessment", assessment_id, detail={"saved": saved, "released": release, "class": ta["class"]})
    return {"saved": saved, "released": release}


# ---------------------------------------------------------------- attendance
def _class_access(conn, ctx, class_id):
    require(ctx, "attendance.take")
    c = db.row(conn, "SELECT * FROM classes WHERE id=?", (class_id,))
    if not c:
        raise ApiError(404, "not_found", "Class not found")
    if ctx.has_any(["student_affairs_officer"]):
        return c
    if ctx.teacher_id and (c["homeroom_teacher_id"] == ctx.teacher_id or db.scalar(conn, "SELECT 1 FROM teaching_assignments WHERE class_id=? AND teacher_id=?", (class_id, ctx.teacher_id))):
        return c
    if ctx.has_any(["teaching_assistant"]) and ctx.department_id:
        return c   # TAs support classes across their department (configurable)
    raise ApiError(403, "forbidden", "You do not teach this class.")


def attendance_classes(conn, ctx):
    ay = current_ay(conn)
    if ctx.has_any(["student_affairs_officer", "teaching_assistant"]):
        return db.rows(conn, "SELECT id, name FROM classes WHERE academic_year_id=? ORDER BY name", (ay["id"],))
    if ctx.teacher_id:
        return db.rows(conn, "SELECT DISTINCT c.id, c.name FROM classes c LEFT JOIN teaching_assignments ta ON ta.class_id=c.id "
                             "WHERE c.academic_year_id=? AND (c.homeroom_teacher_id=? OR ta.teacher_id=?) ORDER BY c.name", (ay["id"], ctx.teacher_id, ctx.teacher_id))
    return []


def attendance_sheet(conn, ctx, class_id, date=None):
    c = _class_access(conn, ctx, class_id)
    date = date or today_s()
    rows = db.rows(conn, "SELECT s.id AS student_id, s.first_name, s.last_name, a.status, a.note FROM class_enrollments ce JOIN students s ON s.id=ce.student_id "
                         "LEFT JOIN attendance_records a ON a.student_id=s.id AND a.class_id=ce.class_id AND a.date=? "
                         "WHERE ce.class_id=? AND s.status IN ('enrolled','onboarding') ORDER BY s.last_name, s.first_name", (date, class_id))
    return {"class": c, "date": date, "students": rows}


def save_attendance(conn, ctx, class_id, date, entries):
    _class_access(conn, ctx, class_id)
    roster = {r["student_id"] for r in db.rows(conn, "SELECT student_id FROM class_enrollments WHERE class_id=?", (class_id,))}
    if date > today_s():
        raise ApiError(422, "validation", "Attendance cannot be recorded for a future date.")
    n = 0
    with db.tx(conn):
        for e in entries:
            sid, st = int(e.get("student_id")), e.get("status")
            if sid not in roster or st not in ("present", "absent", "late", "excused"):
                raise ApiError(422, "validation", "Invalid entry for student %s" % sid)
            conn.execute("INSERT INTO attendance_records (student_id, class_id, date, status, note, recorded_by) VALUES (?,?,?,?,?,?) "
                         "ON CONFLICT(student_id, class_id, date) DO UPDATE SET status=excluded.status, note=excluded.note, recorded_by=excluded.recorded_by",
                         (sid, class_id, date, st, e.get("note") or None, ctx.user_id))
            n += 1
        audit.log(conn, ctx, "attendance.save", "class", class_id, detail={"date": date, "records": n})
    return {"saved": n}


def student_overview(conn, ctx, student_id):
    """Learner dashboard data — usable by the student and by verified guardians (scoped)."""
    st = get_record(conn, ctx, "students", student_id)
    cls = db.row(conn, "SELECT c.id, c.name FROM class_enrollments ce JOIN classes c ON c.id=ce.class_id JOIN academic_years ay ON ay.id=c.academic_year_id "
                       "WHERE ce.student_id=? AND ay.is_current=1", (student_id,))
    att = db.row(conn, "SELECT SUM(status IN ('present','late')) AS present, COUNT(*) AS total, SUM(status='absent') AS absent FROM attendance_records WHERE student_id=?", (student_id,))
    grades = db.rows(conn, "SELECT g.score, a.max_score, a.title, a.assessment_type, g.feedback, g.graded_at, sub.name AS subject FROM grades g "
                           "JOIN assessments a ON a.id=g.assessment_id JOIN units u ON u.id=a.unit_id JOIN curriculum_maps m ON m.id=u.curriculum_map_id "
                           "JOIN subjects sub ON sub.id=m.subject_id WHERE g.student_id=? AND g.released=1 ORDER BY g.graded_at DESC LIMIT 6", (student_id,))
    tasks = db.rows(conn, "SELECT a.id, a.title, a.due_date, a.kind, s.name AS subject, (SELECT status FROM submissions x WHERE x.assignment_id=a.id AND x.student_id=?) AS submission "
                          "FROM assignments a JOIN teaching_assignments ta ON ta.id=a.teaching_assignment_id JOIN subjects s ON s.id=ta.subject_id "
                          "WHERE a.status='published' AND ta.class_id=? AND a.due_date >= ? ORDER BY a.due_date LIMIT 8",
                    (student_id, cls["id"] if cls else -1, today_s()))
    units = db.rows(conn, "SELECT u.id, u.title, s.name AS subject, u.inquiry_question FROM units u JOIN curriculum_maps m ON m.id=u.curriculum_map_id "
                          "JOIN subjects s ON s.id=m.subject_id JOIN academic_years ay ON ay.id=m.academic_year_id "
                          "WHERE ay.is_current=1 AND m.status='published' AND m.year_level_id=? AND u.status='in_progress' ORDER BY s.name", (st["year_level_id"],))
    balance = db.scalar(conn, "SELECT SUM(amount_cents - paid_cents) FROM invoices WHERE student_id=? AND status IN ('issued','partially_paid')", (student_id,), 0) \
        if ctx.has_any(["parent", "finance_officer"]) else None
    return {"student": st, "class": cls, "attendance": {"rate": round(100.0 * (att["present"] or 0) / att["total"], 1) if att["total"] else None,
                                                       "absent": att["absent"] or 0, "records": att["total"]},
            "recent_feedback": grades, "upcoming_tasks": tasks, "current_units": units, "outstanding_balance_cents": balance}
