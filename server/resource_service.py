"""Generic, permission-aware CRUD over the resource registry (with validation, versioning, audit, CSV)."""
import csv
import datetime as dt
import io
import json
import re

from . import audit, db
from .errors import ApiError
from .resources import RESOURCES
from .scopes import can_create, can_read_any, can_write_any, compile_scope

HOOKS = {"before_create": {}, "after_create": {}, "before_update": {}, "after_update": {}}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DATETIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2})?")


def hook(kind, key):
    def deco(fn):
        HOOKS[kind][key] = fn
        return fn
    return deco


def get_resource(key):
    r = RESOURCES.get(key)
    if not r:
        raise ApiError(404, "not_found", "Unknown resource '%s'" % key)
    return r


def visible_fields(ctx, r):
    return [f for f in r.fields if f.roles is None or ctx.has_any(f.roles)]


def _select(ctx, r):
    cols = ["t.id"]
    for f in visible_fields(ctx, r):
        cols.append("t.%s" % f.name)
        if f.type == "fk" and f.ref in RESOURCES:
            ref = RESOURCES[f.ref]
            cols.append("(SELECT %s FROM %s x WHERE x.id = t.%s) AS %s__label" % (ref.label_expr, ref.table, f.name, f.name))
    cols.append("(%s) AS _label" % _qualified_label(r))
    return ", ".join(cols)


def _qualified_label(r):
    # label_expr uses bare column names; evaluate it against the current row via a correlated subquery
    return "SELECT %s FROM %s y WHERE y.id = t.id" % (r.label_expr, r.table)


def _decode(r, rowd):
    for f in r.fields:
        if f.type == "json" and isinstance(rowd.get(f.name), str):
            try:
                rowd[f.name] = json.loads(rowd[f.name])
            except ValueError:
                pass
        if f.type == "bool" and f.name in rowd and rowd[f.name] is not None:
            rowd[f.name] = bool(rowd[f.name])
    return rowd


def list_records(conn, ctx, key, params):
    r = get_resource(key)
    if not can_read_any(ctx, r):
        audit.log(conn, ctx, "resource.list", key, outcome="denied")
        raise ApiError(403, "forbidden", "You do not have access to %s." % r.label)
    where, args = compile_scope(ctx, r, "read")
    clauses, cargs = [where], list(args)
    vis = {f.name: f for f in visible_fields(ctx, r)}
    for k, v in params.items():
        if v in (None, ""):
            continue
        if k.startswith("f."):
            name = k[2:]
            if name not in vis:
                raise ApiError(400, "bad_filter", "Cannot filter on %s" % name)
            clauses.append("t.%s = ?" % name)
            cargs.append(_coerce_filter(vis[name], v))
        elif k.startswith("v."):
            name = k[2:]
            if name not in r.virtual_filters:
                raise ApiError(400, "bad_filter", "Unknown filter %s" % name)
            clauses.append(r.virtual_filters[name])
            cargs.append(v)
    q = (params.get("q") or "").strip()
    if q:
        search_cols = [c for c in r.search if c in vis] or [f.name for f in vis.values() if f.type in ("text",)][:3]
        if search_cols:
            clauses.append("(" + " OR ".join("t.%s LIKE ?" % c for c in search_cols) + ")")
            cargs.extend(["%" + q.replace("%", "") + "%"] * len(search_cols))
    order = r.order
    sort = params.get("sort")
    if sort:
        desc = sort.startswith("-")
        name = sort.lstrip("-")
        if name in vis or name == "id":
            order = "t.%s %s" % (name, "DESC" if desc else "ASC")
    per_page = min(max(int(params.get("per_page") or 50), 1), 500)
    page = max(int(params.get("page") or 1), 1)
    wsql = " AND ".join("(%s)" % c for c in clauses)
    total = db.scalar(conn, "SELECT COUNT(*) FROM %s t WHERE %s" % (r.table, wsql), cargs, 0)
    data = db.rows(conn, "SELECT %s FROM %s t WHERE %s ORDER BY %s LIMIT ? OFFSET ?" % (_select(ctx, r), r.table, wsql, order),
                   cargs + [per_page, (page - 1) * per_page])
    if r.audit_reads:
        audit.log(conn, ctx, "resource.list", key, detail={"count": len(data), "q": q})
    return {"rows": [_decode(r, d) for d in data], "total": total, "page": page, "per_page": per_page}


