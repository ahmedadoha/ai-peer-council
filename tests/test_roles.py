"""Tests for role-based seats and single-model councils (#15)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from council.adapters.mock import MockPeerAdapter
from council.commands import parse_owner_input
from council.formatting import seat_badge
from council.models import PeerConfig
from council.orchestrator import CouncilOrchestrator
from council.prompts import build_peer_system_prompt, role_instruction

SEATS = ["Gemini", "ChatGPT", "Claude"]
REPO = Path(__file__).resolve().parent.parent


def _peer(seat: str = "Claude", role: str | None = None) -> PeerConfig:
    return PeerConfig(seat=seat, display_name=seat, adapter="mock", model="m", role=role)


class TestRolePrompt(unittest.TestCase):
    def test_preset_and_free_text(self) -> None:
        self.assertIn("Skeptic", role_instruction("skeptic"))
        self.assertIn("accessibility reviewer", role_instruction("accessibility reviewer"))
        self.assertEqual(role_instruction(None), "")

    def test_role_only_in_prompt_when_set(self) -> None:
        with_role = build_peer_system_prompt(_peer(role="security"), ["Claude", "Gemini"], False, 100)
        without = build_peer_system_prompt(_peer(), ["Claude", "Gemini"], False, 100)
        self.assertIn("Your role", with_role)
        self.assertNotIn("Your role", without)

    def test_config_roundtrip(self) -> None:
        peer = PeerConfig.from_dict({"seat": "A", "role": "cost"})
        self.assertEqual(peer.role, "cost")
        self.assertEqual(PeerConfig.from_dict(peer.to_dict()).role, "cost")
        self.assertIsNone(PeerConfig.from_dict({"seat": "A"}).role)


class TestRoleCommand(unittest.TestCase):
    def test_role_command_parsed_and_stripped(self) -> None:
        parsed = parse_owner_input("Review my plan /role claude=skeptic please", SEATS)
        self.assertEqual(parsed.role_overrides, {"Claude": "skeptic"})
        self.assertEqual(parsed.cleaned_text, "Review my plan please")

    def test_badge_for_role_seat(self) -> None:
        self.assertTrue(seat_badge("Claude-Skeptic").startswith("🟧"))


class TestSingleModelCouncil(unittest.IsolatedAsyncioTestCase):
    def _orch(self, tmp: str, peers: list[dict]) -> tuple[CouncilOrchestrator, Path]:
        root = Path(tmp).resolve()
        (root / "council.config.json").write_text(json.dumps({"peers": peers}), encoding="utf-8")
        ws = root / "proj"
        ws.mkdir()
        return CouncilOrchestrator(repo_root=root, adapter_factory=lambda p, c: MockPeerAdapter(p)), ws

    async def test_single_peer_gets_suggestion_then_roles_split_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            orch, ws = self._orch(tmp, [{"seat": "Claude", "adapter": "mock", "model": "m"}])
            first = orch.start_session("t", "brief", workspace_path=str(ws))
            self.assertIn("roles", first["role_suggestion"])

            started = orch.start_session("t", "brief", workspace_path=str(ws), roles=["skeptic", "security"])
            self.assertIsNone(started["role_suggestion"])
            self.assertEqual([p["seat"] for p in started["peers"]], ["Claude-Skeptic", "Claude-Security"])
            await orch.run_round_1(started["session_id"])
            closed = orch.close_session(started["session_id"], owner_summary="ok")
            text = Path(closed["discussion_path"]).read_text(encoding="utf-8")
            self.assertIn("Claude-Skeptic", text)
            self.assertIn("Claude-Security", text)

    async def test_config_roles_and_slash_role(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            orch, ws = self._orch(
                tmp,
                [
                    {"seat": "Gemini", "adapter": "mock", "model": "g"},
                    {"seat": "Claude", "adapter": "mock", "model": "k", "role": "cost"},
                ],
            )
            started = orch.start_session("plan /role gemini=skeptic", "brief", workspace_path=str(ws))
            roles = {p["seat"]: p.get("role") for p in started["peers"]}
            self.assertEqual(roles, {"Gemini": "skeptic", "Claude": "cost"})
            self.assertIsNone(started["role_suggestion"])

    async def test_roles_ignored_with_several_peers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            orch, ws = self._orch(
                tmp,
                [{"seat": s, "adapter": "mock", "model": "m"} for s in ("Gemini", "Claude")],
            )
            started = orch.start_session("t", "brief", workspace_path=str(ws), roles=["skeptic"])
            self.assertEqual(len(started["peers"]), 2)
            self.assertTrue(any("roles" in w for w in started["warnings"]))


class TestExampleConfig(unittest.TestCase):
    def test_example_has_three_roles_on_one_model(self) -> None:
        data = json.loads((REPO / "council.config.single-model.example.json").read_text(encoding="utf-8"))
        active = [p for p in data["peers"] if p.get("enabled", True)]
        self.assertEqual(sorted(p["role"] for p in active), ["builder", "security", "skeptic"])
        self.assertEqual({p["model"] for p in active}, {"sonnet"})


if __name__ == "__main__":
    unittest.main()
