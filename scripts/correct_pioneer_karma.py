#!/usr/bin/env python3
"""One-off, idempotent correction of karma that /nexus/trail added to trails whose origin is NOT 'nexus'.

Background: until PR #240 the background anchor thread of POST /nexus/trail was started with the literal "nexus", so
`if orig == "nexus"` never filtered anything and every anchored trail added +1 karma and +1 verified_actions to its
agent, including trails with origin "pioneer" (decision D1 of September: exclude pioneer trails from karma).

Criterion (the only thing this script changes): for each agent, subtract one karma point and one verified action for
every anchored trail (tx_hash not null) with origin 'pioneer'. Karma that came from any other path is left alone.
Trails are never deleted or edited. The result is clamped at 0 and flagged if the arithmetic would go below it.

  python3 scripts/correct_pioneer_karma.py --argentum-db argentum.db --trails-db trails.db            # dry-run (default)
  python3 scripts/correct_pioneer_karma.py ... --apply --backup-dir DIR --commit SHA                  # writes

--apply first makes a dated backup with the sqlite backup API, verifies it (size, sha256 re-read, integrity_check,
same wisdom row count) and refuses to write if anything differs. The write and the audit row are one transaction.
Re-running does nothing: an agent that already has an audit row with this criterion is skipped.
"""
import argparse
import datetime as dt
import hashlib
import os
import sqlite3
import sys

CRITERION = "subtract 1 karma and 1 verified_action per anchored trail with origin='pioneer' (decision D1, 2026-09)"
AUDIT_TABLE = "karma_corrections"
ORIGIN = "pioneer"


def _ro(path):
    return sqlite3.connect(f"file:{os.path.abspath(path)}?mode=ro", uri=True)


def plan(argentum_db, trails_db):
    """Return a list of dicts (one per agent with anchored pioneer-origin trails or any wisdom row involved)."""
    t = _ro(trails_db)
    try:
        counts = dict(t.execute("SELECT agent_id, COUNT(*) FROM trails WHERE origin=? AND tx_hash IS NOT NULL AND tx_hash!='' GROUP BY agent_id", (ORIGIN,)).fetchall())
    finally:
        t.close()
    a = _ro(argentum_db)
    try:
        done = set()
        if a.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (AUDIT_TABLE,)).fetchone():
            done = {r[0] for r in a.execute(f"SELECT agent_id FROM {AUDIT_TABLE} WHERE criterion=?", (CRITERION,))}
        out = []
        for agent, n in sorted(counts.items(), key=lambda kv: -kv[1]):
            row = a.execute("SELECT total_karma, total_karma_real, verified_actions FROM wisdom WHERE entity_id=?", (agent,)).fetchone()
            if row is None:
                out.append({"agent_id": agent, "excluded": n, "status": "no wisdom row (nothing to correct)"})
                continue
            k, kr, va = row
            kr = float(kr if kr is not None else k)
            new_kr, new_va = max(0.0, kr - n), max(0, va - n)
            out.append({"agent_id": agent, "excluded": n, "before_karma": int(kr), "after_karma": int(new_kr),
                        "before_real": kr, "after_real": new_kr, "before_actions": va, "after_actions": new_va,
                        "clamped": (kr - n) < 0 or (va - n) < 0,
                        "status": "already corrected" if agent in done else "to correct"})
        return out
    finally:
        a.close()


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def make_verified_backup(argentum_db, backup_dir, now):
    os.makedirs(backup_dir, exist_ok=True)
    dst = os.path.join(backup_dir, f"argentum.db.{now:%Y%m%dT%H%M%SZ}.bak")
    if os.path.exists(dst):
        raise SystemExit("refused: backup file already exists")
    src = _ro(argentum_db)
    out = sqlite3.connect(dst)
    try:
        src.backup(out)
        n_src = src.execute("SELECT COUNT(*) FROM wisdom").fetchone()[0]
    finally:
        out.close(); src.close()
    size, digest = os.path.getsize(dst), _sha256(dst)
    chk = sqlite3.connect(f"file:{dst}?mode=ro", uri=True)
    try:
        ok = chk.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        n_bak = chk.execute("SELECT COUNT(*) FROM wisdom").fetchone()[0]
    finally:
        chk.close()
    if size == 0 or not ok or n_bak != n_src or _sha256(dst) != digest or os.path.getsize(dst) != size:
        raise SystemExit("refused: the backup did not verify; nothing was written")
    return dst, size, digest


