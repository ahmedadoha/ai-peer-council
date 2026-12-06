"""Convergence evaluation, Deadlock Vote tallying, and Blind MVP Vote mechanics."""

from __future__ import annotations

import json
import re
from collections import Counter

from council.commands import enforce_one_sentence, resolve_seat_name
from council.models import (
    DeadlockBallot,
    DeadlockResolution,
    MvpBallot,
    MvpVoteOutcome,
    Stance,
)

_VOTE_TARGET_RE = re.compile(
    r"(?:vote|mvp|winner|choice|preferred)\s*[:=\-]\s*@?\*{0,2}([A-Za-z0-9_.\-]+)\*{0,2}",
    re.IGNORECASE,
)
_JUSTIFICATION_RE = re.compile(
    r"(?:justification|reason|rationale|why)\s*[:=\-]\s*(.+)",
    re.IGNORECASE | re.DOTALL,
)


def evaluate_convergence(
    latest_stances: dict[str, Stance],
    required_seats: list[str],
) -> tuple[bool, str]:
    """
    Determine whether the council has organically converged or requires a deadlock vote.
    - Converged: Every active peer has registered ENDORSE or CONCERN, and zero peers have BLOCK.
    - Deadlocked/Unresolved: Any peer has BLOCK, or one or more peers have not registered a stance.
    """
    missing = [s for s in required_seats if latest_stances.get(s, Stance.NONE) == Stance.NONE]
    blockers = [s for s in required_seats if latest_stances.get(s) == Stance.BLOCK]
    concerns = [s for s in required_seats if latest_stances.get(s) == Stance.CONCERN]

    if blockers:
        return False, f"Blocked by {', '.join(blockers)}"
    if missing:
        return False, f"Unresolved stance from {', '.join(missing)}"
    if concerns:
        return True, f"Converged with caveats noted by {', '.join(concerns)}"
    return True, "Unanimous endorsement"


def _try_parse_json_object(raw_text: str) -> dict | None:
    text = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL | re.IGNORECASE)
    if fence:
        text = fence.group(1)
    elif "{" in text and "}" in text:
        start = text.find("{")
        end = text.rfind("}") + 1
        text = text[start:end]
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


def parse_mvp_ballot(
    voter_seat: str,
    raw_text: str,
    known_seats: list[str],
) -> MvpBallot:
    """
    Parse a peer's blind MVP ballot and deterministically enforce:
    1. Valid candidate from known_seats
    2. Strict No-Self-Voting rule
    3. Concise 1-sentence justification
    """
    raw_target: str | None = None
    raw_reason: str = ""

    as_json = _try_parse_json_object(raw_text)
    if as_json:
        raw_target = str(
            as_json.get("vote")
            or as_json.get("voted_for")
            or as_json.get("winner")
            or as_json.get("peer")
            or ""
        ).strip()
        raw_reason = str(
            as_json.get("justification")
            or as_json.get("reason")
            or as_json.get("rationale")
            or ""
        ).strip()
    else:
        vote_match = _VOTE_TARGET_RE.search(raw_text)
        if vote_match:
            raw_target = vote_match.group(1).strip()
        just_match = _JUSTIFICATION_RE.search(raw_text)
        if just_match:
            raw_reason = just_match.group(1).strip()
        else:
            # Fallback: use remaining text after the first line
            lines = [ln.strip() for ln in raw_text.strip().splitlines() if ln.strip()]
            if len(lines) > 1:
                raw_reason = " ".join(lines[1:])
            elif lines:
                raw_reason = lines[0]

    resolved_target = resolve_seat_name(raw_target or "", known_seats) if raw_target else None
    justification = enforce_one_sentence(raw_reason or "Delivered the highest-impact contribution.")

    if not resolved_target:
        return MvpBallot(
            voter_seat=voter_seat,
            voted_for_seat=raw_target or "",
            justification=justification,
            valid=False,
            invalid_reason="unknown_candidate",
        )

    if resolved_target.lower() == voter_seat.lower():
        return MvpBallot(
            voter_seat=voter_seat,
            voted_for_seat=resolved_target,
            justification=justification,
            valid=False,
            invalid_reason="self_vote_prohibited",
        )

    return MvpBallot(
        voter_seat=voter_seat,
        voted_for_seat=resolved_target,
        justification=justification,
        valid=True,
        invalid_reason=None,
    )


