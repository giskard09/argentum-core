#!/usr/bin/env python3
"""One-off, idempotent correction for trails of our OWN agents that were counted as client trails or earned karma.

Two causes, one criterion ("trails of our own agents are not client trails and add no karma"):
  1. Until PR #240 the background anchor thread of POST /nexus/trail was started with the literal "nexus", so every
     anchored trail added +1 karma and +1 verified_actions to its agent, whatever its origin (decision D1 of
     September, "exclude Pioneer trails from karma", had no effect).
  2. pioneer-agent-001 sent no `origin` until 2026-06-10 and the server default was 'nexus', so its first 273 trails
     (service pioneer-scan, 2026-06-04..06-09) are labelled client trails; giskard-self has one test trail (2026-06-30).

What it changes, per own agent (OWN_AGENTS):
  A. trails.db: trails with origin 'nexus' get the agent's own origin ('pioneer' / 'internal'). The previous origin
     goes to the audit table trail_origin_corrections. `origin` is not part of the action_ref preimage
     (agent_id, action_type, scope, timestamp), the signature reference or the on-chain payload, so anchored trails stay valid.
  B. argentum.db: subtract 1 karma and 1 verified action for every anchored trail that the agent has with origin
     'pioneer' or that step A relabels, clamped at 0 (flagged). The audit goes to karma_corrections.
Trails are never deleted. Nothing of third parties is touched (only OWN_AGENTS).

  python3 scripts/correct_pioneer_karma.py --argentum-db argentum.db --trails-db trails.db            # dry-run (default)
  python3 scripts/correct_pioneer_karma.py ... --apply --backup-dir DIR --commit SHA                  # writes

--apply first makes dated backups of both databases (sqlite backup API) and verifies them (size, sha256 re-read,
integrity_check, same row count); it refuses to write if anything differs. Each database is changed in one
transaction with its audit rows. Re-running does nothing (audit rows are the memory).
"""
import argparse
import datetime as dt
import hashlib
import os
import sqlite3
import sys

OWN_AGENTS = {"pioneer-agent-001": "pioneer", "giskard-self": "internal"}
CRITERION = ("own agents' trails are not client trails and add no karma: relabel origin 'nexus' -> own origin; "
             "subtract 1 karma and 1 verified_action per anchored trail with origin 'pioneer' or relabelled (decision D1, 2026-09)")
KARMA_AUDIT = "karma_corrections"
ORIGIN_AUDIT = "trail_origin_corrections"


def _ro(path):
    return sqlite3.connect(f"file:{os.path.abspath(path)}?mode=ro", uri=True)


def _has(conn, table):
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone() is not None


def plan(argentum_db, trails_db):
    """-> (relabels, karma_rows). relabels: [{trail_id, agent_id, before, after, anchored}] still to relabel."""
    t = _ro(trails_db)
    try:
        done_ids = set()
        if _has(t, ORIGIN_AUDIT):
            done_ids = {r[0] for r in t.execute(f"SELECT trail_id FROM {ORIGIN_AUDIT} WHERE criterion=?", (CRITERION,))}
        relabels, excluded = [], {}
        for agent, new in OWN_AGENTS.items():
            ids = set()
            for tid, origin, tx in t.execute("SELECT trail_id, origin, tx_hash FROM trails WHERE agent_id=?", (agent,)):
                anchored = bool(tx)
                if origin == "nexus":
                    relabels.append({"trail_id": tid, "agent_id": agent, "before": "nexus", "after": new, "anchored": anchored})
                    if anchored: ids.add(tid)
                elif origin == "pioneer" and anchored:
                    ids.add(tid)
                elif str(tid) in done_ids and anchored:      # already relabelled by a previous run
                    ids.add(tid)
            excluded[agent] = len(ids)
    finally:
        t.close()
    a = _ro(argentum_db)
    try:
        done = set()
        if _has(a, KARMA_AUDIT):
            done = {r[0] for r in a.execute(f"SELECT agent_id FROM {KARMA_AUDIT} WHERE criterion=?", (CRITERION,))}
        rows = []
        for agent in OWN_AGENTS:
            n = excluded.get(agent, 0)
            row = a.execute("SELECT total_karma, total_karma_real, verified_actions FROM wisdom WHERE entity_id=?", (agent,)).fetchone()
            if row is None:
                rows.append({"agent_id": agent, "excluded": n, "status": "no wisdom row (nothing to correct)"}); continue
            k, kr, va = row
            kr = float(kr if kr is not None else k)
            new_kr, new_va = max(0.0, kr - n), max(0, va - n)
            rows.append({"agent_id": agent, "excluded": n, "before_karma": int(kr), "after_karma": int(new_kr),
                         "before_real": kr, "after_real": new_kr, "before_actions": va, "after_actions": new_va,
                         "clamped": (kr - n) < 0 or (va - n) < 0,
                         "status": "already corrected" if agent in done else "to correct"})
        return relabels, rows
    finally:
        a.close()


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def make_verified_backup(db, table, backup_dir, now):
    os.makedirs(backup_dir, exist_ok=True)
    dst = os.path.join(backup_dir, f"{os.path.basename(db)}.{now:%Y%m%dT%H%M%SZ}.bak")
    if os.path.exists(dst):
        raise SystemExit("refused: backup file already exists")
    src = _ro(db)
    out = sqlite3.connect(dst)
    try:
        src.backup(out)
        n_src = src.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    finally:
        out.close(); src.close()
    size, digest = os.path.getsize(dst), _sha256(dst)
    chk = sqlite3.connect(f"file:{dst}?mode=ro", uri=True)
    try:
        ok = chk.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        n_bak = chk.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    finally:
        chk.close()
    if size == 0 or not ok or n_bak != n_src or _sha256(dst) != digest or os.path.getsize(dst) != size:
        raise SystemExit("refused: the backup did not verify; nothing was written")
    return dst, size, digest


