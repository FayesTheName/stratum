"""The controlled LXD release Stratum applies. These values identify the LOCKED release; they are not editable in Stratum.

Source: LXD Controlled Manual Test Kit v0.1.2 (README + SHA256SUMS). The official manual PDF is the read-only master held by
the release owner; Stratum stores only its checksum and can verify a local copy (SOS_LXD_KIT_DIR). It never copies,
re-issues or modifies the architecture.
"""
import hashlib
import json
import os
import pathlib

from .. import audit, db
from ..errors import ApiError, require

RELEASE_CODE = "LXD-IMTR-0.1-LOCKED"
RELEASE = {
    "release_code": RELEASE_CODE,
    "title": "LXD Integrated Manual Test Release v0.1 (CONTROLLED)",
    "baselines": {"LXD-00": "v0.1 (principles)", "LXD-01": "v1.0 (modular design engine, LOCKED)", "OL-03": "v0.5.2 (operating layer / test routes)"},
    "kit_version": "v0.1.2",
    "issued_on": "2026-10-19",
}
KIT_FILES = [
    ("LXD_Integrated_Manual_Test_Release_v0.1_CONTROLLED.pdf", "Official manual — read-only master", "257b7bd21fdfc767e7fb7e4e77515f09b2ce942255199faa294d422609df9109"),
    ("LXD_Manual_Test_Feedback_and_Development_Suggestions_Form_v0.2_EDITABLE.docx", "Feedback form (editable)", "a658735b74b795c09b59289ebccdb035044d0633d29121bf7e713ef05a96a27e"),
    ("LXD_Manual_Test_Feedback_and_Development_Suggestions_Form_v0.2.pdf", "Feedback form (PDF)", "3ffafc2fa41caec503c941ced4a878773e0730c4905e5dc8f0424712bdbfb2fc"),
    ("README_LXD_Controlled_Test_Kit_v0.1.2.md", "Kit instructions", "b00c080036579171f2cbde536649e7ab21caecae771443ca3daf7f21dc6d7834"),
]
FEEDBACK_HEADER = "LXD Controlled Manual Test Release - Feedback instrument only - Does not authorise architecture changes"
REVIEW_ORDER = [
    ("source_resource_defect", "1 · Is it a defect in the source resource?"),
    ("operator_error", "2 · Is it operator error?"),
    ("mapping_configuration_fix", "3 · Can it be fixed by mapping/configuration?"),
    ("covered_by_existing_rule", "4 · Does an existing module, rule or aid already cover it?"),
    ("repeated_structural_gap", "5 · Only then: a repeated structural gap (possible architecture gap)"),
    ("no_action", "No action required"),
]


def ensure(conn):
    """Idempotently register the locked release and its file checksums."""
    rid = db.scalar(conn, "SELECT id FROM lxd_releases WHERE release_code=?", (RELEASE_CODE,))
    if not rid:
        rid = db.insert(conn, "lxd_releases", {"release_code": RELEASE_CODE, "title": RELEASE["title"], "status": "locked",
                                               "baselines": RELEASE["baselines"], "kit_version": RELEASE["kit_version"], "issued_on": RELEASE["issued_on"]})
    for fn, purpose, sha in KIT_FILES:
        conn.execute("INSERT OR IGNORE INTO lxd_release_files (release_id, filename, purpose, sha256) VALUES (?,?,?,?)", (rid, fn, purpose, sha))
    return rid


def current(conn):
    r = db.row(conn, "SELECT r.*, u.display_name AS release_owner FROM lxd_releases r LEFT JOIN users u ON u.id=r.release_owner_user_id WHERE release_code=?", (RELEASE_CODE,))
    if not r:
        raise ApiError(404, "not_found", "LXD release not registered")
    r["baselines"] = json.loads(r["baselines"])
    r["files"] = db.rows(conn, "SELECT filename, purpose, sha256, last_verified_at, last_verified_result FROM lxd_release_files WHERE release_id=?", (r["id"],))
    r["distribution_ready"] = bool(r["feedback_destination"] and r["window_end"])
    r["kit_dir_configured"] = bool(os.environ.get("SOS_LXD_KIT_DIR"))
    return r


def configure(conn, ctx, data):
    """Only distribution settings can change. Architecture identifiers are fixed."""
    require(ctx, "lxd.release.manage")
    allowed = {k: (data.get(k) or None) for k in ("feedback_destination", "window_start", "window_end", "notes") if k in data}
    if data.get("claim_ownership"):
        allowed["release_owner_user_id"] = ctx.user_id
    if allowed.get("window_start") and allowed.get("window_end") and allowed["window_end"] < allowed["window_start"]:
        raise ApiError(422, "validation", "The testing window must end after it starts.", {"fields": {"window_end": "Before start"}})
    forbidden = set(data) - {"feedback_destination", "window_start", "window_end", "notes", "claim_ownership"}
    if forbidden:
        audit.log(conn, ctx, "lxd.release.configure", "lxd_release", None, "denied", {"fields": sorted(forbidden)})
        raise ApiError(403, "locked_release", "The release is LOCKED. Only distribution settings (feedback destination, testing window, notes) can be set in Stratum.")
    rid = db.scalar(conn, "SELECT id FROM lxd_releases WHERE release_code=?", (RELEASE_CODE,))
    with db.tx(conn):
        db.update(conn, "lxd_releases", rid, allowed)
        audit.log(conn, ctx, "lxd.release.configure", "lxd_release", rid, detail={k: v for k, v in allowed.items() if k != "notes"})
    return current(conn)


def verify_files(conn, ctx, kit_dir=None):
    """Compare local kit files against the issued SHA-256 values. A match shows integrity; it does not prevent copying."""
    require(ctx, "lxd.release.manage")
    kit_dir = kit_dir or os.environ.get("SOS_LXD_KIT_DIR")
    if not kit_dir:
        raise ApiError(409, "not_configured", "Set SOS_LXD_KIT_DIR to the folder holding the release owner's kit files, then restart Stratum.")
    base = pathlib.Path(kit_dir)
    rid = db.scalar(conn, "SELECT id FROM lxd_releases WHERE release_code=?", (RELEASE_CODE,))
    out = []
    with db.tx(conn):
        for fn, _purpose, sha in KIT_FILES:
            p = base / fn
            if not p.is_file():
                res = "missing"
            else:
                h = hashlib.sha256()
                with open(p, "rb") as f:
                    for chunk in iter(lambda: f.read(65536), b""):
                        h.update(chunk)
                res = "match" if h.hexdigest() == sha else "mismatch"
            conn.execute("UPDATE lxd_release_files SET last_verified_at=datetime('now'), last_verified_result=? WHERE release_id=? AND filename=?", (res, rid, fn))
            out.append({"filename": fn, "result": res})
        audit.log(conn, ctx, "lxd.release.verify", "lxd_release", rid, detail={"results": {o["filename"]: o["result"] for o in out}})
    return {"results": out, "all_match": all(o["result"] == "match" for o in out)}
