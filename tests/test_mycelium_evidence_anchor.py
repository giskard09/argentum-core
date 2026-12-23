"""Tests for MyceliumAnchor — EvidenceAnchor community plugin."""

import hashlib
import unicodedata
from unittest.mock import MagicMock, patch

import pytest

from mycelium_evidence_anchor import (
    AnchorVerifyStatus,
    MyceliumAnchor,
    _compute_action_ref,
)


def _fake_trail_id():
    return "test-trail-0000-0000-0000-000000000001"


def _fake_tx():
    return "0x" + "b" * 64


def _anchor_response(trail_id, tx_hash, anchored_at="2026-05-14T10:00:00.000Z"):
    return {"trail_id": trail_id, "tx_hash": tx_hash, "anchored_at": anchored_at}


def _verify_response(evidence_hash, tx_hash, verified=True, agent_id="test-agent", action_ref="abc123"):
    # real shape of GET /trails/verify: {"verified": bool, "trail": {...}}; the evidence hash lives in delegation_ref
    trail = {"trail_id": _fake_trail_id(), "agent_id": agent_id, "action_ref": action_ref, "tx_hash": tx_hash, "anchor_status": "anchored"}
    if evidence_hash is not None:
        trail["delegation_ref"] = evidence_hash
    return {"verified": verified, "trail": trail}


# ---------------------------------------------------------------------------

class TestComputeActionRef:
    def test_deterministic(self):
        a = _compute_action_ref("agent-1", "agt:evidence_anchor", "agt-evidence", 1000)
        b = _compute_action_ref("agent-1", "agt:evidence_anchor", "agt-evidence", 1000)
        assert a == b

    def test_differs_on_agent(self):
        a = _compute_action_ref("agent-1", "agt:evidence_anchor", "agt-evidence", 1000)
        b = _compute_action_ref("agent-2", "agt:evidence_anchor", "agt-evidence", 1000)
        assert a != b

    def test_hex_sha256(self):
        ref = _compute_action_ref("x", "y", "z", 0)
        assert len(ref) == 64
        int(ref, 16)  # must be valid hex

    # NFC vs NFD: precomposed accented char (single code point) vs base char
    # + combining mark (two code points) — visually identical, byte-different.
    # Built via unicodedata.normalize rather than relying on a source-literal
    # glyph, since editors/tooling commonly normalize typed unicode to NFC on
    # save, which would silently defeat the "these are really different
    # bytes" premise the test depends on.
    _RAW_ACCENTED = "café"  # "café", NFC form (single U+00E9)

    def test_nfc_nfd_agent_id_same_ref(self):
        nfc = unicodedata.normalize("NFC", self._RAW_ACCENTED)
        nfd = unicodedata.normalize("NFD", self._RAW_ACCENTED)
        assert nfc != nfd  # sanity: the two forms really are different bytes
        a = _compute_action_ref(f"agent-{nfc}", "agt:evidence_anchor", "agt-evidence", 1000)
        b = _compute_action_ref(f"agent-{nfd}", "agt:evidence_anchor", "agt-evidence", 1000)
        assert a == b

    def test_nfc_nfd_scope_same_ref(self):
        nfc = unicodedata.normalize("NFC", self._RAW_ACCENTED)
        nfd = unicodedata.normalize("NFD", self._RAW_ACCENTED)
        assert nfc != nfd
        a = _compute_action_ref("agent-1", "agt:evidence_anchor", f"scope-{nfc}", 1000)
        b = _compute_action_ref("agent-1", "agt:evidence_anchor", f"scope-{nfd}", 1000)
        assert a == b

    def test_nfc_nfd_action_type_same_ref(self):
        nfc = unicodedata.normalize("NFC", self._RAW_ACCENTED)
        nfd = unicodedata.normalize("NFD", self._RAW_ACCENTED)
        assert nfc != nfd
        a = _compute_action_ref("agent-1", f"op-{nfc}", "agt-evidence", 1000)
        b = _compute_action_ref("agent-1", f"op-{nfd}", "agt-evidence", 1000)
        assert a == b


