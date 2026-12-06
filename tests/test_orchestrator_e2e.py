"""End-to-end simulation tests for the Multi-Agent Council Orchestrator (Phases 0–4)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from council.adapters.mock import MockPeerAdapter
from council.config import CouncilConfig
from council.models import PeerConfig
from council.orchestrator import CouncilOrchestrator


class TestOrchestratorE2E(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp_dir.name)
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

    async def test_full_lifecycle_blind_consensus_self_vote_retry_and_scoreboard(self) -> None:
        adapters_by_seat: dict[str, MockPeerAdapter] = {}

        def responder(peer: PeerConfig, sys_p: str, user_p: str, call_num: int) -> str:
            # Verify anti-deference rule: Round 1 prompts NEVER contain historical champion titles
            if "Blind Initial Proposal" in user_p:
                self.assertNotIn("The Boss", sys_p)
                self.assertNotIn("The Boss", user_p)
                return f"{peer.seat} independent blind design per spec.md:10.\nStance: ENDORSE"

            if "Direct Owner Question" in user_p:
                return f"{peer.seat} direct answer: WAL mode eliminates read locks per sqlite.org [Assumed]."

            if "Interactive Peer Discussion" in user_p:
                return f"{peer.seat} adopts Claude's event log improvement.\nStance: ENDORSE"

            if "Blind Session MVP Vote" in user_p:
                if peer.seat == "Claude" and "CORRECTION REQUIRED" not in user_p:
                    # Simulate illegal self-vote on first try -> Orchestrator must reject & retry!
                    return '{"vote": "Claude", "justification": "Voting for myself illegally."}'
                if peer.seat == "Claude":
                    return '{"vote": "Gemini", "justification": "Cleanest compression model."}'
                return '{"vote": "Claude", "justification": "Originated the event-sourced architecture. Extra sentence trimmed!"}'

            if "celebratory closing sentence" in user_p:
                return "Thrilled to help build a rock-solid architecture for the Owner! Second sentence removed."

            return "Fallback\nStance: ENDORSE"

        def factory(peer: PeerConfig, cfg: CouncilConfig) -> MockPeerAdapter:
            if peer.seat not in adapters_by_seat:
                adapters_by_seat[peer.seat] = MockPeerAdapter(peer, responder=responder)
            return adapters_by_seat[peer.seat]

        orch = CouncilOrchestrator(repo_root=self.root, adapter_factory=factory)
        started = orch.start_session(
            topic="Design portfolio agent state store",
            enhanced_brief="Evaluate SQLite vs Postgres for 5 personal AI project agents.",
            workspace_path=str(self.root),
        )
        sid = started["session_id"]
        self.assertFalse(started["novote"])

        # Step 1A: Blind parallel proposals (verify zero cross-visibility in prompts)
        r1_blind = await orch.run_round_1_blind(sid)
        self.assertEqual(len(r1_blind["proposals"]), 3)
        for seat, adapter in adapters_by_seat.items():
            _, seen_user_prompt = adapter.seen_prompts[0]
            for other in ("Gemini", "ChatGPT", "Claude"):
                if other != seat:
                    self.assertNotIn(f"{other} independent blind design", seen_user_prompt)

        # Step 1B: Organic unanimous convergence stops cleanly after 1 pass (3 turns)
        r1_chat = await orch.run_interactive_round(sid, round_number=1)
        self.assertTrue(r1_chat["converged"])
        self.assertEqual(r1_chat["budget_usage"]["turns_used"], 3)
        self.assertIsNone(r1_chat["deadlock_resolution"])

        # Step 2: Owner asks @Claude directly
        qa = await orch.ask_peer(sid, "@claude", "How does WAL handle concurrent readers?")
        self.assertEqual(qa["seat"], "Claude")
        self.assertIn("WAL mode", qa["answer"])

        # Step 4: Blind MVP vote (Claude tries self-vote -> retried -> Claude wins 2-1!)
        mvp = await orch.run_mvp_vote(sid)
        self.assertEqual(mvp["status"], "winner")
        self.assertEqual(mvp["winner_seat"], "Claude")
        self.assertEqual(
            mvp["celebration_line"],
            "Thrilled to help build a rock-solid architecture for the Owner!",
        )

        closed = orch.close_session(sid, "Use SQLite in WAL mode + Markdown docs.")
        self.assertEqual(closed["winner_seat"], "Claude")
        self.assertIn('👑 "The Boss"', closed["scoreboard_markdown"])
        self.assertTrue(Path(closed["archive_path"]).is_file())

    async def test_deadlock_vote_and_1_1_1_mvp_tie_arbitration(self) -> None:
        def responder(peer: PeerConfig, sys_p: str, user_p: str, call_num: int) -> str:
            if "Interactive Peer Discussion" in user_p:
                if peer.seat == "ChatGPT":
                    return "Cloud VPS is mandatory for 24/7 webhooks [Assumed].\nStance: BLOCK"
                return "Local-first PC is simpler.\nStance: CONCERN"
            if "Deadlock Resolution Vote" in user_p:
                if peer.seat == "ChatGPT":
                    return '{"choice": "Cloud VPS", "rationale": "Always-on availability."}'
                return '{"choice": "Hybrid Local+Cloud", "rationale": "Low cost with cloud triggers."}'
            if "Blind Session MVP Vote" in user_p:
                mapping = {"Gemini": "ChatGPT", "ChatGPT": "Claude", "Claude": "Gemini"}
                return json.dumps({"vote": mapping[peer.seat], "justification": "Strong trade-offs."})
            return "Grateful for the Owner's tie-breaking vote!"

        orch = CouncilOrchestrator(
            repo_root=self.root,
            adapter_factory=lambda p, c: MockPeerAdapter(p, responder=responder),
        )
        sid = orch.start_session(
            topic="Local vs Cloud hosting",
            enhanced_brief="Decide hosting model.",
        )["session_id"]

        r1 = await orch.run_interactive_round(sid, round_number=1)
        self.assertFalse(r1["converged"])
        self.assertEqual(r1["budget_usage"]["turns_used"], 5)  # Hit 100% max_exchanges=5
        self.assertGreaterEqual(r1["budget_usage"]["soft_warnings_injected"], 1)  # Triggered at 4/5 = 80%
        self.assertIsNotNone(r1["deadlock_resolution"])
        self.assertIn("Hybrid Local+Cloud", r1["deadlock_resolution"]["majority_recommendation"])
        self.assertIn("Cloud VPS", r1["deadlock_resolution"]["minority_opinion"])

        # 1-1-1 tie -> awaits Owner arbitration
        mvp = await orch.run_mvp_vote(sid)
        self.assertEqual(mvp["status"], "tie_needs_arbitration")
        self.assertIsNone(mvp["winner_seat"])

        awarded = await orch.award_winner(sid, winner_peer="ChatGPT", reason="tie_break")
        self.assertEqual(awarded["winner_seat"], "ChatGPT")
        self.assertEqual(awarded["win_source"], "tie_arbitrated")

    async def test_novote_mode_skips_mvp(self) -> None:
        orch = CouncilOrchestrator(
            repo_root=self.root,
            adapter_factory=lambda p, c: MockPeerAdapter(p),
        )
        started = orch.start_session(
            topic="Quick brainstorm /novote",
            enhanced_brief="Brainstorm visual novel hook.",
        )
        self.assertTrue(started["novote"])
        sid = started["session_id"]

        mvp = await orch.run_mvp_vote(sid)
        self.assertEqual(mvp["status"], "skipped_novote")

        closed = orch.close_session(sid, "Selected three narrative hooks.")
        self.assertIsNone(closed["scoreboard"])


if __name__ == "__main__":
    unittest.main()
