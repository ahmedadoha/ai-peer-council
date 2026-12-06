"""Unit tests for SQLite scoreboard persistence, titles, hot-reload config, and Markdown export."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from council.config import load_config
from council.ledger import CouncilLedger
from council.models import (
    BudgetConfig,
    LivingBrief,
    MvpBallot,
    PeerConfig,
    SessionRecord,
    SessionStatus,
    Stance,
    TurnRecord,
    WinSource,
)


class TestLedgerAndConfig(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp_dir.name)
        self.ledger = CouncilLedger(
            db_path=self.root / "data" / "council_ledger.db",
            sessions_dir=self.root / "data" / "sessions",
        )
        self.peers = [
            PeerConfig(seat="Gemini", display_name="Gemini", adapter="mock", model="gemini-2.5-pro"),
            PeerConfig(seat="ChatGPT", display_name="ChatGPT", adapter="mock", model="gpt-4.1"),
            PeerConfig(seat="Claude", display_name="Claude", adapter="mock", model="claude-sonnet-4"),
        ]

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def _make_closed_session(
        self,
        sid: str,
        winner: str | None,
        model_id: str | None,
        source: WinSource,
        novote: bool = False,
    ) -> SessionRecord:
        s = SessionRecord(
            id=sid,
            topic=f"Topic {sid}",
            enhanced_brief="Clarified brief.",
            workspace_path=str(self.root),
            novote=novote,
            budget=BudgetConfig(),
            living_brief=LivingBrief(goal_and_scope="Test goal"),
            peers=self.peers,
            status=SessionStatus.CLOSED,
            current_round=1,
            winner_seat=winner,
            winner_model_id=model_id,
            win_source=source,
            celebration_line="Honored to help ship a clean architecture!" if winner else None,
            final_summary="Final consensus summary.",
            closed_at="2026-12-06T03:00:00+00:00",
        )
        return self.ledger.create_session(s)

    def test_scoreboard_titles_and_model_version_tracking(self) -> None:
        # Claude wins twice across two different model versions -> "The Boss"
        self._make_closed_session("s1", "Claude", "claude-sonnet-4", WinSource.PEER_VOTE)
        self._make_closed_session("s2", "Claude", "claude-opus-4", WinSource.OWNER_OVERRIDE)
        # Gemini wins once -> "The Star"
        self._make_closed_session("s3", "Gemini", "gemini-2.5-pro", WinSource.PEER_VOTE)
        # Collaborative /novote session -> no winner, still increments participation
        self._make_closed_session("s4", None, None, WinSource.NOVOTE, novote=True)

        board = self.ledger.get_scoreboard(["Gemini", "ChatGPT", "Claude"])
        self.assertEqual(board["total_closed_sessions"], 4)
        self.assertEqual(board["novote_sessions"], 1)

        by_seat = {row["seat"]: row for row in board["standings"]}
        self.assertEqual(by_seat["Claude"]["wins"], 2)
        self.assertIn("The Boss", by_seat["Claude"]["title"])
        self.assertEqual(
            by_seat["Claude"]["models_used"],
            {"claude-sonnet-4": 1, "claude-opus-4": 1},
        )
        self.assertEqual(by_seat["Gemini"]["wins"], 1)
        self.assertIn("The Star", by_seat["Gemini"]["title"])
        self.assertEqual(by_seat["ChatGPT"]["wins"], 0)

        md_table = self.ledger.format_scoreboard_markdown()
        self.assertIn('👑 "The Boss"', md_table)
        self.assertIn('⭐ "The Star"', md_table)

    def test_turns_ballots_and_markdown_export(self) -> None:
        self._make_closed_session("s10", "ChatGPT", "gpt-4.1", WinSource.PEER_VOTE)
        self.ledger.record_turn(
            TurnRecord(
                session_id="s10",
                round_number=1,
                phase="round_1_blind",
                peer_seat="ChatGPT",
                model_id="gpt-4.1",
                content="Blind proposal content.",
                stance=Stance.ENDORSE,
                word_count=3,
            )
        )
        self.ledger.save_mvp_ballots(
            "s10",
            [MvpBallot("Claude", "ChatGPT", "Sharpest tradeoff analysis.")],
        )
        exported = self.ledger.export_session_markdown("s10")
        self.assertTrue(exported.is_file())
        text = exported.read_text(encoding="utf-8")
        self.assertIn("Session MVP Winner", text)
        self.assertIn("Sharpest tradeoff analysis.", text)

    def test_hot_reload_config_and_local_override(self) -> None:
        (self.root / "council.config.json").write_text(
            json.dumps(
                {
                    "council_name": "Test Council",
                    "peers": [
                        {"seat": "Claude", "adapter": "cli", "model": "sonnet"},
                        {"seat": "ChatGPT", "adapter": "openai_compat", "model": "gpt-4.1"},
                    ],
                }
            ),
            encoding="utf-8",
        )
        cfg1 = load_config(self.root)
        self.assertEqual(cfg1.get_peer("Claude").model, "sonnet")

        # Edit council.local.json -> next load_config picks up new model immediately without restart
        (self.root / "council.local.json").write_text(
            json.dumps({"peers": [{"seat": "Claude", "model": "opus"}]}),
            encoding="utf-8",
        )
        cfg2 = load_config(self.root)
        self.assertEqual(cfg2.get_peer("Claude").model, "opus")


if __name__ == "__main__":
    unittest.main()