# ---------------------------------------------------------------------------

class TestMyceliumAnchorAnchor:
    def _make_anchor(self):
        return MyceliumAnchor(agent_id="test-agent", base_url="https://test.example")

    @patch("mycelium_evidence_anchor.requests.post")
    def test_anchor_returns_receipt(self, mock_post):
        trail_id = _fake_trail_id()
        tx = _fake_tx()
        mock_post.return_value = MagicMock(
            status_code=200,
            json=lambda: _anchor_response(trail_id, tx),
        )

        anchor = self._make_anchor()
        evidence_hash = hashlib.sha256(b"test payload").hexdigest()
        receipt = anchor.anchor(evidence_hash, {})

        assert receipt.backend == "mycelium-trails"
        assert receipt.anchor_id == trail_id
        assert receipt.evidence_hash == evidence_hash
        assert receipt.metadata["tx_hash"] == tx

    @patch("mycelium_evidence_anchor.requests.post")
    def test_anchor_passes_parent_trail_id(self, mock_post):
        mock_post.return_value = MagicMock(
            status_code=200,
            json=lambda: _anchor_response(_fake_trail_id(), _fake_tx()),
        )
        anchor = self._make_anchor()
        anchor.anchor("hash", {"parent_trail_id": "parent-id", "root_trail_id": "root-id"})

        payload = mock_post.call_args.kwargs["json"]
        assert payload["parent_trail_id"] == "parent-id"
        assert payload["root_trail_id"] == "root-id"

    @patch("mycelium_evidence_anchor.requests.post")
    def test_anchor_raises_on_http_error(self, mock_post):
        import requests as req
        mock_post.side_effect = req.RequestException("timeout")
        anchor = self._make_anchor()
        with pytest.raises(RuntimeError, match="anchor failed"):
            anchor.anchor("hash", {})


# ---------------------------------------------------------------------------

class TestMyceliumAnchorVerify:
    def _make_anchor(self):
        return MyceliumAnchor(agent_id="test-agent", base_url="https://test.example")

    def _receipt(self, evidence_hash, tx=_fake_tx()):
        from mycelium_evidence_anchor import AnchorReceipt
        return AnchorReceipt(
            backend="mycelium-trails",
            anchor_id=_fake_trail_id(),
            anchored_at="2026-05-14T10:00:00.000Z",
            evidence_hash=evidence_hash,
            metadata={"tx_hash": tx, "action_ref": "abc123", "agent_id": "test-agent"},
        )

    @patch("mycelium_evidence_anchor.requests.get")
    def test_verify_verified(self, mock_get):
        eh = hashlib.sha256(b"payload").hexdigest()
        mock_get.return_value = MagicMock(
            status_code=200,
            json=lambda: _verify_response(eh, _fake_tx()),
        )
        anchor = self._make_anchor()
        result = anchor.verify(eh, self._receipt(eh))
        assert result.status == AnchorVerifyStatus.VERIFIED
        assert result.inclusion_proof is not None

    @patch("mycelium_evidence_anchor.requests.get")
    def test_verify_not_found(self, mock_get):
        mock_get.return_value = MagicMock(
            status_code=200,
            json=lambda: {"verified": False},
        )
        anchor = self._make_anchor()
        result = anchor.verify("hash", self._receipt("hash"))
        assert result.status == AnchorVerifyStatus.NOT_FOUND

    @patch("mycelium_evidence_anchor.requests.get")
    def test_verify_hash_mismatch(self, mock_get):
        mock_get.return_value = MagicMock(
            status_code=200,
            json=lambda: _verify_response("different_hash", _fake_tx()),
        )
        anchor = self._make_anchor()
        result = anchor.verify("my_hash", self._receipt("my_hash"))
        assert result.status == AnchorVerifyStatus.HASH_MISMATCH

    @patch("mycelium_evidence_anchor.requests.get")
    def test_verify_backend_unavailable(self, mock_get):
        import requests as req
        mock_get.side_effect = req.RequestException("connection refused")
        anchor = self._make_anchor()
        result = anchor.verify("hash", self._receipt("hash"))
        assert result.status == AnchorVerifyStatus.BACKEND_UNAVAILABLE
        assert "connection refused" in result.error_detail