def _coerce_filter(f, v):
    if f.type in ("int", "fk"):
        try:
            return int(v)
        except ValueError:
            raise ApiError(400, "bad_filter", "%s must be a number" % f.label)
    if f.type == "bool":
        return 1 if str(v).lower() in ("1", "true", "yes") else 0
    return v


def get_record(conn, ctx, key, rid, mode="read"):
    r = get_resource(key)
    if mode == "read" and not can_read_any(ctx, r):
        raise ApiError(403, "forbidden", "You do not have access to %s." % r.label)
    where, args = compile_scope(ctx, r, mode)
    rec = db.row(conn, "SELECT %s FROM %s t WHERE t.id = ? AND %s" % (_select(ctx, r), r.table, where), [rid] + args)
    if not rec:
        # Same answer whether it doesn't exist or is out of scope (no existence leaks).
        audit.log(conn, ctx, "resource.%s" % mode, key, rid, outcome="denied")
        raise ApiError(404, "not_found", "%s not found or not accessible." % r.singular)
    if r.audit_reads and mode == "read":
        audit.log(conn, ctx, "resource.read", key, rid)
    return _decode(r, rec)


def describe_record(conn, ctx, key, rid):
    r = get_resource(key)
    rec = get_record(conn, ctx, key, rid)
    related = []
    for rk, spec, label in r.related:
        rr = RESOURCES.get(rk)
        if rr and can_read_any(ctx, rr):
            name = spec.split(":")[0]
            pref = "v." if ":" in spec else "f."
            related.append({"resource": rk, "label": label, "filter": {pref + name: rid}})
    versions = []
    if r.versioned:
        versions = db.rows(conn, "SELECT v.version, v.changed_at, u.display_name AS changed_by FROM record_versions v "
                                 "LEFT JOIN users u ON u.id = v.changed_by WHERE entity_type=? AND entity_id=? ORDER BY version DESC LIMIT 20",
                           (key, rid))
    can_edit = can_write_any(ctx, r) and _in_write_scope(conn, ctx, r, rid)
    return {"record": rec, "related": related, "versions": versions, "can_edit": can_edit}


def _in_write_scope(conn, ctx, r, rid):
    where, args = compile_scope(ctx, r, "write")
    return bool(db.scalar(conn, "SELECT 1 FROM %s t WHERE t.id=? AND %s" % (r.table, where), [rid] + args))


# ---------------------------------------------------------------- validation
def _validate(conn, ctx, r, data, creating):
    out, errors = {}, {}
    vis = {f.name: f for f in visible_fields(ctx, r)}
    for k in data:
        if k.startswith("_"):
            continue
        if k not in r.field_map:
            errors[k] = "Unknown field"
            continue
        f = r.field_map[k]
        if k not in vis:
            errors[k] = "Not permitted"
            continue
        if creating and not f.create:
            errors[k] = "Set by the system"
            continue
        if not creating and not f.editable:
            errors[k] = "Read-only"
            continue
        if f.write_roles and not ctx.has_any(f.write_roles):
            errors[k] = "Your role cannot change this field"
            continue
        try:
            out[k] = coerce(conn, ctx, f, data[k])
        except ValueError as e:
            errors[k] = str(e)
    if creating:
        for f in r.fields:
            if f.required and f.create and out.get(f.name) in (None, "") and f.name not in r.autofill:
                errors[f.name] = "Required"
    else:
        for k, v in out.items():
            if r.field_map[k].required and v in (None, ""):
                errors[k] = "Required"
    if errors:
        raise ApiError(422, "validation", "Please correct the highlighted fields.", {"fields": errors})
    return out


