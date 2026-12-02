"""Roles, permissions and the per-request security context.

Design rules
* Least privilege: no role holds every permission. Super Administrator configures the platform but
  does NOT receive safeguarding, payroll-approval, contract or hiring powers.
* Segregation of duties is enforced in the workflow engine (preparer != approver etc.).
* High-impact permissions always require explicit confirmation and are audited.
"""
from . import db

# key, name, category, privileged, description
ROLES = [
    ("super_admin", "Super Administrator", "administration", 1, "Configures the platform, users and integrations. No automatic access to safeguarding, payroll detail or contracts."),
    ("director", "School Director", "leadership", 1, "Executive authority: final approvals for hiring, payroll, major purchases."),
    ("principal", "Principal", "leadership", 1, "Academic and operational leadership; admissions decisions; standard approvals."),
    ("vice_principal", "Vice Principal", "leadership", 1, "Deputises for the principal; student affairs and timetable oversight."),
    ("academic_coordinator", "Academic Coordinator", "academic", 0, "Owns curriculum quality, alignment and academic interventions."),
    ("head_of_department", "Head of Department", "academic", 0, "Leads a department: curriculum, staffing requests, purchase requests."),
    ("teacher", "Teacher", "academic", 0, "Plans, teaches and assesses assigned classes."),
    ("teaching_assistant", "Teaching Assistant", "support", 0, "Supports classes; records attendance and observations."),
    ("counselor", "Counselor", "student_services", 0, "Pastoral and counseling support; referrals."),
    ("admissions_officer", "Admissions Officer", "administration", 0, "Runs the admissions pipeline up to the decision."),
    ("registrar", "Registrar", "administration", 0, "Owns official student records and enrollment confirmation."),
    ("student_affairs_officer", "Student Affairs Officer", "student_services", 0, "Attendance, welfare, behavior and interventions."),
    ("safeguarding_lead", "Safeguarding Lead", "student_services", 1, "Designated Safeguarding Lead: restricted case records."),
    ("nurse", "School Nurse", "student_services", 0, "Health visits and medical notes."),
    ("hr_officer", "HR Officer", "administration", 1, "Recruitment and employee lifecycle. Cannot alter payroll payments."),
    ("finance_officer", "Finance Officer", "administration", 1, "Billing, budgets, invoice verification, payroll preparation."),
    ("procurement_officer", "Procurement Officer", "administration", 0, "Requisitions, suppliers, purchase orders, inventory."),
    ("facilities_manager", "Facilities Manager", "operations", 0, "Rooms, maintenance, goods receiving, assets."),
    ("it_admin", "IT Administrator", "operations", 1, "Accounts, access, backups, system health, audit review."),
    ("it_support", "IT Support", "support", 0, "Technical support tickets."),
    ("librarian", "Librarian", "support", 0, "Library resources and learning materials."),
    ("maintenance", "Maintenance Staff", "support", 0, "Maintenance requests."),
    ("security", "Security Staff", "support", 0, "Campus events and visitor-related notices."),
    ("admin_assistant", "Administrative Assistant", "support", 0, "Front office: inquiries, events, messages."),
    ("student", "Student", "learner", 0, "Personal learning environment."),
    ("parent", "Parent / Guardian", "family", 0, "Access to verified linked children only."),
]
ROLE_KEYS = [r[0] for r in ROLES]
LEADERSHIP = ["director", "principal", "vice_principal"]
ACADEMIC_LEADS = ["academic_coordinator", "head_of_department"]
TEACHING = ["teacher", "teaching_assistant"]
NON_STAFF = ["student", "parent"]
STAFF = [r for r in ROLE_KEYS if r not in NON_STAFF]
EXEC = ["super_admin"] + LEADERSHIP

