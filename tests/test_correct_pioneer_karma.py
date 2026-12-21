"""scripts/correct_pioneer_karma.py on toy databases only (never production)."""
import importlib.util
import os
import sqlite3

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("cpk", os.path.join(ROOT, "scripts", "correct_pioneer_karma.py"))
cpk = importlib.util.module_from_spec(spec); spec.loader.exec_module(cpk)


def _dbs(tmp_path, wisdom, trails):
    a, t = tmp_path / "argentum.db", tmp_path / "trails.db"
    c = sqlite3.connect(a)
    c.execute("CREATE TABLE wisdom (entity_id TEXT PRIMARY KEY, entity_name TEXT, entity_type TEXT, total_karma INTEGER, verified_actions INTEGER DEFAULT 0, attestations_given INTEGER DEFAULT 0, last_action TEXT, total_karma_real REAL)")
    for e, k, va in wisdom:
        c.execute("INSERT INTO wisdom (entity_id, entity_name, entity_type, total_karma, verified_actions, total_karma_real) VALUES (?,?,?,?,?,?)", (e, e, "agent", k, va, float(k)))
    c.commit(); c.close()
    c = sqlite3.connect(t)
    c.execute("CREATE TABLE trails (trail_id INTEGER PRIMARY KEY, agent_id TEXT, origin TEXT, tx_hash TEXT)")
    for agent, origin, n, anchored in trails:
        for i in range(n):
            c.execute("INSERT INTO trails (agent_id, origin, tx_hash) VALUES (?,?,?)", (agent, origin, "0x" + "ab" * 32 if anchored else None))
    c.commit(); c.close()
    return str(a), str(t)


def _state(a, agent):
    c = sqlite3.connect(a); r = c.execute("SELECT total_karma, verified_actions FROM wisdom WHERE entity_id=?", (agent,)).fetchone(); c.close(); return r


def test_dry_run_prints_and_writes_nothing(tmp_path, capsys):
    a, t = _dbs(tmp_path, [("pioneer-agent-001", 100, 90)], [("pioneer-agent-001", "pioneer", 60, True)])
    before = open(a, "rb").read()
    assert cpk.main(["--argentum-db", a, "--trails-db", t]) == 0
    out = capsys.readouterr().out
    assert "DRY-RUN" in out and "100 -> 40" in out and "90 -> 30" in out
    assert open(a, "rb").read() == before


def test_only_anchored_pioneer_trails_count_and_other_karma_survives(tmp_path):
    a, t = _dbs(tmp_path, [("p", 100, 90), ("client", 50, 50)],
                [("p", "pioneer", 60, True), ("p", "pioneer", 10, False), ("p", "nexus", 30, True), ("client", "nexus", 50, True)])
    rows = {r["agent_id"]: r for r in cpk.plan(a, t)}
    assert rows["p"]["excluded"] == 60 and rows["p"]["after_karma"] == 40 and "client" not in rows


def test_apply_makes_a_verified_backup_corrects_and_audits(tmp_path, capsys):
    a, t = _dbs(tmp_path, [("p", 100, 90), ("other", 7, 7)], [("p", "pioneer", 60, True)])
    bdir = tmp_path / "bk"
    assert cpk.main(["--argentum-db", a, "--trails-db", t, "--apply", "--backup-dir", str(bdir), "--commit", "abc123"]) == 0
    assert _state(a, "p") == (40, 30) and _state(a, "other") == (7, 7)
    files = list(bdir.iterdir()); assert len(files) == 1
    bk = sqlite3.connect(files[0]); assert bk.execute("SELECT total_karma FROM wisdom WHERE entity_id='p'").fetchone()[0] == 100; bk.close()
    c = sqlite3.connect(a); r = c.execute("SELECT agent_id, trails_excluded, karma_before, karma_after, commit_sha, backup_sha256 FROM karma_corrections").fetchall(); c.close()
    assert r[0][:5] == ("p", 60, 100.0, 40.0, "abc123") and len(r[0][5]) == 64
    assert "(verified)" in capsys.readouterr().out


def test_second_apply_does_nothing(tmp_path, capsys):
    a, t = _dbs(tmp_path, [("p", 100, 90)], [("p", "pioneer", 60, True)])
    args = ["--argentum-db", a, "--trails-db", t, "--apply", "--backup-dir", str(tmp_path / "bk")]
    cpk.main(args); capsys.readouterr()
    assert cpk.main(args) == 0 and "nothing to do" in capsys.readouterr().out
    assert _state(a, "p") == (40, 30)
    assert len(list((tmp_path / "bk").iterdir())) == 1


def test_apply_without_backup_dir_is_refused_and_writes_nothing(tmp_path):
    a, t = _dbs(tmp_path, [("p", 100, 90)], [("p", "pioneer", 60, True)])
    assert cpk.main(["--argentum-db", a, "--trails-db", t, "--apply"]) == 3
    assert _state(a, "p") == (100, 90)


def test_never_goes_below_zero_and_flags_it(tmp_path, capsys):
    a, t = _dbs(tmp_path, [("p", 10, 5)], [("p", "pioneer", 60, True)])
    cpk.main(["--argentum-db", a, "--trails-db", t, "--apply", "--backup-dir", str(tmp_path / "bk")])
    assert _state(a, "p") == (0, 0)
    c = sqlite3.connect(a); assert c.execute("SELECT clamped FROM karma_corrections").fetchone()[0] == 1; c.close()


def test_karma_changed_since_dry_run_rolls_back(tmp_path, monkeypatch):
    a, t = _dbs(tmp_path, [("p", 100, 90)], [("p", "pioneer", 60, True)])
    rows = cpk.plan(a, t)
    c = sqlite3.connect(a); c.execute("UPDATE wisdom SET total_karma_real=101, total_karma=101"); c.commit(); c.close()
    with pytest.raises(SystemExit):
        cpk.apply(a, rows, "b", "h", "c", __import__("datetime").datetime.now(__import__("datetime").timezone.utc))
    assert _state(a, "p") == (101, 90)
    c = sqlite3.connect(a); n = c.execute("SELECT COUNT(*) FROM sqlite_master WHERE name='karma_corrections'").fetchone()[0]; c.close()
    assert n == 0 or sqlite3.connect(a).execute("SELECT COUNT(*) FROM karma_corrections").fetchone()[0] == 0


def test_agent_without_wisdom_row_is_reported_not_created(tmp_path):
    a, t = _dbs(tmp_path, [("x", 1, 1)], [("ghost", "pioneer", 3, True)])
    r = cpk.plan(a, t)[0]
    assert r["agent_id"] == "ghost" and "nothing to correct" in r["status"]


def test_backup_that_does_not_verify_stops_before_writing(tmp_path, monkeypatch):
    a, t = _dbs(tmp_path, [("p", 100, 90)], [("p", "pioneer", 60, True)])
    monkeypatch.setattr(cpk, "_sha256", lambda p: __import__("random").random().hex())
    with pytest.raises(SystemExit):
        cpk.main(["--argentum-db", a, "--trails-db", t, "--apply", "--backup-dir", str(tmp_path / "bk")])
    assert _state(a, "p") == (100, 90)
