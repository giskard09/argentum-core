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
  B. argentum.db: subtract min(own anchored trails, verified_actions) from karma and from verified actions
     (trails anchored before commit ef67ac2 never added karma); refuses to go below 0 without --accept-clamp. The audit goes to karma_corrections.
Trails are never deleted. Nothing of third parties is touched (only OWN_AGENTS).

  python3 scripts/correct_pioneer_karma.py --argentum-db argentum.db --trails-db trails.db            # dry-run (default)
  python3 scripts/correct_pioneer_karma.py ... --apply --backup-dir DIR --commit SHA                  # writes

STOP THE ARGENTUM SERVER BEFORE --apply (sudo systemctl stop <argentum unit>), then pass --confirm-server-stopped; the
script also tries to take an exclusive lock on both databases and refuses if a writer holds them. Restore, with the
server stopped: copy the backup file named in the audit tables over the database and delete its -wal and -shm files.
The karma subtracted is n = min(own anchored trails, verified_actions - verified actions of the agent in `actions`): karma per trail was only added from commit
ef67ac2 (2026-06-06), so trails anchored before it never added any. If that would still take karma below 0 the script
refuses unless --accept-clamp (recorded in the audit). Idempotency is per agent (an agent with an audit row is skipped);
trails wrongly counted before the deploy of #240 and not covered by this criterion are not corrected here.
--apply requires --expect <plan sha256> (printed by the dry-run you reviewed) and refuses if the plan differs.