# code: (module, description, high_impact, roles)
PERMISSIONS = {
    # dashboards / reports
    "dashboard.executive": ("reports", "View the school executive dashboard", 0, LEADERSHIP),
    "reports.academic": ("reports", "Academic performance & attendance reports", 0, LEADERSHIP + ACADEMIC_LEADS + ["student_affairs_officer", "registrar"]),
    "reports.enrollment": ("reports", "Enrollment & admissions reports", 0, LEADERSHIP + ["admissions_officer", "registrar", "finance_officer"]),
    "reports.finance": ("reports", "Financial summaries", 0, ["director", "principal", "finance_officer"]),
    "reports.hr": ("reports", "HR & workforce reports", 0, ["director", "principal", "hr_officer"]),
    "reports.operations": ("reports", "Procurement, inventory & operations reports", 0, LEADERSHIP + ["procurement_officer", "facilities_manager", "finance_officer"]),
    "terminal.use": ("terminal", "Use the command terminal", 0, STAFF),
    # academics
    "academics.plan": ("academics", "Plan units, lessons and assessments", 0, ["teacher"] + ACADEMIC_LEADS),
    "academics.curriculum.manage": ("academics", "Manage curriculum maps and standards", 0, ACADEMIC_LEADS + ["principal"]),
    "academics.grade": ("academics", "Record grades and feedback", 0, ["teacher"] + ACADEMIC_LEADS),
    "attendance.take": ("academics", "Take class attendance", 0, ["teacher", "teaching_assistant", "student_affairs_officer"]),
    "intervention.raise": ("student_affairs", "Raise an academic concern", 0, ["teacher", "teaching_assistant", "counselor"] + ACADEMIC_LEADS),
    "intervention.review": ("student_affairs", "Review concerns and recommend interventions", 0, ["academic_coordinator", "head_of_department", "vice_principal"]),
    "intervention.assign": ("student_affairs", "Assign intervention owners and review dates", 0, ["student_affairs_officer", "vice_principal", "counselor"]),
    "intervention.monitor": ("student_affairs", "Record intervention progress", 0, ["student_affairs_officer", "counselor", "teacher", "academic_coordinator"]),
    "studentaffairs.discipline.decide": ("student_affairs", "Make disciplinary decisions", 1, ["principal", "vice_principal"]),
    # admissions
    "admissions.process": ("admissions", "Process applications (verify, schedule, evaluate, offer)", 0, ["admissions_officer"]),
    "admissions.decide": ("admissions", "Make admissions decisions", 1, ["principal", "director"]),
    "admissions.enroll": ("admissions", "Confirm enrollment and create student records", 0, ["registrar"]),
    # HR
    "staffing.request": ("hr", "Submit staffing requests", 0, ["head_of_department", "principal", "vice_principal"]),
    "hr.recruit": ("hr", "Run recruitment (vacancies, applicants, interviews, checks)", 0, ["hr_officer"]),
    "hr.position.approve": ("hr", "Approve new positions", 1, ["director", "principal"]),
    "hr.hire.decide": ("hr", "Make hiring decisions", 1, ["director", "principal"]),
    "hr.contract.issue": ("hr", "Issue employment contracts", 1, ["director"]),
    "hr.leave.approve": ("hr", "Approve leave", 0, ["hr_officer", "principal", "vice_principal"]),
    # finance
    "finance.budget.validate": ("finance", "Validate and reserve budget", 0, ["finance_officer"]),
    "finance.billing": ("finance", "Manage billing and record incoming payments", 0, ["finance_officer"]),
    "finance.invoice.verify": ("finance", "Verify supplier invoices (3-way match)", 0, ["finance_officer"]),
    "finance.payment.execute": ("finance", "Record outgoing payments", 1, ["finance_officer"]),
    "finance.payroll.prepare": ("finance", "Prepare and review payroll", 0, ["finance_officer"]),
    "finance.payroll.approve": ("finance", "Approve payroll", 1, ["director"]),
    "finance.payroll.disburse": ("finance", "Record payroll disbursement", 1, ["finance_officer"]),
    # procurement
    "procurement.request": ("procurement", "Raise purchase requests", 0, ["teacher", "head_of_department", "librarian", "facilities_manager", "it_admin", "principal", "academic_coordinator", "nurse"]),
    "procurement.review": ("procurement", "Review requisitions and quotes", 0, ["procurement_officer"]),
    "procurement.approve.standard": ("procurement", "Approve purchases below the major threshold", 1, ["principal", "vice_principal", "director"]),
    "procurement.approve.major": ("procurement", "Approve purchases at/above the major threshold", 1, ["director"]),
    "procurement.order": ("procurement", "Issue purchase orders (purchase commitment)", 1, ["procurement_officer"]),
    "inventory.receive": ("procurement", "Record goods received", 0, ["facilities_manager", "procurement_officer", "librarian"]),
    # safeguarding
    "safeguarding.report": ("safeguarding", "Report a safeguarding concern", 0, STAFF),
    "safeguarding.manage": ("safeguarding", "Manage restricted safeguarding cases", 0, ["safeguarding_lead"]),
    "safeguarding.close": ("safeguarding", "Close safeguarding cases", 1, ["safeguarding_lead"]),
    # communications
    "comms.draft": ("communications", "Draft communications", 0, STAFF),
    "comms.approve": ("communications", "Approve and send communications", 0, LEADERSHIP + ["student_affairs_officer"]),
    # timetable
    "timetable.manage": ("operations", "Generate and publish timetables", 0, ["vice_principal", "academic_coordinator"]),
    # IT
    "it.users.manage": ("it", "Provision accounts and reset access", 0, ["it_admin", "super_admin"]),
    "it.privileges.change": ("it", "Change account roles/privileges", 1, ["super_admin"]),
    "it.audit.read": ("it", "Read audit logs", 0, ["it_admin", "super_admin", "director"]),
    "it.backup": ("it", "Create backups and exports", 0, ["it_admin", "super_admin"]),
    "it.system": ("it", "View system health and integrations", 0, ["it_admin", "super_admin", "it_support"]),
    "lxd.test": ("lxd", "Run LXD controlled manual tests and submit tester feedback", 0, ["teacher", "head_of_department", "academic_coordinator", "principal", "vice_principal"]),
    "lxd.release.manage": ("lxd", "Act as LXD release owner: distribution settings, checksum verification, feedback review", 0, ["academic_coordinator", "principal"]),
    "students.archive": ("students", "Archive (soft-delete) student records", 1, ["registrar"]),
}

