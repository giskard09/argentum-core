"""scripts/correct_pioneer_karma.py on toy databases only (never production)."""
import datetime as dt
import importlib.util
import os
import sqlite3

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("cpk", os.path.join(ROOT, "scripts", "correct_pioneer_karma.py"))
cpk = importlib.util.module_from_spec(spec); spec.loader.exec_module(cpk)
P, G = "pioneer-agent-001", "giskard-self"


def _dbs(tmp_path, wisdom, trails, actions=()):
    a, t = tmp_path / "argentum.db", tmp_path / "trails.db"
    c = sqlite3.connect(a)
    c.execute("CREATE TABLE wisdom (entity_id TEXT PRIMARY KEY, entity_name TEXT, entity_type TEXT, total_karma INTEGER, verified_actions INTEGER DEFAULT 0, attestations_given INTEGER DEFAULT 0, last_action TEXT, total_karma_real REAL)")
    for e, k, va in wisdom:
        c.execute("INSERT INTO wisdom (entity_id, entity_name, entity_type, total_karma, verified_actions, total_karma_real) VALUES (?,?,?,?,?,?)", (e, e, "agent", k, va, float(k)))
    if actions:
        c.execute("CREATE TABLE actions (id INTEGER PRIMARY KEY AUTOINCREMENT, entity_id TEXT, status TEXT, karma_value INTEGER)")
        for e, status, kv in actions:
            c.execute("INSERT INTO actions (entity_id, status, karma_value) VALUES (?,?,?)", (e, status, kv))
    c.commit(); c.close()
    c = sqlite3.connect(t)
    c.execute("CREATE TABLE trails (trail_id INTEGER PRIMARY KEY AUTOINCREMENT, agent_id TEXT, origin TEXT, tx_hash TEXT, action_ref TEXT)")
    for agent, origin, n, anchored in trails:
        for i in range(n):
            c.execute("INSERT INTO trails (agent_id, origin, tx_hash, action_ref) VALUES (?,?,?,?)", (agent, origin, "0x" + "ab" * 32 if anchored else None, f"r{agent}{origin}{i}{anchored}"))
    c.commit(); c.close()
    return str(a), str(t)


def _w(a, agent):
    c = sqlite3.connect(a); r = c.execute("SELECT total_karma, verified_actions FROM wisdom WHERE entity_id=?", (agent,)).fetchone(); c.close(); return r


def _origins(t, agent=None):
    c = sqlite3.connect(t)
    q = "SELECT agent_id, origin, COUNT(*) FROM trails" + (" WHERE agent_id=?" if agent else "") + " GROUP BY 1,2 ORDER BY 1,2"
    r = c.execute(q, (agent,) if agent else ()).fetchall(); c.close(); return r


def _apply_args(a, t, bdir, *extra, commit="c0ffee"):
    relabels, rows = cpk.plan(a, t)
    return ["--argentum-db", a, "--trails-db", t, "--apply", "--backup-dir", str(bdir), "--commit", commit,
            "--expect", cpk.plan_sha256(relabels, rows), "--confirm-server-stopped", *extra]


def _case(tmp_path):
    return _dbs(tmp_path, [(P, 500, 480), (G, 37, 1), ("conformance-check", 417, 417)],
                [(P, "pioneer", 60, True), (P, "pioneer", 5, False), (P, "nexus", 10, True), (P, "nexus", 1, False), (P, "internal", 7, True),
                 (G, "nexus", 1, True), ("conformance-check", "nexus", 40, True), ("safeagent-prod", "nexus", 3, True)])


def test_dry_run_prints_and_writes_nothing(tmp_path, capsys):
    a, t = _case(tmp_path)
    b1, b2 = open(a, "rb").read(), open(t, "rb").read()
    assert cpk.main(["--argentum-db", a, "--trails-db", t]) == 0
    out = capsys.readouterr().out
    assert "DRY-RUN" in out and "11 trails origin 'nexus' -> 'pioneer' (10 anchored)" in out and "1 trails origin 'nexus' -> 'internal'" in out
    assert "500 -> 430" in out and "37 -> 36" in out
    assert open(a, "rb").read() == b1 and open(t, "rb").read() == b2


def test_third_parties_and_internal_trails_are_never_touched(tmp_path):
    a, t = _case(tmp_path)
    cpk.main(_apply_args(a, t, tmp_path / "bk"))
    assert ("conformance-check", "nexus", 40) in _origins(t) and ("safeagent-prod", "nexus", 3) in _origins(t)
    assert (P, "internal", 7) in _origins(t)
    assert _w(a, "conformance-check") == (417, 417)


