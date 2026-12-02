"""Timetabling agent logic: weekly views, conflict detection and a constraint-respecting greedy generator."""
from .. import audit, db
from ..errors import ApiError, require
from ..scopes import CHILDREN
from .common import current_ay

ROOM_FOR = {"Science": "lab", "Physical Education": "gym", "Arts": "studio"}


def periods(conn):
    return db.rows(conn, "SELECT * FROM timetable_periods ORDER BY day_of_week, period_no")


def _entries(conn, status, where="1=1", args=()):
    ay = current_ay(conn)
    return db.rows(conn, "SELECT te.id, te.period_id, te.room_id, r.name AS room, ta.id AS ta_id, ta.class_id, c.name AS class, s.name AS subject, "
                         "ta.teacher_id, e.first_name || ' ' || e.last_name AS teacher FROM timetable_entries te "
                         "JOIN teaching_assignments ta ON ta.id=te.teaching_assignment_id JOIN classes c ON c.id=ta.class_id "
                         "JOIN subjects s ON s.id=ta.subject_id JOIN teachers t ON t.id=ta.teacher_id JOIN employees e ON e.id=t.employee_id "
                         "LEFT JOIN rooms r ON r.id=te.room_id WHERE te.academic_year_id=? AND te.status=? AND %s" % where,
                   [ay["id"], status] + list(args))


def week_view(conn, ctx, class_id=None, teacher_id=None, student_id=None, status="published"):
    label = None
    if "student" in ctx.roles and ctx.student_id:
        student_id = ctx.student_id
    if student_id:
        if "parent" in ctx.roles and not ctx.has_any([r for r in ctx.roles if r != "parent"]):
            if not db.scalar(conn, "SELECT 1 FROM (%s) x WHERE x.student_id=?" % CHILDREN, (ctx.guardian_id, student_id)):
                raise ApiError(403, "forbidden", "Not your child.")
        elif "student" in ctx.roles and student_id != ctx.student_id:
            raise ApiError(403, "forbidden", "You can only view your own timetable.")
        c = db.row(conn, "SELECT c.id, c.name FROM class_enrollments ce JOIN classes c ON c.id=ce.class_id JOIN academic_years ay ON ay.id=c.academic_year_id "
                         "WHERE ce.student_id=? AND ay.is_current=1", (student_id,))
        if not c:
            return {"periods": periods(conn), "entries": [], "label": "No class placement yet"}
        class_id, label = c["id"], "Class " + c["name"]
    elif not class_id and not teacher_id:
        if ctx.teacher_id:
            teacher_id = ctx.teacher_id
        elif "parent" in ctx.roles and ctx.guardian_id:
            kid = db.scalar(conn, CHILDREN + " LIMIT 1", (ctx.guardian_id,))
            return week_view(conn, ctx, student_id=kid) if kid else {"periods": periods(conn), "entries": [], "label": "No linked children"}
    if class_id:
        ents = _entries(conn, status, "ta.class_id=?", (class_id,))
        label = label or "Class " + (db.scalar(conn, "SELECT name FROM classes WHERE id=?", (class_id,)) or "")
    elif teacher_id:
        ents = _entries(conn, status, "ta.teacher_id=?", (teacher_id,))
        label = "Teacher " + (db.scalar(conn, "SELECT e.first_name || ' ' || e.last_name FROM teachers t JOIN employees e ON e.id=t.employee_id WHERE t.id=?", (teacher_id,)) or "")
    else:
        ents, label = [], "Choose a class or teacher"
    return {"periods": periods(conn), "entries": ents, "label": label,
            "classes": db.rows(conn, "SELECT id, name FROM classes WHERE academic_year_id=? ORDER BY name", (current_ay(conn)["id"],)) if not ctx.has_any(["student", "parent"]) else [],
            "teachers": db.rows(conn, "SELECT t.id, e.first_name || ' ' || e.last_name AS name FROM teachers t JOIN employees e ON e.id=t.employee_id ORDER BY e.last_name") if not ctx.has_any(["student", "parent"]) else []}