class TestVerifyIsStrict:
    """verify() is VERIFIED only if the answer is about the record asked for AND carries the expected hash."""
    EH = hashlib.sha256(b"payload").hexdigest()

    def _verify(self, body, status=200):
        from mycelium_evidence_anchor import AnchorReceipt
        a = MyceliumAnchor(agent_id="test-agent", base_url="https://test.example")
        rc = AnchorReceipt(backend="mycelium-trails", anchor_id=_fake_trail_id(), anchored_at="x", evidence_hash=self.EH,
                           metadata={"tx_hash": "0xFORGED", "action_ref": "abc123", "agent_id": "test-agent"})
        with patch("mycelium_evidence_anchor.requests.get", return_value=MagicMock(status_code=status, json=lambda: body)):
            return a.verify(self.EH, rc)

    def test_honest_real_shape_is_verified(self):
        assert self._verify(_verify_response(self.EH, "0x" + "1" * 64)).status == AnchorVerifyStatus.VERIFIED

    def test_a_different_stored_hash_is_a_mismatch(self):
        assert self._verify(_verify_response("f" * 64, "0x" + "1" * 64)).status == AnchorVerifyStatus.HASH_MISMATCH

    def test_no_stored_hash_is_not_verified(self):
        r = self._verify(_verify_response(None, "0x" + "1" * 64))
        assert r.status == AnchorVerifyStatus.HASH_MISMATCH and "no stored" in r.error_detail

    def test_a_record_with_another_action_ref_or_agent_is_not_verified(self):
        assert self._verify(_verify_response(self.EH, "0x" + "1" * 64, action_ref="f" * 64)).status == AnchorVerifyStatus.NOT_FOUND
        assert self._verify(_verify_response(self.EH, "0x" + "1" * 64, agent_id="other")).status == AnchorVerifyStatus.NOT_FOUND

    def test_verified_false_with_a_trail_attached_is_not_verified(self):
        assert self._verify(_verify_response(self.EH, "0x" + "1" * 64, verified=False)).status == AnchorVerifyStatus.NOT_FOUND

    def test_a_404_is_not_found_not_backend_unavailable(self):
        assert self._verify({"verified": False}, status=404).status == AnchorVerifyStatus.NOT_FOUND

    def test_a_non_object_answer_is_not_verified(self):
        assert self._verify(["x"]).status == AnchorVerifyStatus.BACKEND_UNAVAILABLE

    @patch("mycelium_evidence_anchor.requests.post")
    def test_anchor_refuses_an_answer_about_another_record(self, mock_post):
        mock_post.return_value = MagicMock(status_code=200, json=lambda: {"trail_id": "old", "action_ref": "f" * 64})
        with pytest.raises(RuntimeError, match="another action_ref"):
            MyceliumAnchor(agent_id="test-agent", base_url="https://test.example").anchor(self.EH, {})

    def test_fallback_by_trail_id_requires_the_same_trail_id(self):
        from mycelium_evidence_anchor import AnchorReceipt
        a = MyceliumAnchor(agent_id="test-agent", base_url="https://test.example")
        rc = AnchorReceipt(backend="mycelium-trails", anchor_id=_fake_trail_id(), anchored_at="x", evidence_hash=self.EH, metadata={"agent_id": "test-agent"})
        for tid, ag, expect in (("another", "test-agent", AnchorVerifyStatus.NOT_FOUND), (_fake_trail_id(), "other", AnchorVerifyStatus.NOT_FOUND),
                                (_fake_trail_id(), "test-agent", AnchorVerifyStatus.VERIFIED)):
            body = {"trail_id": tid, "agent_id": ag, "delegation_ref": self.EH, "tx_hash": "0x" + "1" * 64}
            with patch("mycelium_evidence_anchor.requests.get", return_value=MagicMock(status_code=200, json=lambda b=body: b)):
                assert a.verify(self.EH, rc).status == expect

    def test_the_receipt_must_belong_to_the_trail_and_to_this_evidence_hash(self):
        body = _verify_response(self.EH, "0x" + "1" * 64); body["trail"]["trail_id"] = "some-other-trail"
        assert self._verify(body).status == AnchorVerifyStatus.NOT_FOUND
        from mycelium_evidence_anchor import AnchorReceipt
        a = MyceliumAnchor(agent_id="test-agent", base_url="https://test.example")
        rc = AnchorReceipt(backend="mycelium-trails", anchor_id=_fake_trail_id(), anchored_at="x", evidence_hash="0" * 64,
                           metadata={"action_ref": "abc123", "agent_id": "test-agent"})
        with patch("mycelium_evidence_anchor.requests.get", return_value=MagicMock(status_code=200, json=lambda: _verify_response(self.EH, "0x" + "1" * 64))):
            assert a.verify(self.EH, rc).status == AnchorVerifyStatus.HASH_MISMATCH

    def test_the_inclusion_proof_never_comes_from_the_receipt(self):
        r = self._verify(_verify_response(self.EH, ""))                  # backend has no tx_hash; receipt carries a forged one
        assert r.status == AnchorVerifyStatus.VERIFIED and r.inclusion_proof is None
        for status in ("failed", "submitted", "weird", None):                # only a confirmed anchoring yields a proof
            body = _verify_response(self.EH, "0x" + "1" * 64)
            if status: body["trail"]["anchor_status"] = status
            else: del body["trail"]["anchor_status"]
            assert self._verify(body).inclusion_proof is None, status
        body = _verify_response(self.EH, "0x" + "1" * 64); body["trail"]["anchor_status"] = "anchored"
        assert self._verify(body).inclusion_proof is not None


