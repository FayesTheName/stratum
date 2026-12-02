"""DEMONSTRATION DATA — entirely fictional people and figures, clearly labelled in the UI (schools.is_demo = 1).

Workflows in the seed are driven through the REAL workflow engine as the relevant users, so the demo state
(admissions in progress, payroll awaiting approval, purchases at various stages…) is produced by the same code
paths users exercise. Passwords are never hard-coded: a random demo password is generated (or taken from
SOS_DEMO_PASSWORD) and written to data/DEMO_CREDENTIALS.local.txt.
"""
import datetime as dt
import random
import secrets

from . import api  # noqa: F401  (registers resource hooks)
from . import db, rbac
from .agents import registry as agent_registry
from .agents.tools import scan_attendance_patterns
from .config import config
from .rbac import load_context
from .resource_service import create_record
from .security import hash_password
from .services import timetable
from .workflows import definitions  # noqa: F401
from .workflows import engine

R = random.Random(20261201)
TODAY = dt.date.today()


def d(days):
    return (TODAY + dt.timedelta(days=days)).isoformat()


def weekday_back(n):
    x, c = TODAY, 0
    while True:
        x -= dt.timedelta(days=1)
        if x.weekday() < 5:
            c += 1
            if c == n:
                return x.isoformat()


STAFF = [
    # username, first, last, dept, title, roles, salary/yr, teacher specialization
    ("director", "Malis", "Chan", "LEAD", "School Director", ["director"], 72000, None),
    ("principal", "Ramon", "Dizon", "LEAD", "Principal", ["principal"], 60000, None),
    ("vp", "Sophea", "Keo", "LEAD", "Vice Principal", ["vice_principal"], 50000, None),
    ("coordinator", "Grace", "Villanueva", "LEAD", "Academic Coordinator", ["academic_coordinator"], 42000, None),
    ("admissions", "Bopha", "Long", "ADM", "Admissions Officer", ["admissions_officer"], 22000, None),
    ("registrar", "Paolo", "Reyes", "ADM", "Registrar", ["registrar"], 24000, None),
    ("frontdesk", "Dina", "Torres", "ADM", "Administrative Assistant", ["admin_assistant"], 14000, None),
    ("hr", "Chenda", "Ouk", "HR", "HR Officer", ["hr_officer"], 26000, None),
    ("finance", "Liza", "Santos", "FIN", "Finance Officer", ["finance_officer"], 30000, None),
    ("finance2", "Vibol", "Meas", "FIN", "Senior Finance Officer", ["finance_officer"], 34000, None),
    ("procurement", "Jun", "Bautista", "OPS", "Procurement Officer", ["procurement_officer"], 24000, None),
    ("facilities", "Sokun", "Phan", "OPS", "Facilities Manager", ["facilities_manager"], 26000, None),
    ("maintenance", "Pich", "Nhem", "OPS", "Maintenance Technician", ["maintenance"], 12000, None),
    ("security", "Leo", "Garcia", "OPS", "Security Supervisor", ["security"], 12000, None),
    ("studentaffairs", "Mara", "Cruz", "SA", "Student Affairs Officer", ["student_affairs_officer"], 26000, None),
    ("safeguarding", "Nita", "Heng", "SA", "Designated Safeguarding Lead", ["safeguarding_lead"], 32000, None),
    ("counselor", "Ana", "Mendoza", "SA", "School Counselor", ["counselor"], 28000, None),
    ("nurse", "Srey", "Lim", "SA", "School Nurse", ["nurse"], 22000, None),
    ("librarian", "Joy", "Ramos", "SA", "Librarian", ["librarian"], 18000, None),
    ("itadmin", "Kevin", "Tan", "IT", "IT Administrator", ["it_admin"], 32000, None),
    ("itsupport", "Rith", "Sam", "IT", "IT Support Technician", ["it_support"], 16000, None),
    ("superadmin", "Platform", "Owner", "IT", "Systems Owner", ["super_admin"], 36000, None),
    ("ta", "Kanha", "Pov", "ENG", "Teaching Assistant", ["teaching_assistant"], 12000, None),
    ("t.navarro", "Elena", "Navarro", "ENG", "Head of English", ["teacher", "head_of_department"], 32000, "English"),
    ("t.chea", "Daniel", "Chea", "ENG", "English Teacher", ["teacher"], 26000, "English"),
    ("t.aquino", "Marco", "Aquino", "MATH", "Head of Mathematics", ["teacher", "head_of_department"], 32000, "Mathematics"),
    ("t.sun", "Leakhena", "Sun", "MATH", "Mathematics Teacher", ["teacher"], 26000, "Mathematics"),
    ("teacher", "Isabel", "Flores", "SCI", "Head of Science", ["teacher", "head_of_department"], 32000, "Science"),
    ("t.kong", "Visal", "Kong", "SCI", "Science Teacher", ["teacher"], 26000, "Science"),
    ("t.lim", "Rosa", "Lim", "HUM", "Humanities Teacher", ["teacher"], 26000, "Humanities"),
    ("t.nov", "Sopheap", "Nov", "HUM", "Humanities Teacher", ["teacher"], 25000, "Humanities"),
    ("t.diaz", "Carmen", "Diaz", "ART", "Arts Teacher", ["teacher"], 25000, "Arts"),
    ("t.yim", "Samnang", "Yim", "PE", "PE Teacher", ["teacher"], 24000, "Physical Education"),
]
DEPTS = [("English", "ENG", "academic"), ("Mathematics", "MATH", "academic"), ("Science", "SCI", "academic"), ("Humanities", "HUM", "academic"),
         ("Arts", "ART", "academic"), ("Physical Education", "PE", "academic"), ("Leadership", "LEAD", "administrative"),
         ("Administration & Admissions", "ADM", "administrative"), ("Human Resources", "HR", "administrative"), ("Finance", "FIN", "administrative"),
         ("Operations & Facilities", "OPS", "operations"), ("Information Technology", "IT", "operations"), ("Student Services", "SA", "administrative")]
SUBJECTS = [("English", "ENG", 5), ("Mathematics", "MATH", 5), ("Science", "SCI", 5), ("Humanities", "HUM", 4), ("Arts", "ART", 2), ("Physical Education", "PE", 2)]
UNIT_TOPICS = {
    "English": [("Voices and Perspectives", "How do authors shape how we see the world?"), ("Persuasive Writing", "What makes an argument convincing?"),
                ("Myths and Legends", "Why do cultures tell stories?"), ("Poetry in Motion", "How does form shape meaning?")],
    "Mathematics": [("Ratio and Proportion", "How do quantities relate?"), ("Linear Relationships", "How can patterns predict change?"),
                    ("Geometry and Measurement", "How do we measure the world?"), ("Statistics and Chance", "How can data mislead?")],
    "Science": [("Forces and Motion", "Why do objects move the way they do?"), ("Ecosystems", "How do living things depend on each other?"),
                ("Particles and Matter", "What is everything made of?"), ("Energy Transfer", "Where does energy go?")],
    "Humanities": [("Ancient Civilisations", "What makes a civilisation endure?"), ("Mekong Communities", "How do rivers shape societies?"),
                   ("Rights and Responsibilities", "Who decides what is fair?"), ("Migration Stories", "Why do people move?")],
    "Arts": [("Visual Storytelling", "How can images tell stories?"), ("Traditional Crafts", "How do traditions evolve?"),
             ("Colour and Emotion", "How does colour make us feel?"), ("Public Art", "Who is art for?")],
    "Physical Education": [("Invasion Games", "How does teamwork create success?"), ("Health and Fitness", "How do our choices affect our bodies?"),
                           ("Athletics", "How can we improve performance?"), ("Movement and Dance", "How does movement communicate?")],
}
OUTCOME_TEMPLATES = [("explain", "understand", "relational"), ("apply", "apply", "multistructural"), ("evaluate", "evaluate", "extended_abstract")]
FIRST = ["Sokha", "Miguel", "Chantrea", "Bianca", "Dara", "Liam", "Sreyneang", "Carlos", "Pisey", "Andrea", "Rotha", "Gabriel", "Kunthea", "Sofia",
         "Vannak", "Mateo", "Bopha", "Isla", "Rachana", "Diego", "Sreymom", "Lucas", "Nary", "Camila", "Piseth", "Elijah", "Monyroth", "Hana",
         "Kosal", "Paula", "Thida", "Nathan", "Sophy", "Julia", "Veasna", "Marco", "Kalyan", "Luna", "Chenda", "Rafael", "Serey", "Ella"]
