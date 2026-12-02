"""Row-level (attribute-based) access scopes.

A resource declares which roles get which scope, e.g. ``read={"all": [...], "teaching": ["teacher"],
"children": ["parent"]}``. For a user holding several roles the scopes are OR-ed. Each scope compiles
to a SQL predicate on alias ``t``. A user with no matching scope gets ``0=1`` (sees nothing).
"""

TAUGHT_STUDENTS = (
    "SELECT ce.student_id FROM class_enrollments ce JOIN classes c ON c.id = ce.class_id "
    "WHERE c.homeroom_teacher_id = ? OR ce.class_id IN (SELECT class_id FROM teaching_assignments WHERE teacher_id = ?)")
CHILDREN = "SELECT student_id FROM student_guardians WHERE guardian_id = ? AND verified = 1"
STUDENT_CLASSES = "SELECT class_id FROM class_enrollments WHERE student_id = ?"
CHILD_CLASSES = "SELECT class_id FROM class_enrollments WHERE student_id IN (%s)" % CHILDREN
STUDENT_YEAR_MAPS = ("SELECT id FROM curriculum_maps WHERE status='published' AND year_level_id = "
                     "(SELECT year_level_id FROM students WHERE id = ?)")
CHILD_YEAR_MAPS = ("SELECT id FROM curriculum_maps WHERE status='published' AND year_level_id IN "
                   "(SELECT year_level_id FROM students WHERE id IN (%s))" % CHILDREN)


def _none():
    return "0=1", []


def scope_all(ctx, r):
    return "1=1", []


def scope_own_student(ctx, r):
    if not ctx.student_id or not r.student_col:
        return _none()
    return "t.%s = ?" % r.student_col, [ctx.student_id]


def scope_children(ctx, r):
    if not ctx.guardian_id or not r.student_col:
        return _none()
    return "t.%s IN (%s)" % (r.student_col, CHILDREN), [ctx.guardian_id]


def scope_teaching(ctx, r):
    if not ctx.teacher_id or not r.student_col:
        # teaching assistants are not teachers; give them the classes of their department? -> none
        return _none()
    return "t.%s IN (%s)" % (r.student_col, TAUGHT_STUDENTS), [ctx.teacher_id, ctx.teacher_id]


def scope_own_employee(ctx, r):
    if not ctx.employee_id or not r.employee_col:
        return _none()
    return "t.%s = ?" % r.employee_col, [ctx.employee_id]


def scope_department(ctx, r):
    if not ctx.department_id or not r.dept_col:
        return _none()
    return "t.%s = ?" % r.dept_col, [ctx.department_id]


def scope_own_user(ctx, r):
    if not r.user_col:
        return _none()
    cols = r.user_col if isinstance(r.user_col, (list, tuple)) else [r.user_col]
    return "(" + " OR ".join("t.%s = ?" % c for c in cols) + ")", [ctx.user_id] * len(cols)


SCOPES = {
    "all": scope_all,
    "own_student": scope_own_student,
    "children": scope_children,
    "teaching": scope_teaching,
    "own_employee": scope_own_employee,
    "department": scope_department,
    "own_user": scope_own_user,
}


def compile_scope(ctx, r, mode="read"):
    """Return (sql, params) predicate for resource r for this user, or ('0=1', [])."""
    spec = r.read if mode == "read" else r.write
    if r.inherit and mode == "read":
        parent_key, fk = r.inherit
        from .resources import RESOURCES
        parent = RESOURCES[parent_key]
        psql, pparams = compile_scope(ctx, parent, "read")
        own_sql, own_params = _compile_spec(ctx, r, spec) if spec else ("0=1", [])
        sql = "(t.%s IN (SELECT t.id FROM %s t WHERE %s) OR %s)" % (fk, parent.table, psql, own_sql)
        return sql, pparams + own_params
    return _compile_spec(ctx, r, spec)


def _compile_spec(ctx, r, spec):
    parts, params = [], []
    for scope_name, roles in (spec or {}).items():
        if not ctx.has_any(roles):
            continue
        fn = r.custom_scopes.get(scope_name) or SCOPES.get(scope_name)
        if fn is None:
            raise KeyError("unknown scope %s on %s" % (scope_name, r.key))
        sql, p = fn(ctx, r)
        if sql == "1=1":
            extra = r.scope_extra.get(scope_name)
            if not extra:
                return "1=1", []
        extra = r.scope_extra.get(scope_name)
        if extra:
            sql = "(%s AND %s)" % (sql, extra)
        parts.append("(%s)" % sql)
        params.extend(p)
    if not parts:
        return "0=1", []
    return "(" + " OR ".join(parts) + ")", params


def can_read_any(ctx, r):
    if r.inherit and RESOURCE_PARENT_READABLE(ctx, r):
        return True
    return any(ctx.has_any(roles) for roles in (r.read or {}).values())


def RESOURCE_PARENT_READABLE(ctx, r):
    from .resources import RESOURCES
    return can_read_any(ctx, RESOURCES[r.inherit[0]])


def can_write_any(ctx, r):
    return any(ctx.has_any(roles) for roles in (r.write or {}).values())


def can_create(ctx, r):
    return ctx.has_any(r.create or [])