def conflicts(conn, status="published"):
    ents = _entries(conn, status)
    out = []
    seen = {}
    for e in ents:
        for kind, key in (("teacher", e["teacher_id"]), ("class", e["class_id"]), ("room", e["room_id"])):
            if key is None:
                continue
            k = (kind, key, e["period_id"])
            if k in seen:
                out.append({"type": "%s double-booked" % kind, "detail": "%s / %s in period %s" % (seen[k]["subject"] + " " + seen[k]["class"], e["subject"] + " " + e["class"], e["period_id"])})
            else:
                seen[k] = e
    loads = db.rows(conn, "SELECT ta.teacher_id, e.first_name || ' ' || e.last_name AS teacher, t.max_periods_per_week, COUNT(te.id) AS periods "
                          "FROM timetable_entries te JOIN teaching_assignments ta ON ta.id=te.teaching_assignment_id JOIN teachers t ON t.id=ta.teacher_id "
                          "JOIN employees e ON e.id=t.employee_id WHERE te.status=? GROUP BY ta.teacher_id", (status,))
    for l in loads:
        if l["periods"] > l["max_periods_per_week"]:
            out.append({"type": "teacher overload", "detail": "%s has %d periods (max %d)" % (l["teacher"], l["periods"], l["max_periods_per_week"])})
    ay = current_ay(conn)
    short = db.rows(conn, "SELECT c.name AS class, s.name AS subject, ta.periods_per_week, "
                          "(SELECT COUNT(*) FROM timetable_entries te WHERE te.teaching_assignment_id=ta.id AND te.status=?) AS scheduled "
                          "FROM teaching_assignments ta JOIN classes c ON c.id=ta.class_id JOIN subjects s ON s.id=ta.subject_id WHERE c.academic_year_id=?", (status, ay["id"]))
    for s in short:
        if s["scheduled"] < s["periods_per_week"]:
            out.append({"type": "under-scheduled", "detail": "%s %s: %d of %d periods" % (s["class"], s["subject"], s["scheduled"], s["periods_per_week"])})
    return {"status": status, "entries": len(ents), "conflicts": out, "loads": loads}


def generate(conn, ctx, publish=False, actor_agent="timetable"):
    """Greedy generator: writes a DRAFT, reports conflicts; publishing replaces the live timetable only if conflict-free."""
    if ctx is not None:
        require(ctx, "timetable.manage")
    ay = current_ay(conn)
    ps = periods(conn)
    rooms = db.rows(conn, "SELECT * FROM rooms ORDER BY name")
    tas = db.rows(conn, "SELECT ta.*, c.room_id AS home_room, s.name AS subject, t.max_periods_per_week FROM teaching_assignments ta "
                        "JOIN classes c ON c.id=ta.class_id JOIN subjects s ON s.id=ta.subject_id JOIN teachers t ON t.id=ta.teacher_id "
                        "WHERE c.academic_year_id=? ORDER BY (s.name IN ('Science','Physical Education','Arts')) DESC, ta.periods_per_week DESC, ta.id", (ay["id"],))
    busy_t, busy_c, busy_r, load, day_count = set(), set(), set(), {}, {}
    placed, unplaced = [], []
    for ta in tas:
        rtype = ROOM_FOR.get(ta["subject"])
        candidates_rooms = [r["id"] for r in rooms if r["room_type"] == rtype] if rtype else [ta["home_room"]]
        for _ in range(ta["periods_per_week"]):
            best = None
            for p in sorted(ps, key=lambda p: (day_count.get((ta["id"], p["day_of_week"]), 0), p["period_no"], p["day_of_week"])):
                if (ta["teacher_id"], p["id"]) in busy_t or (ta["class_id"], p["id"]) in busy_c:
                    continue
                if load.get(ta["teacher_id"], 0) >= ta["max_periods_per_week"]:
                    break
                if day_count.get((ta["id"], p["day_of_week"]), 0) >= 2:
                    continue
                room = next((r for r in candidates_rooms if r and (r, p["id"]) not in busy_r), None)
                if room is None:
                    continue
                best = (p, room)
                break
            if not best:
                unplaced.append("%s · %s" % (ta["subject"], ta["class_id"]))
                continue
            p, room = best
            busy_t.add((ta["teacher_id"], p["id"]))
            busy_c.add((ta["class_id"], p["id"]))
            busy_r.add((room, p["id"]))
            load[ta["teacher_id"]] = load.get(ta["teacher_id"], 0) + 1
            day_count[(ta["id"], p["day_of_week"])] = day_count.get((ta["id"], p["day_of_week"]), 0) + 1
            placed.append((ta["id"], p["id"], room))
    with db.tx(conn):
        conn.execute("DELETE FROM timetable_entries WHERE academic_year_id=? AND status='draft'", (ay["id"],))
        for ta_id, pid, room in placed:
            db.insert(conn, "timetable_entries", {"academic_year_id": ay["id"], "teaching_assignment_id": ta_id, "period_id": pid, "room_id": room, "status": "draft"})
        report = conflicts(conn, "draft")
        published = False
        if publish:
            if report["conflicts"]:
                raise ApiError(409, "conflicts", "The draft has %d conflict(s); resolve them before publishing." % len(report["conflicts"]),
                               {"conflicts": report["conflicts"][:20]})
            conn.execute("DELETE FROM substitutions WHERE timetable_entry_id IN (SELECT id FROM timetable_entries WHERE academic_year_id=? AND status='published')", (ay["id"],))
            conn.execute("DELETE FROM timetable_entries WHERE academic_year_id=? AND status='published'", (ay["id"],))
            conn.execute("UPDATE timetable_entries SET status='published' WHERE academic_year_id=? AND status='draft'", (ay["id"],))
            published = True
        audit.log(conn, ctx, "timetable.generate", "timetable", None, detail={"placed": len(placed), "unplaced": len(unplaced), "published": published},
                  agent=actor_agent)
    return {"placed": len(placed), "unplaced": unplaced, "conflicts": report["conflicts"], "published": published}
