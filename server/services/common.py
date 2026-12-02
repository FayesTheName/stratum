"""Small shared helpers for domain services."""
import datetime as dt

from .. import db


def today():
    return dt.date.today()


def today_s():
    return dt.date.today().isoformat()


def current_ay(conn):
    return db.row(conn, "SELECT * FROM academic_years WHERE is_current=1 ORDER BY start_date DESC LIMIT 1")


def previous_ay(conn):
    cur = current_ay(conn)
    if not cur:
        return None
    return db.row(conn, "SELECT * FROM academic_years WHERE start_date < ? ORDER BY start_date DESC LIMIT 1", (cur["start_date"],))


def current_term(conn):
    t = db.row(conn, "SELECT * FROM terms WHERE start_date <= ? AND end_date >= ? ORDER BY start_date DESC LIMIT 1", (today_s(), today_s()))
    if t:
        return t
    return db.row(conn, "SELECT * FROM terms WHERE start_date <= ? ORDER BY start_date DESC LIMIT 1", (today_s(),))


def next_number(conn, table, column, prefix):
    year = today().year
    n = db.scalar(conn, "SELECT COUNT(*) FROM %s WHERE %s LIKE ?" % (table, column), ("%s-%d-%%" % (prefix, year),), 0) + 1
    while db.scalar(conn, "SELECT 1 FROM %s WHERE %s = ?" % (table, column), ("%s-%d-%04d" % (prefix, year, n),)):
        n += 1
    return "%s-%d-%04d" % (prefix, year, n)


def money(cents, currency="USD"):
    if cents is None:
        return "—"
    return "%s %s" % (currency, "{:,.2f}".format(cents / 100.0))


def week_bounds(d=None):
    d = d or today()
    start = d - dt.timedelta(days=d.weekday())
    return start, start + dt.timedelta(days=6)


def school_days_back(n, end=None):
    """Return the last n weekdays up to and including end (default today)."""
    d = end or today()
    out = []
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d -= dt.timedelta(days=1)
    return list(reversed(out))