--apply first makes dated backups of both databases (sqlite backup API) and verifies them (size, sha256 re-read,
integrity_check, same row count); it refuses to write if anything differs. Each database is changed in one
transaction with its audit rows. Re-running does nothing (audit rows are the memory).
"""
import argparse
import datetime as dt
import hashlib
import json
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
            own = excluded.get(agent, 0)
            row = a.execute("SELECT total_karma, total_karma_real, verified_actions FROM wisdom WHERE entity_id=?", (agent,)).fetchone()
            if row is None:
                rows.append({"agent_id": agent, "excluded": own, "status": "no wisdom row (nothing to correct)"}); continue
            if agent in done:
                au = a.execute(f"SELECT trails_excluded, karma_before, karma_after, actions_before, actions_after FROM {KARMA_AUDIT} WHERE agent_id=? AND criterion=?", (agent, CRITERION)).fetchone()
                rows.append({"agent_id": agent, "excluded": own, "status": "already corrected", "audit": au}); continue
            k, kr, va = row
            kr = float(kr if kr is not None else k)
            act_n, act_karma = (a.execute("SELECT COUNT(*), COALESCE(SUM(karma_value), 0) FROM actions WHERE entity_id=? AND status='verified'", (agent,)).fetchone()
                                if _has(a, "actions") else (0, 0))
            # verified_actions = verified ACTIONS (karma_value each) + anchored TRAILS (1 each, only from ef67ac2): the actions are not ours to
            # subtract here (attestations between our own accounts are a separate criterion)
            n = min(own, max(0, va - act_n))
            new_kr, new_va = kr - n, va - n
            rows.append({"agent_id": agent, "excluded": n, "own_anchored": own, "actions_verified": act_n, "actions_karma": act_karma, "before_karma": int(kr), "after_karma": int(max(0.0, new_kr)),
                         "before_real": kr, "after_real": max(0.0, new_kr), "before_actions": va, "after_actions": new_va,
                         "clamped": new_kr < 0, "status": "to correct"})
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


def plan_sha256(relabels, rows):
    """Hash of exactly what --apply would do: the ids to relabel and the karma numbers per agent."""
    keys = ("agent_id", "excluded", "actions_verified", "actions_karma", "before_real", "after_real", "before_actions", "after_actions", "status")
    doc = {"relabels": sorted((r["trail_id"], r["before"], r["after"]) for r in relabels),
           "karma": [[r.get(k) for k in keys] for r in rows]}
    return hashlib.sha256(json.dumps(doc, sort_keys=True, default=str).encode()).hexdigest()


def assert_not_in_use(*paths):
    """Best-effort guard, NOT proof that the server is stopped (the operator stops it and passes --confirm-server-stopped):
    refuses if a -wal or -shm file exists next to a database (a live server keeps them), if `systemctl is-active` reports
    an argentum unit active, or if another process holds a write lock right now. An idle connection or a reader passes."""
    import glob, shutil, subprocess
    for p in paths:
        extra = [f for f in (os.path.abspath(p) + "-wal", os.path.abspath(p) + "-shm") if os.path.exists(f)]
        if extra:
            raise SystemExit(f"refused: {', '.join(os.path.basename(f) for f in extra)} exists: a server (or a crashed one) may still hold {p}; "
                             "stop it cleanly (a clean stop removes them) before --apply")
    if shutil.which("systemctl"):
        for unit in ("argentum", "argentum-core", "argentum-api"):
            r = subprocess.run(["systemctl", "is-active", unit], capture_output=True, text=True)
            if r.stdout.strip() == "active":
                raise SystemExit(f"refused: systemd unit {unit} is active; stop it before --apply")
    for p in paths:
        c = sqlite3.connect(os.path.abspath(p), timeout=0)
        try:
            c.execute("BEGIN EXCLUSIVE"); c.execute("ROLLBACK")
        except sqlite3.OperationalError:
            raise SystemExit(f"refused: {p} is locked by another process; stop the argentum server first")
        finally:
            c.close()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--argentum-db", required=True); ap.add_argument("--trails-db", required=True)
    ap.add_argument("--apply", action="store_true"); ap.add_argument("--backup-dir"); ap.add_argument("--commit", default="unknown")
    ap.add_argument("--expect", help="plan sha256 printed by the reviewed dry-run"); ap.add_argument("--accept-clamp", action="store_true")
    ap.add_argument("--confirm-server-stopped", action="store_true")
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
            if r["before_real"] != r["before_karma"]:
                print(f"    note: {r['agent_id']} total_karma {r['before_karma']} differs from total_karma_real {r['before_real']:g} (a slash?)")
            print(f"  karma {r['agent_id']}: {r['before_karma']} -> {r['after_karma']}, verified_actions {r['before_actions']} -> {r['after_actions']}"
                  f" (subtracting {r['excluded']} = min({r['own_anchored']} anchored own trails, verified_actions - {r['actions_verified']} verified action(s) worth {r['actions_karma']:g} karma that stay){' WOULD GO BELOW 0' if r['clamped'] else ''} [{r['status']}]")
        elif r.get("audit"):
            au = r["audit"]
            print(f"  karma {r['agent_id']}: already corrected (audit: {au[1]:g} -> {au[2]:g}, verified_actions {au[3]} -> {au[4]}, {au[0]} trails excluded)")
        else:
            print(f"  karma {r['agent_id']}: {r['excluded']} anchored own trails, {r['status']}")
    sha = plan_sha256(relabels, rows)
    print("PLAN SHA256:", sha)
    if not a.apply:
        print("to apply: STOP the argentum server, then rerun with --apply --backup-dir DIR --commit SHA --expect", sha, "--confirm-server-stopped")
        return 0
    if a.expect != sha:
        print("refused: --apply needs --expect equal to the PLAN SHA256 of the reviewed dry-run (the plan differs or was not given)"); return 3
    if not a.confirm_server_stopped:
        print("refused: stop the argentum server and pass --confirm-server-stopped"); return 3
    if any(r.get("clamped") for r in rows if r["status"] == "to correct") and not a.accept_clamp:
        print("refused: karma would go below 0 for an agent; review it and pass --accept-clamp (recorded in the audit)"); return 3
    if not a.backup_dir:
        print("refused: --apply needs --backup-dir"); return 3
    todo_k = [r for r in rows if r["status"] == "to correct"]
    if not relabels and not todo_k:
        print("nothing to do (idempotent)"); return 0
    assert_not_in_use(a.argentum_db, a.trails_db)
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