# Agent tool permissions: one per agent, invoked on behalf of the calling user.
AGENT_PERMS = {
    "agent.academic": ["teacher"] + ACADEMIC_LEADS + LEADERSHIP,
    "agent.lxd": ["teacher"] + ACADEMIC_LEADS + ["principal", "vice_principal"],
    "agent.teacher": ["teacher", "teaching_assistant"] + ACADEMIC_LEADS,
    "agent.student": ["student"],
    "agent.admissions": ["admissions_officer", "registrar"] + LEADERSHIP,
    "agent.student_affairs": ["student_affairs_officer", "counselor", "vice_principal", "principal"],
    "agent.hr": ["hr_officer", "director", "principal"],
    "agent.finance": ["finance_officer", "director", "principal"],
    "agent.procurement": ["procurement_officer", "finance_officer", "facilities_manager", "director", "head_of_department"],
    "agent.timetable": ["vice_principal", "academic_coordinator", "principal", "teacher"],
    "agent.communications": STAFF,
    "agent.safeguarding": ["safeguarding_lead"],
    "agent.reporting": LEADERSHIP + ACADEMIC_LEADS + ["finance_officer", "hr_officer", "registrar", "admissions_officer", "procurement_officer"],
    "agent.it": ["it_admin", "super_admin"],
}
for _code, _roles in AGENT_PERMS.items():
    PERMISSIONS[_code] = ("agents", "Use the %s agent" % _code.split(".")[1].replace("_", " "), 0, _roles)

PRIVILEGED_ROLES = {r[0] for r in ROLES if r[3]}


