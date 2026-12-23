"""
Mycelium Trails — community plugin for the AGT EvidenceAnchor SPI.

Implements EvidenceAnchor (anchor + verify) backed by Mycelium Trails
on Arbitrum One, through the argentum.rgiskard.xyz API.
anchor() posts to POST /trails, which currently rejects this body: it does not work against the current server.

Install:
    pip install requests

Registration (explicit, as required by AGT):
    from plugins.agt_evidence_anchor import MyceliumAnchor
    agt_registry.register("mycelium", MyceliumAnchor())

Conforms to: MYCELIUM-EXTERNAL-ANCHOR-PROPOSAL.md v3
An anchoring transaction cannot be changed once confirmed; the record read by verify() lives in the server's database.

What VERIFIED means, and what it does not
-----------------------------------------
VERIFIED: the server at base_url holds a record with this trail_id and agent_id (and action_ref, when the
receipt has one) whose stored evidence hash equals yours. Nothing more. In particular it does NOT establish:
  - who wrote the record: the agent_id comes from the receipt and is not proof of authorship;
  - when: receipt.anchored_at and receipt.backend are not checked;
  - that action_ref derives from any preimage, or which service wrote the record;
  - anything on chain: this plugin does not read the chain. An inclusion proof is the transaction hash
    the server reports for a record it marks 'anchored'; check that transaction yourself.
You are trusting the server.
"""

from __future__ import annotations

import datetime
import re
import time
from typing import Any

import requests

from .action_ref import compute_action_ref, format_timestamp
from .types import (
    AnchorReceipt,
    AnchorVerifyResult,
    AnchorVerifyStatus,
    EvidenceAnchor,
    InclusionProof,
)

_BASE_URL = "https://argentum.rgiskard.xyz"
_BACKEND_NAME = "mycelium-trails"
_DEFAULT_TIMEOUT = 10


def _tx_hash(value: Any) -> str:
    """A transaction hash as 0x + 64 hex, or "" if the value is not one (the server stores it without 0x too)."""
    m = re.fullmatch(r"(?:0x)?([0-9a-fA-F]{64})", value) if isinstance(value, str) else None
    return f"0x{m.group(1)}" if m else ""


