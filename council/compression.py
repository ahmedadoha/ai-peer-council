"""Deterministic Living Brief + Open Questions compressor across rounds."""

from __future__ import annotations

import re

from council.models import DeadlockResolution, LivingBrief, Stance, TurnRecord

_CITATION_RE = re.compile(r"\bper\s+([A-Za-z0-9_./\\:\-]+(?:#L\d+(?:-L?\d+)?)?)", re.IGNORECASE)
_ASSUMED_SENTENCE_RE = re.compile(r"([^.!?\n]*\[Assumed\][^.!?\n]*[.!?]?)", re.IGNORECASE)
_NEEDS_VERIFY_RE = re.compile(r"\[Needs Verification:\s*([^\]]+)\]", re.IGNORECASE)


def _first_meaningful_lines(text: str, max_chars: int = 420) -> str:
    cleaned_lines = [
        ln.strip()
        for ln in text.strip().splitlines()
        if ln.strip() and not re.match(r"^(?:stance|verdict|position)\s*[:=\-]", ln.strip(), re.IGNORECASE)
    ]
    joined = " ".join(cleaned_lines)
    if len(joined) <= max_chars:
        return joined
    return joined[:max_chars].rstrip() + "..."


def compress_round_to_living_brief(
    prior_brief: LivingBrief,
    round_turns: list[TurnRecord],
    latest_stances: dict[str, Stance],
    steering_prompt: str | None = None,
    deadlock_resolution: DeadlockResolution | None = None,
) -> LivingBrief:
    """
    Compress round turns into a compact LivingBrief + Open Questions state
    so Round N+1 never re-sends bloated full raw transcripts across all active models.
    """
    confirmed_facts = list(prior_brief.confirmed_facts)
    open_questions: list[str] = []
    minority_risks: list[str] = []
    steering_notes = list(prior_brief.steering_notes)

    if steering_prompt and steering_prompt.strip():
        note = steering_prompt.strip()
        if note not in steering_notes:
            steering_notes.append(note)

    for turn in round_turns:
        for cite_match in _CITATION_RE.finditer(turn.content):
            fact_entry = f"Cited `per {cite_match.group(1)}` ({turn.peer_seat})"
            if fact_entry not in confirmed_facts:
                confirmed_facts.append(fact_entry)

        for nv in _NEEDS_VERIFY_RE.finditer(turn.content):
            q = f"Verify: {nv.group(1).strip()} (flagged by {turn.peer_seat})"
            if q not in open_questions:
                open_questions.append(q)

        for assumed in _ASSUMED_SENTENCE_RE.finditer(turn.content):
            snippet = assumed.group(1).strip()
            if snippet and len(open_questions) < 6:
                q = f"Unchecked assumption ({turn.peer_seat}): {snippet[:160]}"
                if q not in open_questions:
                    open_questions.append(q)

        if turn.stance in (Stance.CONCERN, Stance.BLOCK):
            risk_entry = f"[{turn.peer_seat} — {turn.stance.value}] {_first_meaningful_lines(turn.content, 240)}"
            if risk_entry not in minority_risks:
                minority_risks.append(risk_entry)

    # Update leading proposal from deadlock majority or latest ENDORSE/CONCERN synthesis
    leading_proposal = prior_brief.current_leading_proposal
    if deadlock_resolution and deadlock_resolution.deadlocked:
        leading_proposal = deadlock_resolution.majority_recommendation
        if deadlock_resolution.minority_opinion and deadlock_resolution.minority_opinion not in minority_risks:
            minority_risks.append(f"[Deadlock Minority] {deadlock_resolution.minority_opinion}")
    else:
        endorsed_turns = [t for t in round_turns if t.stance == Stance.ENDORSE]
        candidate_turns = endorsed_turns or round_turns
        if candidate_turns:
            latest = candidate_turns[-1]
            leading_proposal = f"({latest.peer_seat} synthesis): {_first_meaningful_lines(latest.content, 480)}"

    stance_map = {seat: st.value for seat, st in latest_stances.items()}

    return LivingBrief(
        goal_and_scope=prior_brief.goal_and_scope,
        confirmed_facts=confirmed_facts[-10:],
        current_leading_proposal=leading_proposal,
        peer_stances=stance_map,
        open_questions=open_questions[:8],
        minority_risks=minority_risks[-6:],
        steering_notes=steering_notes[-6:],
    )