def sync(conn):
    """Idempotently write role/permission definitions to the database."""
    with db.tx(conn):
        for key, name, cat, priv, desc in ROLES:
            conn.execute(
                "INSERT INTO roles (key,name,category,is_privileged,description) VALUES (?,?,?,?,?) "
                "ON CONFLICT(key) DO UPDATE SET name=excluded.name, category=excluded.category, "
                "is_privileged=excluded.is_privileged, description=excluded.description",
                (key, name, cat, priv, desc))
        for code, (module, desc, hi, _roles) in PERMISSIONS.items():
            conn.execute(
                "INSERT INTO permissions (code,module,description,high_impact) VALUES (?,?,?,?) "
                "ON CONFLICT(code) DO UPDATE SET module=excluded.module, description=excluded.description, high_impact=excluded.high_impact",
                (code, module, desc, hi))
        conn.execute("DELETE FROM role_permissions")
        for code, (_m, _d, _h, roles) in PERMISSIONS.items():
            for rk in roles:
                conn.execute(
                    "INSERT OR IGNORE INTO role_permissions (role_id, permission_id) "
                    "SELECT r.id, p.id FROM roles r, permissions p WHERE r.key=? AND p.code=?", (rk, code))


def is_high_impact(code):
    p = PERMISSIONS.get(code)
    return bool(p and p[2])


class Context:
    """Who is acting. Built once per request from the session."""

    def __init__(self, user_id, username, display_name, roles, perms, student_id=None, guardian_id=None,
                 employee_id=None, teacher_id=None, department_id=None, ip=None, mfa_verified=False):
        self.user_id = user_id
        self.username = username
        self.display_name = display_name
        self.roles = set(roles)
        self.perms = set(perms)
        self.student_id = student_id
        self.guardian_id = guardian_id
        self.employee_id = employee_id
        self.teacher_id = teacher_id
        self.department_id = department_id
        self.ip = ip
        self.mfa_verified = mfa_verified

    def can(self, perm):
        return perm in self.perms

    def has_any(self, roles):
        return bool(self.roles.intersection(roles))

    @property
    def privileged(self):
        return bool(self.roles & PRIVILEGED_ROLES)

    def public(self):
        return {
            "id": self.user_id, "username": self.username, "display_name": self.display_name,
            "roles": sorted(self.roles), "permissions": sorted(self.perms),
            "student_id": self.student_id, "guardian_id": self.guardian_id,
            "employee_id": self.employee_id, "teacher_id": self.teacher_id,
            "department_id": self.department_id, "privileged": self.privileged,
        }


def load_context(conn, user_id, ip=None, mfa_verified=False):
    u = db.row(conn, "SELECT id, username, display_name, status FROM users WHERE id=?", (user_id,))
    if not u or u["status"] != "active":
        return None
    roles = [r["key"] for r in db.rows(conn, "SELECT r.key FROM user_roles ur JOIN roles r ON r.id=ur.role_id WHERE ur.user_id=?", (user_id,))]
    perms = [r["code"] for r in db.rows(conn,
        "SELECT DISTINCT p.code FROM user_roles ur JOIN role_permissions rp ON rp.role_id=ur.role_id "
        "JOIN permissions p ON p.id=rp.permission_id WHERE ur.user_id=?", (user_id,))]
    st = db.row(conn, "SELECT id FROM students WHERE user_id=?", (user_id,))
    gd = db.row(conn, "SELECT id FROM guardians WHERE user_id=?", (user_id,))
    emp = db.row(conn, "SELECT e.id, e.department_id, t.id AS teacher_id FROM employees e LEFT JOIN teachers t ON t.employee_id=e.id WHERE e.user_id=?", (user_id,))
    return Context(
        u["id"], u["username"], u["display_name"], roles, perms,
        student_id=st and st["id"], guardian_id=gd and gd["id"],
        employee_id=emp and emp["id"], teacher_id=emp and emp["teacher_id"],
        department_id=emp and emp["department_id"], ip=ip, mfa_verified=mfa_verified)


class SystemContext(Context):
    """Used by agents executing automatic workflow steps. Has no roles; acts only through
    explicitly coded handlers, and every action is audited with actor_agent set."""

    def __init__(self, agent_key, on_behalf_of=None):
        super().__init__(on_behalf_of, "agent:" + agent_key, agent_key, [], [])
        self.agent_key = agent_key
