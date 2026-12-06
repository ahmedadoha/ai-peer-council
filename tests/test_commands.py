"""Unit tests for Owner command parsing, @Model routing, stance extraction, and sentence limits."""

from __future__ import annotations

import unittest

from council.commands import (
    enforce_one_sentence,
    extract_stance,
    parse_owner_input,
    resolve_seat_name,
)
from council.models import Stance

SEATS = ["Gemini", "ChatGPT", "Claude"]


class TestCommands(unittest.TestCase):
    def test_novote_detection_and_cleaning(self) -> None:
        parsed = parse_owner_input("Help me design a caching layer /novote please", SEATS)
        self.assertTrue(parsed.has_novote)
        self.assertEqual(parsed.cleaned_text, "Help me design a caching layer please")
        self.assertFalse(parsed.has_vote)
        self.assertFalse(parsed.has_end)

    def test_vote_and_end_flags(self) -> None:
        self.assertTrue(parse_owner_input("/vote", SEATS).has_vote)
        self.assertTrue(parse_owner_input("Thanks everyone, /end", SEATS).has_end)
        self.assertFalse(parse_owner_input("/ending_soon", SEATS).has_end)

    def test_owner_override_winner_command_and_phrase(self) -> None:
        p1 = parse_owner_input("/ai_winner claude", SEATS)
        self.assertEqual(p1.override_winner, "Claude")

        p2 = parse_owner_input("Great debate — the winner is @gpt!", SEATS)
        self.assertEqual(p2.override_winner, "ChatGPT")

    def test_targeted_peer_at_mention(self) -> None:
        p = parse_owner_input("@Claude why did you flag SQLite locking risk?", SEATS)
        self.assertEqual(p.target_peer, "Claude")
        self.assertEqual(p.peer_question, "why did you flag SQLite locking risk?")

    def test_stance_extraction_priority(self) -> None:
        msg1 = "I endorse parts of this, though latency matters.\nStance: **CONCERN**"
        self.assertEqual(extract_stance(msg1), Stance.CONCERN)

        msg2 = "This drops user records without backup [BLOCK]"
        self.assertEqual(extract_stance(msg2), Stance.BLOCK)

        msg3 = "Solid architecture per spec.md:18. ENDORSE"
        self.assertEqual(extract_stance(msg3), Stance.ENDORSE)

        msg4 = "Just asking a clarifying question with no tag."
        self.assertEqual(extract_stance(msg4), Stance.NONE)

    def test_enforce_one_sentence(self) -> None:
        multi = "Thank you peers for a sharp technical review! Excited to build the next one. Cheers!"
        self.assertEqual(
            enforce_one_sentence(multi),
            "Thank you peers for a sharp technical review!",
        )

    def test_resolve_seat_aliases(self) -> None:
        self.assertEqual(resolve_seat_name("sonnet", SEATS), "Claude")
        self.assertEqual(resolve_seat_name("@openai", SEATS), "ChatGPT")
        self.assertEqual(resolve_seat_name("Gemini", SEATS), "Gemini")


if __name__ == "__main__":
    unittest.main()
