"""
Mycelium Trails — community plugin for the AGT EvidenceAnchor SPI.

Implements EvidenceAnchor (anchor + verify) on Mycelium Trails (anchored on Arbitrum One)
through the argentum.rgiskard.xyz API.
anchor() posts to POST /trails, which currently rejects this body: it does not work against the current server.

Install:
    pip install requests  # only external dependency

Registration (explicit, as required by AGT):
    from mycelium_evidence_anchor import MyceliumAnchor
    agt_registry.register("mycelium", MyceliumAnchor())

Conforms to: MYCELIUM-EXTERNAL-ANCHOR-PROPOSAL.md (v3)
SPI: EvidenceAnchor ABC (agt-evidence package)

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

import hashlib
import json
import re
import time
import unicodedata
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional

import requests

# ---------------------------------------------------------------------------
# Inline SPI stubs — used when agt-evidence is not installed.
# Replace with: from agt_evidence import EvidenceAnchor, AnchorReceipt, ...
# ---------------------------------------------------------------------------

class AnchorVerifyStatus(str, Enum):
    VERIFIED = "VERIFIED"
    NOT_FOUND = "NOT_FOUND"
    HASH_MISMATCH = "HASH_MISMATCH"
    BACKEND_UNAVAILABLE = "BACKEND_UNAVAILABLE"


@dataclass
class InclusionProof:
    tx_hash: str
    block_number: Optional[int] = None
    explorer_url: Optional[str] = None


@dataclass
class AnchorReceipt:
    backend: str
    anchor_id: str        # trail_id
    anchored_at: str      # RFC 3339 UTC
    evidence_hash: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class AnchorVerifyResult:
    status: AnchorVerifyStatus
    evidence_hash: str
    inclusion_proof: Optional[InclusionProof] = None
    error_detail: Optional[str] = None


class EvidenceAnchor(ABC):
    @abstractmethod
    def anchor(self, evidence_hash: str, metadata: dict[str, Any]) -> AnchorReceipt: ...

    @abstractmethod
    def verify(self, evidence_hash: str, receipt: AnchorReceipt) -> AnchorVerifyResult: ...


# ---------------------------------------------------------------------------
# Plugin
# ---------------------------------------------------------------------------

_BASE_URL = "https://argentum.rgiskard.xyz"
_BACKEND_NAME = "mycelium-trails"
_DEFAULT_TIMEOUT = 10  # seconds


def _tx_hash(value: Any) -> str:
    """A transaction hash as 0x + 64 hex, or "" if the value is not one (the server stores it without 0x too)."""
    m = re.fullmatch(r"(?:0x)?([0-9a-fA-F]{64})", value) if isinstance(value, str) else None
    return f"0x{m.group(1)}" if m else ""


class MyceliumAnchor(EvidenceAnchor):
    """
    AGT EvidenceAnchor community plugin backed by Mycelium Trails, anchored on Arbitrum One.

    anchor() is meant to write a trail record and return a receipt; see the module note: it
    does not work against the current server. verify() confirms the evidence_hash is recorded at that
    trail_id via the public /trails/verify endpoint.

    An anchoring transaction cannot be changed once confirmed; the record read by verify() lives in the
    server's database.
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

    # ------------------------------------------------------------------
    # anchor
    # ------------------------------------------------------------------

    def anchor(self, evidence_hash: str, metadata: dict[str, Any]) -> AnchorReceipt:
        """
        Writes evidence_hash to Mycelium Trails.

        metadata keys used (all optional):
          - action_type  (str)  default: "agt:evidence_anchor"
          - scope        (str)  default: "agt-evidence"
          - agent_id     (str)  overrides instance agent_id for this call
        """
        agent_id = metadata.get("agent_id", self.agent_id)
        action_type = metadata.get("action_type", "agt:evidence_anchor")
        scope = metadata.get("scope", "agt-evidence")
        ts = int(time.time())

        action_ref = _compute_action_ref(agent_id, action_type, scope, ts)

        payload = {
            "agent_id": agent_id,
            "service": "agt-evidence",
            "operation": action_type,
            "action_ref": action_ref,
            "payment_hash": evidence_hash,  # evidence_hash doubles as payment_hash for AGT use
            "timestamp": ts,
            "claims": {
                "evidence_hash": evidence_hash,
                "source": "agt-evidence-anchor",
                **{k: v for k, v in metadata.items() if k not in ("agent_id", "action_type", "scope")},
            },
            "success": True,
            "scope": scope,
        }

        # Optional chaining fields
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
        anchored_at = data.get("anchored_at") or data.get("timestamp", "")

        return AnchorReceipt(
            backend=_BACKEND_NAME,
            anchor_id=trail_id,
            anchored_at=anchored_at,
            evidence_hash=evidence_hash,
            metadata={
                "tx_hash": tx_hash,
                "action_ref": action_ref,
                "agent_id": agent_id,
            },
        )

    # ------------------------------------------------------------------
    # verify
    # ------------------------------------------------------------------

    def verify(self, evidence_hash: str, receipt: AnchorReceipt) -> AnchorVerifyResult:
        """
        Confirms evidence_hash is recorded at receipt.anchor_id (trail_id).

        Calls GET /trails/verify?agent_id=X&action_ref=Y — no API key required.
        Falls back to GET /trails/{trail_id} if action_ref is not in receipt metadata.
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
                return AnchorVerifyResult(status=AnchorVerifyStatus.NOT_FOUND, evidence_hash=evidence_hash)
            resp.raise_for_status()
            data = resp.json()
        except requests.RequestException as exc:
            return AnchorVerifyResult(
                status=AnchorVerifyStatus.BACKEND_UNAVAILABLE,
                evidence_hash=evidence_hash,
                error_detail=str(exc),
            )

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
            tx_hash=tx_hash,
            explorer_url=f"https://arbiscan.io/tx/{tx_hash}" if tx_hash else None,
        ) if tx_hash else None

        return AnchorVerifyResult(
            status=AnchorVerifyStatus.VERIFIED,
            evidence_hash=evidence_hash,
            inclusion_proof=proof,
        )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _format_timestamp_rfc3339(timestamp_s: int) -> str:
    """Unix seconds -> RFC 3339 UTC, 3-digit ms precision (canonical action-ref.md format)."""
    dt = time.gmtime(timestamp_s)
    return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", dt)


def _compute_action_ref(agent_id: str, action_type: str, scope: str, timestamp: int) -> str:
    """Domain-separated, JCS-canonicalized action_ref for this plugin's own hash space.

    Three fixes over the prior implementation:
    (1) domain separation — "mycelium-evidence-anchor:v1:" prefix, so this plugin's
        hashes can never collide with the canonical action-ref.md preimage (a bare
        4-field JCS object with no prefix) or with any other protocol using the same
        field shape. Gap surfaced indirectly via an AEOESS comment in a2aproject/A2A#2028
        (general point, not directed at us).
    (2) canonicalization — RFC 8785 JCS over a field object, matching the shape used by
        docs/spec/action-ref.md and plugins/agt_evidence_anchor/action_ref.py, instead of
        ad hoc colon-concatenation. This plugin is intentionally its own hash domain, not
        an alias for the canonical action_ref — it does not touch or reuse action-ref.md's
        preimage, which has real production adopters (see ADOPTERS.md) and is not
        being changed here.
    (3) Unicode normalization — agent_id/action_type/scope here come from caller-supplied
        `metadata` with no ASCII-only Domain restriction (unlike action_ref.py's
        `_validate_domain`, which rejects any non-ASCII value outright before hashing —
        that makes NFC vs NFD moot on the canonical path). This plugin genuinely allows
        non-ASCII values, so two byte-different but visually-identical strings (NFC vs
        NFD composition of the same agent_id) would otherwise hash to two different
        action_ref values for the same logical identity. Flagged by Henri Sirkkavaara
        (SCITT list, 2026-08-16) against RFC 8785/JCS generally; this is the one site in
        this repo where it was a live gap rather than already closed by the ASCII-only
        Domain check. 2026-08-16.
    """
    agent_id = unicodedata.normalize("NFC", agent_id)
    action_type = unicodedata.normalize("NFC", action_type)
    scope = unicodedata.normalize("NFC", scope)
    payload = {
        "agent_id": agent_id,
        "action_type": action_type,
        "scope": scope,
        "timestamp": _format_timestamp_rfc3339(timestamp),
    }
    canonical = json.dumps(dict(sorted(payload.items())), separators=(",", ":"), ensure_ascii=False)
    domain_tagged = f"mycelium-evidence-anchor:v1:{canonical}"
    return hashlib.sha256(domain_tagged.encode("utf-8")).hexdigest()
