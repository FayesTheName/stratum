"""Entry point: migrate, seed demonstration data on first run, serve the API and the web app."""
import sys

from . import db, rbac, seed
from .agents import registry as agent_registry
from .config import config
from .http_core import make_server


def prepare(db_path=None, seed_demo=None):
    config.data_dir.mkdir(parents=True, exist_ok=True)
    conn = db.init_db(db_path)
    rbac.sync(conn)
    agent_registry.sync(conn)
    from .lxd import release as lxd_release
    lxd_release.ensure(conn)
    info = None
    if (config.seed_demo if seed_demo is None else seed_demo) and not db.scalar(conn, "SELECT COUNT(*) FROM schools"):
        info = seed.run(conn)
    conn.close()
    return info


def main():
    info = prepare()
    if info:
        print("Seeded DEMONSTRATION data. Demo credentials written to %s" % (config.data_dir / "DEMO_CREDENTIALS.local.txt"))
    srv = make_server()
    print("Stratum running at http://%s:%d  (Ctrl+C to stop)" % (config.host, config.port))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        srv.server_close()
        sys.exit(0)


if __name__ == "__main__":
    main()
