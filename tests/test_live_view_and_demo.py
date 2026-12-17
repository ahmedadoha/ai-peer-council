"""Tests for the demo command (#6), live progress/status (#7) and moderator disclosure (#12)."""

from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path

from council.adapters.mock import MockPeerAdapter
from council.demo import run_demo
from council.formatting import moderator_note
from council.mcp_server import CouncilMCPServer
from council.models import PeerConfig
from council.orchestrator import CouncilOrchestrator

PEERS = [
    {"seat": "Gemini", "adapter": "mock", "model": "g"},
    {"seat": "ChatGPT", "adapter": "mock", "model": "c"},
    {"seat": "Claude", "adapter": "mock", "model": "k"},
]


def _write_config(root: Path) -> None:
    (root / "council.config.json").write_text(
        json.dumps(
            {
                "default_budget": {"max_words_per_turn": 80, "max_exchanges_per_round": 4, "max_words_per_round": 600},
                "peers": PEERS,
            }
        ),
        encoding="utf-8",
    )


class TestDemo(unittest.TestCase):
    def test_demo_runs_offline_and_writes_both_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            lines: list[str] = []
            rc = run_demo(out=tmp, say=lines.append)
            self.assertEqual(rc, 0)
            files = sorted(p.name for p in (Path(tmp) / ".council").glob("*.md"))
            self.assertEqual(len(files), 2, files)
            self.assertTrue(any(f.endswith("-discussion.md") for f in files))
            self.assertTrue(any(f.endswith("-proposal-and-prompt.md") for f in files))
            text = "\n".join(lines)
            self.assertIn("no AI calls", text)
            self.assertIn("Session MVP", text)
            self.assertIn("Gemini proposed (1/3)", text)  # progress shown during the run


class TestLiveStatusAndProgress(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        _write_config(self.root)
        self.ws = self.root / "proj"
        self.ws.mkdir()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    async def test_status_line_updates_and_progress_callback_fires(self) -> None:
        seen_status: list[str] = []
        live_path_holder: dict[str, Path] = {}

        def responder(peer: PeerConfig, sys_p: str, user_p: str, n: int) -> str:
            text = live_path_holder["p"].read_text(encoding="utf-8")
            m = re.search(r"^> [⏳✅] \*\*Status:\*\* (.*)$", text, re.MULTILINE)
            seen_status.append(m.group(1) if m else "")
            return f"{peer.seat} view.\nStance: ENDORSE"

        orch = CouncilOrchestrator(repo_root=self.root, adapter_factory=lambda p, c: MockPeerAdapter(p, responder=responder))
        messages: list[str] = []
        orch.progress_callback = messages.append
        started = orch.start_session("t", "brief", workspace_path=str(self.ws))
        live_path_holder["p"] = Path(started["live_exchange_path"])
        self.assertIn("live_exchange.md", started["tell_the_owner"])

        await orch.run_round_1(started["session_id"])

        self.assertTrue(any("Round 1A" in s for s in seen_status), seen_status)
        self.assertTrue(any("is replying" in s for s in seen_status), seen_status)
        self.assertTrue(any("(3/3)" in m for m in messages), messages)
        self.assertTrue(any("is replying" in m for m in messages), messages)
        final = live_path_holder["p"].read_text(encoding="utf-8")
        self.assertEqual(final.count("**Status:**"), 1, "status line must be rewritten, not appended")
        self.assertIn("✅ **Status:** Round 1 finished", final)

    async def test_mcp_progress_notifications_only_with_token(self) -> None:
        orch = CouncilOrchestrator(
            repo_root=self.root, adapter_factory=lambda p, c: MockPeerAdapter(p)
        )
        sent: list[dict] = []
        server = CouncilMCPServer(orch, send=sent.append)

        async def call(name: str, args: dict, token=None, req_id: int = 1):
            params = {"name": name, "arguments": args}
            if token is not None:
                params["_meta"] = {"progressToken": token}
            resp = await server.handle_jsonrpc({"jsonrpc": "2.0", "id": req_id, "method": "tools/call", "params": params})
            return json.loads(resp["result"]["content"][0]["text"])

        started = await call("council_start_session", {"topic": "t", "enhanced_brief": "b", "workspace_path": str(self.ws)})
        await call("council_run_round_1", {"session_id": started["session_id"]}, token="tok-1", req_id=2)

        notes = [m for m in sent if m.get("method") == "notifications/progress"]
        self.assertTrue(notes)
        self.assertTrue(all(n["params"]["progressToken"] == "tok-1" for n in notes))
        progress = [n["params"]["progress"] for n in notes]
        self.assertEqual(progress, sorted(progress))
        self.assertEqual(len(set(progress)), len(progress), "progress must strictly increase")
        self.assertTrue(all(n["params"]["message"] for n in notes))

        sent.clear()
        await call("council_get_scoreboard", {}, token=None, req_id=3)
        self.assertEqual(sent, [])


class TestModeratorDisclosure(unittest.IsolatedAsyncioTestCase):
    async def test_host_from_client_info_is_shown_in_all_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            _write_config(root)
            ws = root / "proj"
            ws.mkdir()
            orch = CouncilOrchestrator(repo_root=root, adapter_factory=lambda p, c: MockPeerAdapter(p))
            server = CouncilMCPServer(orch, send=lambda m: None)
            await server.handle_jsonrpc(
                {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                 "params": {"protocolVersion": "2024-11-05", "clientInfo": {"name": "claude-code", "version": "2.1.0"}}}
            )
            self.assertEqual(orch.host_name, "claude-code 2.1.0")

            started = orch.start_session("t", "b", workspace_path=str(ws))
            live = Path(started["live_exchange_path"]).read_text(encoding="utf-8")
            self.assertIn("**Moderator:** **claude-code 2.1.0**", live)
            self.assertIn("Same vendor as the **Claude** seat", live)

            await orch.run_round_1(started["session_id"])
            await orch.run_mvp_vote(started["session_id"])
            closed = orch.close_session(started["session_id"], owner_summary="Done.")
            for key in ("discussion_path", "proposal_prompt_path"):
                self.assertIn("claude-code 2.1.0", Path(closed[key]).read_text(encoding="utf-8"))

    def test_note_is_empty_without_host_and_neutral_for_unrelated_hosts(self) -> None:
        peers = [PeerConfig(seat="Claude", display_name="Claude", adapter="mock", model="m")]
        self.assertEqual(moderator_note("", peers), "")
        self.assertNotIn("Same vendor", moderator_note("Visual Studio Code 1.99", peers))


if __name__ == "__main__":
    unittest.main()
