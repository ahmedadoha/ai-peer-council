"""Mechanical word and turn budget tracking (~80% soft warning + 100% hard cutoff)."""

from __future__ import annotations

import re
from dataclasses import dataclass

from council.models import BudgetConfig

_WORD_RE = re.compile(r"\S+")


def count_words(text: str) -> int:
    return len(_WORD_RE.findall(text))


def truncate_to_word_limit(text: str, max_words: int) -> tuple[str, bool]:
    """Enforce per-turn word cap deterministically if a model exceeds its turn limit."""
    if max_words <= 0:
        return "", bool(text.strip())
    matches = list(_WORD_RE.finditer(text))
    if len(matches) <= max_words:
        return text.strip(), False
    cutoff_index = matches[max_words - 1].end()
    truncated = text[:cutoff_index].rstrip() + " [Truncated at turn word limit]"
    return truncated, True


@dataclass
class BudgetSnapshot:
    turns_used: int
    max_exchanges: int
    words_used: int
    max_words: int
    exchange_ratio: float
    word_ratio: float
    soft_warning_active: bool
    hard_stop_reached: bool


class RoundBudgetTracker:
    """Tracks exact word and exchange usage within a single interactive round."""

    def __init__(self, config: BudgetConfig) -> None:
        self.config = config
        self.turns_used: int = 0
        self.words_used: int = 0
        self.soft_warning_triggered: bool = False

    @property
    def exchange_ratio(self) -> float:
        if self.config.max_exchanges_per_round <= 0:
            return 1.0
        return self.turns_used / self.config.max_exchanges_per_round

    @property
    def word_ratio(self) -> float:
        if self.config.max_words_per_round <= 0:
            return 1.0
        return self.words_used / self.config.max_words_per_round

    @property
    def max_ratio(self) -> float:
        return max(self.exchange_ratio, self.word_ratio)

    @property
    def is_hard_stopped(self) -> bool:
        return (
            self.turns_used >= self.config.max_exchanges_per_round
            or self.words_used >= self.config.max_words_per_round
        )

    @property
    def should_inject_soft_warning(self) -> bool:
        return (not self.is_hard_stopped) and (self.max_ratio >= self.config.soft_warning_ratio)

    @property
    def remaining_words(self) -> int:
        return max(0, self.config.max_words_per_round - self.words_used)

    @property
    def remaining_exchanges(self) -> int:
        return max(0, self.config.max_exchanges_per_round - self.turns_used)

    def can_accept_turn(self) -> bool:
        return not self.is_hard_stopped

    def record_turn(self, text: str, enforce_per_turn_cap: bool = True) -> tuple[str, int, bool]:
        """Record a peer turn, capping to remaining round/turn budget if needed."""
        if self.is_hard_stopped:
            return "", 0, True

        allowed_words = self.remaining_words
        if enforce_per_turn_cap:
            allowed_words = min(allowed_words, self.config.max_words_per_turn)

        processed_text, was_truncated = truncate_to_word_limit(text, allowed_words)
        # Count actual user-content words (excluding our truncation badge if added)
        raw_words = min(count_words(text), allowed_words)

        self.turns_used += 1
        self.words_used += raw_words
        if self.should_inject_soft_warning:
            self.soft_warning_triggered = True

        return processed_text, raw_words, was_truncated

    def soft_warning_directive(self) -> str:
        pct = int(round(self.max_ratio * 100))
        return (
            f"[ORCHESTRATOR BUDGET WARNING — {pct}% USED: "
            f"{self.remaining_exchanges} exchange(s) / {self.remaining_words} words remaining. "
            "State your final convergence stance (ENDORSE, CONCERN, or BLOCK) concisely now; "
            "unresolved BLOCKs at 100% cutoff will go immediately to a Deadlock Vote.]"
        )

    def snapshot(self) -> BudgetSnapshot:
        return BudgetSnapshot(
            turns_used=self.turns_used,
            max_exchanges=self.config.max_exchanges_per_round,
            words_used=self.words_used,
            max_words=self.config.max_words_per_round,
            exchange_ratio=round(self.exchange_ratio, 4),
            word_ratio=round(self.word_ratio, 4),
            soft_warning_active=self.should_inject_soft_warning,
            hard_stop_reached=self.is_hard_stopped,
        )


# Rough typical wall time of one CLI/API peer call; used only for the pre-session estimate.
SECONDS_PER_CALL = 40


def estimate_session(peer_count: int, budget: BudgetConfig, novote: bool = False) -> dict[str, int | str]:
    """Upper-bound estimate of one session with a single interactive round (no token counts).

    Blind round and MVP votes run in parallel (one call-time each); debate turns run one after another.
    """
    n = max(0, peer_count)
    votes = 0 if novote else n + 1  # ballots + winner's celebration line
    calls = n + budget.max_exchanges_per_round + votes
    steps = 1 + budget.max_exchanges_per_round + (0 if novote else 2)
    minutes = max(1, round(steps * SECONDS_PER_CALL / 60))
    words = budget.max_words_per_round
    text = f"up to {calls} model calls, about {minutes} min, up to {words:,} words of discussion"
    return {"calls": calls, "minutes": minutes, "discussion_words": words, "text": text}
