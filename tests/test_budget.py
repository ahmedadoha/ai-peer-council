"""Unit tests for mechanical word/exchange budget tracking (~80% warning & 100% hard cutoff)."""

from __future__ import annotations

import unittest

from council.budget import RoundBudgetTracker, count_words
from council.models import BudgetConfig


class TestBudget(unittest.TestCase):
    def test_word_counter(self) -> None:
        self.assertEqual(count_words("  one   two\nthree [Assumed] "), 4)

    def test_80_percent_warning_and_100_percent_hard_stop_by_turns(self) -> None:
        cfg = BudgetConfig(
            max_words_per_turn=50,
            max_exchanges_per_round=5,
            max_words_per_round=500,
            soft_warning_ratio=0.8,
        )
        tracker = RoundBudgetTracker(cfg)

        for _ in range(3):
            tracker.record_turn("short turn text")
            self.assertFalse(tracker.should_inject_soft_warning)
            self.assertFalse(tracker.is_hard_stopped)

        # Turn 4 of 5 = 80% -> soft warning triggers!
        tracker.record_turn("fourth turn hits eighty percent")
        self.assertTrue(tracker.should_inject_soft_warning)
        self.assertTrue(tracker.soft_warning_triggered)
        self.assertIn("80% USED", tracker.soft_warning_directive())
        self.assertFalse(tracker.is_hard_stopped)

        # Turn 5 of 5 = 100% -> hard stop!
        tracker.record_turn("fifth turn hits hard stop")
        self.assertTrue(tracker.is_hard_stopped)
        self.assertFalse(tracker.can_accept_turn())

        # Extra turn after hard stop is rejected completely
        text, words, truncated = tracker.record_turn("should be blocked")
        self.assertEqual(text, "")
        self.assertEqual(words, 0)
        self.assertTrue(truncated)

    def test_per_turn_and_round_word_truncation(self) -> None:
        cfg = BudgetConfig(
            max_words_per_turn=10,
            max_exchanges_per_round=10,
            max_words_per_round=25,
            soft_warning_ratio=0.8,
        )
        tracker = RoundBudgetTracker(cfg)

        # Exceeds 10-word per-turn cap
        long_msg = " ".join(f"w{i}" for i in range(16))
        out1, used1, trunc1 = tracker.record_turn(long_msg)
        self.assertEqual(used1, 10)
        self.assertTrue(trunc1)
        self.assertIn("[Truncated at turn word limit]", out1)

        # Second 10-word turn -> 20/25 = 80% word ratio -> soft warning!
        tracker.record_turn(" ".join(f"x{i}" for i in range(10)))
        self.assertTrue(tracker.should_inject_soft_warning)
        self.assertEqual(tracker.remaining_words, 5)

        # Third turn has 10 words, but only 5 words remain in round budget -> capped to 5 -> 100% stop!
        _, used3, trunc3 = tracker.record_turn(" ".join(f"y{i}" for i in range(10)))
        self.assertEqual(used3, 5)
        self.assertTrue(trunc3)
        self.assertTrue(tracker.is_hard_stopped)


if __name__ == "__main__":
    unittest.main()
