"""Family space helpers: assignee matching, unknown-name guard, and voice member extraction."""

from __future__ import annotations

import re
import time
from collections import OrderedDict
from collections.abc import Sequence
from dataclasses import dataclass

from backend.schemas import (
    ExtractedGroceryItem,
    ExtractedTask,
    FamilyMemberDraft,
    FamilyMemberOut,
    FamilyRole,
)

FAMILY_PROPOSAL_TTL_SECONDS = 15 * 60
MAX_FAMILY_PROPOSALS = 64

# Kinship aliases mapped to canonical lower-case nicknames (strictly matched against existing
# family members only — NEVER invents a member).
_KINSHIP_SYNONYM_GROUPS: tuple[frozenset[str], ...] = (
    frozenset({"amma", "mom", "mum", "mummy", "mother", "maa", "ma", "ammi", "aai"}),
    frozenset({"nanna", "dad", "daddy", "papa", "father", "appa", "baba", "abba"}),
    frozenset({"akka", "didi", "chechi", "sister", "sis"}),
    frozenset({"anna", "bhaiya", "bhai", "chetta", "brother", "bro"}),
    frozenset({"wife", "husband", "spouse", "partner"}),
    frozenset({"son", "daughter", "beta", "beti", "pillalu"}),
)

_SELF_TOKENS: frozenset[str] = frozenset({"nenu", "me", "myself", "main", "hum", "i"})

_DEFAULT_ROLE_HINTS: dict[str, FamilyRole] = {
    "amma": "mom",
    "mom": "mom",
    "mummy": "mom",
    "mother": "mom",
    "maa": "mom",
    "nanna": "dad",
    "dad": "dad",
    "daddy": "dad",
    "papa": "dad",
    "father": "dad",
    "wife": "spouse",
    "husband": "spouse",
    "spouse": "spouse",
    "akka": "sibling",
    "anna": "sibling",
    "didi": "sibling",
    "bhai": "sibling",
    "sister": "sibling",
    "brother": "sibling",
    "son": "son",
    "daughter": "daughter",
    "nenu": "son",
    "me": "other",
}

_FAMILY_LIST_CUE_RE = re.compile(
    r"(?:family\s+(?:lo|mein|has|members?(?:\s+are)?)|members?\s*[:\-])\s*(?P<rest>[^.!?]+)",
    re.IGNORECASE,
)


def _norm_token(value: str) -> str:
    return re.sub(r"[^a-z0-9\u0900-\u0DFF]+", " ", value.strip().lower()).strip()


def _synonym_group(token: str) -> frozenset[str] | None:
    for group in _KINSHIP_SYNONYM_GROUPS:
        if token in group:
            return group
    return None


def resolve_assignee_member(
    assignee_name: str | None,
    members: Sequence[FamilyMemberOut],
    *,
    actor_member_id: int | None = None,
) -> tuple[FamilyMemberOut | None, bool]:
    """Match an extracted assignee name strictly against existing family members.

    Returns (matched_member, is_unknown_name):
      - If assignee_name is None/empty -> (None, False).
      - If matched to an existing member -> (member, False).
      - If non-empty and unmatched -> (None, True) so caller leaves task unassigned
        and informs the user without inventing a member.
    """
    if not assignee_name or not assignee_name.strip():
        return None, False

    target = _norm_token(assignee_name)
    if not target:
        return None, False

    if target in _SELF_TOKENS and actor_member_id is not None:
        actor = next((m for m in members if m.id == actor_member_id), None)
        if actor is not None:
            return actor, False

    # 1. Exact case-insensitive name match
    for member in members:
        if _norm_token(member.name) == target:
            return member, False

    # 2. First-word / prefix match when unique (e.g. "Tanish" -> "Tanish M")
    prefix_matches = [
        m
        for m in members
        if _norm_token(m.name).startswith(target + " ") or target.startswith(_norm_token(m.name))
    ]
    if len(prefix_matches) == 1:
        return prefix_matches[0], False

    # 3. Kinship synonym match (e.g. "Mom" <-> "Amma"/role "mom", "Dad" <-> "Nanna"/role "dad")
    group = _synonym_group(target)
    if group is not None:
        syn_matches = [
            m for m in members if _norm_token(m.name) in group or _norm_token(m.role) in group
        ]
        if len(syn_matches) == 1:
            return syn_matches[0], False

    # 4. Exact role match when unambiguous (e.g. only one member with role == 'dad' or 'son')
    if target in ("dad", "mom", "son", "daughter", "parent", "child", "spouse", "sibling"):
        role_matches = [m for m in members if m.role == target]
        if len(role_matches) == 1:
            return role_matches[0], False

    return None, True


