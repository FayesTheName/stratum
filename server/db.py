"""Database access: connections, transactions, migrations, small query helpers.

SQL is kept close to ANSI so the schema can move to PostgreSQL (see docs/01-ARCHITECTURE.md).
"""
import contextlib
import json
import sqlite3

from .config import MIGRATIONS_DIR, config


def connect(path=None):
    conn = sqlite3.connect(path or config.db_path, timeout=15, isolation_level=None,
                           check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 15000")
    return conn


@contextlib.contextmanager
def tx(conn):
    """Atomic unit of work. Nested calls reuse the outer transaction via savepoints."""
    if conn.in_transaction:
        name = "sp_%d" % id(object())
        conn.execute("SAVEPOINT " + name)
        try:
            yield conn
            conn.execute("RELEASE " + name)
        except BaseException:
            conn.execute("ROLLBACK TO " + name)
            conn.execute("RELEASE " + name)
            raise
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def rows(conn, sql, params=()):
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def row(conn, sql, params=()):
    r = conn.execute(sql, params).fetchone()
    return dict(r) if r else None


def scalar(conn, sql, params=(), default=None):
    r = conn.execute(sql, params).fetchone()
    if r is None or r[0] is None:
        return default
    return r[0]


def insert(conn, table, data):
    cols = list(data.keys())
    sql = "INSERT INTO %s (%s) VALUES (%s)" % (table, ", ".join(cols), ", ".join("?" * len(cols)))
    cur = conn.execute(sql, [_adapt(data[c]) for c in cols])
    return cur.lastrowid


def update(conn, table, row_id, data):
    if not data:
        return
    cols = list(data.keys())
    sql = "UPDATE %s SET %s WHERE id = ?" % (table, ", ".join("%s = ?" % c for c in cols))
    conn.execute(sql, [_adapt(data[c]) for c in cols] + [row_id])


def _adapt(v):
    if isinstance(v, (dict, list)):
        return json.dumps(v)
    if isinstance(v, bool):
        return int(v)
    return v


def migrate(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT (datetime('now')))")
    applied = {r[0] for r in conn.execute("SELECT version FROM schema_migrations")}
    done = []
    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        if path.name in applied:
            continue
        # executescript commits implicitly; run each file then record it.
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.executescript("BEGIN;\n" + path.read_text() + "\nINSERT INTO schema_migrations(version) VALUES ('%s');\nCOMMIT;" % path.name)
        conn.execute("PRAGMA foreign_keys = ON")
        done.append(path.name)
    return done


def init_db(path=None):
    conn = connect(path)
    conn.execute("PRAGMA journal_mode = WAL")
    migrate(conn)
    return conn
