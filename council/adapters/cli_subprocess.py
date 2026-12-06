"""Windows-safe CLI Subprocess Adapter (`claude`, `codex`, `gemini`) using subscription logins."""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
from pathlib import Path

from council.adapters.base import AdapterResponse, PeerAdapter
from council.config import resolve_api_key
from council.models import PeerConfig


def locate_cli_binary(executable_name: str) -> str | None:
    """Find CLI executable on PATH or standard Windows install locations (e.g. ~/.local/bin)."""
    direct = shutil.which(executable_name)
    if direct:
        return direct

    home = Path.home()
    candidates = [
        home / ".local" / "bin" / f"{executable_name}.exe",
        home / ".local" / "bin" / executable_name,
        Path(os.environ.get("APPDATA", "")) / "npm" / f"{executable_name}.cmd",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / executable_name / f"{executable_name}.exe",
    ]
    for cand in candidates:
        if cand.is_file():
            return str(cand)
    return None


class CLISubprocessAdapter(PeerAdapter):
    """
    Runs subscription-authenticated CLI agents (`claude -p`, `codex exec`, `gemini -p`)
    in strictly read-only mode with `cwd=workspace_path` and UTF-8 stdin piping
    (avoiding Windows 8191-char command-line limits).
    """

    def __init__(self, peer_config: PeerConfig, timeout_seconds: int = 180) -> None:
        super().__init__(peer_config)
        self.timeout_seconds = timeout_seconds

    def _provider(self) -> str:
        return (self.peer_config.cli_provider or self.peer_config.cli_executable or "claude").lower()

    def _exe_name(self) -> str:
        return self.peer_config.cli_executable or self._provider()

    def _build_command(self, binary_path: str, has_workspace: bool = True) -> list[str]:
        provider = self._provider()
        if provider == "claude":
            tools_csv = (
                ",".join(self.peer_config.read_only_tools or ["Read", "Glob", "Grep"])
                if has_workspace
                else ""
            )
            cmd = [
                binary_path,
                "-p",
                "--output-format",
                "text",
                "--tools",
                tools_csv,
            ]
            if self.peer_config.model:
                cmd.extend(["--model", self.peer_config.model])
            return cmd

        if provider == "codex":
            cmd = [
                binary_path,
                "exec",
                "--sandbox",
                "read-only",
                "--skip-git-repo-check",
            ]
            if self.peer_config.model:
                cmd.extend(["-m", self.peer_config.model])
            cmd.append("-")
            return cmd

        if provider == "gemini":
            cmd = [binary_path, "-p", ""]
            if self.peer_config.model:
                cmd.extend(["-m", self.peer_config.model])
            return cmd

        return [binary_path]

    async def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        workspace_path: str | None = None,
        max_words: int | None = None,
    ) -> AdapterResponse:
        binary = locate_cli_binary(self._exe_name())
        if not binary:
            # Optional graceful fallback to HTTP API adapter if configured and key is set
            if self.peer_config.fallback_adapter == "anthropic" and resolve_api_key(self.peer_config):
                from council.adapters.anthropic_api import AnthropicAdapter

                return await AnthropicAdapter(self.peer_config).generate(
                    system_prompt, user_prompt, workspace_path, max_words
                )
            raise RuntimeError(
                f"CLI binary '{self._exe_name()}' not found for seat '{self.peer_config.seat}'. "
                "See claude_integration.md or configure an API adapter in council.config.json."
            )

        combined_stdin = f"<SYSTEM_INSTRUCTIONS>\n{system_prompt}\n</SYSTEM_INSTRUCTIONS>\n\n{user_prompt}"
        cwd = str(Path(workspace_path).resolve()) if workspace_path and Path(workspace_path).is_dir() else None
        cmd = self._build_command(binary, has_workspace=bool(cwd))

        def _run_sync() -> subprocess.CompletedProcess[str]:
            env = os.environ.copy()
            env["PYTHONIOENCODING"] = "utf-8"
            return subprocess.run(
                cmd,
                input=combined_stdin,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                cwd=cwd,
                timeout=self.timeout_seconds,
                env=env,
            )

        proc = await asyncio.to_thread(_run_sync)
        if proc.returncode != 0:
            err_msg = (proc.stderr or proc.stdout or "").strip()[:500]
            raise RuntimeError(
                f"CLI peer '{self.peer_config.seat}' ({binary}) exited with code {proc.returncode}: {err_msg}"
            )

        return AdapterResponse(
            peer_seat=self.peer_config.seat,
            model_id=f"{self._provider()}-cli:{self.peer_config.model}",
            content=proc.stdout.strip(),
        )

    def healthcheck(self) -> tuple[bool, str]:
        binary = locate_cli_binary(self._exe_name())
        if binary:
            return True, f"Ready (CLI binary found at `{binary}`, model `{self.peer_config.model}`)"
        if self.peer_config.fallback_adapter and resolve_api_key(self.peer_config):
            return True, f"CLI `{self._exe_name()}` missing, but fallback `{self.peer_config.fallback_adapter}` key is set"
        return False, f"CLI binary `{self._exe_name()}` not found (and no fallback API key set)"