def extract_members_heuristic(transcript: str) -> list[FamilyMemberDraft]:
    """Deterministic fallback to extract family members from 'family lo ...' phrases."""
    match = _FAMILY_LIST_CUE_RE.search(transcript)
    if match is None:
        return []
    raw_chunk = match.group("rest")
    # Split on commas, 'and', 'mariyu', 'aur', '&'
    raw_parts = re.split(r",|\band\b|\bmariyu\b|\baur\b|&", raw_chunk, flags=re.IGNORECASE)
    members: list[FamilyMemberDraft] = []
    seen: set[str] = set()
    for part in raw_parts:
        cleaned = re.sub(
            r"\b(unnaru|unnam|hai|hain|are|there|lo|mein|add|cheyyi|create|space|for)\b",
            "",
            part,
            flags=re.IGNORECASE,
        )
        cleaned = " ".join(cleaned.split()).strip(" .:-")
        if not cleaned or len(cleaned) > 40:
            continue
        low = cleaned.lower()
        display = "Me" if low in _SELF_TOKENS else cleaned.title()
        key = display.lower()
        if key in seen:
            continue
        seen.add(key)
        role = _DEFAULT_ROLE_HINTS.get(low, "other")
        members.append(FamilyMemberDraft(name=display, role=role))
        if len(members) >= 12:
            break
    return members


@dataclass
class StoredFamilyCaptureProposal:
    """Server-side pending family assignment proposal awaiting user confirmation."""

    proposal_id: str
    profile_id: str
    actor_member_id: int | None
    transcript: str
    language_code: str | None
    tasks: list[ExtractedTask]
    grocery_items: list[ExtractedGroceryItem]
    unmatched_assignees: list[str]
    detected_intent: str | None
    intent_label: str | None
    intent_probability: float | None
    fallback_used: bool
    created_at_mono: float


class FamilyCaptureProposalStore:
    """Bounded TTL store for unconfirmed family task/assignment captures."""

    def __init__(self) -> None:
        self._items: OrderedDict[str, StoredFamilyCaptureProposal] = OrderedDict()

    def _evict_expired(self) -> None:
        now_m = time.monotonic()
        expired = [
            key
            for key, item in self._items.items()
            if (now_m - item.created_at_mono) > FAMILY_PROPOSAL_TTL_SECONDS
        ]
        for key in expired:
            self._items.pop(key, None)

    def put(self, proposal: StoredFamilyCaptureProposal) -> None:
        self._evict_expired()
        self._items[proposal.proposal_id] = proposal
        self._items.move_to_end(proposal.proposal_id)
        while len(self._items) > MAX_FAMILY_PROPOSALS:
            self._items.popitem(last=False)

    def pop(self, proposal_id: str) -> StoredFamilyCaptureProposal | None:
        self._evict_expired()
        return self._items.pop(proposal_id, None)

    def clear(self) -> None:
        self._items.clear()


__all__ = [
    "FamilyCaptureProposalStore",
    "StoredFamilyCaptureProposal",
    "extract_members_heuristic",
    "resolve_assignee_member",
]