def test_apply_relabels_corrects_karma_and_audits_the_previous_origin(tmp_path, capsys):
    a, t = _case(tmp_path)
    bdir = tmp_path / "bk"
    assert cpk.main(_apply_args(a, t, bdir, commit="abc123")) == 0
    assert _origins(t, P) == [(P, "internal", 7), (P, "pioneer", 76)] and _origins(t, G) == [(G, "internal", 1)]
    assert _w(a, P) == (430, 410) and _w(a, G) == (36, 0)
    assert len(list(bdir.iterdir())) == 2
    c = sqlite3.connect(t)
    r = c.execute("SELECT origin_before, origin_after, commit_sha, backup_sha256 FROM trail_origin_corrections WHERE agent_id=?", (P,)).fetchall()
    assert len(r) == 11 and all(x[0] == "nexus" and x[1] == "pioneer" and x[2] == "abc123" and len(x[3]) == 64 for x in r)
    c.close()
    c = sqlite3.connect(a); k = c.execute("SELECT agent_id, trails_excluded, karma_before, karma_after FROM karma_corrections ORDER BY agent_id").fetchall(); c.close()
    assert k == [(G, 1, 37.0, 36.0), (P, 70, 500.0, 430.0)]
    assert capsys.readouterr().out.count("(verified)") == 2


def test_second_apply_does_nothing(tmp_path, capsys):
    a, t = _case(tmp_path)
    cpk.main(_apply_args(a, t, tmp_path / "bk")); capsys.readouterr()
    args = _apply_args(a, t, tmp_path / "bk")
    before = (_w(a, P), _origins(t))
    assert cpk.main(args) == 0 and "nothing to do" in capsys.readouterr().out
    assert (_w(a, P), _origins(t)) == before and len(list((tmp_path / "bk").iterdir())) == 2


def test_dry_run_after_apply_counts_the_relabelled_trails_once(tmp_path, capsys):
    a, t = _case(tmp_path)
    cpk.main(_apply_args(a, t, tmp_path / "bk")); capsys.readouterr()
    cpk.main(["--argentum-db", a, "--trails-db", t])
    assert "already corrected" in capsys.readouterr().out


def test_subtracts_min_of_own_anchored_trails_and_verified_actions(tmp_path):
    a, t = _dbs(tmp_path, [(P, 10, 5)], [(P, "pioneer", 60, True), (P, "nexus", 20, True)])
    cpk.main(_apply_args(a, t, tmp_path / "bk"))
    assert _w(a, P) == (5, 0)                                  # n = min(80, 5): karma never earned per trail is not removed


def test_clamp_is_refused_without_accept_clamp_and_recorded_with_it(tmp_path, capsys):
    a, t = _dbs(tmp_path, [(P, 3, 5)], [(P, "pioneer", 60, True)])            # karma 3 < verified 5: still below 0
    assert cpk.main(_apply_args(a, t, tmp_path / "bk")) == 3 and "accept-clamp" in capsys.readouterr().out
    assert _w(a, P) == (3, 5)
    assert cpk.main(_apply_args(a, t, tmp_path / "bk", "--accept-clamp")) == 0 and _w(a, P) == (0, 0)
    c = sqlite3.connect(a); assert c.execute("SELECT clamped FROM karma_corrections").fetchone()[0] == 1; c.close()


def test_apply_needs_the_reviewed_plan_hash_and_the_stopped_server_flag(tmp_path, capsys):
    a, t = _case(tmp_path)
    base = ["--argentum-db", a, "--trails-db", t, "--apply", "--backup-dir", str(tmp_path / "bk")]
    assert cpk.main(base) == 3
    assert cpk.main(base + ["--expect", "0" * 64, "--confirm-server-stopped"]) == 3
    good = _apply_args(a, t, tmp_path / "bk"); good.remove("--confirm-server-stopped")
    assert cpk.main(good) == 3 and "stopped" in capsys.readouterr().out
    assert _w(a, P) == (500, 480)


def test_apply_refuses_while_another_process_holds_a_write_lock(tmp_path):
    a, t = _case(tmp_path)
    args = _apply_args(a, t, tmp_path / "bk")
    c = sqlite3.connect(a); c.execute("BEGIN IMMEDIATE")
    try:
        with pytest.raises(SystemExit): cpk.main(args)
    finally:
        c.rollback(); c.close()
    assert _w(a, P) == (500, 480)


def test_dry_run_after_apply_shows_only_what_the_audit_says(tmp_path, capsys):
    a, t = _case(tmp_path)
    cpk.main(_apply_args(a, t, tmp_path / "bk")); capsys.readouterr()
    cpk.main(["--argentum-db", a, "--trails-db", t]); out = capsys.readouterr().out
    assert "already corrected (audit: 500 -> 430" in out and "WOULD GO BELOW" not in out and "CLAMPED" not in out


def test_apply_without_backup_dir_is_refused_and_writes_nothing(tmp_path):
    a, t = _case(tmp_path)
    assert cpk.main(["--argentum-db", a, "--trails-db", t, "--apply"]) == 3
    assert _w(a, P) == (500, 480) and ("pioneer-agent-001", "nexus", 11) in _origins(t)