class TestVerifyRejectsUnbindableInput:
    EH = hashlib.sha256(b"payload").hexdigest()

    def _run(self, anchor_id=None, metadata="default", tx="0x" + "1" * 64):
        from mycelium_evidence_anchor import AnchorReceipt
        body = _verify_response(self.EH, tx); body["trail"]["anchor_status"] = "anchored"
        md = {"action_ref": "abc123", "agent_id": "test-agent"} if metadata == "default" else metadata
        rc = AnchorReceipt(backend="mycelium-trails", anchor_id=_fake_trail_id() if anchor_id is None else anchor_id,
                           anchored_at="x", evidence_hash=self.EH, metadata=md)
        with patch("mycelium_evidence_anchor.requests.get", return_value=MagicMock(status_code=200, json=lambda: body)):
            return MyceliumAnchor(agent_id="test-agent", base_url="https://test.example").verify(self.EH, rc)

    def test_a_receipt_without_a_trail_id_or_metadata_is_rejected(self):
        for kw in ({"anchor_id": ""}, {"anchor_id": 7}, {"metadata": None}, {"metadata": []}):
            assert self._run(**kw).status == AnchorVerifyStatus.NOT_FOUND, kw

    def test_only_a_transaction_hash_is_a_proof(self):
        for tx in ("lol", "0x1", "0x" + "g" * 64, 5, "0x" + "1" * 64 + "/x"):
            assert self._run(tx=tx).inclusion_proof is None, tx
        proof = self._run(tx="2" * 64).inclusion_proof                                # stored without 0x
        assert proof.tx_hash == "0x" + "2" * 64
        assert proof.explorer_url == "https://arbiscan.io/tx/0x" + "2" * 64           # the server anchors on Arbitrum

    def test_anchor_refuses_an_answer_without_trail_id(self):
        with patch("mycelium_evidence_anchor.requests.post", return_value=MagicMock(json=lambda: {})):
            with pytest.raises(RuntimeError, match="no trail_id"):
                MyceliumAnchor().anchor(self.EH, {})
