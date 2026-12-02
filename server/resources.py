"""Resource registry: the single source of truth for every module's records.

Each resource declares fields (types + validation), who can read/write/create it, and the row-level
scope that applies per role (see scopes.py). The generic API, forms, tables, CSV export, global search
and the access-matrix documentation are all generated from this registry.
"""
from . import scopes as S
from .rbac import (ACADEMIC_LEADS, EXEC, LEADERSHIP, STAFF)

ALL_USERS = STAFF + ["student", "parent"]
ACAD = ACADEMIC_LEADS
SA_TEAM = ["student_affairs_officer", "counselor"]
PASTORAL_READ = ["principal", "vice_principal"] + ACAD + SA_TEAM
FIN = ["finance_officer"]


class F:
    def __init__(self, name, type="text", label=None, required=False, options=None, ref=None, editable=True,
                 list=False, filter=False, roles=None, write_roles=None, confirm_perm=None, help=None,
                 default=None, maxlen=None, scoped=False, create=True):
        self.name, self.type, self.required, self.options, self.ref = name, type, required, options, ref
        self.label = label or name.replace("_id", "").replace("_cents", "").replace("_", " ").capitalize()
        self.editable, self.list, self.filter, self.roles = editable, list, filter, roles
        self.write_roles, self.confirm_perm, self.help, self.default = write_roles, confirm_perm, help, default
        self.maxlen = maxlen or (10000 if type == "textarea" else 300)
        self.scoped, self.create = scoped, create

    def meta(self):
        return {k: v for k, v in dict(
            name=self.name, type=self.type, label=self.label, required=self.required, options=self.options,
            ref=self.ref, editable=self.editable, list=self.list, filter=self.filter, help=self.help,
            default=self.default, confirm=bool(self.confirm_perm), create=self.create).items() if v not in (None, False)}


class R:
    def __init__(self, key, table, label, group, fields, read, write=None, create=None, label_expr="name",
                 search=(), student_col=None, employee_col=None, dept_col=None, user_col=None, autofill=None,
                 scope_extra=None, custom_scopes=None, related=(), order="t.id DESC", versioned=False,
                 inherit=None, virtual_filters=None, audit_reads=False, desc="", singular=None, icon="doc"):
        self.key, self.table, self.label, self.group, self.fields = key, table, label, group, fields
        self.read, self.write, self.create = read, write or {}, create or []
        self.label_expr, self.search = label_expr, list(search)
        self.student_col, self.employee_col, self.dept_col, self.user_col = student_col, employee_col, dept_col, user_col
        self.autofill = autofill or {}
        self.scope_extra = scope_extra or {}
        self.custom_scopes = custom_scopes or {}
        self.related, self.order, self.versioned, self.inherit = related, order, versioned, inherit
        self.virtual_filters = virtual_filters or {}
        self.audit_reads, self.desc, self.icon = audit_reads, desc, icon
        self.singular = singular or label.rstrip("s")
        self.field_map = {f.name: f for f in fields}
        if label_expr == "name" and "name" not in self.field_map:
            self.label_expr = next(("substr(%s, 1, 80)" % c for c in ("title", "subject", "task", "period", "code", "description")
                                    if c in self.field_map), "'#' || id")


def money(name, label=None, **kw):
    return F(name, "money", label=label, **kw)


def custom(sql_builder):
    return sql_builder


# ---------------------------------------------------------------- custom scopes
def _student_classes(ctx, r):
    if not ctx.student_id:
        return "0=1", []
    return "t.id IN (%s)" % S.STUDENT_CLASSES, [ctx.student_id]


def _child_classes(ctx, r):
    if not ctx.guardian_id:
        return "0=1", []
    return "t.id IN (%s)" % S.CHILD_CLASSES, [ctx.guardian_id]


def _ta_student(ctx, r):
    if not ctx.student_id:
        return "0=1", []
    return "t.class_id IN (%s)" % S.STUDENT_CLASSES, [ctx.student_id]


def _ta_children(ctx, r):
    if not ctx.guardian_id:
        return "0=1", []
    return "t.class_id IN (%s)" % S.CHILD_CLASSES, [ctx.guardian_id]


def _assign_student(ctx, r):
    if not ctx.student_id:
        return "0=1", []
    return ("t.status='published' AND t.teaching_assignment_id IN (SELECT id FROM teaching_assignments WHERE class_id IN (%s))"
            % S.STUDENT_CLASSES), [ctx.student_id]


def _assign_children(ctx, r):
    if not ctx.guardian_id:
        return "0=1", []
    return ("t.status='published' AND t.teaching_assignment_id IN (SELECT id FROM teaching_assignments WHERE class_id IN (%s))"
            % S.CHILD_CLASSES), [ctx.guardian_id]


def _assign_teacher(ctx, r):
    if not ctx.teacher_id:
        return "0=1", []
    return "t.teaching_assignment_id IN (SELECT id FROM teaching_assignments WHERE teacher_id = ?)", [ctx.teacher_id]


def _map_student(ctx, r):
    if not ctx.student_id:
        return "0=1", []
    return "t.id IN (%s)" % S.STUDENT_YEAR_MAPS, [ctx.student_id]


def _map_children(ctx, r):
    if not ctx.guardian_id:
        return "0=1", []
    return "t.id IN (%s)" % S.CHILD_YEAR_MAPS, [ctx.guardian_id]


def _unit_student(ctx, r):
    if not ctx.student_id:
        return "0=1", []
    return "t.curriculum_map_id IN (%s)" % S.STUDENT_YEAR_MAPS, [ctx.student_id]


def _unit_children(ctx, r):
    if not ctx.guardian_id:
        return "0=1", []
    return "t.curriculum_map_id IN (%s)" % S.CHILD_YEAR_MAPS, [ctx.guardian_id]


def _via_unit_student(ctx, r):
    if not ctx.student_id:
        return "0=1", []
    return "t.unit_id IN (SELECT id FROM units WHERE curriculum_map_id IN (%s))" % S.STUDENT_YEAR_MAPS, [ctx.student_id]


def _via_unit_children(ctx, r):
    if not ctx.guardian_id:
        return "0=1", []
    return "t.unit_id IN (SELECT id FROM units WHERE curriculum_map_id IN (%s))" % S.CHILD_YEAR_MAPS, [ctx.guardian_id]


def _guardian_self(ctx, r):
    if not ctx.guardian_id:
        return "0=1", []
    return "t.id = ?", [ctx.guardian_id]


def _guardian_teaching(ctx, r):
    if not ctx.teacher_id:
        return "0=1", []
    return "t.id IN (SELECT guardian_id FROM student_guardians WHERE student_id IN (%s))" % S.TAUGHT_STUDENTS, [ctx.teacher_id, ctx.teacher_id]


def _teacher_self(ctx, r):
    if not ctx.teacher_id:
        return "0=1", []
    return "t.teacher_id = ?", [ctx.teacher_id]


def _invoice_family(ctx, r):
    if not ctx.guardian_id:
        return "0=1", []
    return "(t.guardian_id = ? OR t.student_id IN (%s))" % S.CHILDREN, [ctx.guardian_id, ctx.guardian_id]


def _payment_family(ctx, r):
    if not ctx.guardian_id:
        return "0=1", []
    return ("t.invoice_id IN (SELECT id FROM invoices WHERE guardian_id = ? OR student_id IN (%s))" % S.CHILDREN,
            [ctx.guardian_id, ctx.guardian_id])


def _events_students(ctx, r):
    return "t.audience IN ('all','students')", []


def _events_parents(ctx, r):
    return "t.audience IN ('all','parents')", []


def _comms_students(ctx, r):
    return "t.status='sent' AND t.audience IN ('all','students')", []


def _comms_parents(ctx, r):
    return "t.status='sent' AND t.audience IN ('all','parents')", []


def _comms_staff(ctx, r):
    return "((t.status='sent' AND t.audience IN ('all','staff')) OR t.author_user_id = ?)", [ctx.user_id]


def _slots_parent(ctx, r):
    if not ctx.guardian_id:
        return "0=1", []
    return ("(t.guardian_id = ? OR (t.status='open' AND t.teacher_id IN (SELECT ta.teacher_id FROM teaching_assignments ta "
            "WHERE ta.class_id IN (%s))))" % S.CHILD_CLASSES), [ctx.guardian_id, ctx.guardian_id]


def _recruit_dept(ctx, r):
    if not ctx.department_id:
        return "0=1", []
    return "t.position_id IN (SELECT id FROM job_positions WHERE department_id = ?)", [ctx.department_id]


def _pr_dept(ctx, r):
    if not ctx.department_id:
        return "0=1", []
    return "t.pr_id IN (SELECT id FROM purchase_requests WHERE department_id = ?)", [ctx.department_id]


def _consent_forms_family(ctx, r):
    return "1=1", []


# ---------------------------------------------------------------- registry
STATUS_ACTIVE = ["onboarding", "active", "on_leave", "resigned", "terminated"]

