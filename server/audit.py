"""Audit trail writer. Every consequential action and every denial is recorded."""
import json


def log(conn, ctx, action, entity_type=None, entity_id=None, outcome="success", detail=None, agent=None):
    conn.execute(
        "INSERT INTO audit_logs (actor_user_id, actor_agent, action, entity_type, entity_id, outcome, detail, ip) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (
            getattr(ctx, "user_id", None) if ctx else None,
            agent,
            action,
            entity_type,
            entity_id,
            outcome,
            json.dumps(detail, default=str) if detail is not None else None,
            getattr(ctx, "ip", None) if ctx else None,
        ),
    )


def version(conn, ctx, entity_type, entity_id, data):
    nxt = conn.execute(
        "SELECT COALESCE(MAX(version),0)+1 FROM record_versions WHERE entity_type=? AND entity_id=?",
        (entity_type, entity_id)).fetchone()[0]
    conn.execute(
        "INSERT INTO record_versions (entity_type, entity_id, version, data, changed_by) VALUES (?,?,?,?,?)",
        (entity_type, entity_id, nxt, json.dumps(data, default=str), getattr(ctx, "user_id", None)))
    return nxt
