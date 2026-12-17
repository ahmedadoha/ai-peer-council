"""Regression tests: secret protection, .council self-ignore, platform paths, prompts, blind-round stance."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import install
from council.adapters.cli_subprocess import CLISubprocessAdapter
from council.adapters.mock import MockPeerAdapter
from council.formatting import resolve_safe_output_dir
from council.models import PeerConfig, Stance
from council.orchestrator import CouncilOrchestrator
from council.prompts import build_mvp_rubric_block, build_peer_system_prompt
from council.research import WorkspaceResearchSandbox
from council.secrets import claude_deny_rules, find_sensitive_files, is_sensitive_name, is_sensitive_path


class TestSecrets(unittest.TestCase):
    def test_patterns_cover_common_secret_files(self) -> None:
        for name in [".env", ".env.local", "a.pem", "id_rsa", "id_ed25519", "credentials.json", ".npmrc",
                     ".pypirc", "secrets.yaml", "prod.tfvars", "council.local.json"]:
            self.assertTrue(is_sensitive_name(name), name)
        for name in ["README.md", "environment.py", "keyboard.py", "main.py"]:
            self.assertFalse(is_sensitive_name(name), name)
        self.assertTrue(is_sensitive_path("home/.ssh/config"))
        self.assertTrue(is_sensitive_path(".aws/credentials"))

    def test_sandbox_blocks_secret_dirs_and_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / ".ssh").mkdir()
            (ws / ".ssh" / "config").write_text("TOP-SECRET-HOST", encoding="utf-8")
            (ws / "id_rsa").write_text("TOP-SECRET-KEY", encoding="utf-8")
            (ws / "ok.txt").write_text("fine", encoding="utf-8")
            sb = WorkspaceResearchSandbox(ws)
            listing = sb.list_workspace_files()
            self.assertIn("ok.txt", listing)
            self.assertNotIn("id_rsa", listing)
            self.assertNotIn("config", listing)
            self.assertIn("No matches", sb.search_workspace_text("TOP-SECRET"))
            self.assertIn("Tool error", sb.execute_tool("read_workspace_file", {"relative_path": ".ssh/config"}))
            self.assertIn("Tool error", sb.execute_tool("read_workspace_file", {"relative_path": "id_rsa"}))

    def test_claude_cli_command_denies_secret_reads(self) -> None:
        peer = PeerConfig(seat="Claude", display_name="Claude", adapter="cli", model="sonnet", cli_provider="claude", cli_executable="claude")
        cmd = CLISubprocessAdapter(peer)._build_command("claude")
        for rule in claude_deny_rules():
            self.assertIn(rule, cmd)
        self.assertIn("Read(**/.env)", cmd)
        self.assertLess(cmd.index("--disallowedTools"), cmd.index("--tools"))

    def test_find_sensitive_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / ".env").write_text("X=1", encoding="utf-8")
            self.assertEqual(find_sensitive_files(tmp), [".env"])


class TestCouncilFolderGitignore(unittest.TestCase):
    def test_council_folder_ignores_itself(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = resolve_safe_output_dir(tmp)
            gi = out / ".gitignore"
            self.assertTrue(gi.is_file())
            self.assertIn("*", gi.read_text(encoding="utf-8").splitlines())
            self.assertFalse((Path(tmp) / ".gitignore").exists())


class TestVSCodePaths(unittest.TestCase):
    def test_platform_specific_user_dirs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, patch.object(Path, "home", return_value=Path(tmp)):
            env = {k: v for k, v in os.environ.items() if k not in ("APPDATA", "XDG_CONFIG_HOME")}
            with patch.dict(os.environ, env, clear=True):
                self.assertEqual(install.vscode_user_dir("darwin"), Path(tmp) / "Library/Application Support/Code/User")
                self.assertEqual(install.vscode_user_dir("linux"), Path(tmp) / ".config/Code/User")
                self.assertEqual(install.vscode_user_dir("win32"), Path(tmp) / "AppData/Roaming/Code/User")
            with patch.dict(os.environ, {"XDG_CONFIG_HOME": str(Path(tmp) / "xdg")}):
                self.assertEqual(install.vscode_user_dir("linux"), Path(tmp) / "xdg/Code/User")
            with patch.dict(os.environ, {"APPDATA": str(Path(tmp) / "Roaming")}):
                self.assertEqual(install.vscode_user_dir("win32"), Path(tmp) / "Roaming/Code/User")


class TestPromptsUseRealPeerCount(unittest.TestCase):
    def test_two_peer_prompts_say_two(self) -> None:
        peer = PeerConfig(seat="Claude", display_name="Claude", adapter="mock", model="m")
        sys_p = build_peer_system_prompt(peer, ["Claude", "Gemini"], novote=False, max_words_per_turn=100)
        self.assertIn("2-model AI Council", sys_p)
        self.assertIn("the 2 peers will vote", sys_p)
        self.assertNotIn("3", sys_p.split("Core Operating Principles")[0])
        self.assertIn("the 4 peers", build_mvp_rubric_block(4))


class TestBlindRoundStance(unittest.IsolatedAsyncioTestCase):
    async def test_block_survives_truncation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "council.config.json").write_text(
                json.dumps({
                    "default_budget": {"max_words_per_turn": 10, "max_exchanges_per_round": 3, "max_words_per_round": 100},
                    "peers": [{"seat": "Claude", "adapter": "mock", "model": "m"}],
                }),
                encoding="utf-8",
            )
            long_reply = " ".join(["word"] * 40) + "\nStance: BLOCK"
            orch = CouncilOrchestrator(
                repo_root=root,
                adapter_factory=lambda p, c: MockPeerAdapter(p, scripted_replies=[long_reply]),
            )
            ws = root / "ws"
            ws.mkdir()
            started = orch.start_session("t", "brief", workspace_path=str(ws))
            await orch.run_round_1_blind(started["session_id"])
            turns = orch.ledger.get_turns(started["session_id"])
            blind = [t for t in turns if t.phase == "round_1_blind"]
            self.assertEqual(blind[0].stance, Stance.BLOCK)


if __name__ == "__main__":
    unittest.main()
