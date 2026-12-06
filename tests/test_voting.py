"""Unit tests for stance convergence, Deadlock Vote, and Blind MVP Vote (no self-vote, 1-1-1 tie)."""

from __future__ import annotations

import unittest

from council.models import Stance, TurnRecord
from council.voting import (
    evaluate_convergence,
    extract_and_strip_hidden_ballot,
    parse_deadlock_ballot,
    parse_mvp_ballot,
    synthesize_deadlock_from_turns,
    tally_deadlock_votes,
    tally_mvp_votes,
)

SEATS = ["Gemini", "ChatGPT", "Claude"]


class TestVoting(unittest.TestCase):
    def test_convergence_evaluation(self) -> None:
        ok, note = evaluate_convergence(
            {"Gemini": Stance.ENDORSE, "ChatGPT": Stance.CONCERN, "Claude": Stance.ENDORSE},
            SEATS,
        )
        self.assertTrue(ok)
        self.assertIn("ChatGPT", note)

        ok_block, note_block = evaluate_convergence(
            {"Gemini": Stance.ENDORSE, "ChatGPT": Stance.BLOCK, "Claude": Stance.ENDORSE},
            SEATS,
        )
        self.assertFalse(ok_block)
        self.assertIn("Blocked by ChatGPT", note_block)

    def test_extract_and_strip_hidden_ballot_keeps_text_clean(self) -> None:
        raw = (
            "Adopt SQLite WAL mode per db.py:12.\n"
            "Stance: ENDORSE\n"
            "HiddenVote: Claude | Spotted the write-lock contention early. Extra sentence trimmed.\n"
            "WinQuote: Honored to help ship a fast storage layer! Extra sentence."
        )
        cleaned, ballot = extract_and_strip_hidden_ballot("Gemini", raw, SEATS)
        self.assertNotIn("HiddenVote", cleaned)
        self.assertNotIn("WinQuote", cleaned)
        self.assertIn("Stance: ENDORSE", cleaned)
        assert ballot is not None
        self.assertTrue(ballot.valid)
        self.assertEqual(ballot.voted_for_seat, "Claude")
        self.assertEqual(ballot.justification, "Spotted the write-lock contention early.")
        self.assertEqual(ballot.win_quote, "Honored to help ship a fast storage layer!")

    def test_hidden_self_vote_marked_invalid(self) -> None:
        raw = "My proposal is best.\nStance: ENDORSE\nHiddenVote: Gemini | Voting for myself."
        cleaned, ballot = extract_and_strip_hidden_ballot("Gemini", raw, SEATS)
        self.assertNotIn("HiddenVote", cleaned)
        assert ballot is not None
        self.assertFalse(ballot.valid)
        self.assertEqual(ballot.invalid_reason, "self_vote_prohibited")

    def test_self_vote_is_deterministically_rejected(self) -> None:
        ballot = parse_mvp_ballot(
            voter_seat="Claude",
            raw_text='{"vote": "Claude", "justification": "My own architecture was best."}',
            known_seats=SEATS,
        )
        self.assertFalse(ballot.valid)
        self.assertEqual(ballot.invalid_reason, "self_vote_prohibited")

    def test_majority_mvp_win_and_1_sentence_trim(self) -> None:
        b1 = parse_mvp_ballot(
            "Gemini",
            "VOTE: Claude\nJUSTIFICATION: Originated the event-sourced SQLite design. Also great prose!",
            SEATS,
        )
        b2 = parse_mvp_ballot(
            "ChatGPT",
            '{"vote": "Claude", "justification": "Caught the race condition in Round 1B."}',
            SEATS,
        )
        b3 = parse_mvp_ballot(
            "Claude",
            "VOTE: ChatGPT\nJUSTIFICATION: Strong cost breakdown.",
            SEATS,
        )
        self.assertEqual(
            b1.justification,
            "Originated the event-sourced SQLite design.",
        )
        outcome = tally_mvp_votes([b1, b2, b3])
        self.assertEqual(outcome.status, "winner")
        self.assertEqual(outcome.winner_seat, "Claude")
        self.assertEqual(outcome.tally["Claude"], 2)

    def test_1_1_1_draw_requires_owner_arbitration(self) -> None:
        ballots = [
            parse_mvp_ballot("Gemini", "VOTE: ChatGPT\nJUSTIFICATION: Clear API schema.", SEATS),
            parse_mvp_ballot("ChatGPT", "VOTE: Claude\nJUSTIFICATION: Spotted security flaw.", SEATS),
            parse_mvp_ballot("Claude", "VOTE: Gemini\nJUSTIFICATION: Best compression design.", SEATS),
        ]
        outcome = tally_mvp_votes(ballots)
        self.assertEqual(outcome.status, "tie_needs_arbitration")
        self.assertIsNone(outcome.winner_seat)
        self.assertEqual(outcome.tally, {"ChatGPT": 1, "Claude": 1, "Gemini": 1})

    def test_deadlock_vote_records_majority_and_minority(self) -> None:
        ballots = [
            parse_deadlock_ballot("Gemini", "VOTE: SQLite\nRATIONALE: Zero ops overhead.", SEATS),
            parse_deadlock_ballot("Claude", "VOTE: SQLite\nRATIONALE: Portable single file.", SEATS),
            parse_deadlock_ballot("ChatGPT", "VOTE: Postgres\nRATIONALE: Multi-host concurrency.", SEATS),
        ]
        res = tally_deadlock_votes(ballots)
        self.assertTrue(res.deadlocked)
        self.assertIn("SQLite", res.majority_recommendation)
        self.assertIn("ChatGPT -> Postgres", res.minority_opinion)

    def test_synthesize_deadlock_from_turns_zero_llm_calls(self) -> None:
        turns = [
            TurnRecord("s1", 1, "interactive", "Gemini", "m", "Use SQLite WAL.\nStance: ENDORSE", Stance.ENDORSE),
            TurnRecord("s1", 1, "interactive", "Claude", "m", "SQLite fits single host.\nStance: CONCERN", Stance.CONCERN),
            TurnRecord("s1", 1, "interactive", "ChatGPT", "m", "Need cloud Postgres.\nStance: BLOCK", Stance.BLOCK),
        ]
        res = synthesize_deadlock_from_turns(
            turns,
            {"Gemini": Stance.ENDORSE, "Claude": Stance.CONCERN, "ChatGPT": Stance.BLOCK},
            SEATS,
        )
        self.assertTrue(res.deadlocked)
        self.assertIn("Majority Position (2/3 peers)", res.majority_recommendation)
        self.assertIn("ChatGPT — BLOCK", res.minority_opinion)


if __name__ == "__main__":
    unittest.main()