def apply_relabel(trails_db, relabels, backup_path, backup_sha, commit, now):
    conn = sqlite3.connect(os.path.abspath(trails_db))
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(f"""CREATE TABLE IF NOT EXISTS {ORIGIN_AUDIT} (
            id INTEGER PRIMARY KEY AUTOINCREMENT, corrected_at TEXT NOT NULL, trail_id TEXT NOT NULL, agent_id TEXT NOT NULL,
            origin_before TEXT, origin_after TEXT NOT NULL, criterion TEXT NOT NULL, backup_path TEXT, backup_sha256 TEXT, commit_sha TEXT)""")
        n = 0
        for r in relabels:
            cur = conn.execute("UPDATE trails SET origin=? WHERE trail_id=? AND agent_id=? AND origin=?", (r["after"], r["trail_id"], r["agent_id"], r["before"]))
            if cur.rowcount != 1:
                raise SystemExit(f"refused: trail {r['trail_id']} changed since the dry-run; rolled back, run again")
            conn.execute(f"INSERT INTO {ORIGIN_AUDIT} (corrected_at, trail_id, agent_id, origin_before, origin_after, criterion, backup_path, backup_sha256, commit_sha) VALUES (?,?,?,?,?,?,?,?,?)",
                         (f"{now:%Y-%m-%dT%H:%M:%SZ}", r["trail_id"], r["agent_id"], r["before"], r["after"], CRITERION, backup_path, backup_sha, commit))
            n += 1
        conn.commit()
        return n
    except BaseException:
        conn.rollback(); raise
    finally:
        conn.close()


def apply_karma(argentum_db, rows, backup_path, backup_sha, commit, now):
    conn = sqlite3.connect(os.path.abspath(argentum_db))
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(f"""CREATE TABLE IF NOT EXISTS {KARMA_AUDIT} (
            id INTEGER PRIMARY KEY AUTOINCREMENT, corrected_at TEXT NOT NULL, agent_id TEXT NOT NULL, criterion TEXT NOT NULL,
            trails_excluded INTEGER NOT NULL, karma_before REAL NOT NULL, karma_after REAL NOT NULL,
            actions_before INTEGER NOT NULL, actions_after INTEGER NOT NULL, clamped INTEGER NOT NULL,
            backup_path TEXT, backup_sha256 TEXT, commit_sha TEXT)""")
        done = 0
        for r in rows:
            if r["status"] != "to correct":
                continue
            if conn.execute(f"SELECT 1 FROM {KARMA_AUDIT} WHERE agent_id=? AND criterion=?", (r["agent_id"], CRITERION)).fetchone():
                continue
            cur = conn.execute("UPDATE wisdom SET total_karma_real=?, total_karma=CAST(? AS INTEGER), verified_actions=? WHERE entity_id=? AND COALESCE(total_karma_real,total_karma)=? AND verified_actions=?",
                               (r["after_real"], r["after_real"], r["after_actions"], r["agent_id"], r["before_real"], r["before_actions"]))
            if cur.rowcount != 1:
                raise SystemExit(f"refused: karma of {r['agent_id']} changed since the dry-run; rolled back, run again")
            conn.execute(f"INSERT INTO {KARMA_AUDIT} (corrected_at, agent_id, criterion, trails_excluded, karma_before, karma_after, actions_before, actions_after, clamped, backup_path, backup_sha256, commit_sha) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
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
    relabels, rows = plan(a.argentum_db, a.trails_db)
    print(f"criterion: {CRITERION}")
    print("MODE:", "APPLY" if a.apply else "DRY-RUN (nothing is written)")
    by = {}
    for r in relabels:
        by.setdefault((r["agent_id"], r["before"], r["after"]), [0, 0]); by[(r["agent_id"], r["before"], r["after"])][0] += 1; by[(r["agent_id"], r["before"], r["after"])][1] += r["anchored"]
    for (ag, b, af), (n, anc) in by.items():
        print(f"  relabel {ag}: {n} trails origin '{b}' -> '{af}' ({anc} anchored)")
    if not by:
        print("  no trails to relabel")
    for r in rows:
        if "before_karma" in r:
            print(f"  karma {r['agent_id']}: {r['before_karma']} -> {r['after_karma']}, verified_actions {r['before_actions']} -> {r['after_actions']}"
                  f" ({r['excluded']} anchored own trails){' CLAMPED at 0' if r['clamped'] else ''} [{r['status']}]")
        else:
            print(f"  karma {r['agent_id']}: {r['excluded']} anchored own trails, {r['status']}")
    if not a.apply:
        return 0
    if not a.backup_dir:
        print("refused: --apply needs --backup-dir"); return 3
    todo_k = [r for r in rows if r["status"] == "to correct"]
    if not relabels and not todo_k:
        print("nothing to do (idempotent)"); return 0
    now = dt.datetime.now(dt.timezone.utc)
    bt = make_verified_backup(a.trails_db, "trails", a.backup_dir, now)
    ba = make_verified_backup(a.argentum_db, "wisdom", a.backup_dir, now)
    for p, s, d in (bt, ba):
        print(f"backup: {p} size={s} sha256={d} (verified)")
    n1 = apply_relabel(a.trails_db, relabels, bt[0], bt[2], a.commit, now) if relabels else 0
    n2 = apply_karma(a.argentum_db, rows, ba[0], ba[2], a.commit, now)
    print(f"relabelled {n1} trail(s); corrected karma of {n2} agent(s); audit rows in {ORIGIN_AUDIT} and {KARMA_AUDIT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
