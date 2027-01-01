"""An open report or a pending dispute shows on every read of the action and of the karma it gave, and changes neither.
Nothing leaves the process."""
import base64

import pytest
from nacl.signing import SigningKey

from tests.test_dispute_slash_and_quota import dispute, rule
from tests.test_route_identity_matrix import ADMIN, GENESIS, env  # noqa: F401  (fixture)

BADGE_FIELDS = ("agent_id", "karma", "verified_at", "verified_actions", "source")


@pytest.fixture()
def signing(env, monkeypatch):
    sk = SigningKey.generate()
    monkeypatch.setattr(env.a, "ARGENTUM_SIGNING_KEY", base64.b64encode(bytes(sk)).decode())
    monkeypatch.setattr(env.a, "ARGENTUM_VERIFY_KEY", base64.b64encode(bytes(sk.verify_key)).decode())


def valid(env, agent, badge, signature):
    return env.post(f"/karma/{agent}/verify", {"badge": badge, "signature": signature}).json()["valid"]


def read(env, aid, who="worker"):
    """(per action: /action, /actions, trace) and (per entity: badge, /entity, leaderboard)."""
    c = env.c
    actions = [c.get(f"/action/{aid}").json(),
               next(a for a in c.get("/actions").json() if a["id"] == aid),
               next(a for a in c.get(f"/entity/{who}/trace").json()["actions"] if a["id"] == aid)]
    entities = [c.get(f"/karma/{who}").json()["challenges"],
                c.get(f"/entity/{who}").json(),
                next(r for r in c.get("/leaderboard").json() if r["entity_id"] == who)]
    return actions, entities


def expect(env, aid, status, reports, disputes, at_stake):
    actions, entities = read(env, aid)
    for a in actions:
        assert (a["status"], a["open_reports"], a["karma_in_dispute"]) == (status, reports, at_stake)
    for e in entities:
        assert (e["open_reports"], e["pending_disputes"], e["karma_in_dispute"]) == (reports, disputes, at_stake)
    assert env.karma("worker") == env.c.get("/karma/worker").json()["karma"]


def verified(env):
    env.give("worker", 30, actions=2)
    return env.action(status="verified")


def test_an_open_report_shows_and_changes_nothing(env, signing):
    aid = verified(env)
    expect(env, aid, "verified", 0, 0, 0)
    env.report(aid)
    expect(env, aid, "verified", 1, 0, 10)
    assert env.karma("worker") == 30


def test_two_reports_put_the_karma_at_stake_once(env, signing):
    aid = env.report(env.report(verified(env)))
    expect(env, aid, "verified", 2, 0, 10)


def test_a_reported_and_disputed_action_counts_once(env, signing):
    aid = env.report(verified(env))
    dispute(env, aid)
    expect(env, aid, "disputed", 1, 1, 10)


@pytest.mark.parametrize("ruling, status, reports, at_stake", [(1, "slashed", 0, 0), (2, "verified", 1, 10)])
def test_after_a_ruling(env, signing, ruling, status, reports, at_stake):
    aid = env.report(verified(env))
    dispute(env, aid)
    assert rule(env, aid, ruling).status_code == 200
    expect(env, aid, status, reports, 0, at_stake)


def test_a_disputed_action_that_never_gave_karma_has_none_at_stake(env, signing):
    env.give("worker", 30, actions=2)
    aid = env.action()
    dispute(env, aid)
    expect(env, aid, "disputed", 0, 1, 0)


def test_the_karma_of_an_attester_is_at_stake_too(env, signing):
    aid = verified(env)
    env.give("friend", 9)
    env.sql("INSERT INTO attestations (id, action_id, attester_id, attester_name, created_at, weight) "
            "VALUES ('t1',?,'friend','friend','2026-01-01',1.0)", aid)
    env.report(aid)
    block = env.c.get("/karma/friend").json()["challenges"]
    assert (block["open_reports"], block["karma_in_dispute"]) == (0, env.a.ACTION_TYPES["WITNESS"]["karma"])


def test_karma_in_dispute_is_never_more_than_the_karma(env, signing):
    env.give("worker", 4)
    env.report(env.action(status="verified"))
    assert env.c.get("/karma/worker").json()["challenges"]["karma_in_dispute"] == 4


def test_both_signatures_verify_and_the_badge_one_covers_the_same_five_fields(env, signing):
    env.report(verified(env))
    k = env.c.get("/karma/worker").json()
    badge = {f: k[f] for f in BADGE_FIELDS}
    assert valid(env, "worker", badge, k["signature"])
    block = dict(k["challenges"])
    signature = block.pop("signature")
    assert block["verified_at"] == k["verified_at"]
    assert valid(env, "worker", block, signature)
    assert not valid(env, "worker", {**block, "open_reports": 0}, signature)


def test_text_tools_mention_a_challenge_only_when_there_is_one(env):
    aid = verified(env)
    calls = [("get_karma", {"entity_id": "worker"}), ("get_action_detail", {"action_id": aid}), ("get_leaderboard", {})]
    assert not any("hallenged" in env.tool(name, **args) for name, args in calls)
    env.report(aid)
    for name, args in calls:
        out = env.tool(name, **args)
        assert "1 open report(s)" in out and "10 karma in dispute" in out, (name, out)


def test_a_report_that_is_no_longer_open_does_not_count(env, signing):
    aid = env.report(verified(env))
    env.sql("UPDATE reports SET status = 'dismissed'")
    expect(env, aid, "verified", 0, 0, 0)


@pytest.mark.parametrize("limit, rows", [(-1, 0), (1, 1), (10_000, 3)])
def test_the_leaderboard_limit_is_bounded(env, limit, rows):
    for who in ("a", "b", "c"):
        env.give(who, 1)
    assert len(env.c.get(f"/leaderboard?limit={limit}").json()) == rows


def dismiss(env, aid, by=GENESIS):
    rid = env.sql("SELECT id FROM reports WHERE action_id = ?", aid)[0]["id"]
    return env.signed(f"/report/{rid}/dismiss", by, {"confirmer_id": by})


def test_a_dismissed_report_leaves_the_reads_and_stays_listed(env, signing):
    aid = env.report(verified(env))
    assert dismiss(env, aid).status_code == 200
    expect(env, aid, "verified", 0, 0, 0)
    listed = env.c.get("/reports").json()[0]
    assert (listed["status"], listed["resolved_by"], bool(listed["resolved_at"])) == ("dismissed", GENESIS, True)
    assert dismiss(env, aid).status_code == 400
    assert env.post(f"/action/{aid}/slash", {"confirmer_id": GENESIS}, ADMIN).status_code == 400


def test_nobody_dismisses_a_report_on_their_own_action(env):
    aid = env.report(env.action(owner=GENESIS, status="verified"))
    assert dismiss(env, aid).status_code == 403
    assert env.sql("SELECT status FROM reports")[0]["status"] == "open"


def test_dismissing_an_unknown_report_is_404(env):
    assert env.signed("/report/nope/dismiss", GENESIS, {"confirmer_id": GENESIS}).status_code == 404