LAST = ["Sok", "Santos", "Chhim", "Reyes", "Kim", "Garcia", "Heng", "Cruz", "Ly", "Mendoza", "Prak", "Torres", "Ouk", "Flores", "Seng",
        "Ramos", "Touch", "Navarro", "Chan", "Aquino", "Nuon", "Bautista", "Meas", "Villanueva", "Pen", "Castillo", "Vong", "Lopez", "Tep", "Rivera"]


def run(conn):
    rbac.sync(conn)
    agent_registry.sync(conn)
    if db.scalar(conn, "SELECT COUNT(*) FROM schools"):
        return None
    password = config.demo_password or ("Demo-" + secrets.token_urlsafe(9) + "7A")
    pw_hash_cache = {}

    def pw():
        # unique salt per user; iterations from config
        return hash_password(password)

    with db.tx(conn):
        sch = db.insert(conn, "schools", {"name": "Stratum Demo Academy", "country": "Cambodia", "jurisdiction": "KH / PH", "timezone": "Asia/Phnom_Penh",
                                          "currency": "USD", "is_demo": 1})
        camp = db.insert(conn, "campuses", {"school_id": sch, "name": "Main Campus", "address": "Fictional Street 1, Phnom Penh"})
        for code, name, jur, en, notes in [
            ("KH-PDP", "Cambodia personal data protection (draft law) & Law on E-Commerce", "Cambodia", 1, "Configure once the PDP law is enacted."),
            ("PH-DPA", "Philippines Data Privacy Act of 2012 (RA 10173)", "Philippines", 1, "Requires a Data Protection Officer and breach notification within 72h."),
            ("GDPR", "EU General Data Protection Regulation", "European Union", 0, "Enable if processing EU residents' data.")]:
            db.insert(conn, "compliance_frameworks", {"code": code, "name": name, "jurisdiction": jur, "enabled": en, "notes": notes})
        for ent, yrs, act, basis in [("students", 7, "archive", "Academic records retained after leaving"), ("safeguarding_cases", 25, "archive", "Child protection guidance"),
                                     ("payroll_records", 7, "archive", "Tax/accounting obligations"), ("admission_applications", 2, "anonymise", "Unsuccessful applications"),
                                     ("audit_logs", 5, "archive", "Security accountability"), ("messages", 3, "delete", "Operational correspondence")]:
            db.insert(conn, "data_retention_policies", {"entity_type": ent, "retain_years": yrs, "action": act, "legal_basis": basis})

        start_year = TODAY.year if TODAY.month >= 8 else TODAY.year - 1
        ays = {}
        for label, y in (("prev", start_year - 1), ("cur", start_year)):
            ays[label] = db.insert(conn, "academic_years", {"school_id": sch, "name": "%d–%d" % (y, y + 1), "start_date": "%d-08-11" % y,
                                                            "end_date": "%d-06-19" % (y + 1), "is_current": int(label == "cur")})
        terms = {}
        for label, y in (("prev", start_year - 1), ("cur", start_year)):
            for i, (n, s, e) in enumerate([("Term 1", "%d-08-11" % y, "%d-12-18" % y), ("Term 2", "%d-01-06" % (y + 1), "%d-03-27" % (y + 1)),
                                           ("Term 3", "%d-04-13" % (y + 1), "%d-06-19" % (y + 1))]):
                terms[(label, i + 1)] = db.insert(conn, "terms", {"academic_year_id": ays[label], "name": n, "start_date": s, "end_date": e, "sequence": i + 1})
        years = {o: db.insert(conn, "year_levels", {"school_id": sch, "name": "Year %d" % o, "ordinal": o}) for o in (7, 8, 9, 10)}
        depts = {c: db.insert(conn, "departments", {"school_id": sch, "name": n, "code": c, "kind": k}) for n, c, k in DEPTS}
        subjects = {n: db.insert(conn, "subjects", {"department_id": depts[c], "name": n, "code": c}) for n, c, _ in SUBJECTS}
        rooms = {}
        for o in (7, 8, 9, 10):
            for s in "AB":
                rooms["%d%s" % (o, s)] = db.insert(conn, "rooms", {"campus_id": camp, "name": "Room %d%s" % (o, s), "capacity": 26, "room_type": "classroom"})
        for n, t, cap in [("Science Lab 1", "lab", 24), ("Science Lab 2", "lab", 24), ("Gymnasium", "gym", 60), ("Art Studio", "studio", 24),
                          ("Library", "library", 40), ("Main Office", "office", 10), ("Hall", "hall", 200)]:
            rooms[n] = db.insert(conn, "rooms", {"campus_id": camp, "name": n, "capacity": cap, "room_type": t})
        for day in range(1, 6):
            for p, (st, en) in enumerate([("07:30", "08:20"), ("08:25", "09:15"), ("09:35", "10:25"), ("10:30", "11:20"), ("12:30", "13:20"), ("13:25", "14:15")]):
                db.insert(conn, "timetable_periods", {"day_of_week": day, "period_no": p + 1, "start_time": st, "end_time": en})

        # ---------------- staff
        users, emps, teachers = {}, {}, {}
        for i, (un, fn, ln, dc, title, roles, sal, spec) in enumerate(STAFF):
            uid = db.insert(conn, "users", {"username": un, "email": "%s@stratum-demo.invalid" % un.replace(".", ""), "display_name": "%s %s" % (fn, ln),
                                            "password_hash": pw(), "status": "active", "is_demo": 1})
            for r in roles:
                conn.execute("INSERT INTO user_roles (user_id, role_id) SELECT ?, id FROM roles WHERE key=?", (uid, r))
            pos = db.insert(conn, "job_positions", {"department_id": depts[dc], "title": title, "budgeted_salary_cents": sal * 100, "status": "filled"})
            eid = db.insert(conn, "employees", {"user_id": uid, "employee_number": "EMP-%04d" % (i + 1), "first_name": fn, "last_name": ln,
                                                "email": "%s@stratum-demo.invalid" % un.replace(".", ""), "department_id": depts[dc], "position_id": pos,
                                                "job_title": title, "status": "active", "hire_date": "%d-08-01" % (start_year - R.randint(0, 6)), "is_demo": 1})
            end = d(R.choice([45, 75])) if i in (6, 12, 24) else "%d-07-31" % (start_year + 1 + R.randint(0, 1))
            cid = db.insert(conn, "employee_contracts", {"employee_id": eid, "position_id": pos, "contract_type": "fixed_term", "start_date": "%d-08-01" % start_year,
                                                         "end_date": end, "annual_salary_cents": sal * 100, "allowances_cents": 15000 if spec else 0, "status": "active",
                                                         "issued_at": "%d-07-15 09:00:00" % start_year})
            db.insert(conn, "payroll_profiles", {"employee_id": eid, "contract_id": cid, "monthly_gross_cents": sal * 100 // 12, "allowances_cents": 15000 if spec else 0,
                                                 "tax_rate_bp": 1000 if sal < 30000 else 1500, "social_security_cents": 2000, "created_by_agent": "finance"})
            if spec:
                teachers[un] = db.insert(conn, "teachers", {"employee_id": eid, "specialization": spec, "max_periods_per_week": 24})
                db.insert(conn, "employee_credentials", {"employee_id": eid, "kind": "teaching_license", "name": "Teaching licence", "issuer": "Ministry of Education (demo)",
                                                         "issued_on": "2021-06-01", "expires_on": d(60) if un == "t.chea" else "2029-06-01", "verified": 1})
            db.insert(conn, "employee_credentials", {"employee_id": eid, "kind": "background_check", "name": "Police clearance", "issuer": "Demo authority",
                                                     "issued_on": "2025-07-01", "expires_on": d(30) if un == "t.yim" else "2027-07-01", "verified": 1})
            users[un], emps[un] = uid, eid
        for dc, un in (("ENG", "t.navarro"), ("MATH", "t.aquino"), ("SCI", "teacher"), ("LEAD", "principal"), ("FIN", "finance2"), ("HR", "hr"),
                       ("ADM", "registrar"), ("OPS", "facilities"), ("IT", "itadmin"), ("SA", "studentaffairs"), ("HUM", "t.lim"), ("ART", "t.diaz"), ("PE", "t.yim")):
            conn.execute("UPDATE departments SET head_employee_id=? WHERE code=?", (emps[un], dc))
        # leave
        month_start = TODAY.replace(day=1)
        db.insert(conn, "leave_requests", {"employee_id": emps["t.kong"], "leave_type": "unpaid", "start_date": month_start.isoformat(),
                                           "end_date": (month_start + dt.timedelta(days=1)).isoformat(), "days": 2, "reason": "Family matter", "status": "approved",
                                           "approved_by": users["hr"]})
        db.insert(conn, "leave_requests", {"employee_id": emps["t.chea"], "leave_type": "annual", "start_date": d(14), "end_date": d(16), "days": 3, "reason": "Wedding", "status": "pending"})
        db.insert(conn, "leave_requests", {"employee_id": emps["counselor"], "leave_type": "sick", "start_date": d(-20), "end_date": d(-19), "days": 2, "status": "approved", "approved_by": users["hr"]})
        db.insert(conn, "leave_requests", {"employee_id": emps["procurement"], "leave_type": "professional", "start_date": d(-40), "end_date": d(-38), "days": 3, "status": "approved", "approved_by": users["hr"]})
        conn.execute("INSERT INTO employees (employee_number, first_name, last_name, email, department_id, job_title, status, hire_date, end_date, is_demo) "
                     "VALUES ('EMP-0090','Former','Teacher','former@stratum-demo.invalid',?, 'Science Teacher','resigned','2022-08-01',?,1)", (depts["SCI"], d(-120)))
        for un in ("teacher", "t.navarro", "t.aquino"):
            db.insert(conn, "cpd_records", {"employee_id": emps[un], "title": "Universal Design for Learning in practice", "provider": "Regional PD network (demo)", "hours": 12, "completed_on": d(-60),
                                            "reflection": "Redesigned unit entry points with multiple means of engagement."})
            db.insert(conn, "professional_goals", {"employee_id": emps[un], "goal": "Increase use of hinge questions for formative assessment", "success_measure": "Used in 80% of lessons", "status": "active", "review_date": d(60)})
        db.insert(conn, "classroom_observations", {"teacher_id": teachers["t.chea"], "observer_employee_id": emps["coordinator"], "date": d(-10), "focus": "Feedback quality",
                                                    "strengths": "Clear success criteria; strong questioning.", "next_steps": "Give students time to act on feedback in lesson."})
        db.insert(conn, "performance_reviews", {"employee_id": emps["t.chea"], "reviewer_employee_id": emps["t.navarro"], "period": "%d–%d" % (start_year - 1, start_year),
                                                "rating": "effective", "strengths": "Planning and rapport", "development_areas": "Differentiation", "status": "acknowledged"})

        # ---------------- budgets & fees
        for code, dep in depts.items():
            staff_cost = db.scalar(conn, "SELECT COALESCE(SUM(annual_salary_cents + allowances_cents*12),0) FROM employee_contracts c JOIN employees e ON e.id=c.employee_id "
                                         "WHERE e.department_id=? AND c.status='active'", (dep,), 0)
            db.insert(conn, "budgets", {"department_id": dep, "academic_year_id": ays["cur"], "category": "staffing", "allocated_cents": int(staff_cost * 1.25) + 3000000,
                                        "committed_cents": staff_cost * 7 // 12})
            db.insert(conn, "budgets", {"department_id": dep, "academic_year_id": ays["cur"], "category": "resources", "allocated_cents": 800000 if dep != depts["SCI"] else 1500000})
            db.insert(conn, "budgets", {"department_id": dep, "academic_year_id": ays["cur"], "category": "operations", "allocated_cents": 400000})
        fees = {}
        for lab in ("prev", "cur"):
            for o, y in years.items():
                fees[(lab, o)] = db.insert(conn, "fee_structures", {"academic_year_id": ays[lab], "year_level_id": y, "name": "Tuition — Year %d" % o,
                                                                    "amount_cents": (300000 + (o - 7) * 20000) * (100 if lab == "cur" else 96) // 100,
                                                                    "deposit_cents": 50000, "frequency": "term"})

        # ---------------- classes, students, guardians
        classes = {}
        homerooms = {"7A": "t.navarro", "7B": "t.chea", "8A": "teacher", "8B": "t.aquino", "9A": "t.sun", "9B": "t.kong", "10A": "t.lim", "10B": "t.nov"}
        for o in (7, 8, 9, 10):
            for s in "AB":
                n = "%d%s" % (o, s)
                classes[n] = db.insert(conn, "classes", {"academic_year_id": ays["cur"], "year_level_id": years[o], "name": n,
                                                         "homeroom_teacher_id": teachers[homerooms[n]], "room_id": rooms[n], "capacity": 13})
        names = set()
        students = []
        sn = 0
        for o in (7, 8, 9, 10):
            for s in "AB":
                for k in range(11):
                    while True:
                        fn, ln = R.choice(FIRST), R.choice(LAST)
                        if (fn, ln) not in names:
                            names.add((fn, ln))
                            break
                    sn += 1
                    dob = dt.date(TODAY.year - o - 5, R.randint(1, 12), R.randint(1, 28)).isoformat()
                    sid = db.insert(conn, "students", {"student_number": "STU-%d-%04d" % (start_year - (o - 7), sn), "first_name": fn, "last_name": ln,
                                                       "date_of_birth": dob, "gender": R.choice(["female", "male"]), "year_level_id": years[o], "status": "enrolled",
                                                       "learning_support_needs": "Dyslexia — provide text-to-speech and extra time" if sn % 17 == 0 else None,
                                                       "medical_notes": "Asthma — inhaler in nurse's office" if sn % 23 == 0 else None, "is_demo": 1})
                    students.append({"id": sid, "first": fn, "last": ln, "year": o, "class": "%d%s" % (o, s), "ability": R.gauss(72, 9)})
                    conn.execute("INSERT INTO class_enrollments (class_id, student_id, start_date) VALUES (?,?,?)", (classes["%d%s" % (o, s)], sid, "%d-08-11" % start_year))
                    db.insert(conn, "enrollments", {"student_id": sid, "academic_year_id": ays["cur"], "year_level_id": years[o], "class_id": classes["%d%s" % (o, s)],
                                                    "enrolled_on": "%d-08-11" % start_year})
                    if o >= 8:
                        db.insert(conn, "enrollments", {"student_id": sid, "academic_year_id": ays["prev"], "year_level_id": years[o - 1], "status": "completed",
                                                        "enrolled_on": "%d-08-11" % (start_year - 1)})
        for k in range(12):   # last year's Year 10 cohort, now graduated
            fn, ln = FIRST[k], LAST[(k * 7) % len(LAST)] + "-G"
            sid = db.insert(conn, "students", {"student_number": "STU-%d-%04d" % (start_year - 4, 900 + k), "first_name": fn, "last_name": ln,
                                               "date_of_birth": "%d-03-0%d" % (TODAY.year - 16, k % 9 + 1), "year_level_id": years[10], "status": "graduated", "is_demo": 1})
            db.insert(conn, "enrollments", {"student_id": sid, "academic_year_id": ays["prev"], "year_level_id": years[10], "status": "completed", "enrolled_on": "%d-08-11" % (start_year - 1)})
        # demo learner (Year 8) and a family with two children (Year 8 + Year 10)
        demo_st = next(s for s in students if s["class"] == "8A")
        sib = next(s for s in students if s["class"] == "10A")
        gids = {}
        for i, s in enumerate(students):
            if s is sib:
                continue
            gfn = R.choice(FIRST)
            gid = db.insert(conn, "guardians", {"first_name": gfn, "last_name": s["last"], "email": "family%03d@stratum-demo.invalid" % i, "phone": "+855 12 %06d" % (100000 + i),
                                                "preferred_language": R.choice(["en", "km", "fil"]), "is_demo": 1})
            conn.execute("INSERT INTO student_guardians (student_id, guardian_id, relationship, is_primary, verified, verified_by, verified_at) VALUES (?,?,?,1,1,?,datetime('now'))",
                         (s["id"], gid, R.choice(["mother", "father"]), users["registrar"]))
            gids[s["id"]] = gid
        demo_gid = gids[demo_st["id"]]
        conn.execute("INSERT INTO student_guardians (student_id, guardian_id, relationship, is_primary, verified, verified_by, verified_at) VALUES (?,?,?,1,1,?,datetime('now'))",
                     (sib["id"], demo_gid, "mother", users["registrar"]))
        conn.execute("UPDATE students SET last_name=? WHERE id=?", (demo_st["last"], sib["id"]))
        sib["last"] = demo_st["last"]
        gids[sib["id"]] = demo_gid
        su = db.insert(conn, "users", {"username": "student", "email": None, "display_name": "%s %s" % (demo_st["first"], demo_st["last"]), "password_hash": pw(), "status": "active", "is_demo": 1})
        conn.execute("INSERT INTO user_roles (user_id, role_id) SELECT ?, id FROM roles WHERE key='student'", (su,))
        conn.execute("UPDATE students SET user_id=? WHERE id=?", (su, demo_st["id"]))
        g = db.row(conn, "SELECT * FROM guardians WHERE id=?", (demo_gid,))
        pu = db.insert(conn, "users", {"username": "parent", "email": g["email"], "display_name": "%s %s" % (g["first_name"], g["last_name"]), "password_hash": pw(), "status": "active", "is_demo": 1})
        conn.execute("INSERT INTO user_roles (user_id, role_id) SELECT ?, id FROM roles WHERE key='parent'", (pu,))
        conn.execute("UPDATE guardians SET user_id=? WHERE id=?", (pu, demo_gid))
        users["student"], users["parent"] = su, pu

        # ---------------- teaching assignments
        subj_teachers = {"English": ["t.navarro", "t.chea"], "Mathematics": ["t.aquino", "t.sun"], "Science": ["teacher", "t.kong"],
                         "Humanities": ["t.lim", "t.nov"], "Arts": ["t.diaz"], "Physical Education": ["t.yim"]}
        tas = {}
        for cname, cid in classes.items():
            o = int(cname[:-1])
            for sname, scode, ppw in SUBJECTS:
                ts = subj_teachers[sname]
                t = ts[0] if len(ts) == 1 else ts[(0 if o in (7, 8) else 1)] if sname != "English" else ts[0 if cname.endswith("A") else 1]
                if sname == "Science":
                    t = "teacher" if o in (8, 9) else "t.kong"
                tas[(cname, sname)] = db.insert(conn, "teaching_assignments", {"class_id": cid, "subject_id": subjects[sname], "teacher_id": teachers[t], "periods_per_week": ppw})

        # ---------------- curriculum
        standards = {}
        for sname, scode, _ in SUBJECTS:
            for o in (7, 8, 9, 10):
                for k in range(1, 4):
                    standards[(sname, o, k)] = db.insert(conn, "curriculum_standards", {
                        "framework": "Stratum Demo Framework", "code": "%s.%d.%d" % (scode, o, k), "subject_id": subjects[sname], "year_level_id": years[o],
                        "strand": ["Knowledge & understanding", "Inquiry & application", "Communication & reflection"][k - 1],
                        "description": "Year %d %s standard %d (demonstration)" % (o, sname, k)})
        cur_units, prev_units = {}, {}
        for lab in ("prev", "cur"):
            for o in ((7, 8, 9) if lab == "prev" else (7, 8, 9, 10)):
                for sname, _c, _p in SUBJECTS:
                    owner = conn.execute("SELECT teacher_id FROM teaching_assignments WHERE id=?", (tas[("%dA" % (o if lab == "cur" else o + 1), sname)],)).fetchone()[0]
                    mp = db.insert(conn, "curriculum_maps", {"subject_id": subjects[sname], "year_level_id": years[o], "academic_year_id": ays[lab],
                                                             "title": "%s · Year %d · %s" % (sname, o, "%d–%d" % ((start_year - 1, start_year) if lab == "prev" else (start_year, start_year + 1))),
                                                             "status": "published", "owner_teacher_id": owner})
                    topics = UNIT_TOPICS[sname]
                    plan = [(1, 2), (2, 3)] if lab == "prev" else [(1, 1), (2, 2)]
                    for seq, (tix, term_no) in enumerate(plan):
                        title, q = topics[(o + tix) % 4]
                        cur_unit = (lab == "cur" and seq == 0)
                        complete_design = cur_unit and (o + len(sname)) % 3 != 0
                        u = db.insert(conn, "units", {
                            "curriculum_map_id": mp, "term_id": terms[(lab, term_no)], "sequence": seq + 1, "title": title, "duration_weeks": 8,
                            "approach": "inquiry" if sname not in ("Mathematics",) else "mixed", "inquiry_question": q,
                            "enduring_understanding": "Learners understand that %s." % q.lower().rstrip("?"),
                            "learner_profile": "Mixed-attainment class; 30%% EAL learners; one student with a reading support plan." if complete_design else None,
                            "prior_knowledge": "Builds on Year %d %s." % (o - 1, sname) if complete_design else None,
                            "udl_representation": "Text, diagrams and short video; key vocabulary pre-taught.",
                            "udl_engagement": "Choice of contexts; collaborative inquiry roles." if complete_design else None,
                            "udl_expression": "Written, oral or visual responses.",
                            "differentiation": "Scaffolded templates; extension challenges." if complete_design else None,
                            "feedback_strategy": "Weekly hinge questions and peer feedback using success criteria." if complete_design else None,
                            "status": ("completed" if lab == "prev" else "in_progress" if seq == 0 else "draft"), "owner_teacher_id": owner})
                        for k in range(1, 4):
                            conn.execute("INSERT INTO unit_standards (unit_id, standard_id) VALUES (?,?)", (u, standards[(sname, o, k)]))
                        outs = []
                        for k, (verb, bloom, solo) in enumerate(OUTCOME_TEMPLATES):
                            vague = cur_unit and not complete_design and k == 0
                            outs.append(db.insert(conn, "learning_outcomes", {
                                "unit_id": u, "statement": ("Understand key ideas in %s" % title.lower()) if vague else "%s %s concepts in %s" % (verb.capitalize(), ["core", "key", "competing"][k], title.lower()),
                                "bloom_level": bloom, "solo_level": solo, "success_criteria": "I can %s using evidence." % verb, "standard_id": standards[(sname, o, k + 1)]}))
                        fa = db.insert(conn, "assessments", {"unit_id": u, "title": "%s — checkpoint" % title, "assessment_type": "formative", "method": "Quiz / exit tickets",
                                                             "max_score": 20, "weight": 0.3, "due_date": d(-24) if lab == "cur" else None, "status": "released"})
                        sa = db.insert(conn, "assessments", {"unit_id": u, "title": "%s — performance task" % title, "assessment_type": "summative",
                                                             "method": "Performance task with rubric", "max_score": 100, "weight": 1, "due_date": d(-6) if lab == "cur" else None,
                                                             "status": "released" if lab == "prev" or seq == 0 else "planned"})
                        conn.execute("INSERT INTO assessment_outcomes VALUES (?,?)", (fa, outs[0]))
                        conn.execute("INSERT INTO assessment_outcomes VALUES (?,?)", (sa, outs[1]))
                        if complete_design or lab == "prev":
                            conn.execute("INSERT INTO assessment_outcomes VALUES (?,?)", (sa, outs[2]))
                        db.insert(conn, "resources", {"unit_id": u, "title": "%s — core reading pack" % title, "resource_type": "document", "udl_tags": "text, visual",
                                                      "accessibility_notes": "Dyslexia-friendly font; audio version available" if complete_design else None})
                        if lab == "cur":
                            db.insert(conn, "resources", {"unit_id": u, "title": "%s — explainer video" % title, "url": "https://example.org/demo-video", "resource_type": "video", "udl_tags": "audio, captions"})
                        (cur_units if lab == "cur" else prev_units)[(o, sname, seq)] = {"unit": u, "fa": fa, "sa": sa, "outs": outs, "map": mp, "title": title}
                        # lessons for current unit 1
                        if cur_unit:
                            ta = tas[("%dA" % o, sname)]
                            tid = conn.execute("SELECT teacher_id FROM teaching_assignments WHERE id=?", (ta,)).fetchone()[0]
                            this_week = TODAY - dt.timedelta(days=TODAY.weekday())
                            dates = [weekday_back(15), weekday_back(10), weekday_back(6), weekday_back(2),
                                     (this_week + dt.timedelta(days=3)).isoformat(), (this_week + dt.timedelta(days=4)).isoformat()]
                            for li, ld in enumerate(dates):
                                delivered = ld < TODAY.isoformat()
                                incomplete = (li == 5 and (o + len(sname)) % 2 == 0)
                                full = not incomplete
                                lid = db.insert(conn, "lessons", {
                                    "unit_id": u, "teaching_assignment_id": ta, "title": "%s — lesson %d" % (title, li + 1), "planned_date": ld, "duration_min": 50,
                                    "status": "delivered" if delivered else ("draft" if incomplete else "planned"),
                                    "gain_attention": "Provocation image and question", "inform_objectives": "Share learning intention and success criteria",
                                    "recall_prior": "Retrieval quiz" if full else None, "present_content": "Chunked mini-lesson with diagram",
                                    "guide_learning": "Worked example then faded example" if full else None, "elicit_performance": "Paired practice" if full else None,
                                    "provide_feedback": "Hinge question + verbal feedback" if full else None, "assess_performance": "Exit ticket" if full else None,
                                    "enhance_transfer": "Connect to real-world context" if full else None,
                                    "reflection": "Most students met the intention; revisit misconception next lesson." if delivered else None, "author_teacher_id": tid})
                                if li < 5 or not incomplete:
                                    conn.execute("INSERT INTO lesson_outcomes VALUES (?,?)", (lid, outs[min(li // 2, 2)] if complete_design else outs[min(li // 3, 1)]))

        # ---------------- grades (history + current)
        decliners = set(s["id"] for s in R.sample([s for s in students if s["year"] >= 8 and s is not demo_st], 6))
        decliners.add(demo_st["id"])
        for s in students:
            for sname, _c, _p in SUBJECTS:
                off = {"Mathematics": -3, "Science": -1, "English": 1, "Arts": 5, "Physical Education": 6, "Humanities": 0}[sname]
                base = s["ability"] + off
                periods = []
                if s["year"] >= 8:
                    periods += [("prev", prev_units[(s["year"] - 1, sname, 0)]["sa"], terms[("prev", 2)]),
                                ("prev", prev_units[(s["year"] - 1, sname, 1)]["sa"], terms[("prev", 3)])]
                periods.append(("cur", cur_units[(s["year"], sname, 0)]["sa"], terms[("cur", 1)]))
                for i, (_lab, aid, tid) in enumerate(periods):
                    if s["id"] in decliners and len(periods) == 3:
                        sc = base + 10 - 9 * i + R.uniform(-1, 1)
                    else:
                        sc = base + R.uniform(-6, 6) + i * 0.8
                    db.insert(conn, "grades", {"assessment_id": aid, "student_id": s["id"], "term_id": tid, "score": round(max(15, min(99, sc)), 1),
                                               "feedback": "Clear reasoning; next step: justify with more evidence." if sc >= 70 else "Revisit the worked examples and act on the success criteria.",
                                               "released": 1, "graded_by": users["teacher"]})
                fa = cur_units[(s["year"], sname, 0)]["fa"]
                db.insert(conn, "grades", {"assessment_id": fa, "student_id": s["id"], "term_id": terms[("cur", 1)], "score": round(max(4, min(20, base / 5 + R.uniform(-2, 2))), 1),
                                           "released": 1, "graded_by": users["teacher"]})

        # ---------------- attendance (last 15 school days; today partially recorded)
        absentees = set(s["id"] for s in R.sample(students, 5)) | {demo_st["id"]}
        for back in range(15, -1, -1):
            day = TODAY if back == 0 else dt.date.fromisoformat(weekday_back(back))
            if day.weekday() >= 5:
                continue
            for s in students:
                if back == 0 and s["class"][-1] == "B":
                    continue   # today's B classes not yet taken → teacher to-do
                if s["id"] in absentees and back in (1, 3, 4, 7) and s["id"] != demo_st["id"]:
                    st = "absent"
                elif s["id"] == demo_st["id"] and back in (2, 6):
                    st = "absent"
                else:
                    r = R.random()
                    st = "present" if r > 0.06 else "late" if r > 0.025 else "absent"
                db.insert(conn, "attendance_records", {"student_id": s["id"], "class_id": classes[s["class"]], "date": day.isoformat(), "status": st,
                                                       "recorded_by": users[homerooms[s["class"]]]})

        # ---------------- pastoral
        for s in R.sample(students, 6):
            db.insert(conn, "behavior_records", {"student_id": s["id"], "kind": R.choice(["positive", "positive", "observation", "concern"]), "date": d(-R.randint(1, 20)),
                                                 "description": R.choice(["Excellent collaboration in group inquiry", "Helped a new student settle in", "Repeated disruption during practical work",
                                                                          "Observed difficulty decoding longer texts"]), "recorded_by": users["teacher"]})
        db.insert(conn, "support_referrals", {"student_id": students[16]["id"], "referral_type": "learning_support", "reason": "Reading fluency below expected; requests assessment.",
                                              "status": "open", "referred_by": users["t.navarro"]})
        db.insert(conn, "support_referrals", {"student_id": students[40]["id"], "referral_type": "counseling", "reason": "Peer friendship difficulties.", "status": "in_progress",
                                              "referred_by": users["t.lim"], "assigned_employee_id": emps["counselor"]})
        db.insert(conn, "health_visits", {"student_id": demo_st["id"], "visit_at": d(-5) + " 10:15:00", "reason": "Headache", "action": "Rest 20 minutes; returned to class", "guardian_notified": 1, "recorded_by": users["nurse"]})
        for i, (cat, risk, summ) in enumerate([("Wellbeing", "medium", "Student disclosed anxiety about home situation to homeroom teacher (fictional demo case)."),
                                               ("Attendance & welfare", "high", "Pattern of absences with unexplained injuries noted (fictional demo case).")]):
            db.insert(conn, "safeguarding_cases", {"case_number": "SG-%d-%04d" % (TODAY.year, i + 1), "student_id": students[30 + i * 20]["id"], "category": cat, "summary": summ,
                                                   "risk_level": risk, "status": "open" if i else "monitoring", "reported_by": users["t.lim"],
                                                   "assigned_dsl_user_id": users["safeguarding"], "next_action_due": d(1 + i)})

        # ---------------- assignments & submissions & portfolio
        for (cname, sname), ta in tas.items():
            o = int(cname[:-1])
            cu = cur_units[(o, sname, 0)]
            aid = db.insert(conn, "assignments", {"teaching_assignment_id": ta, "title": "%s — reflection task" % cu["title"], "kind": "homework",
                                                  "instructions": "Write a short reflection connecting this week's learning to the inquiry question.", "due_date": d(R.choice([2, 4, 6])),
                                                  "status": "published", "created_by": users["teacher"]})
            if cname == demo_st["class"] and sname == "Science":
                db.insert(conn, "assignments", {"teaching_assignment_id": ta, "title": "Forces investigation write-up", "kind": "task", "instructions": "Use the lab template.",
                                                "due_date": d(9), "status": "published", "created_by": users["teacher"]})
            for s in [x for x in students if x["class"] == cname][:4]:
                db.insert(conn, "submissions", {"assignment_id": aid, "student_id": s["id"], "content": "My reflection on %s… (demo)" % cu["title"].lower(),
                                                "teacher_feedback": "Good link to the inquiry question." if s["id"] % 2 else None})
        for t, refl, sa in [("Model of balanced forces", "I learned to represent forces with arrows; next I want to explain friction better.", "developing"),
                            ("Persuasive speech recording", "My evidence was stronger this time because I used two sources.", "proficient")]:
            db.insert(conn, "portfolio_entries", {"student_id": demo_st["id"], "title": t, "reflection": refl, "self_assessment": sa, "visibility": "family",
                                                  "teacher_comment": "Great reflection — keep going!", "outcome_id": cur_units[(8, "Science", 0)]["outs"][0]})
        db.insert(conn, "portfolio_entries", {"student_id": demo_st["id"], "title": "Private goals", "reflection": "Practise retrieval every Tuesday.", "visibility": "private"})

        # ---------------- billing
        for s in students:
            gid = gids[s["id"]]
            db.insert(conn, "billing_profiles", {"student_id": s["id"], "payer_guardian_id": gid, "fee_structure_id": fees[("cur", s["year"])]})
            amt = db.scalar(conn, "SELECT amount_cents FROM fee_structures WHERE id=?", (fees[("cur", s["year"])],))
            inv = db.insert(conn, "invoices", {"invoice_number": "INV-%d-T1-%04d" % (start_year, s["id"]), "student_id": s["id"], "guardian_id": gid,
                                               "description": "Tuition — Term 1", "amount_cents": amt, "due_date": "%d-09-15" % start_year, "issued_at": "%d-08-15 09:00:00" % start_year})
            r = R.random()
            paid = amt if r > 0.12 else (amt // 2 if r > 0.05 else 0)
            if paid:
                db.insert(conn, "payments", {"direction": "incoming", "invoice_id": inv, "amount_cents": paid, "method": R.choice(["bank_transfer", "aba_pay", "gcash", "card"]),
                                             "reference": "DEMO-%d" % inv, "paid_on": "%d-09-%02d" % (start_year, R.randint(1, 20)), "recorded_by": users["finance"]})
                conn.execute("UPDATE invoices SET paid_cents=?, status=? WHERE id=?", (paid, "paid" if paid == amt else "partially_paid", inv))
            db.insert(conn, "invoices", {"invoice_number": "INV-%d-T2-%04d" % (start_year, s["id"]), "student_id": s["id"], "guardian_id": gid,
                                         "description": "Tuition — Term 2", "amount_cents": amt, "due_date": "%d-01-15" % (start_year + 1)})

        # ---------------- procurement master data
        sups = {}
        for n, cat, rating, ot in [("Mekong Lab Supplies (demo)", "Science equipment", 4.6, 96), ("Angkor Office Mart (demo)", "Stationery", 4.1, 88),
                                   ("Manila EdTech Trading (demo)", "IT equipment", 3.8, 79), ("Capital Sports Co. (demo)", "Sports", 4.3, 91),
                                   ("Riverside Printing (demo)", "Printing", 3.5, 72)]:
            sups[n] = db.insert(conn, "suppliers", {"name": n, "category": cat, "rating": rating, "on_time_delivery_pct": ot, "contact_email": "sales@%s.invalid" % n.split()[0].lower(), "status": "active"})
        inv_items = {}
        for sku, n, cat, q, rl in [("SCI-BEAK-250", "Beakers 250 ml", "Science", 18, 30), ("SCI-GLOVE-M", "Nitrile gloves (M, box)", "Science", 6, 10),
                                   ("STA-A4-REAM", "A4 paper ream", "Stationery", 140, 50), ("STA-WB-MARK", "Whiteboard markers (box)", "Stationery", 8, 15),
                                   ("PE-BALL-FB", "Football", "Sports", 22, 10), ("IT-HDMI-2M", "HDMI cable 2 m", "IT", 12, 5), ("ART-ACRYL", "Acrylic paint set", "Arts", 4, 8),
                                   ("LIB-BOOK-YA", "Young-adult fiction titles", "Library", 320, 50)]:
            inv_items[sku] = db.insert(conn, "inventory_items", {"sku": sku, "name": n, "category": cat, "quantity": q, "reorder_level": rl, "unit": "each"})
        for tag, n, cat, cost, room in [("AST-0001", "Interactive display 75\"", "AV", 280000, "Room 8A"), ("AST-0002", "Microscope set (12)", "Science", 190000, "Science Lab 1"),
                                        ("AST-0003", "Laptop cart (24)", "IT", 1440000, "Library")]:
            db.insert(conn, "assets", {"asset_tag": tag, "name": n, "category": cat, "purchase_cost_cents": cost, "acquired_on": d(-400), "status": "in_service", "room_id": rooms.get(room)})

        # ---------------- comms, events, meetings, consent, tickets
        for title, aud, st in [("Welcome back to Term 1", "all", "sent"), ("Parent–teacher conferences next week", "parents", "sent"),
                               ("Staff PD day: assessment for learning", "staff", "sent"), ("Year 8 field trip to the National Museum", "parents", "pending_approval")]:
            db.insert(conn, "communications", {"comm_type": "announcement", "audience": aud, "title": title, "body": "%s. Details in the calendar. (demonstration)" % title,
                                               "status": st, "author_user_id": users["studentaffairs"], "approved_by": users["principal"] if st == "sent" else None,
                                               "sent_at": d(-R.randint(2, 30)) if st == "sent" else None})
        db.insert(conn, "communications", {"comm_type": "newsletter", "audience": "parents", "title": "December newsletter (draft)", "body": "Draft newsletter body.", "status": "draft", "author_user_id": users["teacher"]})
        for title, et, days, loc, aud in [("Parent–teacher conferences", "meeting", 6, "Classrooms", "parents"), ("Term 1 examinations begin", "exam", 9, "Hall", "all"),
                                          ("Year 8 field trip", "trip", 12, "National Museum", "all"), ("Winter break begins", "holiday", 17, None, "all"),
                                          ("Staff PD day", "meeting", 4, "Library", "staff")]:
            db.insert(conn, "school_events", {"title": title, "event_type": et, "starts_at": d(days) + " 08:00", "location": loc, "audience": aud, "created_by": users["frontdesk"]})
        for k in range(6):
            db.insert(conn, "meeting_slots", {"teacher_id": teachers["teacher"], "starts_at": d(6) + " %02d:%02d" % (14 + k // 4, (k % 4) * 15), "duration_min": 15, "location": "Room 8A"})
        db.insert(conn, "consent_forms", {"title": "Year 8 field trip to the National Museum", "description": "Permission for the day trip; transport by school bus.", "due_date": d(8),
                                          "year_level_id": years[8], "created_by": users["studentaffairs"]})
        db.insert(conn, "messages", {"sender_user_id": users["teacher"], "recipient_user_id": users["parent"], "subject": "Great progress in Science",
                                     "body": "%s presented their forces model confidently today. (demonstration message)" % demo_st["first"], "student_id": demo_st["id"]})
        db.insert(conn, "messages", {"sender_user_id": users["studentaffairs"], "recipient_user_id": users["teacher"], "subject": "Attendance check-in",
                                     "body": "Could you confirm Friday's register for 8A?"})
        db.insert(conn, "maintenance_requests", {"room_id": rooms["Science Lab 2"], "title": "Fume cupboard fan noisy", "priority": "high", "status": "open", "reported_by": users["t.kong"]})
        db.insert(conn, "it_tickets", {"title": "Projector in Room 9B not detected", "category": "support", "priority": "normal", "requester_user_id": users["t.sun"]})

    # ================= workflows through the real engine (each in its own transaction)
    C = lambda un: load_context(conn, users[un])

    def step(iid, data=None, as_=None, decision=None):
        s = db.row(conn, "SELECT * FROM workflow_steps WHERE instance_id=? AND status='active'", (iid,))
        payload = dict(data or {})
        if decision:
            payload.update({"decision": decision, "confirm": True, "comment": "Demo decision"})
        return engine.complete_step(conn, C(as_), s["id"], payload, via="ui")

    # --- Admissions (A)
    ay_cur = db.scalar(conn, "SELECT id FROM academic_years WHERE is_current=1")
    y = {o: db.scalar(conn, "SELECT id FROM year_levels WHERE ordinal=?", (o,)) for o in (7, 8, 9, 10)}
    apps = [("Nimol", "Chhay", 7, "Chhay", "Sopheak", 6), ("Isabela", "Lagman", 8, "Lagman", "Teresa", 4), ("Ratanak", "Sor", 9, "Sor", "Vichet", 3),
            ("Mika", "Dela Rosa", 7, "Dela Rosa", "Carla", 2), ("Bunthoeun", "Hok", 10, "Hok", "Sreyleak", 1), ("Andrei", "Pascual", 8, "Pascual", "Marites", 0)]
    for i, (fn, ln, o, gl, gf, stage) in enumerate(apps):
        inq = db.insert(conn, "admission_inquiries", {"family_name": gl, "contact_email": "applicant%d@stratum-demo.invalid" % i, "year_level_id": y[o],
                                                      "source": R.choice(["Website", "Referral", "Open day"]), "status": "contacted"})
        rec = create_record(conn, C("admissions"), "admission_applications", {
            "applicant_first_name": fn, "applicant_last_name": ln, "date_of_birth": dt.date(TODAY.year - o - 5, 5, 10 + i).isoformat(), "year_level_id": y[o],
            "academic_year_id": ay_cur, "guardian_first_name": gf, "guardian_last_name": gl, "guardian_email": "applicant%d@stratum-demo.invalid" % i,
            "relationship": "mother", "previous_school": "Demo Primary School", "inquiry_id": inq,
            "learning_support_needs": "Speech and language support" if i == 0 else None})
        iid = rec["workflow_instance_id"]
        seq = [({"documents_complete": True}, "admissions", None), ({"assessment_date": d(-10 + i), "interview_date": d(-9 + i)}, "admissions", None),
               ({"evaluation_score": 78 - i * 3, "evaluation_notes": "Curious and articulate (demo)."}, "admissions", None),
               ({}, "principal", "approve"), ({"amount_cents": 50000, "reference": "DEP-%d" % i, "method": "aba_pay"}, "finance", None),
               ({"start_date": d(7)}, "registrar", None)]
        for data, who, dec in seq[:stage]:
            step(iid, data, who, dec)
    # one extra inquiry still new
    db.insert(conn, "admission_inquiries", {"family_name": "Ventura", "contact_email": "ventura@stratum-demo.invalid", "year_level_id": y[7], "source": "Website", "status": "new"})

    # --- Recruitment (B): one in shortlisting, one awaiting finance budget check
    out = engine.start(conn, C("teacher"), "recruitment", {"title": "Science Teacher (Chemistry)", "department_id": db.scalar(conn, "SELECT id FROM departments WHERE code='SCI'"),
                                                            "budgeted_salary_cents": 2800000, "justification": "Enrollment growth in Years 9–10 science (demo)."}, via="ui")
    iid = out["instance"]["id"]
    step(iid, {}, "finance", "approve")
    step(iid, {}, "principal", "approve")
    step(iid, {"job_description": "Teach chemistry-focused science across Years 9–10 using inquiry and UDL. (demo)"}, "hr")
    step(iid, {"closing_date": d(10), "channels": "School website, regional job board"}, "hr")
    pos = out["instance"]["subject_id"]
    for nm, em, st, refs, creds, fb in [("Arjun Mehta", "arjun.mehta@candidate.invalid", "interview", 1, 1, "Strong practical demo lesson."),
                                         ("Lea Fernandez", "lea.fernandez@candidate.invalid", "shortlisted", 0, 1, None),
                                         ("Tola Sim", "tola.sim@candidate.invalid", "received", 0, 0, None)]:
        db.insert(conn, "recruitment_applications", {"position_id": pos, "candidate_name": nm, "candidate_email": em, "status": st, "references_verified": refs,
                                                     "credentials_verified": creds, "interview_feedback": fb, "cv_summary": "Fictional candidate profile.", "score": 8 if fb else None})
    engine.start(conn, C("vp"), "recruitment", {"title": "PE Teaching Assistant", "department_id": db.scalar(conn, "SELECT id FROM departments WHERE code='PE'"),
                                                   "budgeted_salary_cents": 1200000, "justification": "Support for growing after-school sports programme (demo)."}, via="ui")

    # --- Procurement (C) at various stages
    def pr(who, title, items, stages, cat="resources", supplier=None):
        o = engine.start(conn, C(who), "procurement", {"title": title, "justification": "Demonstration purchase request.", "items": items, "budget_category": cat}, via="ui")
        i = o["instance"]["id"]
        total = sum(it["quantity"] * it["unit_cost_cents"] for it in items)
        major = total >= config.procurement_major_threshold_cents
        plan = [({"supplier_id": supplier or sups["Mekong Lab Supplies (demo)"]}, "procurement", None), ({}, "finance", "approve"),
                ({}, "director" if major else "principal", "approve"), ({"expected_delivery": d(5)}, "procurement", "approve"),
                ({"complete": True, "notes": "All items checked"}, "facilities", None), ({"invoice_ref": "SUP-INV-%d" % i, "amount_cents": total}, "finance", None),
                ({"method": "bank_transfer", "reference": "PAY-%d" % i}, "finance2", "approve")]
        for data, w, dec in plan[:stages]:
            step(i, data, w, dec)
        return i
    pr("teacher", "Replacement beakers and gloves", [{"description": "Beakers 250 ml", "quantity": 40, "unit_cost_cents": 350, "inventory_item_id": inv_items["SCI-BEAK-250"]},
                                                     {"description": "Nitrile gloves (M, box)", "quantity": 10, "unit_cost_cents": 900, "inventory_item_id": inv_items["SCI-GLOVE-M"]}], 7)
    pr("t.navarro", "Class novels for Year 9", [{"description": "Class set of novels", "quantity": 26, "unit_cost_cents": 1200}], 1, supplier=sups["Angkor Office Mart (demo)"])
    pr("t.aquino", "Graphing calculators", [{"description": "Graphing calculator", "quantity": 12, "unit_cost_cents": 6500}], 2, supplier=sups["Manila EdTech Trading (demo)"])
    pr("teacher", "Data-logging sensor kits", [{"description": "Sensor kit", "quantity": 8, "unit_cost_cents": 32000}], 2, cat="resources")
    pr("t.yim", "Footballs and cones", [{"description": "Football", "quantity": 15, "unit_cost_cents": 1800, "inventory_item_id": inv_items["PE-BALL-FB"]}], 4, supplier=sups["Capital Sports Co. (demo)"])
    pr("t.diaz", "Acrylic paint sets", [{"description": "Acrylic paint set", "quantity": 20, "unit_cost_cents": 1500, "inventory_item_id": inv_items["ART-ACRYL"]}], 0, supplier=sups["Angkor Office Mart (demo)"])

    # --- Payroll (E): previous months disbursed, last month awaiting director approval
    first_month = dt.date(start_year, 8, 1)
    m = first_month
    months = []
    while m < TODAY.replace(day=1):
        months.append(m.strftime("%Y-%m"))
        m = (m + dt.timedelta(days=32)).replace(day=1)
    for k, period in enumerate(months):
        o = engine.start(conn, C("finance"), "payroll", {"period": period}, via="ui")
        i = o["instance"]["id"]
        step(i, {"checks_confirmed": True}, "finance2")
        if k < len(months) - 1:
            step(i, {}, "director", "approve")
            step(i, {"reference": "BATCH-%s" % period}, "finance", "approve")
            conn.execute("UPDATE payments SET paid_on=? WHERE payroll_run_id=(SELECT id FROM payroll_runs WHERE period=?)", (period + "-25", period))

    # --- Intervention (D) for the demo learner
    o = engine.start(conn, C("teacher"), "intervention", {"student_id": demo_st["id"], "subject_id": subjects["Science"],
                                                          "concern": "Summative scores have fallen across the last two reporting periods; two recent absences."}, via="ui")
    step(o["instance"]["id"], {"recommendation": "Weekly small-group retrieval practice; check-in with homeroom teacher; review in 3 weeks."}, "coordinator")

    # --- Agents: attendance scan; timetable generation & publish
    scan_attendance_patterns(conn, agent="student_affairs")
    tt = timetable.generate(conn, None, publish=False, actor_agent="timetable")
    with db.tx(conn):
        ay = db.scalar(conn, "SELECT id FROM academic_years WHERE is_current=1")
        conn.execute("DELETE FROM timetable_entries WHERE academic_year_id=? AND status='published'", (ay,))
        conn.execute("UPDATE timetable_entries SET status='published' WHERE academic_year_id=? AND status='draft'", (ay,))

    write_credentials(password)
    return {"password": password, "timetable": tt}


def write_credentials(password):
    config.data_dir.mkdir(parents=True, exist_ok=True)
    p = config.data_dir / "DEMO_CREDENTIALS.local.txt"
    lines = ["Stratum — DEMONSTRATION accounts (fictional people). Do not use in production.", "",
             "Password for every demo account: %s" % password, "", "Usernames:"]
    lines += ["  %-15s %s" % (s[0], ", ".join(s[5])) for s in STAFF] + ["  %-15s student" % "student", "  %-15s parent (two children)" % "parent"]
    p.write_text("\n".join(lines) + "\n")
    try:
        p.chmod(0o600)
    except OSError:
        pass
    return p