def tally_mvp_votes(ballots: list[MvpBallot]) -> MvpVoteOutcome:
    """Tally validated blind MVP ballots and detect majority wins vs ties (e.g., 1-1-1)."""
    valid_ballots = [b for b in ballots if b.valid and b.voted_for_seat]
    if not valid_ballots:
        return MvpVoteOutcome(
            status="no_valid_votes",
            winner_seat=None,
            tally={},
            ballots=ballots,
        )

    counts = Counter(b.voted_for_seat for b in valid_ballots)
    ranked = counts.most_common()
    top_seat, top_votes = ranked[0]

    if len(ranked) > 1 and ranked[1][1] == top_votes:
        return MvpVoteOutcome(
            status="tie_needs_arbitration",
            winner_seat=None,
            tally=dict(counts),
            ballots=ballots,
        )

    return MvpVoteOutcome(
        status="winner",
        winner_seat=top_seat,
        tally=dict(counts),
        ballots=ballots,
    )


def parse_deadlock_ballot(
    voter_seat: str,
    raw_text: str,
    known_seats: list[str],
) -> DeadlockBallot:
    """Parse a peer's deadlock resolution ballot (option/proposal + concise rationale)."""
    as_json = _try_parse_json_object(raw_text)
    if as_json:
        choice = str(
            as_json.get("choice")
            or as_json.get("preferred")
            or as_json.get("vote")
            or "Proposal A"
        ).strip()
        rationale = str(as_json.get("rationale") or as_json.get("reason") or "").strip()
    else:
        vote_match = _VOTE_TARGET_RE.search(raw_text)
        choice = vote_match.group(1).strip() if vote_match else "Majority Option"
        just_match = _JUSTIFICATION_RE.search(raw_text)
        rationale = just_match.group(1).strip() if just_match else raw_text.strip()

    canonical = resolve_seat_name(choice, known_seats) or choice
    return DeadlockBallot(
        voter_seat=voter_seat,
        preferred_seat_or_option=canonical,
        rationale=enforce_one_sentence(rationale, max_words=60),
    )


def tally_deadlock_votes(ballots: list[DeadlockBallot]) -> DeadlockResolution:
    """Record both the Majority Recommendation and Minority Opinion on deadlock."""
    if not ballots:
        return DeadlockResolution(
            deadlocked=True,
            majority_recommendation="No deadlock votes recorded.",
            minority_opinion="None.",
            ballots=[],
            tally={},
        )

    counts = Counter(b.preferred_seat_or_option for b in ballots)
    ranked = counts.most_common()
    top_option, _ = ranked[0]

    majority_voters = [b for b in ballots if b.preferred_seat_or_option == top_option]
    minority_voters = [b for b in ballots if b.preferred_seat_or_option != top_option]

    maj_summary = (
        f"Option '{top_option}' ({len(majority_voters)}/{len(ballots)} votes): "
        + " ".join(f"[{b.voter_seat}] {b.rationale}" for b in majority_voters)
    )
    if minority_voters:
        min_summary = " ".join(
            f"[{b.voter_seat} -> {b.preferred_seat_or_option}] {b.rationale}"
            for b in minority_voters
        )
    else:
        min_summary = "Unanimous on deadlock ballot."

    return DeadlockResolution(
        deadlocked=True,
        majority_recommendation=maj_summary,
        minority_opinion=min_summary,
        ballots=ballots,
        tally=dict(counts),
    )
