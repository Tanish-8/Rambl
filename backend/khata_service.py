"""Khata capture proposal store for confirm-before-save business ledger entries."""

from __future__ import annotations

import time
from collections import OrderedDict
from dataclasses import dataclass

from backend.schemas import ExtractedLedgerEntry

KHATA_PROPOSAL_TTL_SECONDS = 15 * 60
MAX_KHATA_PROPOSALS = 64


@dataclass
class StoredKhataCaptureProposal:
    """Server-side pending khata ledger proposal awaiting explicit user confirmation."""

    proposal_id: str
    profile_id: str
    transcript: str
    language_code: str | None
    entries: list[ExtractedLedgerEntry]
    saved_tasks_count: int
    detected_intent: str | None
    intent_label: str | None
    intent_probability: float | None
    fallback_used: bool
    created_at_mono: float


class KhataCaptureProposalStore:
    """Bounded TTL store for unconfirmed business khata entries."""

    def __init__(self) -> None:
        self._items: OrderedDict[str, StoredKhataCaptureProposal] = OrderedDict()

    def _evict_expired(self) -> None:
        now_m = time.monotonic()
        expired = [
            key
            for key, item in self._items.items()
            if (now_m - item.created_at_mono) > KHATA_PROPOSAL_TTL_SECONDS
        ]
        for key in expired:
            self._items.pop(key, None)

    def put(self, proposal: StoredKhataCaptureProposal) -> None:
        self._evict_expired()
        self._items[proposal.proposal_id] = proposal
        self._items.move_to_end(proposal.proposal_id)
        while len(self._items) > MAX_KHATA_PROPOSALS:
            self._items.popitem(last=False)

    def pop(self, proposal_id: str) -> StoredKhataCaptureProposal | None:
        self._evict_expired()
        return self._items.pop(proposal_id, None)

    def clear(self) -> None:
        self._items.clear()


__all__ = ["KhataCaptureProposalStore", "StoredKhataCaptureProposal"]
