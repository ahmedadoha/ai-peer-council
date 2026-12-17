"""Tests for the pre-session estimate and the post-session usage section (#14)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from council.adapters.mock import MockPeerAdapter
from council.budget import estimate_session
from council.models import BudgetConfig
from council.orchestrator import CouncilOrchestrator


class TestEstimate(unittest.TestCase):
    def test_default_budget_three_peers(self) -> None:
        est = estimate_session(3, BudgetConfig())
        # 3 blind + 6 debate + 3 ballots + 1 celebration
        self.assertEqual(est["calls"], 13)
        self.assertIn("13 model calls", est["text"])

    def test_novote_has_no_vote_calls(self) -> None:
        self.assertEqual(estimate_session(3, BudgetConfig(), novote=True)["calls"], 9)


class TestUsageInFinalFiles(unittest.IsolatedAsyncioTestCase):
    async def test_estimate_returned_and_usage_written(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "council.config.json").write_text(
                json.dumps({"peers": [{"seat": s, "adapter": "mock", "model": "m"} for s in ("Gemini", "ChatGPT")]}),
                encoding="utf-8",
            )
            ws = root / "proj"
            ws.mkdir()
            orch = CouncilOrchestrator(repo_root=root, adapter_factory=lambda p, c: MockPeerAdapter(p))
            started = orch.start_session("t", "brief", workspace_path=str(ws))
            self.assertIn("model calls", started["estimate"]["text"])
            self.assertIn(started["estimate"]["text"], started["tell_the_owner"])
            await orch.run_round_1(started["session_id"])
            closed = orch.close_session(started["session_id"], owner_summary="ok")
            text = Path(closed["discussion_path"]).read_text(encoding="utf-8")
            self.assertIn("**Usage:**", text)
            self.assertIn("call(s)", text)
            self.assertIn("**Total:**", text)


if __name__ == "__main__":
    unittest.main()