def apply(argentum_db, rows, backup_path, backup_sha, commit, now):
    conn = sqlite3.connect(os.path.abspath(argentum_db))
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(f"""CREATE TABLE IF NOT EXISTS {AUDIT_TABLE} (
            id INTEGER PRIMARY KEY AUTOINCREMENT, corrected_at TEXT NOT NULL, agent_id TEXT NOT NULL, criterion TEXT NOT NULL,
            trails_excluded INTEGER NOT NULL, karma_before REAL NOT NULL, karma_after REAL NOT NULL,
            actions_before INTEGER NOT NULL, actions_after INTEGER NOT NULL, clamped INTEGER NOT NULL,
            backup_path TEXT, backup_sha256 TEXT, commit_sha TEXT)""")
        done = 0
        for r in rows:
            if r["status"] != "to correct":
                continue
            if conn.execute(f"SELECT 1 FROM {AUDIT_TABLE} WHERE agent_id=? AND criterion=?", (r["agent_id"], CRITERION)).fetchone():
                continue
            cur = conn.execute("UPDATE wisdom SET total_karma_real=?, total_karma=CAST(? AS INTEGER), verified_actions=? WHERE entity_id=? AND COALESCE(total_karma_real,total_karma)=? AND verified_actions=?",
                               (r["after_real"], r["after_real"], r["after_actions"], r["agent_id"], r["before_real"], r["before_actions"]))
            if cur.rowcount != 1:
                raise SystemExit(f"refused: karma of {r['agent_id']} changed since the dry-run; rolled back, run again")
            conn.execute(f"INSERT INTO {AUDIT_TABLE} (corrected_at, agent_id, criterion, trails_excluded, karma_before, karma_after, actions_before, actions_after, clamped, backup_path, backup_sha256, commit_sha) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                         (f"{now:%Y-%m-%dT%H:%M:%SZ}", r["agent_id"], CRITERION, r["excluded"], r["before_real"], r["after_real"],
                          r["before_actions"], r["after_actions"], int(r["clamped"]), backup_path, backup_sha, commit))
            done += 1
        conn.commit()
        return done
    except BaseException:
        conn.rollback(); raise
    finally:
        conn.close()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--argentum-db", required=True); ap.add_argument("--trails-db", required=True)
    ap.add_argument("--apply", action="store_true"); ap.add_argument("--backup-dir"); ap.add_argument("--commit", default="unknown")
    a = ap.parse_args(argv)
    rows = plan(a.argentum_db, a.trails_db)
    print(f"criterion: {CRITERION}")
    print("MODE:", "APPLY" if a.apply else "DRY-RUN (nothing is written)")
    for r in rows:
        if "before_karma" in r:
            print(f"  {r['agent_id']}: karma {r['before_karma']} -> {r['after_karma']}, verified_actions {r['before_actions']} -> {r['after_actions']}"
                  f" ({r['excluded']} anchored pioneer trails){' CLAMPED at 0' if r['clamped'] else ''} [{r['status']}]")
        else:
            print(f"  {r['agent_id']}: {r['excluded']} anchored pioneer trails, {r['status']}")
    if not rows:
        print("  no agent has anchored pioneer-origin trails")
    if not a.apply:
        return 0
    if not a.backup_dir:
        print("refused: --apply needs --backup-dir"); return 3
    todo = [r for r in rows if r["status"] == "to correct"]
    if not todo:
        print("nothing to do (idempotent)"); return 0
    now = dt.datetime.now(dt.timezone.utc)
    bpath, size, digest = make_verified_backup(a.argentum_db, a.backup_dir, now)
    print(f"backup: {bpath} size={size} sha256={digest} (verified)")
    n = apply(a.argentum_db, rows, bpath, digest, a.commit, now)
    print(f"corrected {n} agent(s); audit rows written to {AUDIT_TABLE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