def coerce(conn, ctx, f, v):
    if v is None or v == "":
        return None
    t = f.type
    if t in ("text", "textarea", "email", "url", "enum"):
        v = str(v).strip()
        if len(v) > f.maxlen:
            raise ValueError("Too long (max %d)" % f.maxlen)
        if t == "email" and not EMAIL_RE.match(v):
            raise ValueError("Enter a valid email address")
        if t == "url" and not re.match(r"^https?://", v):
            raise ValueError("Must start with http:// or https://")
        if t == "enum" and v not in (f.options or []):
            raise ValueError("Choose one of: %s" % ", ".join(f.options))
        return v
    if t in ("int", "money"):
        try:
            iv = int(v)
        except (TypeError, ValueError):
            raise ValueError("Must be a whole number")
        if t == "money" and iv < 0:
            raise ValueError("Cannot be negative")
        return iv
    if t == "real":
        try:
            return float(v)
        except (TypeError, ValueError):
            raise ValueError("Must be a number")
    if t == "bool":
        return 1 if v in (True, 1, "1", "true", "on", "yes") else 0
    if t == "date":
        v = str(v)[:10]
        if not DATE_RE.match(v):
            raise ValueError("Use YYYY-MM-DD")
        dt.date.fromisoformat(v)
        return v
    if t == "datetime":
        v = str(v).replace("T", " ")
        if not DATETIME_RE.match(v):
            raise ValueError("Use YYYY-MM-DD HH:MM")
        return v[:19] if len(v) >= 16 else v
    if t == "json":
        if isinstance(v, str):
            try:
                json.loads(v)
            except ValueError:
                raise ValueError("Must be valid JSON")
            return v
        return json.dumps(v)
    if t == "fk":
        try:
            iv = int(v)
        except (TypeError, ValueError):
            raise ValueError("Invalid reference")
        ref = RESOURCES.get(f.ref)
        if ref is not None:
            if not db.scalar(conn, "SELECT 1 FROM %s WHERE id=?" % ref.table, (iv,)):
                raise ValueError("Referenced %s does not exist" % ref.singular.lower())
            if f.scoped:
                where, args = compile_scope(ctx, ref, "read")
                if not db.scalar(conn, "SELECT 1 FROM %s t WHERE t.id=? AND %s" % (ref.table, where), [iv] + args):
                    raise ValueError("You do not have access to that %s" % ref.singular.lower())
        return iv
    return v


def _autofill(conn, ctx, r, data):
    for col, src in r.autofill.items():
        if col in data and data[col] is not None and r.field_map.get(col) and r.field_map[col].create:
            continue
        if src == "school":
            val = db.scalar(conn, "SELECT id FROM schools ORDER BY id LIMIT 1")
        elif src == "now":
            val = dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
        else:
            val = getattr(ctx, src, None)
        if val is None and r.field_map.get(col) is not None and r.field_map[col].required:
            raise ApiError(403, "forbidden", "Your account is not linked to the record this requires (%s)." % src)
        data[col] = val


# ---------------------------------------------------------------- writes
def create_record(conn, ctx, key, data):
    r = get_resource(key)
    if not can_create(ctx, r):
        audit.log(conn, ctx, "resource.create", key, outcome="denied")
        raise ApiError(403, "forbidden", "You cannot create %s." % r.label.lower())
    clean = _validate(conn, ctx, r, data, creating=True)
    with db.tx(conn):
        _autofill(conn, ctx, r, clean)
        if key in HOOKS["before_create"]:
            HOOKS["before_create"][key](conn, ctx, clean)
        try:
            rid = db.insert(conn, r.table, clean)
        except Exception as e:  # sqlite3.IntegrityError
            raise ApiError(409, "conflict", _integrity_message(e))
        # Row-level check: the new row must be inside the creator's read scope.
        where, args = compile_scope(ctx, r, "read")
        if not db.scalar(conn, "SELECT 1 FROM %s t WHERE t.id=? AND %s" % (r.table, where), [rid] + args):
            raise ApiError(403, "forbidden", "That record is outside your permitted scope.")
        if r.versioned:
            audit.version(conn, ctx, key, rid, clean)
        audit.log(conn, ctx, "resource.create", key, rid, detail=_redact(r, clean))
        if key in HOOKS["after_create"]:
            HOOKS["after_create"][key](conn, ctx, rid, clean)
    return get_record(conn, ctx, key, rid)