class MyceliumAnchor(EvidenceAnchor):
    """
    AGT EvidenceAnchor community plugin backed by Mycelium Trails on Arbitrum One.

    anchor() is meant to write a trail record and return a receipt; see the module note: it
    does not work against the current server. verify() confirms the evidence_hash via /trails/verify.

    Failure semantics: anchor() raises RuntimeError on network failure.
    The caller (AGT runtime) applies mode semantics (enforce/queue/best_effort).
    """

    def __init__(
        self,
        agent_id: str = "agt-evidence-anchor",
        base_url: str = _BASE_URL,
        timeout: int = _DEFAULT_TIMEOUT,
    ) -> None:
        self.agent_id = agent_id
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def anchor(self, evidence_hash: str, metadata: dict[str, Any]) -> AnchorReceipt:
        """
        Writes evidence_hash to Mycelium Trails.

        metadata keys (all optional):
          - agent_id    (str)  overrides instance agent_id for this call
          - action_type (str)  default: "agt:evidence_anchor"
          - scope       (str)  default: "agt-evidence"
          - parent_trail_id (str)
          - root_trail_id   (str)

        Raises RuntimeError if the Mycelium API is unreachable.
        """
        agent_id = metadata.get("agent_id", self.agent_id)
        action_type = metadata.get("action_type", "agt:evidence_anchor")
        scope = metadata.get("scope", "agt-evidence")

        _now = datetime.datetime.now(datetime.timezone.utc)
        now_dt = _now.replace(microsecond=(_now.microsecond // 1000) * 1000)
        ts_str = format_timestamp(now_dt)
        ts_unix = int(time.time())

        action_ref = compute_action_ref(agent_id, action_type, scope, ts_str)

        payload: dict[str, Any] = {
            "agent_id": agent_id,
            "service": "agt-evidence",
            "operation": action_type,
            "action_ref": action_ref,
            "payment_hash": evidence_hash,
            "timestamp": ts_unix,
            "claims": {
                "evidence_hash": evidence_hash,
                "source": "agt-evidence-anchor",
                **{
                    k: v
                    for k, v in metadata.items()
                    if k not in ("agent_id", "action_type", "scope",
                                 "parent_trail_id", "root_trail_id")
                },
            },
            "success": True,
            "scope": scope,
        }

        if "parent_trail_id" in metadata:
            payload["parent_trail_id"] = metadata["parent_trail_id"]
        if "root_trail_id" in metadata:
            payload["root_trail_id"] = metadata["root_trail_id"]

        try:
            resp = requests.post(
                f"{self.base_url}/trails",
                json=payload,
                timeout=self.timeout,
            )
            resp.raise_for_status()
            data = resp.json()
        except requests.RequestException as exc:
            raise RuntimeError(f"MyceliumAnchor.anchor failed: {exc}") from exc

        for key, sent in (("action_ref", action_ref), ("agent_id", agent_id)):
            if key in data and data[key] != sent:      # an answer about another record is not our receipt
                raise RuntimeError(f"MyceliumAnchor.anchor failed: the server answered with another {key}")

        trail_id = data.get("trail_id", "")
        if not trail_id:                                   # such a receipt could never be verified
            raise RuntimeError("MyceliumAnchor.anchor failed: the server returned no trail_id")
        tx_hash = data.get("tx_hash") or ""      # never the payment_hash: that is the evidence hash, not a transaction
        anchored_at = data.get("anchored_at") or ts_str

        return AnchorReceipt(
            backend=_BACKEND_NAME,
            anchor_id=trail_id,
            anchored_at=anchored_at,
            evidence_hash=evidence_hash,
            metadata={
                "action_ref": action_ref,
                "agent_id": agent_id,
                "tx_hash": tx_hash,
            },
        )

    def verify(self, evidence_hash: str, receipt: AnchorReceipt) -> AnchorVerifyResult:
        """
        Confirms evidence_hash is recorded at receipt.anchor_id (trail_id).

        Uses GET /trails/verify?agent_id=X&action_ref=Y when action_ref is
        present in receipt.metadata. Falls back to GET /trails/{trail_id}.

        Returns AnchorVerifyResult with:
          VERIFIED           — the server's record matches (see the module note); the InclusionProof
                               is present only for an 'anchored' record with a 64-hex tx_hash
          NOT_FOUND          — no record for this receipt, another record, or a malformed receipt
          HASH_MISMATCH      — no stored hash, a different one, or a receipt for another hash
          BACKEND_UNAVAILABLE — network or API error, or an unexpected response shape
        """
        # a receipt we cannot bind to one record is rejected, not raised on
        if (not isinstance(receipt.metadata, dict) or not isinstance(receipt.anchor_id, str)
                or not receipt.anchor_id):
            return AnchorVerifyResult(status=AnchorVerifyStatus.NOT_FOUND, evidence_hash=evidence_hash,
                                      error_detail="malformed receipt: metadata and a trail_id are required")

        action_ref = receipt.metadata.get("action_ref")
        agent_id = receipt.metadata.get("agent_id", self.agent_id)

        try:
            if action_ref:
                resp = requests.get(
                    f"{self.base_url}/trails/verify",
                    params={"agent_id": agent_id, "action_ref": action_ref},
                    timeout=self.timeout,
                )
            else:
                resp = requests.get(
                    f"{self.base_url}/trails/{receipt.anchor_id}",
                    timeout=self.timeout,
                )

            if resp.status_code == 404:
                return AnchorVerifyResult(
                    status=AnchorVerifyStatus.NOT_FOUND,
                    evidence_hash=evidence_hash,
                )

            resp.raise_for_status()
            data = resp.json()

        except requests.RequestException as exc:
            return AnchorVerifyResult(
                status=AnchorVerifyStatus.BACKEND_UNAVAILABLE,
                evidence_hash=evidence_hash,
                error_detail=str(exc),
            )

        # Real response shapes (verified 2026-08-20 against argentum.py):
        #   GET /trails/verify   -> {"verified": true, "trail": {...delegation_ref, tx_hash, ...}}
        #   GET /trails/{id}     -> {"source": "mycelium", ...delegation_ref, tx_hash, ...} (flat)
        # Neither ever has top-level "claims" or "payment_hash" — reading those always
        # returned None, making HASH_MISMATCH unreachable dead code. Fix reads the
        # actual field (delegation_ref is where an external payment_hash/evidence_hash
        # lands, per mycelium_trails.get_trail_by_payment_hash).
        # The response must be ABOUT the record we asked for, and must carry the evidence hash we expect.
        # Anything else is not VERIFIED: a 200 is not proof (a trail of another agent/action_ref, verified=false
        # with a trail attached, or a trail with no stored hash all used to pass).
        if not isinstance(data, dict):
            return AnchorVerifyResult(status=AnchorVerifyStatus.BACKEND_UNAVAILABLE, evidence_hash=evidence_hash,
                                      error_detail="unexpected response shape")
        trail = data["trail"] if isinstance(data.get("trail"), dict) else data
        if receipt.evidence_hash != evidence_hash:
            return AnchorVerifyResult(status=AnchorVerifyStatus.HASH_MISMATCH, evidence_hash=evidence_hash,
                                      error_detail="the receipt was issued for a different evidence hash")
        if action_ref:
            ok = data.get("verified") is True and isinstance(data.get("trail"), dict)
            same = trail.get("action_ref") == action_ref and trail.get("agent_id") == agent_id
            same = same and trail.get("trail_id") == receipt.anchor_id
        else:
            ok = bool(trail.get("trail_id"))
            same = trail.get("trail_id") == receipt.anchor_id and trail.get("agent_id") == agent_id
        if not ok or not same:
            return AnchorVerifyResult(
                status=AnchorVerifyStatus.NOT_FOUND,
                evidence_hash=evidence_hash,
                error_detail="no verified record for this agent_id/action_ref (or trail_id)" if not ok else "the response is about a different record",
            )

        stored_hash = trail.get("delegation_ref") or trail.get("payment_hash")
        if not stored_hash:
            return AnchorVerifyResult(
                status=AnchorVerifyStatus.HASH_MISMATCH,
                evidence_hash=evidence_hash,
                error_detail="the record has no stored evidence hash",
            )
        if stored_hash != evidence_hash:
            return AnchorVerifyResult(
                status=AnchorVerifyStatus.HASH_MISMATCH,
                evidence_hash=evidence_hash,
                error_detail=f"stored: {stored_hash}",
            )

        # the inclusion proof comes ONLY from the backend's own record (never from the receipt we were handed) and only
        # for a CONFIRMED anchoring (allowlist: 'submitted', 'failed', unknown or missing statuses give no proof; older
        # rows with a tx_hash but no anchor_status therefore verify without a proof rather than with an unconfirmed one)
        tx_hash = _tx_hash(trail.get("tx_hash")) if trail.get("anchor_status") == "anchored" else ""
        proof = InclusionProof(
            proof_type="tx_receipt",
            proof_data={
                "tx_hash": tx_hash,
                "explorer_url": f"https://arbiscan.io/tx/{tx_hash}" if tx_hash else None,
            },
        ) if tx_hash else None

        return AnchorVerifyResult(
            status=AnchorVerifyStatus.VERIFIED,
            evidence_hash=evidence_hash,
            inclusion_proof=proof,
        )
