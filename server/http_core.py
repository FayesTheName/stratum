"""Minimal, dependency-free HTTP layer: routing, JSON, cookies, sessions, CSRF, security headers, static files."""
import datetime as dt
import json
import mimetypes
import re
import traceback
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import audit, db
from .config import WEB_DIR, config
from .errors import ApiError
from .rbac import load_context
from .security import iso, limiter, token_hash, utcnow

SESSION_COOKIE = "sos_session"
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
       "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")


class Request:
    def __init__(self, handler, method, path, query, body, conn):
        self.handler, self.method, self.path, self.query, self.body, self.conn = handler, method, path, query, body, conn
        self.headers = handler.headers
        self.ip = handler.client_address[0]
        self.ctx = None
        self.session = None
        self.params = {}
        self.set_cookies = []
        c = SimpleCookie()
        try:
            c.load(self.headers.get("Cookie") or "")
        except Exception:
            pass
        self.cookies = {k: v.value for k, v in c.items()}

    def json(self):
        if not self.body:
            return {}
        try:
            data = json.loads(self.body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise ApiError(400, "bad_json", "Request body must be valid JSON.")
        if not isinstance(data, dict):
            raise ApiError(400, "bad_json", "Request body must be a JSON object.")
        return data


class Response:
    def __init__(self, body, status=200, content_type="application/json; charset=utf-8", headers=None):
        self.body, self.status, self.content_type, self.headers = body, status, content_type, headers or {}


class Router:
    def __init__(self):
        self.routes = []

    def add(self, method, pattern, fn, auth=True):
        rx = re.compile("^" + re.sub(r"\{(\w+)\}", r"(?P<\1>[^/]+)", pattern) + "$")
        self.routes.append((method, rx, fn, auth))

    def match(self, method, path):
        allowed = False
        for m, rx, fn, auth in self.routes:
            mo = rx.match(path)
            if mo:
                if m == method:
                    return fn, auth, mo.groupdict()
                allowed = True
        if allowed:
            raise ApiError(405, "method_not_allowed", "Method not allowed")
        raise ApiError(404, "not_found", "No such endpoint")


router = Router()


def route(method, pattern, auth=True):
    def deco(fn):
        router.add(method, pattern, fn, auth)
        return fn
    return deco


# ---------------------------------------------------------------- sessions
def load_session(req):
    tok = req.cookies.get(SESSION_COOKIE)
    if not tok:
        return None
    s = db.row(req.conn, "SELECT * FROM sessions WHERE token_hash=?", (token_hash(tok),))
    if not s:
        return None
    now = utcnow()
    idle_limit = dt.datetime.strptime(s["last_seen_at"], "%Y-%m-%d %H:%M:%S") + dt.timedelta(minutes=config.session_idle_minutes)
    if now > dt.datetime.strptime(s["expires_at"], "%Y-%m-%d %H:%M:%S") or now > idle_limit:
        req.conn.execute("DELETE FROM sessions WHERE id=?", (s["id"],))
        return None
    req.conn.execute("UPDATE sessions SET last_seen_at=? WHERE id=?", (iso(now), s["id"]))
    return s


def session_cookie(token, max_age=None):
    parts = ["%s=%s" % (SESSION_COOKIE, token), "Path=/", "HttpOnly", "SameSite=Strict"]
    if config.cookie_secure:
        parts.append("Secure")
    if max_age is not None:
        parts.append("Max-Age=%d" % max_age)
    return "; ".join(parts)


# ---------------------------------------------------------------- handler
class Handler(BaseHTTPRequestHandler):
    server_version = "Stratum"
    sys_version = ""

    def log_message(self, fmt, *args):  # quieter logs; no request bodies are logged
        if not getattr(self.server, "quiet", False):
            super().log_message(fmt, *args)

    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def do_PATCH(self):
        self._dispatch("PATCH")

    def do_DELETE(self):
        self._dispatch("DELETE")

    def _security_headers(self):
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")

    def _send(self, resp, cookies=()):
        body = resp.body
        if isinstance(body, (dict, list)):
            body = json.dumps(body, default=str)
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(resp.status)
        self.send_header("Content-Type", resp.content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store" if resp.content_type.startswith("application/json") else "no-cache")
        for k, v in resp.headers.items():
            self.send_header(k, v)
        for c in cookies:
            self.send_header("Set-Cookie", c)
        self._security_headers()
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _dispatch(self, method):
        url = urlparse(self.path)
        path = url.path
        if not path.startswith("/api/"):
            if method != "GET":
                return self._send(Response({"error": {"code": "method_not_allowed", "message": "Method not allowed"}}, 405))
            return self._static(path)
        length = int(self.headers.get("Content-Length") or 0)
        if length > config.max_body_bytes:
            return self._send(Response(ApiError(413, "too_large", "Request body too large").body(), 413))
        body = self.rfile.read(length) if length else b""
        query = {k: v[-1] for k, v in parse_qs(url.query).items()}
        conn = db.connect(self.server.db_path)
        req = Request(self, method, path, query, body, conn)
        try:
            if not limiter.hit("api:" + req.ip, 600, 60):
                raise ApiError(429, "rate_limited", "Too many requests. Slow down.")
            fn, auth, params = router.match(method, path)
            req.params = params
            req.session = load_session(req)
            if req.session:
                req.ctx = load_context(conn, req.session["user_id"], ip=req.ip, mfa_verified=bool(req.session["mfa_verified"]))
            if auth:
                if not req.ctx:
                    raise ApiError(401, "unauthenticated", "Please sign in.")
                if config.mfa_enforce and req.ctx.privileged and not req.ctx.mfa_verified and not path.startswith("/api/auth/"):
                    raise ApiError(403, "mfa_required", "Multi-factor authentication is required for privileged roles.")
                if method != "GET" and self.headers.get("X-CSRF-Token") != req.session["csrf_token"]:
                    audit.log(conn, req.ctx, "csrf.reject", outcome="denied")
                    raise ApiError(403, "csrf", "Security token missing or invalid. Reload the page.")
            out = fn(req)
            resp = out if isinstance(out, Response) else Response(out if out is not None else {"ok": True})
            self._send(resp, req.set_cookies)
        except ApiError as e:
            self._send(Response(e.body(), e.status), req.set_cookies)
        except Exception:
            traceback.print_exc()
            try:
                audit.log(conn, req.ctx, "server.error", outcome="error", detail={"path": path})
            except Exception:
                pass
            self._send(Response({"error": {"code": "server_error", "message": "Unexpected server error. It has been logged."}}, 500))
        finally:
            conn.close()

    def _static(self, path):
        rel = path.lstrip("/") or "index.html"
        target = (WEB_DIR / rel).resolve()
        if not str(target).startswith(str(WEB_DIR.resolve())) or not target.is_file():
            target = WEB_DIR / "index.html"   # SPA fallback
        ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript",):
            ctype += "; charset=utf-8"
        self._send(Response(target.read_bytes(), 200, ctype))


def make_server(db_path=None, host=None, port=None, quiet=False):
    from . import api  # noqa: F401  (registers routes)
    srv = ThreadingHTTPServer((host or config.host, port if port is not None else config.port), Handler)
    srv.db_path = db_path or config.db_path
    srv.quiet = quiet
    srv.daemon_threads = True
    return srv