RESOURCES_LIST = [
    # ===================== institution
    R("academic_years", "academic_years", "Academic years", "Institution", [
        F("name", required=True, list=True), F("start_date", "date", required=True, list=True),
        F("end_date", "date", required=True, list=True), F("is_current", "bool", list=True),
        F("school_id", "fk", ref="schools", editable=False, create=False)],
        read={"all": ALL_USERS}, write={"all": ["super_admin", "principal"]}, create=["super_admin"],
        autofill={"school_id": "school"}, order="t.start_date DESC", icon="calendar"),
    R("terms", "terms", "Terms", "Institution", [
        F("academic_year_id", "fk", ref="academic_years", required=True, list=True, filter=True),
        F("name", required=True, list=True), F("sequence", "int", required=True),
        F("start_date", "date", required=True, list=True), F("end_date", "date", required=True, list=True)],
        read={"all": ALL_USERS}, write={"all": ["super_admin", "principal"]}, create=["super_admin", "principal"],
        order="t.start_date DESC", icon="calendar"),
    R("year_levels", "year_levels", "Year levels", "Institution", [
        F("name", required=True, list=True), F("ordinal", "int", required=True, list=True),
        F("school_id", "fk", ref="schools", editable=False, create=False)],
        read={"all": ALL_USERS}, write={"all": ["super_admin"]}, create=["super_admin"],
        autofill={"school_id": "school"}, order="t.ordinal", icon="layers"),
    R("departments", "departments", "Departments", "Institution", [
        F("name", required=True, list=True), F("code", required=True, list=True),
        F("kind", "enum", options=["academic", "administrative", "operations"], list=True, filter=True),
        F("head_employee_id", "fk", ref="employees", list=True),
        F("school_id", "fk", ref="schools", editable=False, create=False)],
        read={"all": STAFF}, write={"all": ["super_admin", "director"]}, create=["super_admin"],
        autofill={"school_id": "school"}, search=["name", "code"], order="t.name",
        related=[("employees", "department_id", "Staff"), ("budgets", "department_id", "Budgets"),
                 ("subjects", "department_id", "Subjects")], icon="building"),
    R("schools", "schools", "Schools", "Institution", [
        F("name", required=True, list=True), F("country", list=True), F("jurisdiction", list=True),
        F("timezone"), F("currency"), F("is_demo", "bool", editable=False, list=True)],
        read={"all": STAFF}, write={"all": ["super_admin"]}, icon="building"),
    R("rooms", "rooms", "Rooms", "Operations", [
        F("name", required=True, list=True), F("campus_id", "fk", ref="campuses", required=True, list=True),
        F("capacity", "int", list=True), F("room_type", "enum", options=["classroom", "lab", "gym", "studio", "office", "library", "hall"], list=True, filter=True)],
        read={"all": STAFF}, write={"all": ["facilities_manager", "super_admin"]}, create=["facilities_manager", "super_admin"],
        search=["name"], order="t.name", icon="door"),
    R("campuses", "campuses", "Campuses", "Institution", [
        F("name", required=True, list=True), F("address", list=True), F("school_id", "fk", ref="schools", editable=False, create=False)],
        read={"all": STAFF}, write={"all": ["super_admin"]}, create=["super_admin"], autofill={"school_id": "school"}, icon="building"),

    # ===================== people
    R("students", "students", "Students", "Students", [
        F("student_number", required=True, list=True, editable=False),
        F("first_name", required=True, list=True), F("last_name", required=True, list=True),
        F("preferred_name"), F("date_of_birth", "date", required=True),
        F("gender", "enum", options=["female", "male", "non_binary", "not_stated"]),
        F("year_level_id", "fk", ref="year_levels", required=True, list=True, filter=True),
        F("status", "enum", options=["onboarding", "enrolled", "withdrawn", "graduated", "archived"], list=True, filter=True,
          confirm_perm=None, write_roles=["registrar"]),
        F("learning_support_needs", "textarea", roles=STAFF and (["teacher", "teaching_assistant", "registrar", "nurse"] + PASTORAL_READ + ["safeguarding_lead"])),
        F("medical_notes", "textarea", roles=["nurse", "principal", "safeguarding_lead"], write_roles=["nurse"]),
        F("admission_application_id", "fk", ref="admission_applications", editable=False, create=False)],
        read={"all": EXEC + ACAD + ["registrar", "admissions_officer", "student_affairs_officer", "safeguarding_lead",
                                     "counselor", "nurse", "finance_officer", "librarian"],
              "teaching": ["teacher"], "own_student": ["student"], "children": ["parent"]},
        write={"all": ["registrar", "student_affairs_officer", "nurse"]}, create=["registrar"],
        label_expr="first_name || ' ' || last_name", search=["first_name", "last_name", "student_number", "preferred_name"],
        student_col="id", order="t.last_name, t.first_name", versioned=True,
        virtual_filters={"class_id": "t.id IN (SELECT student_id FROM class_enrollments WHERE class_id = ?)",
                         "guardian_id": "t.id IN (SELECT student_id FROM student_guardians WHERE guardian_id = ?)"},
        related=[("attendance_records", "student_id", "Attendance"), ("grades", "student_id", "Grades"),
                 ("portfolio_entries", "student_id", "Portfolio"), ("guardians", "student_id:guardian", "Guardians"),
                 ("enrollments", "student_id", "Enrollments"), ("behavior_records", "student_id", "Behavior"),
                 ("support_referrals", "student_id", "Referrals"), ("intervention_plans", "student_id", "Interventions"),
                 ("invoices", "student_id", "Invoices"), ("health_visits", "student_id", "Health visits")],
        icon="student", desc="Single source of truth for learners. Created by the admissions → registrar handover."),
    R("guardians", "guardians", "Guardians", "Students", [
        F("first_name", required=True, list=True), F("last_name", required=True, list=True),
        F("email", "email", required=True, list=True), F("phone", list=True), F("address", "textarea"),
        F("preferred_language", "enum", options=["en", "km", "fil", "zh", "fr"])],
        read={"all": ["registrar", "admissions_officer", "student_affairs_officer", "finance_officer", "safeguarding_lead", "counselor"] + EXEC,
              "teaching_g": ["teacher"], "self": ["parent"]},
        write={"all": ["registrar"], "self": ["parent"]}, create=["registrar"],
        custom_scopes={"teaching_g": _guardian_teaching, "self": _guardian_self},
        label_expr="first_name || ' ' || last_name", search=["first_name", "last_name", "email"], order="t.last_name",
        virtual_filters={"student_id": "t.id IN (SELECT guardian_id FROM student_guardians WHERE student_id = ?)"},
        related=[("students", "guardian_id:student", "Children"), ("invoices", "guardian_id", "Invoices")], icon="family"),
    R("employees", "employees", "Employees", "People", [
        F("employee_number", required=True, list=True, editable=False),
        F("first_name", required=True, list=True), F("last_name", required=True, list=True),
        F("email", "email", required=True, list=True), F("phone", roles=["hr_officer", "director", "principal"]),
        F("job_title", list=True), F("department_id", "fk", ref="departments", list=True, filter=True),
        F("position_id", "fk", ref="job_positions"),
        F("employment_type", "enum", options=["full_time", "part_time", "contract"]),
        F("status", "enum", options=STATUS_ACTIVE, list=True, filter=True), F("hire_date", "date"), F("end_date", "date")],
        read={"all": STAFF}, write={"all": ["hr_officer"]}, create=["hr_officer"],
        label_expr="first_name || ' ' || last_name", search=["first_name", "last_name", "email", "employee_number", "job_title"],
        dept_col="department_id", employee_col="id", order="t.last_name", versioned=True,
        related=[("employee_contracts", "employee_id", "Contracts"), ("leave_requests", "employee_id", "Leave"),
                 ("employee_credentials", "employee_id", "Credentials"), ("cpd_records", "employee_id", "Professional learning"),
                 ("professional_goals", "employee_id", "Goals"), ("performance_reviews", "employee_id", "Reviews"),
                 ("payroll_records", "employee_id", "Payslips")], icon="badge"),
    R("teachers", "teachers", "Teachers", "People", [
        F("employee_id", "fk", ref="employees", required=True, list=True), F("specialization", list=True),
        F("max_periods_per_week", "int", list=True)],
        read={"all": STAFF}, write={"all": ["hr_officer", "academic_coordinator"]}, create=["hr_officer"],
        label_expr="(SELECT first_name || ' ' || last_name FROM employees e WHERE e.id = employee_id)",
        related=[("teaching_assignments", "teacher_id", "Teaching load"), ("classroom_observations", "teacher_id", "Observations")],
        icon="badge"),

    # ===================== academic structure
    R("subjects", "subjects", "Subjects", "Curriculum", [
        F("name", required=True, list=True), F("code", required=True, list=True),
        F("department_id", "fk", ref="departments", required=True, list=True)],
        read={"all": ALL_USERS}, write={"all": ["academic_coordinator", "super_admin"]}, create=["academic_coordinator", "super_admin"],
        search=["name", "code"], order="t.name", icon="book"),
    R("classes", "classes", "Classes", "Curriculum", [
        F("name", required=True, list=True), F("academic_year_id", "fk", ref="academic_years", required=True, list=True, filter=True),
        F("year_level_id", "fk", ref="year_levels", required=True, list=True, filter=True),
        F("homeroom_teacher_id", "fk", ref="teachers", list=True), F("room_id", "fk", ref="rooms", list=True),
        F("capacity", "int", list=True)],
        read={"all": STAFF, "mine": ["student"], "kids": ["parent"]},
        write={"all": ["registrar", "vice_principal", "academic_coordinator"]}, create=["registrar", "academic_coordinator"],
        custom_scopes={"mine": _student_classes, "kids": _child_classes},
        search=["name"], order="t.name",
        related=[("students", "class_id:roster", "Roster"), ("teaching_assignments", "class_id", "Subjects & teachers")], icon="users"),
    R("teaching_assignments", "teaching_assignments", "Teaching assignments", "Curriculum", [
        F("class_id", "fk", ref="classes", required=True, list=True, filter=True),
        F("subject_id", "fk", ref="subjects", required=True, list=True, filter=True),
        F("teacher_id", "fk", ref="teachers", required=True, list=True, filter=True),
        F("periods_per_week", "int", list=True)],
        read={"all": STAFF, "mine": ["student"], "kids": ["parent"]},
        write={"all": ["academic_coordinator", "vice_principal"]}, create=["academic_coordinator", "vice_principal"],
        custom_scopes={"mine": _ta_student, "kids": _ta_children},
        label_expr="(SELECT name FROM classes WHERE id = class_id) || ' · ' || (SELECT name FROM subjects WHERE id = subject_id)",
        order="t.class_id, t.subject_id", icon="link"),
    R("curriculum_standards", "curriculum_standards", "Curriculum standards", "Curriculum", [
        F("code", required=True, list=True), F("framework", required=True, list=True, filter=True),
        F("subject_id", "fk", ref="subjects", required=True, list=True, filter=True),
        F("year_level_id", "fk", ref="year_levels", list=True, filter=True), F("strand", list=True),
        F("description", "textarea", required=True, list=True)],
        read={"all": STAFF}, write={"all": ACAD}, create=ACAD,
        label_expr="code", search=["code", "description", "strand"], order="t.code", icon="target"),
    R("curriculum_maps", "curriculum_maps", "Curriculum maps", "Curriculum", [
        F("title", required=True, list=True), F("subject_id", "fk", ref="subjects", required=True, list=True, filter=True),
        F("year_level_id", "fk", ref="year_levels", required=True, list=True, filter=True),
        F("academic_year_id", "fk", ref="academic_years", required=True, list=True, filter=True),
        F("status", "enum", options=["draft", "published", "archived"], list=True, filter=True),
        F("owner_teacher_id", "fk", ref="teachers", list=True)],
        read={"all": STAFF, "mine": ["student"], "kids": ["parent"]}, write={"all": ACAD + ["principal"]},
        create=ACAD, custom_scopes={"mine": _map_student, "kids": _map_children},
        label_expr="title", search=["title"], order="t.title", related=[("units", "curriculum_map_id", "Units")], icon="map"),
    R("units", "units", "Units", "Curriculum", [
        F("title", required=True, list=True), F("curriculum_map_id", "fk", ref="curriculum_maps", required=True, list=True, filter=True),
        F("term_id", "fk", ref="terms", list=True, filter=True), F("sequence", "int"), F("duration_weeks", "int"),
        F("approach", "enum", options=["inquiry", "project", "direct", "mixed"], list=True, filter=True),
        F("status", "enum", options=["draft", "in_review", "approved", "in_progress", "completed"], list=True, filter=True),
        F("inquiry_question", "textarea", label="Central idea / inquiry question"),
        F("enduring_understanding", "textarea"), F("learner_profile", "textarea"), F("prior_knowledge", "textarea"),
        F("udl_representation", "textarea", label="UDL · Multiple means of representation"),
        F("udl_engagement", "textarea", label="UDL · Multiple means of engagement"),
        F("udl_expression", "textarea", label="UDL · Multiple means of action & expression"),
        F("differentiation", "textarea"), F("feedback_strategy", "textarea"), F("reflection", "textarea"),
        F("owner_teacher_id", "fk", ref="teachers", list=True)],
        read={"all": STAFF, "mine": ["student"], "kids": ["parent"]}, write={"all": ["teacher"] + ACAD}, create=["teacher"] + ACAD,
        custom_scopes={"mine": _unit_student, "kids": _unit_children},
        label_expr="title", search=["title", "inquiry_question"], order="t.curriculum_map_id, t.sequence", versioned=True,
        related=[("learning_outcomes", "unit_id", "Learning outcomes"), ("lessons", "unit_id", "Lessons"),
                 ("assessments", "unit_id", "Assessments"), ("resources", "unit_id", "Resources")], icon="unit"),
    R("learning_outcomes", "learning_outcomes", "Learning outcomes", "Curriculum", [
        F("unit_id", "fk", ref="units", required=True, list=True, filter=True), F("statement", "textarea", required=True, list=True),
        F("bloom_level", "enum", options=["remember", "understand", "apply", "analyze", "evaluate", "create"], list=True, filter=True),
        F("solo_level", "enum", options=["prestructural", "unistructural", "multistructural", "relational", "extended_abstract"]),
        F("success_criteria", "textarea"), F("standard_id", "fk", ref="curriculum_standards", list=True)],
        read={"all": STAFF, "mine": ["student"], "kids": ["parent"]}, write={"all": ["teacher"] + ACAD}, create=["teacher"] + ACAD,
        custom_scopes={"mine": _via_unit_student, "kids": _via_unit_children},
        label_expr="substr(statement, 1, 80)", search=["statement"], order="t.unit_id, t.id", icon="target"),
    R("lessons", "lessons", "Lessons", "Curriculum", [
        F("title", required=True, list=True), F("unit_id", "fk", ref="units", required=True, list=True, filter=True),
        F("teaching_assignment_id", "fk", ref="teaching_assignments", list=True),
        F("planned_date", "date", list=True), F("duration_min", "int"),
        F("status", "enum", options=["draft", "planned", "delivered", "cancelled"], list=True, filter=True),
        F("gain_attention", "textarea", label="1 · Gain attention"), F("inform_objectives", "textarea", label="2 · Inform learners of objectives"),
        F("recall_prior", "textarea", label="3 · Stimulate recall of prior learning"), F("present_content", "textarea", label="4 · Present the content"),
        F("guide_learning", "textarea", label="5 · Provide learning guidance"), F("elicit_performance", "textarea", label="6 · Elicit performance (practice)"),
        F("provide_feedback", "textarea", label="7 · Provide feedback"), F("assess_performance", "textarea", label="8 · Assess performance"),
        F("enhance_transfer", "textarea", label="9 · Enhance retention & transfer"),
        F("differentiation", "textarea"), F("reflection", "textarea", label="Post-lesson reflection"),
        F("author_teacher_id", "fk", ref="teachers", list=True, editable=False, create=False)],
        read={"all": STAFF}, write={"all": ["teacher"] + ACAD}, create=["teacher"] + ACAD,
        autofill={"author_teacher_id": "teacher_id"},
        label_expr="title", search=["title"], order="t.planned_date DESC", versioned=True, icon="lesson"),
    R("resources", "resources", "Learning resources", "Curriculum", [
        F("title", required=True, list=True), F("url", "url", list=True),
        F("resource_type", "enum", options=["document", "video", "interactive", "website", "book", "audio"], list=True, filter=True),
        F("unit_id", "fk", ref="units", list=True, filter=True), F("lesson_id", "fk", ref="lessons"),
        F("udl_tags", label="UDL tags"), F("accessibility_notes", "textarea")],
        read={"all": STAFF, "mine": ["student"], "kids": ["parent"]}, write={"all": ["teacher", "librarian"] + ACAD},
        create=["teacher", "librarian"] + ACAD, custom_scopes={"mine": _via_unit_student, "kids": _via_unit_children},
        autofill={"created_by": "user_id"}, label_expr="title", search=["title", "udl_tags"], icon="link"),
    R("rubrics", "rubrics", "Rubrics", "Assessment", [
        F("title", required=True, list=True), F("subject_id", "fk", ref="subjects", list=True, filter=True),
        F("levels", "json", help='JSON list of level names, e.g. ["Beginning","Developing","Proficient","Extending"]')],
        read={"all": ALL_USERS}, write={"all": ["teacher"] + ACAD}, create=["teacher"] + ACAD,
        autofill={"created_by": "user_id"}, label_expr="title", search=["title"],
        related=[("rubric_criteria", "rubric_id", "Criteria")], icon="grid"),
    R("rubric_criteria", "rubric_criteria", "Rubric criteria", "Assessment", [
        F("rubric_id", "fk", ref="rubrics", required=True, list=True), F("criterion", required=True, list=True),
        F("descriptors", "json", help="JSON list of descriptors, one per level"), F("weight", "real", list=True),
        F("outcome_id", "fk", ref="learning_outcomes")],
        read={"all": ALL_USERS}, write={"all": ["teacher"] + ACAD}, create=["teacher"] + ACAD, label_expr="criterion", icon="grid"),
    R("assessments", "assessments", "Assessments", "Assessment", [
        F("title", required=True, list=True), F("unit_id", "fk", ref="units", required=True, list=True, filter=True),
        F("assessment_type", "enum", options=["diagnostic", "formative", "summative"], required=True, list=True, filter=True),
        F("method", list=True), F("max_score", "real", required=True), F("weight", "real"),
        F("rubric_id", "fk", ref="rubrics"), F("due_date", "date", list=True),
        F("status", "enum", options=["planned", "open", "marking", "released"], list=True, filter=True)],
        read={"all": STAFF, "mine": ["student"], "kids": ["parent"]}, write={"all": ["teacher"] + ACAD}, create=["teacher"] + ACAD,
        custom_scopes={"mine": _via_unit_student, "kids": _via_unit_children},
        label_expr="title", search=["title", "method"], order="t.due_date DESC", icon="check"),
    R("assignments", "assignments", "Assignments & homework", "Assessment", [
        F("title", required=True, list=True), F("teaching_assignment_id", "fk", ref="teaching_assignments", required=True, list=True, filter=True, scoped=True),
        F("assessment_id", "fk", ref="assessments"), F("kind", "enum", options=["homework", "task", "assessment"], list=True, filter=True),
        F("instructions", "textarea"), F("due_date", "date", required=True, list=True),
        F("status", "enum", options=["draft", "published", "closed"], list=True, filter=True)],
        read={"all": ACAD + LEADERSHIP, "teach": ["teacher", "teaching_assistant"], "mine": ["student"], "kids": ["parent"]},
        write={"all": ACAD, "teach": ["teacher"]}, create=["teacher"] + ACAD,
        custom_scopes={"teach": _assign_teacher, "mine": _assign_student, "kids": _assign_children},
        autofill={"created_by": "user_id"}, label_expr="title", search=["title"], order="t.due_date DESC",
        related=[("submissions", "assignment_id", "Submissions")], icon="task"),
    R("submissions", "submissions", "Submissions", "Assessment", [
        F("assignment_id", "fk", ref="assignments", required=True, list=True, filter=True, scoped=True),
        F("student_id", "fk", ref="students", list=True, filter=True, editable=False, create=False),
        F("content", "textarea", required=True, write_roles=["student"]),
        F("status", "enum", options=["submitted", "late", "returned"], list=True, filter=True, write_roles=["teacher"]),
        F("teacher_feedback", "textarea", write_roles=["teacher"]), F("submitted_at", "datetime", list=True, editable=False, create=False)],
        read={"all": ACAD + ["principal"], "teaching": ["teacher"], "own_student": ["student"], "children": ["parent"]},
        write={"teaching": ["teacher"], "own_student": ["student"]}, create=["student"],
        autofill={"student_id": "student_id"}, student_col="student_id", order="t.submitted_at DESC", icon="upload"),
    R("grades", "grades", "Grades & feedback", "Assessment", [
        F("assessment_id", "fk", ref="assessments", required=True, list=True, filter=True),
        F("student_id", "fk", ref="students", required=True, list=True, filter=True, scoped=True),
        F("term_id", "fk", ref="terms", required=True, list=True, filter=True),
        F("score", "real", required=True, list=True), F("feedback", "textarea", list=True),
        F("released", "bool", list=True, help="Released grades become visible to the student and family.")],
        read={"all": ACAD + LEADERSHIP + ["registrar"], "teaching": ["teacher"], "own_student": ["student"], "children": ["parent"]},
        write={"teaching": ["teacher"], "all": ACAD}, create=["teacher"] + ACAD,
        autofill={"graded_by": "user_id"}, student_col="student_id",
        scope_extra={"own_student": "t.released = 1", "children": "t.released = 1"}, order="t.graded_at DESC", icon="star"),
    R("portfolio_entries", "portfolio_entries", "Portfolio", "Learning", [
        F("title", required=True, list=True), F("student_id", "fk", ref="students", list=True, filter=True, editable=False, create=False),
        F("description", "textarea"), F("evidence_url", "url"), F("outcome_id", "fk", ref="learning_outcomes"),
        F("reflection", "textarea", write_roles=["student"]),
        F("self_assessment", "enum", options=["beginning", "developing", "proficient", "extending"], list=True, write_roles=["student"]),
        F("teacher_comment", "textarea", write_roles=["teacher"]),
        F("visibility", "enum", options=["private", "teacher", "family"], list=True, write_roles=["student"]),
        F("created_at", "datetime", list=True, editable=False, create=False)],
        read={"own_student": ["student"], "children": ["parent"], "teaching": ["teacher"], "all": ACAD},
        write={"own_student": ["student"], "teaching": ["teacher"]}, create=["student"],
        autofill={"student_id": "student_id"}, student_col="student_id",
        scope_extra={"children": "t.visibility = 'family'", "teaching": "t.visibility <> 'private'", "all": "t.visibility <> 'private'"},
        search=["title", "reflection"], order="t.created_at DESC", icon="folder"),
    R("attendance_records", "attendance_records", "Attendance", "Students", [
        F("date", "date", required=True, list=True, filter=True),
        F("student_id", "fk", ref="students", required=True, list=True, filter=True, scoped=True),
        F("class_id", "fk", ref="classes", required=True, list=True, filter=True),
        F("status", "enum", options=["present", "absent", "late", "excused"], required=True, list=True, filter=True),
        F("note", list=True)],
        read={"all": LEADERSHIP + ACAD + ["student_affairs_officer", "registrar", "safeguarding_lead", "counselor"],
              "teaching": ["teacher"], "own_student": ["student"], "children": ["parent"]},
        write={"all": ["student_affairs_officer"], "teaching": ["teacher"]}, create=["teacher", "student_affairs_officer"],
        autofill={"recorded_by": "user_id"}, student_col="student_id", order="t.date DESC, t.student_id", icon="check"),
    R("behavior_records", "behavior_records", "Behavior & observations", "Students", [
        F("date", "date", required=True, list=True), F("student_id", "fk", ref="students", required=True, list=True, filter=True, scoped=True),
        F("kind", "enum", options=["positive", "observation", "concern"], required=True, list=True, filter=True),
        F("description", "textarea", required=True, list=True), F("action_taken", "textarea"),
        F("disciplinary_review_required", "bool", list=True),
        F("disciplinary_decision", "textarea", confirm_perm="studentaffairs.discipline.decide", write_roles=["principal", "vice_principal"],
          help="Disciplinary decisions are made only by authorised leaders and require explicit confirmation.")],
        read={"all": PASTORAL_READ, "teaching": ["teacher"]},
        write={"all": PASTORAL_READ, "teaching": ["teacher"]}, create=["teacher", "teaching_assistant"] + SA_TEAM,
        autofill={"recorded_by": "user_id"}, student_col="student_id", order="t.date DESC", icon="note"),
    R("support_referrals", "support_referrals", "Support referrals", "Students", [
        F("student_id", "fk", ref="students", required=True, list=True, filter=True, scoped=True),
        F("referral_type", "enum", options=["learning_support", "counseling", "medical", "pastoral"], required=True, list=True, filter=True),
        F("reason", "textarea", required=True), F("status", "enum", options=["open", "in_progress", "closed"], list=True, filter=True),
        F("assigned_employee_id", "fk", ref="employees", list=True), F("created_at", "datetime", list=True, editable=False, create=False)],
        read={"all": PASTORAL_READ + ["nurse"], "teaching": ["teacher"]}, write={"all": SA_TEAM + ["nurse"]},
        create=["teacher", "teaching_assistant", "nurse"] + SA_TEAM + ACAD,
        autofill={"referred_by": "user_id"}, student_col="student_id", icon="hand"),
    R("intervention_plans", "intervention_plans", "Intervention plans", "Students", [
        F("student_id", "fk", ref="students", required=True, list=True, filter=True, scoped=True),
        F("subject_id", "fk", ref="subjects", list=True), F("concern", "textarea", required=True, list=True),
        F("evidence", "textarea"), F("recommendation", "textarea"), F("owner_employee_id", "fk", ref="employees", list=True),
        F("review_date", "date", list=True), F("status", "enum", options=["proposed", "active", "review", "closed"], list=True, filter=True)],
        read={"all": PASTORAL_READ, "teaching": ["teacher"], "children": ["parent"]},
        write={"all": SA_TEAM + ACAD}, create=[], student_col="student_id",
        scope_extra={"children": "t.status <> 'proposed'"},
        related=[("intervention_notes", "plan_id", "Progress notes")], icon="route"),
    R("intervention_notes", "intervention_notes", "Intervention progress", "Students", [
        F("plan_id", "fk", ref="intervention_plans", required=True, list=True, scoped=True), F("note", "textarea", required=True, list=True),
        F("progress", "enum", options=["no_change", "some_progress", "good_progress", "resolved"], list=True),
        F("created_at", "datetime", list=True, editable=False, create=False)],
        read={}, inherit=("intervention_plans", "plan_id"), create=["teacher", "academic_coordinator"] + SA_TEAM,
        autofill={"created_by": "user_id"}, icon="note"),
    R("health_visits", "health_visits", "Health visits", "Students", [
        F("student_id", "fk", ref="students", required=True, list=True, filter=True), F("visit_at", "datetime", list=True),
        F("reason", required=True, list=True), F("action", "textarea"), F("guardian_notified", "bool", list=True)],
        read={"all": ["nurse", "principal", "safeguarding_lead"], "children": ["parent"]}, write={"all": ["nurse"]}, create=["nurse"],
        autofill={"recorded_by": "user_id"}, student_col="student_id", order="t.visit_at DESC", icon="heart"),
    R("concern_flags", "concern_flags", "Concern flags", "Students", [
        F("student_id", "fk", ref="students", list=True, filter=True, editable=False),
        F("source", "enum", options=["attendance_pattern", "grade_decline", "manual"], list=True, filter=True, editable=False),
        F("detail", list=True, editable=False),
        F("status", "enum", options=["new", "reviewed", "dismissed", "escalated"], list=True, filter=True),
        F("created_by_agent", list=True, editable=False), F("created_at", "datetime", list=True, editable=False, create=False)],
        read={"all": ["student_affairs_officer", "safeguarding_lead", "counselor", "vice_principal", "principal"]},
        write={"all": ["student_affairs_officer", "safeguarding_lead", "counselor", "vice_principal"]}, create=[],
        student_col="student_id", desc="Patterns flagged by agents for HUMAN review. Agents never decide outcomes.", icon="flag"),
    R("safeguarding_cases", "safeguarding_cases", "Safeguarding cases", "Safeguarding", [
        F("case_number", list=True, editable=False, create=False), F("student_id", "fk", ref="students", required=True, list=True),
        F("category", required=True, list=True), F("summary", "textarea", required=True),
        F("risk_level", "enum", options=["low", "medium", "high", "urgent"], list=True, filter=True),
        F("status", "enum", options=["open", "monitoring", "referred_external", "closed"], list=True, filter=True,
          confirm_perm="safeguarding.close", help="Closing a case requires the Safeguarding Lead's explicit confirmation and a rationale."),
        F("assigned_dsl_user_id", "fk", ref="users", list=True), F("next_action_due", "date", list=True),
        F("closure_rationale", "textarea"), F("opened_at", "datetime", list=True, editable=False, create=False)],
        read={"all": ["safeguarding_lead"]}, write={"all": ["safeguarding_lead"]}, create=["safeguarding_lead"],
        student_col="student_id", audit_reads=True, order="t.opened_at DESC",
        related=[("safeguarding_notes", "case_id", "Case notes")],
        desc="RESTRICTED. Visible only to designated safeguarding personnel. Every read is audited.", icon="shield"),
    R("safeguarding_notes", "safeguarding_notes", "Safeguarding notes", "Safeguarding", [
        F("case_id", "fk", ref="safeguarding_cases", required=True, list=True), F("note", "textarea", required=True, list=True),
        F("created_at", "datetime", list=True, editable=False, create=False)],
        read={"all": ["safeguarding_lead"]}, write={}, create=["safeguarding_lead"], autofill={"created_by": "user_id"},
        audit_reads=True, icon="shield"),
    R("cpd_records", "cpd_records", "Professional learning (CPD)", "People", [
        F("employee_id", "fk", ref="employees", list=True, editable=False, create=False), F("title", required=True, list=True),
        F("provider", list=True), F("hours", "real", required=True, list=True), F("completed_on", "date", list=True),
        F("reflection", "textarea")],
        read={"all": ["hr_officer", "principal", "academic_coordinator"], "own_employee": STAFF},
        write={"own_employee": STAFF}, create=STAFF, autofill={"employee_id": "employee_id"}, employee_col="employee_id", icon="growth"),
    R("professional_goals", "professional_goals", "Professional goals", "People", [
        F("employee_id", "fk", ref="employees", list=True, editable=False, create=False), F("goal", "textarea", required=True, list=True),
        F("success_measure", "textarea"), F("status", "enum", options=["active", "achieved", "deferred"], list=True), F("review_date", "date", list=True)],
        read={"all": ["hr_officer", "principal", "academic_coordinator"], "own_employee": STAFF},
        write={"own_employee": STAFF}, create=STAFF, autofill={"employee_id": "employee_id"}, employee_col="employee_id", icon="target"),
    R("classroom_observations", "classroom_observations", "Classroom observations", "People", [
        F("teacher_id", "fk", ref="teachers", required=True, list=True), F("date", "date", required=True, list=True),
        F("focus", list=True), F("strengths", "textarea"), F("next_steps", "textarea"),
        F("observer_employee_id", "fk", ref="employees", list=True, editable=False, create=False)],
        read={"all": ["principal", "vice_principal", "academic_coordinator", "head_of_department"], "mine": ["teacher"]},
        write={"all": ["principal", "vice_principal", "academic_coordinator", "head_of_department"]},
        create=["principal", "vice_principal", "academic_coordinator", "head_of_department"],
        custom_scopes={"mine": _teacher_self}, autofill={"observer_employee_id": "employee_id"}, icon="eye"),

    # ===================== admissions
    R("admission_inquiries", "admission_inquiries", "Inquiries", "Admissions", [
        F("family_name", required=True, list=True), F("contact_email", "email", required=True, list=True), F("contact_phone"),
        F("year_level_id", "fk", ref="year_levels", list=True, filter=True), F("source", list=True),
        F("status", "enum", options=["new", "contacted", "applied", "closed"], list=True, filter=True), F("notes", "textarea"),
        F("created_at", "datetime", list=True, editable=False, create=False)],
        read={"all": ["admissions_officer", "admin_assistant", "registrar"] + LEADERSHIP},
        write={"all": ["admissions_officer", "admin_assistant"]}, create=["admissions_officer", "admin_assistant"],
        label_expr="family_name", search=["family_name", "contact_email"], icon="inbox"),
    R("admission_applications", "admission_applications", "Applications", "Admissions", [
        F("application_number", list=True, editable=False, create=False),
        F("applicant_first_name", required=True, list=True), F("applicant_last_name", required=True, list=True),
        F("date_of_birth", "date", required=True), F("year_level_id", "fk", ref="year_levels", required=True, list=True, filter=True),
        F("academic_year_id", "fk", ref="academic_years", required=True, list=True),
        F("guardian_first_name", required=True), F("guardian_last_name", required=True, list=True),
        F("guardian_email", "email", required=True, list=True), F("guardian_phone"),
        F("relationship", "enum", options=["mother", "father", "parent", "guardian", "grandparent", "other"]),
        F("previous_school"), F("learning_support_needs", "textarea"),
        F("inquiry_id", "fk", ref="admission_inquiries"),
        F("status", "enum", options=["submitted", "documents_verified", "assessment_scheduled", "evaluated", "accepted", "rejected",
                                     "offered", "deposit_paid", "enrolled", "withdrawn"], list=True, filter=True, editable=False, create=False),
        F("assessment_date", "date", editable=False, create=False), F("evaluation_score", "real", editable=False, create=False),
        F("evaluation_notes", "textarea", editable=False, create=False), F("decision_notes", "textarea", editable=False, create=False),
        F("student_id", "fk", ref="students", editable=False, create=False, list=True),
        F("workflow_instance_id", "fk", ref="workflow_instances", editable=False, create=False),
        F("submitted_at", "datetime", list=True, editable=False, create=False)],
        read={"all": ["admissions_officer", "registrar", "admin_assistant", "finance_officer"] + LEADERSHIP},
        write={"all": ["admissions_officer"]}, create=["admissions_officer", "admin_assistant"],
        label_expr="applicant_first_name || ' ' || applicant_last_name",
        search=["applicant_first_name", "applicant_last_name", "application_number", "guardian_email"], order="t.submitted_at DESC",
        related=[("admission_documents", "application_id", "Documents")],
        desc="Creating an application starts the Admission workflow (A).", icon="inbox"),
    R("admission_documents", "admission_documents", "Admission documents", "Admissions", [
        F("application_id", "fk", ref="admission_applications", required=True, list=True),
        F("doc_type", "enum", options=["birth_certificate", "previous_reports", "passport", "immunisation", "photo", "other"], required=True, list=True),
        F("received", "bool", list=True), F("verified", "bool", list=True)],
        read={"all": ["admissions_officer", "registrar"]}, write={"all": ["admissions_officer"]}, create=["admissions_officer"], icon="doc"),
    R("enrollments", "enrollments", "Enrollments", "Admissions", [
        F("student_id", "fk", ref="students", required=True, list=True), F("academic_year_id", "fk", ref="academic_years", required=True, list=True, filter=True),
        F("year_level_id", "fk", ref="year_levels", required=True, list=True, filter=True), F("class_id", "fk", ref="classes", list=True),
        F("status", "enum", options=["confirmed", "withdrawn", "completed"], list=True, filter=True), F("enrolled_on", "date", list=True)],
        read={"all": ["registrar", "admissions_officer", "finance_officer"] + EXEC, "own_student": ["student"], "children": ["parent"]},
        write={"all": ["registrar"]}, create=["registrar"], student_col="student_id", icon="badge"),
    R("onboarding_tasks", "onboarding_tasks", "Onboarding checklist", "Admissions", [
        F("subject_type", "enum", options=["student", "employee"], list=True, filter=True, editable=False),
        F("subject_id", "int", list=True, editable=False), F("task", list=True, editable=False),
        F("owner_role", list=True, filter=True, editable=False), F("status", "enum", options=["open", "done"], list=True, filter=True),
        F("due_date", "date", list=True)],
        read={"all": ["student_affairs_officer", "registrar", "hr_officer", "it_admin", "admissions_officer", "finance_officer"] + EXEC},
        write={"all": ["student_affairs_officer", "registrar", "hr_officer", "it_admin", "admissions_officer", "finance_officer"]},
        create=[], order="t.status, t.due_date", icon="checklist"),

    # ===================== timetable / events / comms
    R("timetable_periods", "timetable_periods", "Bell schedule", "Operations", [
        F("day_of_week", "int", required=True, list=True), F("period_no", "int", required=True, list=True),
        F("start_time", required=True, list=True), F("end_time", required=True, list=True)],
        read={"all": ALL_USERS}, write={"all": ["vice_principal", "academic_coordinator"]}, create=["vice_principal"],
        label_expr="'D' || day_of_week || ' P' || period_no", order="t.day_of_week, t.period_no", icon="clock"),
    R("substitutions", "substitutions", "Substitutions", "Operations", [
        F("timetable_entry_id", "fk", ref="timetable_entries", required=True, list=True), F("date", "date", required=True, list=True),
        F("substitute_teacher_id", "fk", ref="teachers", required=True, list=True), F("reason", list=True)],
        read={"all": STAFF}, write={"all": ["vice_principal", "academic_coordinator"]}, create=["vice_principal", "academic_coordinator"],
        autofill={"arranged_by": "user_id"}, icon="swap"),
    R("timetable_entries", "timetable_entries", "Timetable entries", "Operations", [
        F("teaching_assignment_id", "fk", ref="teaching_assignments", list=True), F("period_id", "fk", ref="timetable_periods", list=True),
        F("room_id", "fk", ref="rooms", list=True), F("status", "enum", options=["draft", "published"], list=True)],
        read={"all": STAFF}, write={}, create=[],
        label_expr="(SELECT 'D' || day_of_week || ' P' || period_no FROM timetable_periods p WHERE p.id = period_id)", icon="clock"),
    R("school_events", "school_events", "Calendar & events", "Operations", [
        F("title", required=True, list=True), F("event_type", "enum", options=["event", "exam", "holiday", "meeting", "trip", "deadline"], list=True, filter=True),
        F("starts_at", "datetime", required=True, list=True), F("ends_at", "datetime"), F("location", list=True),
        F("audience", "enum", options=["all", "staff", "parents", "students"], list=True, filter=True), F("description", "textarea")],
        read={"all": STAFF, "stu": ["student"], "par": ["parent"]},
        write={"all": ["admin_assistant", "student_affairs_officer", "academic_coordinator", "vice_principal"] + EXEC},
        create=["admin_assistant", "student_affairs_officer", "academic_coordinator", "vice_principal"] + EXEC,
        custom_scopes={"stu": _events_students, "par": _events_parents},
        autofill={"created_by": "user_id"}, label_expr="title", search=["title", "location"], order="t.starts_at", icon="calendar"),
    R("communications", "communications", "Announcements & communications", "Communication", [
        F("title", required=True, list=True), F("comm_type", "enum", options=["announcement", "newsletter", "memo", "email"], required=True, list=True, filter=True),
        F("audience", "enum", options=["all", "parents", "staff", "students"], required=True, list=True, filter=True),
        F("body", "textarea", required=True),
        F("status", "enum", options=["draft", "pending_approval", "approved", "sent", "rejected"], list=True, filter=True, editable=False, create=False),
        F("drafted_by_agent", list=True, editable=False, create=False), F("sent_at", "datetime", list=True, editable=False, create=False),
        F("author_user_id", "fk", ref="users", label="Author", editable=False, create=False)],
        read={"all": LEADERSHIP + ["student_affairs_officer"], "staff": [r for r in STAFF if r not in LEADERSHIP],
              "stu": ["student"], "par": ["parent"]},
        write={"own_user": STAFF}, create=STAFF, user_col="author_user_id",
        custom_scopes={"staff": _comms_staff, "stu": _comms_students, "par": _comms_parents},
        autofill={"author_user_id": "user_id"}, label_expr="title", search=["title", "body"], order="t.created_at DESC",
        desc="Drafts are submitted for approval; only authorised roles can approve and send.", icon="megaphone"),
    R("messages", "messages", "Messages", "Communication", [
        F("recipient_user_id", "fk", ref="users", required=True, list=True, label="To"),
        F("sender_user_id", "fk", ref="users", list=True, editable=False, create=False, label="From"),
        F("subject", required=True, list=True), F("body", "textarea", required=True),
        F("student_id", "fk", ref="students", label="About student", scoped=True),
        F("created_at", "datetime", list=True, editable=False, create=False), F("read_at", "datetime", list=True, editable=False, create=False)],
        read={"own_user": ALL_USERS}, write={}, create=ALL_USERS, user_col=["sender_user_id", "recipient_user_id"],
        autofill={"sender_user_id": "user_id"}, label_expr="subject", search=["subject", "body"], order="t.created_at DESC", icon="mail"),
    R("meeting_slots", "meeting_slots", "Parent–teacher meetings", "Communication", [
        F("teacher_id", "fk", ref="teachers", list=True, editable=False, create=False), F("starts_at", "datetime", required=True, list=True),
        F("duration_min", "int", list=True), F("location", list=True),
        F("guardian_id", "fk", ref="guardians", list=True, editable=False, create=False),
        F("student_id", "fk", ref="students", list=True, editable=False, create=False),
        F("status", "enum", options=["open", "booked", "cancelled"], list=True, filter=True, editable=False, create=False)],
        read={"all": LEADERSHIP + ["student_affairs_officer"], "mine": ["teacher"], "fam": ["parent"]},
        write={"mine": ["teacher"]}, create=["teacher"], custom_scopes={"mine": _teacher_self, "fam": _slots_parent},
        autofill={"teacher_id": "teacher_id"}, order="t.starts_at", icon="calendar"),
    R("consent_forms", "consent_forms", "Permission forms", "Communication", [
        F("title", required=True, list=True), F("description", "textarea", required=True), F("due_date", "date", list=True),
        F("year_level_id", "fk", ref="year_levels", list=True)],
        read={"all": STAFF + ["parent"]}, write={"all": ["student_affairs_officer"] + LEADERSHIP},
        create=["student_affairs_officer", "admin_assistant"] + LEADERSHIP, autofill={"created_by": "user_id"},
        label_expr="title", related=[("consent_responses", "form_id", "Responses")], icon="pen"),
    R("consent_responses", "consent_responses", "Permission responses", "Communication", [
        F("form_id", "fk", ref="consent_forms", required=True, list=True),
        F("student_id", "fk", ref="students", required=True, list=True, scoped=True),
        F("guardian_id", "fk", ref="guardians", list=True, editable=False, create=False),
        F("response", "enum", options=["granted", "declined"], required=True, list=True),
        F("responded_at", "datetime", list=True, editable=False, create=False)],
        read={"all": ["student_affairs_officer"] + LEADERSHIP, "teaching": ["teacher"], "children": ["parent"]},
        write={"children": ["parent"]}, create=["parent"], autofill={"guardian_id": "guardian_id"}, student_col="student_id", icon="pen"),

    # ===================== HR
    R("job_positions", "job_positions", "Positions", "People", [
        F("title", required=True, list=True), F("department_id", "fk", ref="departments", required=True, list=True, filter=True),
        F("description", "textarea"), F("employment_type", "enum", options=["full_time", "part_time", "contract"], list=True),
        money("budgeted_salary_cents", "Budgeted annual salary", list=True), F("fte", "real"),
        F("status", "enum", options=["requested", "budget_confirmed", "approved", "open", "filled", "cancelled"], list=True, filter=True, editable=False, create=False),
        F("workflow_instance_id", "fk", ref="workflow_instances", editable=False, create=False)],
        read={"all": EXEC + ["hr_officer", "finance_officer"], "department": ["head_of_department"]},
        write={"all": ["hr_officer"]}, create=[], dept_col="department_id", label_expr="title", search=["title"],
        related=[("recruitment_applications", "position_id", "Applicants")],
        desc="Positions are created by the Recruitment workflow (B) from a staffing request.", icon="briefcase"),
    R("recruitment_applications", "recruitment_applications", "Applicants", "People", [
        F("position_id", "fk", ref="job_positions", required=True, list=True, filter=True), F("candidate_name", required=True, list=True),
        F("candidate_email", "email", required=True, list=True), F("cv_summary", "textarea"),
        F("status", "enum", options=["received", "shortlisted", "interview", "reference_check", "recommended", "hired", "rejected"], list=True, filter=True),
        F("interview_at", "datetime", list=True), F("interview_feedback", "textarea"), F("score", "real", list=True),
        F("references_verified", "bool", list=True), F("credentials_verified", "bool", list=True)],
        read={"all": ["hr_officer", "director", "principal"], "dept": ["head_of_department"]},
        write={"all": ["hr_officer"]}, create=["hr_officer"], custom_scopes={"dept": _recruit_dept},
        label_expr="candidate_name", search=["candidate_name", "candidate_email"], icon="user-plus"),
    R("employee_contracts", "employee_contracts", "Contracts", "People", [
        F("employee_id", "fk", ref="employees", required=True, list=True), F("position_id", "fk", ref="job_positions"),
        F("contract_type", "enum", options=["fixed_term", "permanent", "casual"], list=True),
        F("start_date", "date", required=True, list=True), F("end_date", "date", list=True),
        money("annual_salary_cents", "Annual salary", required=True, list=True), money("allowances_cents", "Monthly allowances"),
        F("status", "enum", options=["draft", "issued", "active", "expired", "terminated"], list=True, filter=True, editable=False, create=False),
        F("issued_at", "datetime", editable=False, create=False)],
        read={"all": ["hr_officer", "director", "principal", "finance_officer"], "own_employee": STAFF},
        write={"all": ["hr_officer"]}, create=["hr_officer"], employee_col="employee_id", versioned=True, order="t.start_date DESC",
        desc="Contracts are issued only by the Director through the Recruitment workflow.", icon="contract"),
    R("employee_credentials", "employee_credentials", "Licenses & credentials", "People", [
        F("employee_id", "fk", ref="employees", required=True, list=True),
        F("kind", "enum", options=["degree", "teaching_license", "certification", "background_check", "first_aid"], required=True, list=True, filter=True),
        F("name", required=True, list=True), F("issuer"), F("issued_on", "date"), F("expires_on", "date", list=True), F("verified", "bool", list=True)],
        read={"all": ["hr_officer", "director", "principal"], "own_employee": STAFF}, write={"all": ["hr_officer"]}, create=["hr_officer"],
        employee_col="employee_id", order="t.expires_on", icon="badge"),
    R("leave_requests", "leave_requests", "Leave", "People", [
        F("employee_id", "fk", ref="employees", list=True, editable=False, create=False),
        F("leave_type", "enum", options=["annual", "sick", "unpaid", "professional", "parental"], required=True, list=True, filter=True),
        F("start_date", "date", required=True, list=True), F("end_date", "date", required=True, list=True),
        F("days", "real", required=True, list=True), F("reason", "textarea"),
        F("status", "enum", options=["pending", "approved", "rejected", "cancelled"], list=True, filter=True, create=False,
          write_roles=["hr_officer", "principal", "vice_principal"])],
        read={"all": ["hr_officer", "principal", "vice_principal", "finance_officer"], "department": ["head_of_department"], "own_employee": STAFF},
        write={"all": ["hr_officer", "principal", "vice_principal"], "own_employee": STAFF}, create=STAFF,
        autofill={"employee_id": "employee_id"}, employee_col="employee_id", order="t.start_date DESC", icon="plane"),
    R("performance_reviews", "performance_reviews", "Performance reviews", "People", [
        F("employee_id", "fk", ref="employees", required=True, list=True), F("period", required=True, list=True),
        F("rating", "enum", options=["developing", "effective", "highly_effective"], list=True),
        F("strengths", "textarea"), F("development_areas", "textarea"),
        F("status", "enum", options=["draft", "shared", "acknowledged"], list=True)],
        read={"all": ["hr_officer", "director", "principal"], "own_employee": STAFF}, write={"all": ["hr_officer", "principal"]},
        create=["hr_officer", "principal"], employee_col="employee_id", icon="growth"),

    # ===================== finance
    R("fee_structures", "fee_structures", "Fee structures", "Finance", [
        F("name", required=True, list=True), F("academic_year_id", "fk", ref="academic_years", required=True, list=True, filter=True),
        F("year_level_id", "fk", ref="year_levels", required=True, list=True, filter=True), money("amount_cents", "Amount", required=True, list=True),
        money("deposit_cents", "Enrollment deposit", list=True), F("frequency", "enum", options=["annual", "term"], list=True)],
        read={"all": ALL_USERS}, write={"all": FIN}, create=FIN, label_expr="name", icon="tag"),
    R("billing_profiles", "billing_profiles", "Billing profiles", "Finance", [
        F("student_id", "fk", ref="students", required=True, list=True), F("payer_guardian_id", "fk", ref="guardians", required=True, list=True),
        F("fee_structure_id", "fk", ref="fee_structures", required=True, list=True), F("created_at", "datetime", list=True, editable=False, create=False)],
        read={"all": FIN + ["registrar", "director"], "children": ["parent"]}, write={"all": FIN}, create=[], student_col="student_id", icon="wallet"),
    R("invoices", "invoices", "Student invoices", "Finance", [
        F("invoice_number", list=True, editable=False, create=False), F("student_id", "fk", ref="students", list=True, filter=True),
        F("guardian_id", "fk", ref="guardians", list=True), F("description", required=True, list=True),
        money("amount_cents", "Amount", required=True, list=True), money("paid_cents", "Paid", list=True, editable=False, create=False),
        F("due_date", "date", required=True, list=True),
        F("status", "enum", options=["draft", "issued", "partially_paid", "paid", "void"], list=True, filter=True, editable=False, create=False)],
        read={"all": FIN + ["director", "principal"], "fam": ["parent"]}, write={"all": FIN}, create=FIN,
        custom_scopes={"fam": _invoice_family}, label_expr="invoice_number", search=["invoice_number", "description"],
        order="t.due_date DESC", related=[("payments", "invoice_id", "Payments")], icon="receipt"),
    R("payments", "payments", "Payments", "Finance", [
        F("direction", "enum", options=["incoming", "outgoing"], list=True, filter=True), F("invoice_id", "fk", ref="invoices", list=True),
        F("supplier_invoice_id", "fk", ref="supplier_invoices", list=True), F("payroll_run_id", "fk", ref="payroll_runs", list=True),
        money("amount_cents", "Amount", list=True), F("method", list=True), F("reference", list=True), F("paid_on", "date", list=True), F("note")],
        read={"all": FIN + ["director"], "fam": ["parent"]}, write={}, create=[], custom_scopes={"fam": _payment_family},
        order="t.paid_on DESC", desc="Recorded payments. No real money moves: bank/payment-gateway integration is pending.", icon="cash"),
    R("budgets", "budgets", "Budgets", "Finance", [
        F("department_id", "fk", ref="departments", required=True, list=True, filter=True),
        F("academic_year_id", "fk", ref="academic_years", required=True, list=True, filter=True),
        F("category", "enum", options=["staffing", "operations", "resources", "capital"], required=True, list=True, filter=True),
        money("allocated_cents", "Allocated", required=True, list=True), money("committed_cents", "Committed", list=True, editable=False, create=False),
        money("spent_cents", "Spent", list=True, editable=False, create=False)],
        read={"all": FIN + EXEC, "department": ["head_of_department"]}, write={"all": FIN}, create=FIN, dept_col="department_id",
        label_expr="(SELECT code FROM departments WHERE id = department_id) || ' · ' || category", icon="pie"),
    R("expenses", "expenses", "Expenses", "Finance", [
        F("department_id", "fk", ref="departments", required=True, list=True, filter=True), F("budget_id", "fk", ref="budgets", list=True),
        F("description", required=True, list=True), money("amount_cents", "Amount", required=True, list=True),
        F("incurred_on", "date", list=True), F("source_type", list=True, editable=False, create=False)],
        read={"all": FIN + ["director", "principal"], "department": ["head_of_department"]}, write={"all": FIN}, create=FIN,
        dept_col="department_id", autofill={"recorded_by": "user_id"}, order="t.incurred_on DESC", icon="cash"),
    R("payroll_profiles", "payroll_profiles", "Payroll profiles", "Finance", [
        F("employee_id", "fk", ref="employees", list=True, editable=False), F("contract_id", "fk", ref="employee_contracts", list=True, editable=False),
        money("monthly_gross_cents", "Monthly gross (from contract)", list=True, editable=False),
        money("allowances_cents", "Allowances", list=True, editable=False),
        F("tax_rate_bp", "int", label="Tax rate (basis points)", list=True), money("social_security_cents", "Social security"),
        F("status", "enum", options=["active", "suspended"], list=True, filter=True), F("created_by_agent", list=True, editable=False)],
        read={"all": FIN + ["director"], "own_employee": STAFF}, write={"all": FIN}, create=[], employee_col="employee_id",
        desc="Created by the Finance agent from an ACTIVE contract. HR cannot edit payroll.", icon="wallet"),
    R("payroll_runs", "payroll_runs", "Payroll runs", "Finance", [
        F("period", list=True), F("status", "enum", options=["draft", "prepared", "reviewed", "approved", "disbursed", "cancelled"], list=True, filter=True),
        F("employee_count", "int", list=True), money("total_gross_cents", "Total gross", list=True), money("total_net_cents", "Total net", list=True),
        F("prepared_by", "fk", ref="users", list=True), F("approved_by", "fk", ref="users", list=True), F("disbursed_by", "fk", ref="users", list=True),
        F("workflow_instance_id", "fk", ref="workflow_instances")],
        read={"all": FIN + ["director"]}, write={}, create=[], label_expr="period", order="t.period DESC",
        related=[("payroll_records", "run_id", "Payroll lines")], icon="wallet"),
    R("payroll_records", "payroll_records", "Payslips", "Finance", [
        F("run_id", "fk", ref="payroll_runs", list=True, filter=True), F("employee_id", "fk", ref="employees", list=True),
        money("gross_cents", "Gross", list=True), money("allowances_cents", "Allowances", list=True), F("unpaid_leave_days", "real", list=True),
        money("unpaid_leave_deduction_cents", "Leave deduction", list=True), money("tax_cents", "Tax", list=True),
        money("social_security_cents", "Social security", list=True), money("net_cents", "Net", list=True)],
        read={"all": FIN + ["director"], "own_employee": STAFF}, write={}, create=[], employee_col="employee_id", icon="receipt"),

    # ===================== procurement & inventory
    R("suppliers", "suppliers", "Suppliers", "Procurement", [
        F("name", required=True, list=True), F("category", list=True, filter=True), F("contact_email", "email", list=True), F("phone"),
        F("tax_id"), F("rating", "real", list=True), F("on_time_delivery_pct", "real", list=True),
        F("status", "enum", options=["active", "suspended"], list=True, filter=True)],
        read={"all": ["procurement_officer", "finance_officer", "facilities_manager"] + EXEC}, write={"all": ["procurement_officer"]},
        create=["procurement_officer"], search=["name", "category"], order="t.name", icon="truck"),
    R("purchase_requests", "purchase_requests", "Purchase requests", "Procurement", [
        F("pr_number", list=True, editable=False, create=False), F("title", required=True, list=True),
        F("department_id", "fk", ref="departments", list=True, filter=True, editable=False, create=False),
        F("justification", "textarea", required=True), money("total_cents", "Estimated total", list=True, editable=False, create=False),
        F("supplier_id", "fk", ref="suppliers", list=True, label="Preferred supplier"),
        F("budget_id", "fk", ref="budgets", editable=False, create=False),
        F("status", "enum", options=["submitted", "procurement_reviewed", "budget_validated", "approved", "ordered", "received",
                                     "invoice_verified", "paid", "rejected"], list=True, filter=True, editable=False, create=False),
        F("requested_by_user_id", "fk", ref="users", list=True, editable=False, create=False),
        F("workflow_instance_id", "fk", ref="workflow_instances", editable=False, create=False),
        F("created_at", "datetime", list=True, editable=False, create=False)],
        read={"all": ["procurement_officer", "finance_officer", "facilities_manager"] + EXEC, "department": ["head_of_department"],
              "own_user": STAFF},
        write={}, create=[], dept_col="department_id", user_col="requested_by_user_id",
        label_expr="pr_number || ' ' || title", search=["pr_number", "title"],
        related=[("purchase_request_items", "pr_id", "Items"), ("quotations", "pr_id", "Quotations"), ("purchase_orders", "pr_id", "Purchase order")],
        desc="Raised from the Procurement page; each request runs the Procurement workflow (C).", icon="cart"),
    R("purchase_request_items", "purchase_request_items", "Requisition items", "Procurement", [
        F("pr_id", "fk", ref="purchase_requests", list=True), F("description", list=True), F("quantity", "int", list=True),
        money("unit_cost_cents", "Unit cost", list=True), F("inventory_item_id", "fk", ref="inventory_items", list=True)],
        read={}, inherit=("purchase_requests", "pr_id"), write={}, create=[], icon="cart"),
    R("quotations", "quotations", "Quotations", "Procurement", [
        F("pr_id", "fk", ref="purchase_requests", required=True, list=True), F("supplier_id", "fk", ref="suppliers", required=True, list=True),
        money("amount_cents", "Amount", required=True, list=True), F("valid_until", "date", list=True), F("selected", "bool", list=True)],
        read={"all": ["procurement_officer", "finance_officer"] + EXEC}, inherit=("purchase_requests", "pr_id"),
        write={"all": ["procurement_officer"]}, create=["procurement_officer"], icon="tag"),
    R("purchase_orders", "purchase_orders", "Purchase orders", "Procurement", [
        F("po_number", list=True), F("pr_id", "fk", ref="purchase_requests", list=True), F("supplier_id", "fk", ref="suppliers", list=True),
        money("total_cents", "Total", list=True), F("status", "enum", options=["issued", "received", "closed", "cancelled"], list=True, filter=True),
        F("issued_at", "datetime", list=True), F("expected_delivery", "date", list=True)],
        read={"all": ["procurement_officer", "finance_officer", "facilities_manager"] + EXEC, "dept": ["head_of_department"]},
        write={}, create=[], custom_scopes={"dept": _pr_dept}, label_expr="po_number", search=["po_number"],
        related=[("goods_receipts", "po_id", "Goods receipts"), ("supplier_invoices", "po_id", "Supplier invoices")], icon="doc"),
    R("goods_receipts", "goods_receipts", "Goods receipts", "Procurement", [
        F("po_id", "fk", ref="purchase_orders", list=True), F("received_by", "fk", ref="users", list=True), F("received_on", "date", list=True),
        F("complete", "bool", list=True), F("notes", "textarea")],
        read={"all": ["procurement_officer", "finance_officer", "facilities_manager"] + EXEC}, write={}, create=[], icon="box"),
    R("supplier_invoices", "supplier_invoices", "Supplier invoices", "Procurement", [
        F("po_id", "fk", ref="purchase_orders", required=True, list=True), F("supplier_id", "fk", ref="suppliers", required=True, list=True),
        F("invoice_ref", required=True, list=True), money("amount_cents", "Amount", required=True, list=True),
        F("status", "enum", options=["received", "matched", "mismatch", "paid"], list=True, filter=True, editable=False, create=False),
        F("received_on", "date", list=True)],
        read={"all": ["finance_officer", "procurement_officer", "director"]}, write={"all": FIN}, create=FIN + ["procurement_officer"],
        label_expr="invoice_ref", icon="receipt"),
    R("inventory_items", "inventory_items", "Inventory", "Procurement", [
        F("sku", required=True, list=True), F("name", required=True, list=True), F("category", list=True, filter=True),
        F("quantity", "int", list=True), F("reorder_level", "int", list=True), F("unit", list=True), F("room_id", "fk", ref="rooms", list=True)],
        read={"all": STAFF}, write={"all": ["procurement_officer", "facilities_manager", "librarian"]},
        create=["procurement_officer", "facilities_manager", "librarian"], search=["sku", "name", "category"], order="t.name",
        virtual_filters={"low_stock": "(t.quantity <= t.reorder_level AND ? = '1')"}, icon="box"),
    R("assets", "assets", "Asset register", "Procurement", [
        F("asset_tag", required=True, list=True), F("name", required=True, list=True), F("category", list=True, filter=True),
        money("purchase_cost_cents", "Cost", list=True), F("acquired_on", "date"),
        F("status", "enum", options=["in_service", "maintenance", "retired"], list=True, filter=True),
        F("assigned_employee_id", "fk", ref="employees", list=True), F("room_id", "fk", ref="rooms", list=True), F("po_id", "fk", ref="purchase_orders")],
        read={"all": ["procurement_officer", "facilities_manager", "it_admin", "finance_officer"] + EXEC, "own_employee": STAFF},
        write={"all": ["procurement_officer", "facilities_manager", "it_admin"]}, create=["procurement_officer", "facilities_manager", "it_admin"],
        employee_col="assigned_employee_id", search=["asset_tag", "name"], icon="laptop"),
    R("maintenance_requests", "maintenance_requests", "Maintenance requests", "Operations", [
        F("title", required=True, list=True), F("room_id", "fk", ref="rooms", list=True), F("description", "textarea"),
        F("priority", "enum", options=["low", "normal", "high", "urgent"], list=True, filter=True),
        F("status", "enum", options=["open", "in_progress", "done"], list=True, filter=True, create=False),
        F("assigned_employee_id", "fk", ref="employees", list=True), F("created_at", "datetime", list=True, editable=False, create=False)],
        read={"all": ["facilities_manager", "maintenance"] + EXEC, "own_user": STAFF},
        write={"all": ["facilities_manager", "maintenance"]}, create=STAFF, user_col="reported_by",
        autofill={"reported_by": "user_id"}, search=["title"], icon="wrench"),
    R("it_tickets", "it_tickets", "IT tickets", "Operations", [
        F("title", required=True, list=True), F("description", "textarea"),
        F("category", "enum", options=["support", "access_request", "incident", "security"], list=True, filter=True),
        F("priority", "enum", options=["low", "normal", "high", "urgent"], list=True, filter=True),
        F("status", "enum", options=["open", "in_progress", "resolved"], list=True, filter=True, create=False),
        F("assignee_user_id", "fk", ref="users", list=True, create=False), F("created_at", "datetime", list=True, editable=False, create=False)],
        read={"all": ["it_admin", "it_support"], "own_user": ALL_USERS}, write={"all": ["it_admin", "it_support"]}, create=ALL_USERS,
        user_col="requester_user_id", autofill={"requester_user_id": "user_id"}, search=["title"], icon="laptop"),

    # ===================== system
    R("users", "users", "User accounts", "System", [
        F("username", required=True, list=True, editable=False), F("display_name", required=True, list=True), F("email", "email", list=True),
        F("status", "enum", options=["pending", "active", "suspended", "archived"], list=True, filter=True),
        F("mfa_enabled", "bool", list=True, editable=False, create=False), F("last_login_at", "datetime", list=True, editable=False, create=False),
        F("is_demo", "bool", list=True, editable=False, create=False)],
        read={"all": ["it_admin", "super_admin"]}, write={"all": ["it_admin", "super_admin"]}, create=[],
        label_expr="display_name", search=["username", "display_name", "email"], order="t.username",
        desc="Roles are changed only through the privilege-change action (Super Administrator, confirmed and audited).", icon="key"),
    R("audit_logs", "audit_logs", "Audit log", "System", [
        F("at", "datetime", list=True), F("actor_user_id", "fk", ref="users", list=True, filter=True), F("actor_agent", list=True, filter=True),
        F("action", list=True, filter=True), F("entity_type", list=True, filter=True), F("entity_id", "int", list=True),
        F("outcome", "enum", options=["success", "denied", "error", "pending"], list=True, filter=True), F("detail", "json"), F("ip")],
        read={"all": ["it_admin", "super_admin", "director"]}, write={}, create=[], search=["action", "entity_type"],
        order="t.id DESC", icon="list"),
    R("compliance_frameworks", "compliance_frameworks", "Compliance frameworks", "System", [
        F("code", required=True, list=True), F("name", required=True, list=True), F("jurisdiction", required=True, list=True),
        F("enabled", "bool", list=True), F("notes", "textarea")],
        read={"all": EXEC + ["it_admin"]}, write={"all": ["super_admin"]}, create=["super_admin"], icon="scale"),
    R("data_retention_policies", "data_retention_policies", "Data retention", "System", [
        F("entity_type", required=True, list=True), F("retain_years", "int", required=True, list=True),
        F("action", "enum", options=["archive", "anonymise", "delete"], required=True, list=True), F("legal_basis", "textarea", list=True)],
        read={"all": EXEC + ["it_admin"]}, write={"all": ["super_admin"]}, create=["super_admin"], label_expr="entity_type", icon="archive"),
    R("ai_tasks", "ai_tasks", "Agent activity", "System", [
        F("created_at", "datetime", list=True), F("agent_key", list=True, filter=True), F("tool", list=True, filter=True),
        F("requested_by_user_id", "fk", ref="users", list=True), F("status", list=True, filter=True), F("engine", list=True),
        F("output_summary", list=True), F("input", "json")],
        read={"all": ["it_admin", "super_admin", "director"], "own_user": STAFF + ["student"]}, write={}, create=[],
        user_col="requested_by_user_id", order="t.id DESC", icon="bot"),
    R("workflow_instances", "workflow_instances", "Workflows", "System", [
        F("title", list=True), F("workflow_key", list=True, filter=True), F("status", list=True, filter=True),
        F("current_step_key", list=True), F("created_at", "datetime", list=True)],
        read={"all": STAFF}, write={}, create=[], label_expr="title", icon="flow"),
]

