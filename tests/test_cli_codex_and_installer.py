"""Unit tests for Codex CLI adapter, Windows ChatGPT Desktop binary discovery, nested-host safeguards, and install.py --codex."""

from __future__ import annotations

import os
from pathlib import Path
import stat
import tempfile
import time
import tomllib
import unittest
from unittest.mock import patch

from council.adapters.cli_subprocess import (
    CLISubprocessAdapter,
    build_clean_subprocess_env,
    locate_cli_binary,
    read_codex_config,
)
from council.models import PeerConfig
import install


class TestCodexAdapterAndInstaller(unittest.IsolatedAsyncioTestCase):
    def test_clean_subprocess_env_strips_claudecode_nested_guard(self) -> None:
        dirty_env = {
            "PATH": "/usr/bin",
            "CLAUDECODE": "1",
            "CLAUDE_CODE_ENTRYPOINT": "cli",
        }
        cleaned = build_clean_subprocess_env(dirty_env)
        self.assertNotIn("CLAUDECODE", cleaned)
        self.assertNotIn("CLAUDE_CODE_ENTRYPOINT", cleaned)
        self.assertEqual(cleaned["PYTHONIOENCODING"], "utf-8")

    def test_locate_cli_binary_discovers_windows_chatgpt_desktop_hashed_codex(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            localappdata = Path(tmp) / "LocalAppData"
            old_hash_dir = localappdata / "OpenAI" / "Codex" / "bin" / "hash_old"
            new_hash_dir = localappdata / "OpenAI" / "Codex" / "bin" / "hash_new"
            old_hash_dir.mkdir(parents=True)
            new_hash_dir.mkdir(parents=True)

            old_bin = old_hash_dir / "codex.exe"
            new_bin = new_hash_dir / "codex.exe"
            old_bin.write_text("old", encoding="utf-8")
            new_bin.write_text("new", encoding="utf-8")

            now = time.time()
            os.utime(old_bin, (now - 100, now - 100))
            os.utime(new_bin, (now, now))

            with (
                patch("council.adapters.cli_subprocess.shutil.which", return_value=None),
                patch.dict(
                    os.environ,
                    {"LOCALAPPDATA": str(localappdata), "APPDATA": str(Path(tmp) / "Roaming")},
                    clear=False,
                ),
            ):
                found = locate_cli_binary("codex")
                self.assertEqual(found, str(new_bin))

    def test_codex_command_flags_default_vs_override_and_recursive_mcp_suppression(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            codex_home = Path(tmp) / ".codex"
            codex_home.mkdir(parents=True)
            (codex_home / "config.toml").write_text(
                'model = "gpt-6.2-sol"\n\n[mcp_servers.context7]\ncommand = "npx"\n',
                encoding="utf-8",
            )

            with patch.dict(os.environ, {"CODEX_HOME": str(codex_home)}, clear=False):
                self.assertEqual(read_codex_config().get("model"), "gpt-6.2-sol")

                # 1. Default model (""): omits `-m`, reads active model label from config.toml, and disables MCP servers
                default_peer = PeerConfig(
                    seat="ChatGPT",
                    display_name="ChatGPT (Codex)",
                    adapter="cli",
                    cli_provider="codex",
                    cli_executable="codex",
                    model="",
                )
                adapter_default = CLISubprocessAdapter(default_peer)
                self.assertEqual(adapter_default.effective_model_label(), "gpt-6.2-sol")
                cmd_default = adapter_default._build_command("/usr/local/bin/codex", has_workspace=True)
                self.assertIn("--ephemeral", cmd_default)
                self.assertIn("--sandbox", cmd_default)
                self.assertIn("read-only", cmd_default)
                self.assertIn("--skip-git-repo-check", cmd_default)
                self.assertIn("mcp_servers.ai-peer-council.enabled=false", cmd_default)
                self.assertIn("mcp_servers.context7.enabled=false", cmd_default)
                self.assertNotIn("-m", cmd_default)
                self.assertEqual(cmd_default[-1], "-")

                # 2. Overridden model ("o3"): passes `-m o3`
                override_peer = PeerConfig(
                    seat="ChatGPT",
                    display_name="ChatGPT (Codex)",
                    adapter="cli",
                    cli_provider="codex",
                    cli_executable="codex",
                    model="o3",
                )
                adapter_override = CLISubprocessAdapter(override_peer)
                self.assertEqual(adapter_override.effective_model_label(), "o3")
                cmd_override = adapter_override._build_command("/usr/local/bin/codex", has_workspace=True)
                m_idx = cmd_override.index("-m")
                self.assertEqual(cmd_override[m_idx + 1], "o3")

        # 3. Verify Claude command includes `--no-session-persistence` and `--disallowedTools mcp__*`
        claude_peer = PeerConfig(
            seat="Claude",
            display_name="Claude",
            adapter="cli",
            cli_provider="claude",
            cli_executable="claude",
            model="sonnet",
        )
        claude_cmd = CLISubprocessAdapter(claude_peer)._build_command("/usr/local/bin/claude", has_workspace=True)
        self.assertIn("--no-session-persistence", claude_cmd)
        self.assertIn("--disallowedTools", claude_cmd)
        self.assertIn("mcp__*", claude_cmd)

    async def test_codex_login_healthcheck_and_runtime_expired_subscription_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            if os.name == "nt":
                fake_codex = Path(tmp) / "fake_codex.bat"
                fake_codex.write_text(
                    "@echo off\r\n"
                    'if "%1"=="login" if "%2"=="status" (\r\n'
                    "  echo Not logged in\r\n"
                    "  exit /b 1\r\n"
                    ")\r\n"
                    "echo Subscription expired 1>&2\r\n"
                    "exit /b 1\r\n",
                    encoding="utf-8",
                )
            else:
                fake_codex = Path(tmp) / "fake_codex.sh"
                fake_codex.write_text(
                    "#!/usr/bin/env bash\n"
                    'if [ "$1" = "login" ] && [ "$2" = "status" ]; then\n'
                    '  echo "Not logged in"\n'
                    "  exit 1\n"
                    "fi\n"
                    'echo "Subscription expired" >&2\n'
                    "exit 1\n",
                    encoding="utf-8",
                )
            fake_codex.chmod(fake_codex.stat().st_mode | stat.S_IEXEC)

            peer = PeerConfig(
                seat="ChatGPT",
                display_name="ChatGPT (Codex)",
                adapter="cli",
                cli_provider="codex",
                cli_executable=str(fake_codex),
                model="",
                fallback_adapter="openai_compat",
                fallback_model="openai/gpt-oss-120b",
                fallback_on_runtime_error=False,
                api_key_env="GROQ_API_KEY",
            )
            with patch.dict(os.environ, {"GROQ_API_KEY": "gsk_dummy"}, clear=False):
                adapter = CLISubprocessAdapter(peer)
                ok, detail = adapter.healthcheck()
                self.assertFalse(ok)
                self.assertIn("not signed in", detail.lower())

                # Runtime error with fallback_on_runtime_error=False must raise so Orchestrator excludes it
                with self.assertRaises(RuntimeError):
                    await adapter.generate("sys", "user")

    def test_install_codex_windows_paths_toml_roundtrip_and_skills(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp) / "home"
            fake_codex_home = fake_home / ".codex"
            fake_codex_home.mkdir(parents=True)
            cfg_toml = fake_codex_home / "config.toml"
            cfg_toml.write_text(
                'model = "gpt-6.2-sol"\napproval_policy = "on-request"\n\n'
                '[mcp_servers.existing_tool]\ncommand = "npx"\nargs = ["-y", "existing"]\n',
                encoding="utf-8",
            )

            win_python = r"C:\Users\ahmed\AppData\Local\Programs\Python\Python315\python.exe"
            win_repo = Path(r"C:\Repos\ai-peer-council")

            with (
                patch("install.Path.home", return_value=fake_home),
                patch.dict(os.environ, {"CODEX_HOME": str(fake_codex_home)}, clear=False),
                patch("install.PYTHON_EXE", win_python),
            ):
                # Verify Windows backslash block parses cleanly with stdlib tomllib
                win_block = install._render_codex_mcp_block(python_exe=win_python, repo_root=win_repo)
                parsed_win = tomllib.loads(win_block)
                self.assertEqual(
                    parsed_win["mcp_servers"]["ai-peer-council"]["command"],
                    win_python,
                )
                self.assertEqual(
                    parsed_win["mcp_servers"]["ai-peer-council"]["tool_timeout_sec"],
                    600,
                )

                # Full install + status + idempotent re-install + disable roundtrip
                msg_on = install.install_codex(enable=True)
                self.assertIn("ENABLED", msg_on)
                self.assertIn("ACTIVE", install.status_codex())

                agents_skill = fake_home / ".agents" / "skills" / "multi-agent-council" / "SKILL.md"
                codex_skill = fake_codex_home / "skills" / "multi-agent-council" / "SKILL.md"
                self.assertTrue(agents_skill.is_file())
                self.assertTrue(codex_skill.is_file())

                parsed_after = tomllib.loads(cfg_toml.read_text(encoding="utf-8"))
                self.assertEqual(parsed_after["model"], "gpt-6.2-sol")
                self.assertIn("existing_tool", parsed_after["mcp_servers"])
                self.assertIn("ai-peer-council", parsed_after["mcp_servers"])

                # Disable removes ai-peer-council and skills while preserving user settings & other MCP servers
                msg_off = install.install_codex(enable=False)
                self.assertIn("DISABLED", msg_off)
                self.assertIn("INACTIVE", install.status_codex())
                self.assertFalse(agents_skill.exists())
                self.assertFalse(codex_skill.exists())

                parsed_disabled = tomllib.loads(cfg_toml.read_text(encoding="utf-8"))
                self.assertEqual(parsed_disabled["model"], "gpt-6.2-sol")
                self.assertIn("existing_tool", parsed_disabled["mcp_servers"])
                self.assertNotIn("ai-peer-council", parsed_disabled["mcp_servers"])


if __name__ == "__main__":
    unittest.main()