def update_record(conn, ctx, key, rid, data):
    r = get_resource(key)
    if not can_write_any(ctx, r):
        audit.log(conn, ctx, "resource.update", key, rid, outcome="denied")
        raise ApiError(403, "forbidden", "You cannot edit %s." % r.label.lower())
    existing = get_record(conn, ctx, key, rid, mode="write")
    clean = _validate(conn, ctx, r, data, creating=False)
    changed = {k: v for k, v in clean.items() if existing.get(k) != v and not (isinstance(existing.get(k), bool) and int(existing.get(k)) == v)}
    for k in changed:
        f = r.field_map[k]
        if f.confirm_perm:
            if k == "status" and changed[k] != "closed" and key == "safeguarding_cases":
                continue
            if not ctx.can(f.confirm_perm):
                audit.log(conn, ctx, "resource.update", key, rid, outcome="denied", detail={"field": k, "needs": f.confirm_perm})
                raise ApiError(403, "forbidden", "Changing '%s' requires the %s permission." % (f.label, f.confirm_perm))
            if data.get("_confirm") is not True:
                raise ApiError(428, "confirmation_required", "Changing '%s' is a high-impact action. Confirm to proceed." % f.label,
                               {"field": k})
    if not changed:
        return existing
    with db.tx(conn):
        if key in HOOKS["before_update"]:
            HOOKS["before_update"][key](conn, ctx, rid, existing, changed)
        try:
            db.update(conn, r.table, rid, changed)
        except Exception as e:
            raise ApiError(409, "conflict", _integrity_message(e))
        if r.versioned:
            full = db.row(conn, "SELECT * FROM %s WHERE id=?" % r.table, (rid,))
            audit.version(conn, ctx, key, rid, full)
        audit.log(conn, ctx, "resource.update", key, rid, detail={"changed": _redact(r, changed)})
        if key in HOOKS["after_update"]:
            HOOKS["after_update"][key](conn, ctx, rid, existing, changed)
    return get_record(conn, ctx, key, rid)


def _redact(r, data):
    out = {}
    for k, v in data.items():
        f = r.field_map.get(k)
        out[k] = "[restricted]" if (f is not None and f.roles) or r.audit_reads else v
    return out


def _integrity_message(e):
    msg = str(e)
    if "UNIQUE" in msg:
        return "A matching record already exists (duplicate prevented): " + msg.split(":")[-1].strip()
    if "FOREIGN KEY" in msg:
        return "A referenced record does not exist."
    if "CHECK" in msg:
        return "A value is outside the allowed range."
    return "The change could not be saved: " + msg


def export_csv(conn, ctx, key, params):
    params = dict(params)
    params["per_page"] = 500
    res = list_records(conn, ctx, key, params)
    r = get_resource(key)
    fields = [f for f in visible_fields(ctx, r)]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id"] + [f.label for f in fields])
    for row_ in res["rows"]:
        vals = [row_["id"]]
        for f in fields:
            v = row_.get(f.name + "__label") if f.type == "fk" else row_.get(f.name)
            if f.type == "money" and v is not None:
                v = "%.2f" % (v / 100.0)
            vals.append(_csv_safe(v))
        w.writerow(vals)
    audit.log(conn, ctx, "resource.export", key, detail={"rows": len(res["rows"])})
    return buf.getvalue()


def _csv_safe(v):
    # Prevent CSV/formula injection when opened in spreadsheet software
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@"):
        return "'" + v
    return v


def global_search(conn, ctx, q, limit=5):
    q = (q or "").strip()
    if len(q) < 2:
        return []
    out = []
    for r in RESOURCES.values():
        if not r.search or not can_read_any(ctx, r):
            continue
        try:
            res = list_records(conn, ctx, r.key, {"q": q, "per_page": limit})
        except ApiError:
            continue
        if res["total"]:
            out.append({"resource": r.key, "label": r.label, "total": res["total"],
                        "items": [{"id": x["id"], "label": x.get("_label")} for x in res["rows"]]})
    audit.log(conn, ctx, "search", detail={"q": q[:60], "groups": len(out)})
    return out
