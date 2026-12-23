"""Tests for MyceliumAnchor (anchor + verify)."""

from unittest.mock import MagicMock, patch

import pytest
import requests

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../../.."))

from plugins.agt_evidence_anchor.anchor import MyceliumAnchor
from plugins.agt_evidence_anchor.types import (
    AnchorReceipt,
    AnchorVerifyStatus,
)

EVIDENCE_HASH = "sha256:abc123def456"
TRAIL_ID = "trail-uuid-0001"
TX_HASH = "0x" + "d" * 64
ACTION_REF = "a" * 64


def _mock_anchor_response():
    resp = MagicMock()
    resp.status_code = 200
    resp.json.return_value = {
        "trail_id": TRAIL_ID,
        "tx_hash": TX_HASH,
        "anchored_at": "2026-05-15T10:00:00.123Z",
    }
    resp.raise_for_status = MagicMock()
    return resp


def _make_receipt(action_ref=ACTION_REF):
    return AnchorReceipt(
        backend="mycelium-trails",
        anchor_id=TRAIL_ID,
        anchored_at="2026-05-15T10:00:00.123Z",
        evidence_hash=EVIDENCE_HASH,
        metadata={"action_ref": action_ref, "agent_id": "test-agent", "tx_hash": TX_HASH},
    )


# ── anchor() ──────────────────────────────────────────────────────────────────

class TestAnchor:
    def test_happy_path_returns_receipt(self):
        with patch("requests.post", return_value=_mock_anchor_response()):
            anchor = MyceliumAnchor(agent_id="test-agent")
            receipt = anchor.anchor(EVIDENCE_HASH, {})

        assert receipt.backend == "mycelium-trails"
        assert receipt.anchor_id == TRAIL_ID
        assert receipt.evidence_hash == EVIDENCE_HASH
        assert "action_ref" in receipt.metadata
        assert receipt.metadata["tx_hash"] == TX_HASH

    def test_metadata_action_type_and_scope_forwarded(self):
        with patch("requests.post", return_value=_mock_anchor_response()) as mock_post:
            anchor = MyceliumAnchor()
            anchor.anchor(EVIDENCE_HASH, {"action_type": "stripe:charge", "scope": "billing"})

        payload = mock_post.call_args.kwargs["json"]
        assert payload["operation"] == "stripe:charge"
        assert payload["scope"] == "billing"

    def test_parent_trail_id_forwarded(self):
        with patch("requests.post", return_value=_mock_anchor_response()) as mock_post:
            anchor = MyceliumAnchor()
            anchor.anchor(EVIDENCE_HASH, {"parent_trail_id": "parent-123"})

        payload = mock_post.call_args.kwargs["json"]
        assert payload.get("parent_trail_id") == "parent-123"

    def test_network_error_raises_runtime_error(self):
        with patch("requests.post", side_effect=requests.ConnectionError("timeout")):
            anchor = MyceliumAnchor()
            with pytest.raises(RuntimeError, match="MyceliumAnchor.anchor failed"):
                anchor.anchor(EVIDENCE_HASH, {})

    def test_action_ref_in_receipt_metadata(self):
        with patch("requests.post", return_value=_mock_anchor_response()):
            anchor = MyceliumAnchor()
            receipt = anchor.anchor(EVIDENCE_HASH, {})

        assert len(receipt.metadata["action_ref"]) == 64


# ── verify() ──────────────────────────────────────────────────────────────────

