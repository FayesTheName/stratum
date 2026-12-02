"""Shared fixture: one seeded demo database per test run (copied per test class for isolation)."""
import os
import shutil
import tempfile
import unittest

os.environ.setdefault("SOS_PBKDF2_ITERATIONS", "1000")   # fast hashing in tests only
os.environ.setdefault("SOS_DEMO_PASSWORD", "Test-Password-123")

from server import config as cfgmod  # noqa: E402

_TEMPLATE = None


def template_db():
    global _TEMPLATE
    if _TEMPLATE is None:
        d = tempfile.mkdtemp(prefix="stratum-test-")
        cfgmod.config.data_dir = __import__("pathlib").Path(d)
        cfgmod.config.backup_dir = cfgmod.config.data_dir / "backups"
        cfgmod.config.pbkdf2_iterations = 1000
        cfgmod.config.demo_password = "Test-Password-123"
        path = os.path.join(d, "template.db")
        cfgmod.config.db_path = path
        from server.app import prepare
        prepare(path, seed_demo=True)
        _TEMPLATE = path
    return _TEMPLATE


class StratumTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        src = template_db()
        cls.tmp = tempfile.mkdtemp(prefix="stratum-case-")
        cls.db_path = os.path.join(cls.tmp, "case.db")
        shutil.copy(src, cls.db_path)
        for ext in ("-wal", "-shm"):
            if os.path.exists(src + ext):
                shutil.copy(src + ext, cls.db_path + ext)
        cfgmod.config.db_path = cls.db_path
        from server import db
        cls.conn = db.connect(cls.db_path)

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def ctx(self, username):
        from server import db
        from server.rbac import load_context
        return load_context(self.conn, db.scalar(self.conn, "SELECT id FROM users WHERE username=?", (username,)))

    def active_step(self, iid):
        from server import db
        return db.row(self.conn, "SELECT * FROM workflow_steps WHERE instance_id=? AND status='active'", (iid,))

    def complete(self, iid, who, data=None, decision=None):
        from server.workflows import engine
        payload = dict(data or {})
        if decision:
            payload.update({"decision": decision, "confirm": True, "comment": "test"})
        return engine.complete_step(self.conn, self.ctx(who), self.active_step(iid)["id"], payload)

    def assertApiError(self, status, fn, *a, **kw):
        from server.errors import ApiError
        with self.assertRaises(ApiError) as cm:
            fn(*a, **kw)
        self.assertEqual(cm.exception.status, status, cm.exception.message)
        return cm.exception
