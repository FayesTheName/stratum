"""Passwords, sessions, CSRF, TOTP multi-factor authentication and rate limiting."""
import base64
import datetime as dt
import hashlib
import hmac
import secrets
import struct
import threading
import time

from .config import config

# ---------------------------------------------------------------- passwords
PASSWORD_MIN = 12


def hash_password(password, iterations=None):
    iterations = iterations or config.pbkdf2_iterations
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    return "pbkdf2_sha256$%d$%s$%s" % (iterations, base64.b64encode(salt).decode(), base64.b64encode(dk).decode())


def verify_password(password, encoded):
    if not encoded or not password:
        # constant-ish work to reduce user-enumeration timing differences
        hashlib.pbkdf2_hmac("sha256", b"x", b"y" * 16, 10000)
        return False
    try:
        algo, iters, salt_b64, hash_b64 = encoded.split("$")
        assert algo == "pbkdf2_sha256"
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), base64.b64decode(salt_b64), int(iters))
        return hmac.compare_digest(dk, base64.b64decode(hash_b64))
    except Exception:
        return False


def password_problems(password):
    problems = []
    if len(password or "") < PASSWORD_MIN:
        problems.append("must be at least %d characters" % PASSWORD_MIN)
    if password and password.lower() == password:
        problems.append("must include an uppercase letter")
    if password and not any(c.isdigit() for c in password):
        problems.append("must include a number")
    return problems


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def new_token(nbytes=32):
    return secrets.token_urlsafe(nbytes)


def utcnow():
    return dt.datetime.utcnow().replace(microsecond=0)


def iso(t):
    return t.strftime("%Y-%m-%d %H:%M:%S")


# ---------------------------------------------------------------- TOTP (RFC 6238)
def new_totp_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def totp_code(secret, for_time=None, step=30, digits=6):
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    counter = int((for_time or time.time()) // step)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = (struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF) % (10 ** digits)
    return str(code).zfill(digits)


def verify_totp(secret, code, window=1):
    if not secret or not code:
        return False
    code = str(code).strip().replace(" ", "")
    now = time.time()
    return any(hmac.compare_digest(totp_code(secret, now + i * 30), code) for i in range(-window, window + 1))


def totp_uri(secret, account, issuer="Stratum"):
    from urllib.parse import quote
    return "otpauth://totp/%s:%s?secret=%s&issuer=%s" % (quote(issuer), quote(account), secret, quote(issuer))


# ---------------------------------------------------------------- rate limiting
class RateLimiter:
    """Sliding-window limiter kept in memory (production: Redis)."""

    def __init__(self):
        self._hits = {}
        self._lock = threading.Lock()

    def hit(self, key, limit, window_s):
        now = time.time()
        with self._lock:
            q = [t for t in self._hits.get(key, []) if now - t < window_s]
            allowed = len(q) < limit
            if allowed:
                q.append(now)
            self._hits[key] = q
            return allowed

    def reset(self, key):
        with self._lock:
            self._hits.pop(key, None)


limiter = RateLimiter()