RESOURCES = {r.key: r for r in RESOURCES_LIST}

# Navigation is derived from resource readability + named permissions.
NAV = [
    ("Overview", [
        ("dashboard", "Dashboard", "#/dashboard", "home", None),
        ("tasks", "My tasks & approvals", "#/tasks", "inbox", "staff"),
        ("terminal", "Command terminal", "#/terminal", "terminal", "terminal.use"),
        ("agents", "AI agents", "#/agents", "bot", "staff"),
        ("workflows", "Workflows", "#/workflows", "flow", "staff"),
        ("reports", "Reports", "#/reports", "chart", "reports.any"),
    ]),
    ("Learning", [
        ("assistant", "Learning assistant", "#/assistant", "spark", "agent.student"),
        ("my_timetable", "Timetable", "#/timetable", "clock", "timetable.view"),
        ("curriculum", "Curriculum map", "#/curriculum", "map", "r:curriculum_maps"),
        ("lxd", "LXD test release", "#/lxd", "target", "lxd.test"),
        ("r:units", None, None, None, None), ("r:lessons", None, None, None, None),
        ("r:assessments", None, None, None, None), ("r:assignments", None, None, None, None),
        ("r:submissions", None, None, None, None),
        ("gradebook", "Gradebook", "#/gradebook", "star", "academics.grade"),
        ("r:grades", None, None, None, None),
        ("attendance_take", "Take attendance", "#/attendance", "check", "attendance.take"),
        ("r:portfolio_entries", None, None, None, None), ("r:resources", None, None, None, None),
        ("r:rubrics", None, None, None, None), ("r:curriculum_standards", None, None, None, None),
    ]),
    ("Students", [
        ("r:students", None, None, None, None), ("r:guardians", None, None, None, None), ("r:classes", None, None, None, None),
        ("r:attendance_records", None, None, None, None), ("r:behavior_records", None, None, None, None),
        ("r:support_referrals", None, None, None, None), ("r:intervention_plans", None, None, None, None),
        ("r:concern_flags", None, None, None, None), ("r:health_visits", None, None, None, None),
        ("safeguarding_report", "Report a concern", "#/safeguarding/report", "shield", "safeguarding.report"),
        ("r:safeguarding_cases", None, None, None, None),
    ]),
    ("Admissions", [
        ("r:admission_inquiries", None, None, None, None), ("r:admission_applications", None, None, None, None),
        ("r:enrollments", None, None, None, None), ("r:onboarding_tasks", None, None, None, None),
    ]),
    ("People", [
        ("r:employees", None, None, None, None), ("staffing", "Request staff", "#/hr/staffing-request", "user-plus", "staffing.request"),
        ("r:job_positions", None, None, None, None), ("r:recruitment_applications", None, None, None, None),
        ("r:employee_contracts", None, None, None, None), ("r:employee_credentials", None, None, None, None),
        ("r:leave_requests", None, None, None, None), ("r:performance_reviews", None, None, None, None),
        ("r:cpd_records", None, None, None, None), ("r:professional_goals", None, None, None, None),
        ("r:classroom_observations", None, None, None, None),
    ]),
    ("Finance", [
        ("r:budgets", None, None, None, None), ("r:fee_structures", None, None, None, None), ("r:invoices", None, None, None, None),
        ("r:payments", None, None, None, None), ("r:billing_profiles", None, None, None, None), ("r:expenses", None, None, None, None),
        ("payroll", "Payroll", "#/finance/payroll", "wallet", "finance.payroll.prepare"),
        ("r:payroll_runs", None, None, None, None), ("r:payroll_profiles", None, None, None, None), ("r:payroll_records", None, None, None, None),
    ]),
    ("Procurement", [
        ("procure_new", "New purchase request", "#/procurement/new", "cart", "procurement.request"),
        ("r:purchase_requests", None, None, None, None), ("r:suppliers", None, None, None, None), ("r:quotations", None, None, None, None),
        ("r:purchase_orders", None, None, None, None), ("r:goods_receipts", None, None, None, None), ("r:supplier_invoices", None, None, None, None),
        ("r:inventory_items", None, None, None, None), ("r:assets", None, None, None, None),
    ]),
    ("Operations", [
        ("timetable_admin", "Timetable builder", "#/timetable/builder", "clock", "timetable.manage"),
        ("r:school_events", None, None, None, None), ("r:rooms", None, None, None, None), ("r:substitutions", None, None, None, None),
        ("r:maintenance_requests", None, None, None, None), ("r:it_tickets", None, None, None, None),
    ]),
    ("Communication", [
        ("r:messages", None, None, None, None), ("r:communications", None, None, None, None),
        ("r:meeting_slots", None, None, None, None), ("r:consent_forms", None, None, None, None), ("r:consent_responses", None, None, None, None),
    ]),
    ("System", [
        ("r:users", None, None, None, None), ("access", "Access matrix", "#/system/access", "key", "it.system"),
        ("system", "System & integrations", "#/system", "server", "it.system"),
        ("r:audit_logs", None, None, None, None), ("r:ai_tasks", None, None, None, None),
        ("r:compliance_frameworks", None, None, None, None), ("r:data_retention_policies", None, None, None, None),
        ("r:departments", None, None, None, None), ("r:academic_years", None, None, None, None), ("r:terms", None, None, None, None),
        ("r:year_levels", None, None, None, None), ("r:subjects", None, None, None, None), ("r:teaching_assignments", None, None, None, None),
        ("r:teachers", None, None, None, None), ("r:timetable_periods", None, None, None, None),
    ]),
]

# Students & parents get a deliberately small navigation.
STUDENT_NAV = ["dashboard", "assistant", "my_timetable", "r:units", "r:assignments", "r:submissions", "r:grades",
               "r:portfolio_entries", "r:attendance_records", "r:school_events", "r:communications", "r:messages", "r:resources", "r:it_tickets"]
PARENT_NAV = ["dashboard", "r:students", "my_timetable", "r:attendance_records", "r:grades", "r:portfolio_entries", "r:assignments",
              "r:invoices", "r:payments", "r:consent_forms", "r:consent_responses", "r:meeting_slots", "r:messages",
              "r:communications", "r:school_events", "r:intervention_plans", "r:health_visits"]
PARENT_LABELS = {"r:students": "My children", "r:invoices": "Fee statements", "r:payments": "Payment history"}
STUDENT_LABELS = {"r:units": "My units of inquiry", "r:assignments": "Tasks & homework", "r:grades": "Grades & feedback",
                  "r:portfolio_entries": "My portfolio", "r:attendance_records": "My attendance", "r:communications": "Announcements",
                  "r:submissions": "My submissions", "r:resources": "Learning resources"}