class TestVerify:
    def _verify_response(self, verified=True, stored_hash=EVIDENCE_HASH, tx_hash=TX_HASH):
        # Real shape of GET /trails/verify (argentum.py:2015): {"verified": bool, "trail": {...}}.
        # delegation_ref is where an external payment_hash/evidence_hash is stored
        # (see mycelium_trails.get_trail_by_payment_hash) — not top-level "claims"/"payment_hash".
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = {
            "verified": verified,
            "trail": {
                "trail_id": TRAIL_ID,
                "agent_id": "test-agent",
                "action_ref": ACTION_REF,
                "delegation_ref": stored_hash,
                "tx_hash": tx_hash,
                "anchor_status": "anchored",
            },
        }
        resp.raise_for_status = MagicMock()
        return resp

    def test_verified_happy_path(self):
        with patch("requests.get", return_value=self._verify_response()):
            anchor = MyceliumAnchor()
            result = anchor.verify(EVIDENCE_HASH, _make_receipt())

        assert result.status == AnchorVerifyStatus.VERIFIED
        assert result.evidence_hash == EVIDENCE_HASH
        assert result.inclusion_proof is not None
        assert result.inclusion_proof.proof_type == "tx_receipt"
        assert result.inclusion_proof.proof_data["tx_hash"] == TX_HASH

    def test_hash_mismatch(self):
        with patch("requests.get", return_value=self._verify_response(stored_hash="sha256:different")):
            anchor = MyceliumAnchor()
            result = anchor.verify(EVIDENCE_HASH, _make_receipt())

        assert result.status == AnchorVerifyStatus.HASH_MISMATCH
        assert "stored" in (result.error_detail or "")

    def test_not_found_on_404(self):
        resp = MagicMock()
        resp.status_code = 404
        resp.raise_for_status = MagicMock()
        with patch("requests.get", return_value=resp):
            anchor = MyceliumAnchor()
            result = anchor.verify(EVIDENCE_HASH, _make_receipt())

        assert result.status == AnchorVerifyStatus.NOT_FOUND

    def test_backend_unavailable_on_network_error(self):
        with patch("requests.get", side_effect=requests.ConnectionError("down")):
            anchor = MyceliumAnchor()
            result = anchor.verify(EVIDENCE_HASH, _make_receipt())

        assert result.status == AnchorVerifyStatus.BACKEND_UNAVAILABLE
        assert result.error_detail is not None

    def test_falls_back_to_trail_id_without_action_ref(self):
        receipt = AnchorReceipt(
            backend="mycelium-trails",
            anchor_id=TRAIL_ID,
            anchored_at="2026-05-15T10:00:00.123Z",
            evidence_hash=EVIDENCE_HASH,
            metadata={"agent_id": "test-agent"},  # no action_ref
        )
        with patch("requests.get", return_value=self._verify_response()) as mock_get:
            anchor = MyceliumAnchor()
            anchor.verify(EVIDENCE_HASH, receipt)

        url = mock_get.call_args.args[0]
        assert TRAIL_ID in url

    def test_inclusion_proof_has_arbiscan_url(self):
        with patch("requests.get", return_value=self._verify_response()):
            anchor = MyceliumAnchor()
            result = anchor.verify(EVIDENCE_HASH, _make_receipt())

        assert result.inclusion_proof is not None
        explorer_url = result.inclusion_proof.proof_data.get("explorer_url", "")
        assert "arbiscan.io" in explorer_url


