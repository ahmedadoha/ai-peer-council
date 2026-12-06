"""End-to-end simulation tests for the Multi-Agent Council Orchestrator (Phases 0–4)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from council.adapters.mock import MockPeerAdapter
from council.config import CouncilConfig
from council.formatting import resolve_safe_output_dir
from council.models import PeerConfig
from council.orchestrator import CouncilOrchestrator


class TestOrchestratorE2E(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp_dir.name)
        self.workspace_dir = self.root / "my_active_project"
        self.workspace_dir.mkdir(parents=True, exist_ok=True)
        (self.root / "council.config.json").write_text(
            json.dumps(
                {
                    "council_name": "E2E Council",
                    "default_budget": {
                        "max_words_per_turn": 120,
                        "max_exchanges_per_round": 5,
                        "max_words_per_round": 600,
                        "soft_warning_ratio": 0.8,
                    },
                    "peers": [
                        {"seat": "Gemini", "adapter": "mock", "model": "gemini-2.5-pro"},
                        {"seat": "ChatGPT", "adapter": "mock", "model": "gpt-4.1"},
                        {"seat": "Claude", "adapter": "mock", "model": "claude-sonnet-4"},
                    ],
                }
            ),
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    async def test_instant_zero_call_hidden_mvp_vote_live_stream_and_two_part_export(self) -> None:
        """
        Verifies all 4 core user requirements end-to-end:
        1. Live exchange streamed to `<workspace>/.council/live_exchange.md` with secret votes stripped.
        2. Two-part output saved ONLY at `/end` or `/vote` in the active workspace (never in `ai-peer-council`).
        3. Round 2 blocked automatically unless `owner_confirmed_next_round=True`.
        4. Hidden in-round votes tallied at `/vote` in 0 extra LLM calls (including pre-submitted WinQuote).
        """
        adapters_by_seat: dict[str, MockPeerAdapter] = {}

        def responder(peer: PeerConfig, sys_p: str, user_p: str, call_num: int) -> str:
            if "Blind Initial Proposal" in user_p:
                self.assertNotIn("The Boss", sys_p)
                self.assertNotIn("The Boss", user_p)
                return f"{peer.seat} independent blind design per spec.md:10.\nStance: ENDORSE"

            if "Direct Owner Question" in user_p:
                return f"{peer.seat} direct answer: WAL mode eliminates read locks per sqlite.org [Assumed]."

            if "Interactive Peer Discussion" in user_p:
                # Verify prior peers' HiddenVote/WinQuote were completely stripped from round_turns_so_far!
                prior_turns_section = user_p.split("### Your Turn Instructions")[0]
                self.assertNotIn("HiddenVote:", prior_turns_section)
                self.assertNotIn("WinQuote:", prior_turns_section)

                target = "Gemini" if peer.seat == "Claude" else "Claude"
                return (
                    f"{peer.seat} adopts Claude's event log improvement.\n"
                    "Stance: ENDORSE\n"
                    f"HiddenVote: {target} | Originated the event-sourced SQLite design. Extra sentence trimmed.\n"
                    f"WinQuote: {peer.seat} is thrilled to help build a rock-solid architecture! Extra sentence."
                )

            raise AssertionError(f"Unexpected extra LLM call for {peer.seat}: {user_p[:120]}")

        def factory(peer: PeerConfig, cfg: CouncilConfig) -> MockPeerAdapter:
            if peer.seat not in adapters_by_seat:
                adapters_by_seat[peer.seat] = MockPeerAdapter(peer, responder=responder)
            return adapters_by_seat[peer.seat]

        orch = CouncilOrchestrator(repo_root=self.root, adapter_factory=factory)
        started = orch.start_session(
            topic="Design portfolio agent state store",
            enhanced_brief="Evaluate SQLite vs Postgres for 5 personal AI project agents.",
            workspace_path=str(self.workspace_dir),
        )
        sid = started["session_id"]
        live_path = Path(started["live_exchange_path"])
        self.assertTrue(live_path.is_file())
        self.assertEqual(live_path.parent, self.workspace_dir / ".council")

        # Merged Round 1 (1A Blind + 1B Interactive)
        r1 = await orch.run_round_1(sid)
        self.assertEqual(len(r1["blind_proposals"]), 3)
        self.assertTrue(r1["converged"])
        self.assertEqual(r1["budget_usage"]["turns_used"], 3)

        # Verify live_exchange.md has readable turns and ZERO leaked HiddenVote/WinQuote lines
        live_md = live_path.read_text(encoding="utf-8")
        self.assertIn("🟦 Gemini", live_md)
        self.assertIn("🟩 ChatGPT", live_md)
        self.assertIn("🟧 Claude", live_md)
        self.assertNotIn("HiddenVote", live_md)
        self.assertNotIn("WinQuote", live_md)

        # Requirement 3: Attempting Round 2 without explicit Owner confirmation MUST fail
        with self.assertRaises(ValueError):
            await orch.run_interactive_round(sid)
        with self.assertRaises(ValueError):
            await orch.run_interactive_round(sid, round_number=2, steering_prompt="Clarifying question?")

        # Owner can ask @Claude directly without triggering Round 2
        qa = await orch.ask_peer(sid, "@claude", "How does WAL handle concurrent readers?")
        self.assertEqual(qa["seat"], "Claude")
        self.assertIn("WAL mode", qa["answer"])

        # Snapshot adapter call counts BEFORE `/vote`
        calls_before_vote = {seat: ad.call_count for seat, ad in adapters_by_seat.items()}

        # Requirement 4: `/vote` tallies hidden ballots + WinQuote in ZERO extra LLM calls!
        mvp = await orch.run_mvp_vote(sid)
        calls_after_vote = {seat: ad.call_count for seat, ad in adapters_by_seat.items()}
        self.assertEqual(calls_before_vote, calls_after_vote, "Expected 0 LLM calls during run_mvp_vote!")
        self.assertTrue(mvp["used_cached_hidden_votes"])
        self.assertEqual(mvp["status"], "winner")
        self.assertEqual(mvp["winner_seat"], "Claude")
        self.assertEqual(
            mvp["celebration_line"],
            "Claude is thrilled to help build a rock-solid architecture!",
        )

        # Requirement 1 & 2: Close session writes BOTH formatted .md files in active workspace (and removes live_exchange.md)
        closed = orch.close_session(
            sid,
            owner_summary="Use SQLite in WAL mode because all 5 agents run locally with low write concurrency.",
            implementation_prompt="1. Configure `PRAGMA journal_mode=WAL;` in `storage.py`.\n2. Risk: Avoid network filesystems.",
        )
        disc_file = Path(closed["discussion_path"])
        prop_file = Path(closed["proposal_prompt_path"])
        self.assertTrue(disc_file.is_file())
        self.assertTrue(prop_file.is_file())
        self.assertEqual(disc_file.parent, self.workspace_dir / ".council")
        self.assertFalse((self.root / "data" / "sessions").exists())
        self.assertFalse(live_path.exists())

        prop_text = prop_file.read_text(encoding="utf-8")
        self.assertIn("## Part 1 — Executive Summary (For the Owner)", prop_text)
        self.assertIn("## Part 2 — AI Implementation Prompt (For Next Coding Model)", prop_text)
        self.assertIn("PRAGMA journal_mode=WAL;", prop_text)
        self.assertIn('👑 "The Boss"', closed["scoreboard_markdown"])

        # Confirmed Round 2 works when Owner explicitly sets owner_confirmed_next_round=True
        sid2 = orch.start_session(
            topic="Round 2 confirmation check",
            enhanced_brief="Verify explicit Round 2.",
            workspace_path=str(self.workspace_dir),
        )["session_id"]
        await orch.run_round_1(sid2)
        r2 = await orch.run_interactive_round(
            sid2,
            round_number=2,
            steering_prompt="Now add backup encryption.",
            owner_confirmed_next_round=True,
        )
        self.assertEqual(r2["round_number"], 2)

    async def test_fallback_single_peer_vote_self_vote_retry_and_1_1_1_tie(self) -> None:
        """If peers omit HiddenVote during discussion, fallback runs lightweight vote & handles self-vote retry + 1-1-1 tie."""
        def responder(peer: PeerConfig, sys_p: str, user_p: str, call_num: int) -> str:
            if "Interactive Peer Discussion" in user_p:
                if peer.seat == "ChatGPT":
                    return "Cloud VPS is mandatory for 24/7 webhooks [Assumed].\nStance: BLOCK"
                return "Local-first PC is simpler.\nStance: CONCERN"
            if "Blind Session MVP Vote" in user_p:
                if peer.seat == "Claude" and "CORRECTION REQUIRED" not in user_p:
                    return '{"vote": "Claude", "justification": "Illegal self-vote."}'
                mapping = {"Gemini": "ChatGPT", "ChatGPT": "Claude", "Claude": "Gemini"}
                return json.dumps(
                    {
                        "vote": mapping[peer.seat],
                        "justification": "Strong trade-offs.",
                        "win_quote": f"{peer.seat} appreciates the Owner's tie-breaker!",
                    }
                )
            return "Grateful for the Owner's tie-breaking vote!"

        orch = CouncilOrchestrator(
            repo_root=self.root,
            adapter_factory=lambda p, c: MockPeerAdapter(p, responder=responder),
        )
        sid = orch.start_session(
            topic="Local vs Cloud hosting",
            enhanced_brief="Decide hosting model.",
            workspace_path=str(self.workspace_dir),
        )["session_id"]

        r1 = await orch.run_interactive_round(sid, round_number=1)
        self.assertFalse(r1["converged"])
        self.assertEqual(r1["budget_usage"]["turns_used"], 5)
        self.assertGreaterEqual(r1["budget_usage"]["soft_warnings_injected"], 1)
        self.assertIsNotNone(r1["deadlock_resolution"])
        self.assertIn("Local-first PC is simpler.", r1["deadlock_resolution"]["majority_recommendation"])
        self.assertIn("Cloud VPS is mandatory", r1["deadlock_resolution"]["minority_opinion"])

        # 1-1-1 tie -> awaits Owner arbitration
        mvp = await orch.run_mvp_vote(sid)
        self.assertFalse(mvp["used_cached_hidden_votes"])
        self.assertEqual(mvp["status"], "tie_needs_arbitration")
        self.assertIsNone(mvp["winner_seat"])

        awarded = await orch.award_winner(sid, winner_peer="ChatGPT", reason="tie_break")
        self.assertEqual(awarded["winner_seat"], "ChatGPT")
        self.assertEqual(awarded["win_source"], "tie_arbitrated")
        self.assertEqual(awarded["celebration_line"], "ChatGPT appreciates the Owner's tie-breaker!")

    async def test_novote_mode_skips_mvp_and_never_writes_to_plugin_repo(self) -> None:
        # Verify resolve_safe_output_dir refuses to write inside the actual ai-peer-council codebase repo
        actual_plugin_repo = Path(__file__).resolve().parent.parent
        safe_dir = resolve_safe_output_dir(
            workspace_path=actual_plugin_repo,
            council_repo_root=actual_plugin_repo,
        )
        self.assertFalse(str(safe_dir).startswith(str(actual_plugin_repo)))

        orch = CouncilOrchestrator(
            repo_root=self.root,
            adapter_factory=lambda p, c: MockPeerAdapter(p),
        )
        started = orch.start_session(
            topic="Quick brainstorm /novote",
            enhanced_brief="Brainstorm visual novel hook.",
            workspace_path=str(self.workspace_dir),
        )
        self.assertTrue(started["novote"])
        sid = started["session_id"]

        mvp = await orch.run_mvp_vote(sid)
        self.assertEqual(mvp["status"], "skipped_novote")

        closed = orch.close_session(sid, owner_summary="Selected three narrative hooks.")
        self.assertIsNone(closed["scoreboard"])
        self.assertTrue(Path(closed["discussion_path"]).is_file())
        self.assertTrue(Path(closed["proposal_prompt_path"]).is_file())


if __name__ == "__main__":
    unittest.main()
