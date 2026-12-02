"""Environment-driven configuration. No secrets live in source code."""
import os
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "web"
MIGRATIONS_DIR = pathlib.Path(__file__).resolve().parent / "migrations"


def _env(name, default=None):
    return os.environ.get(name, default)


def _flag(name, default="0"):
    return _env(name, default).lower() in ("1", "true", "yes", "on")


class Config:
    def __init__(self, **overrides):
        self.data_dir = pathlib.Path(_env("SOS_DATA_DIR", str(ROOT / "data")))
        self.db_path = _env("SOS_DB_PATH", str(self.data_dir / "school_os.db"))
        self.backup_dir = pathlib.Path(_env("SOS_BACKUP_DIR", str(self.data_dir / "backups")))
        self.host = _env("SOS_HOST", "127.0.0.1")
        self.port = int(_env("SOS_PORT", "8710"))
        self.session_idle_minutes = int(_env("SOS_SESSION_IDLE_MIN", "30"))
        self.session_absolute_hours = int(_env("SOS_SESSION_ABS_HOURS", "12"))
        self.cookie_secure = _flag("SOS_COOKIE_SECURE")
        self.pbkdf2_iterations = int(_env("SOS_PBKDF2_ITERATIONS", "310000"))
        self.mfa_enforce = _flag("SOS_MFA_ENFORCE")          # require TOTP for privileged roles
        self.seed_demo = _flag("SOS_SEED_DEMO", "1")         # seed demonstration data on first run
        self.demo_password = _env("SOS_DEMO_PASSWORD")       # optional; otherwise generated randomly
        self.ai_provider = _env("SOS_AI_PROVIDER", "none")   # none | anthropic
        self.ai_model = _env("SOS_AI_MODEL", "claude-sonnet-5-5")
        self.anthropic_api_key = _env("ANTHROPIC_API_KEY")
        self.procurement_major_threshold_cents = int(_env("SOS_PROCUREMENT_MAJOR_CENTS", "200000"))
        self.max_body_bytes = 1_000_000
        for k, v in overrides.items():
            setattr(self, k, v)


config = Config()