def test_trail_changed_since_the_dry_run_rolls_back_the_relabel(tmp_path):
    a, t = _case(tmp_path)
    relabels, rows = cpk.plan(a, t)
    c = sqlite3.connect(t); c.execute("UPDATE trails SET origin='x' WHERE trail_id=?", (relabels[0]["trail_id"],)); c.commit(); c.close()
    with pytest.raises(SystemExit):
        cpk.apply_relabel(t, relabels, "b", "h", "c", dt.datetime.now(dt.timezone.utc))
    assert ("pioneer-agent-001", "nexus", 10) in _origins(t)        # nothing relabelled, one was set to 'x' by the test
    c = sqlite3.connect(t)
    assert c.execute("SELECT COUNT(*) FROM sqlite_master WHERE name='trail_origin_corrections'").fetchone()[0] == 0   # DDL rolled back too
    c.close()


def test_karma_changed_since_the_dry_run_rolls_back(tmp_path):
    a, t = _case(tmp_path)
    relabels, rows = cpk.plan(a, t)
    c = sqlite3.connect(a); c.execute("UPDATE wisdom SET total_karma_real=501, total_karma=501 WHERE entity_id=?", (P,)); c.commit(); c.close()
    with pytest.raises(SystemExit):
        cpk.apply_karma(a, rows, "b", "h", "c", dt.datetime.now(dt.timezone.utc))
    assert _w(a, P) == (501, 480) and _w(a, G) == (37, 1)           # G was not written either: one transaction


def test_agent_without_wisdom_row_is_reported_not_created(tmp_path):
    a, t = _dbs(tmp_path, [("x", 1, 1)], [(P, "pioneer", 3, True)])
    _, rows = cpk.plan(a, t)
    assert all("nothing to correct" in r["status"] for r in rows)


def test_backup_that_does_not_verify_stops_before_writing(tmp_path, monkeypatch):
    a, t = _case(tmp_path)
    monkeypatch.setattr(cpk, "_sha256", lambda p: __import__("random").random().hex())
    with pytest.raises(SystemExit):
        cpk.main(_apply_args(a, t, tmp_path / "bk"))
    assert _w(a, P) == (500, 480) and ("pioneer-agent-001", "nexus", 11) in _origins(t)


def test_rerun_after_a_crash_between_the_two_databases_computes_the_same_karma(tmp_path):
    a, t = _case(tmp_path)
    relabels, rows = cpk.plan(a, t)
    cpk.apply_relabel(t, relabels, "b", "h", "c", dt.datetime.now(dt.timezone.utc))      # trails.db done, argentum.db not yet
    relabels2, rows2 = cpk.plan(a, t)
    assert relabels2 == [] and [(r["agent_id"], r["after_karma"]) for r in rows2] == [(r["agent_id"], r["after_karma"]) for r in rows]


def test_apply_refuses_when_a_wal_or_shm_file_exists(tmp_path):
    a, t = _case(tmp_path)
    args = _apply_args(a, t, tmp_path / "bk")
    open(t + "-wal", "w").close()
    with pytest.raises(SystemExit) as e: cpk.main(args)
    assert "wal" in str(e.value) and _w(a, P) == (500, 480)


def test_dry_run_notes_when_total_karma_and_real_differ(tmp_path, capsys):
    a, t = _case(tmp_path)
    c = sqlite3.connect(a); c.execute("UPDATE wisdom SET total_karma_real=490.5 WHERE entity_id=?", (P,)); c.commit(); c.close()
    cpk.main(["--argentum-db", a, "--trails-db", t])
    assert "differs from total_karma_real" in capsys.readouterr().out


def test_a_verified_action_of_the_agent_and_its_karma_stay(tmp_path, capsys):
    # 1 verified action worth 20 + 60 anchored trails: karma 80, verified 61 -> 20 / 1
    a, t = _dbs(tmp_path, [(P, 80, 61)], [(P, "pioneer", 60, True)], actions=[(P, "verified", 20), (P, "disputed", 10), ("other", "verified", 5)])
    cpk.main(["--argentum-db", a, "--trails-db", t]); out = capsys.readouterr().out
    assert "80 -> 20" in out and "verified_actions 61 -> 1" in out and "1 verified action(s) worth 20 karma that stay" in out
    cpk.main(_apply_args(a, t, tmp_path / "bk"))
    assert _w(a, P) == (20, 1)


def test_the_plan_hash_changes_when_the_actions_change(tmp_path):
    a, t = _dbs(tmp_path, [(P, 80, 61)], [(P, "pioneer", 60, True)], actions=[(P, "verified", 20)])
    h1 = cpk.plan_sha256(*cpk.plan(a, t))
    c = sqlite3.connect(a); c.execute("UPDATE actions SET karma_value=25"); c.commit(); c.close()
    assert cpk.plan_sha256(*cpk.plan(a, t)) != h1