class TestVerifyIsStrict:
    """verify() is VERIFIED only if the answer is about the record asked for AND carries the expected hash."""

    def _run(self, trail, verified=True):
        resp = MagicMock(); resp.status_code = 200; resp.raise_for_status = MagicMock()
        resp.json.return_value = {"verified": verified, "trail": trail}
        with patch("requests.get", return_value=resp):
            return MyceliumAnchor().verify(EVIDENCE_HASH, _make_receipt())

    def _trail(self, **over):
        t = {"trail_id": TRAIL_ID, "agent_id": "test-agent", "action_ref": ACTION_REF,
             "delegation_ref": EVIDENCE_HASH, "tx_hash": TX_HASH}
        t.update(over); return t

    def test_honest_is_verified(self):
        assert self._run(self._trail()).status == AnchorVerifyStatus.VERIFIED

    def test_no_stored_hash_is_not_verified(self):
        t = self._trail(); del t["delegation_ref"]
        r = self._run(t)
        assert r.status == AnchorVerifyStatus.HASH_MISMATCH and "no stored" in r.error_detail

    def test_another_action_ref_or_agent_is_not_verified(self):
        assert self._run(self._trail(action_ref="f" * 64)).status == AnchorVerifyStatus.NOT_FOUND
        assert self._run(self._trail(agent_id="other")).status == AnchorVerifyStatus.NOT_FOUND

    def test_verified_false_with_a_trail_is_not_verified(self):
        assert self._run(self._trail(), verified=False).status == AnchorVerifyStatus.NOT_FOUND

    def test_fallback_by_trail_id_requires_the_same_trail_id(self):
        receipt = AnchorReceipt(backend="mycelium-trails", anchor_id=TRAIL_ID, anchored_at="x", evidence_hash=EVIDENCE_HASH,
                                metadata={"agent_id": "test-agent"})
        resp = MagicMock(); resp.status_code = 200; resp.raise_for_status = MagicMock()
        resp.json.return_value = {"trail_id": "another", "agent_id": "test-agent", "delegation_ref": EVIDENCE_HASH, "tx_hash": TX_HASH}
        with patch("requests.get", return_value=resp):
            assert MyceliumAnchor().verify(EVIDENCE_HASH, receipt).status == AnchorVerifyStatus.NOT_FOUND
        resp.json.return_value = {"trail_id": TRAIL_ID, "agent_id": "other", "delegation_ref": EVIDENCE_HASH, "tx_hash": TX_HASH}
        with patch("requests.get", return_value=resp):
            assert MyceliumAnchor().verify(EVIDENCE_HASH, receipt).status == AnchorVerifyStatus.NOT_FOUND
        resp.json.return_value = {"trail_id": TRAIL_ID, "agent_id": "test-agent", "delegation_ref": EVIDENCE_HASH, "tx_hash": TX_HASH}
        with patch("requests.get", return_value=resp):
            assert MyceliumAnchor().verify(EVIDENCE_HASH, receipt).status == AnchorVerifyStatus.VERIFIED

    def test_a_non_object_answer_is_not_verified(self):
        resp = MagicMock(); resp.status_code = 200; resp.raise_for_status = MagicMock(); resp.json.return_value = ["x"]
        with patch("requests.get", return_value=resp):
            assert MyceliumAnchor().verify(EVIDENCE_HASH, _make_receipt()).status == AnchorVerifyStatus.BACKEND_UNAVAILABLE

    def test_anchor_refuses_an_answer_about_another_record(self):
        resp = MagicMock(); resp.status_code = 200; resp.raise_for_status = MagicMock()
        resp.json.return_value = {"trail_id": "old", "action_ref": "f" * 64}
        with patch("requests.post", return_value=resp):
            with pytest.raises(RuntimeError, match="another action_ref"):
                MyceliumAnchor().anchor(EVIDENCE_HASH, {})

    def test_the_receipt_must_belong_to_the_trail_and_to_this_evidence_hash(self):
        assert self._run(self._trail(trail_id="some-other-trail")).status == AnchorVerifyStatus.NOT_FOUND
        resp = MagicMock(); resp.status_code = 200; resp.raise_for_status = MagicMock()
        resp.json.return_value = {"verified": True, "trail": self._trail()}
        other = AnchorReceipt(backend="mycelium-trails", anchor_id=TRAIL_ID, anchored_at="x", evidence_hash="sha256:other",
                              metadata={"action_ref": ACTION_REF, "agent_id": "test-agent"})
        with patch("requests.get", return_value=resp):
            assert MyceliumAnchor().verify(EVIDENCE_HASH, other).status == AnchorVerifyStatus.HASH_MISMATCH

    def test_the_inclusion_proof_never_comes_from_the_receipt(self):
        t = self._trail(); del t["tx_hash"]                      # the receipt carries TX_HASH; the backend record does not
        r = self._run(t)
        assert r.status == AnchorVerifyStatus.VERIFIED and r.inclusion_proof is None
        for status in ("failed", "submitted", "weird"):
            assert self._run(self._trail(anchor_status=status)).inclusion_proof is None, status
        assert self._run(self._trail()).inclusion_proof is None                  # missing status
        assert self._run(self._trail(anchor_status="anchored")).inclusion_proof is not None


class TestVerifyRejectsUnbindableInput:
    def _run(self, anchor_id=TRAIL_ID, metadata="default", tx=TX_HASH):
        md = {"action_ref": ACTION_REF, "agent_id": "test-agent"} if metadata == "default" else metadata
        rc = AnchorReceipt(backend="mycelium-trails", anchor_id=anchor_id, anchored_at="x",
                           evidence_hash=EVIDENCE_HASH, metadata=md)
        resp = MagicMock(); resp.status_code = 200; resp.raise_for_status = MagicMock()
        resp.json.return_value = {"verified": True, "trail": {
            "trail_id": TRAIL_ID, "agent_id": "test-agent", "action_ref": ACTION_REF,
            "delegation_ref": EVIDENCE_HASH, "tx_hash": tx, "anchor_status": "anchored"}}
        with patch("requests.get", return_value=resp):
            return MyceliumAnchor().verify(EVIDENCE_HASH, rc)

    def test_a_receipt_without_a_trail_id_or_metadata_is_rejected(self):
        for kw in ({"anchor_id": ""}, {"anchor_id": 7}, {"metadata": None}, {"metadata": []}):
            assert self._run(**kw).status == AnchorVerifyStatus.NOT_FOUND, kw

    def test_only_a_transaction_hash_is_a_proof(self):
        for tx in ("lol", "0x1", "0x" + "g" * 64, 5, "0x" + "1" * 64 + "/x"):
            assert self._run(tx=tx).inclusion_proof is None, tx
        assert self._run(tx="2" * 64).inclusion_proof.proof_data["tx_hash"] == "0x" + "2" * 64   # stored without 0x

    def test_anchor_refuses_an_answer_without_trail_id(self):
        resp = MagicMock(); resp.raise_for_status = MagicMock(); resp.json.return_value = {}
        with patch("requests.post", return_value=resp):
            with pytest.raises(RuntimeError, match="no trail_id"):
                MyceliumAnchor().anchor(EVIDENCE_HASH, {})
