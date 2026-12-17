"""Windows-safe CLI Subprocess Adapter (`claude`, `codex`, `gemini`) using subscription logins."""

from __future__ import annotations

import asyncio
from dataclasses import replace
import os
from pathlib import Path
import re
import shutil
import subprocess
import tomllib
from typing import Any

from council.adapters.base import AdapterResponse, PeerAdapter
from council.config import resolve_api_key
from council.models import PeerConfig, ResearchConfig
from council.secrets import claude_deny_rules

_DEFAULT_MODEL_TOKENS = {"", "default", "auto"}


def is_default_model_token(model: str | None) -> bool:
    """Return True when the configured model indicates using the CLI's active default model."""
    return (model or "").strip().lower() in _DEFAULT_MODEL_TOKENS


def codex_home_dir() -> Path:
    """Resolve `$CODEX_HOME` or default `~/.codex` shared by ChatGPT Desktop & Codex CLI."""
    override = os.environ.get("CODEX_HOME", "").strip()
    if override:
        return Path(override).expanduser()
    return Path.home() / ".codex"


def read_codex_config(codex_home: Path | None = None) -> dict[str, Any]:
    """Safely parse `~/.codex/config.toml` via stdlib `tomllib` (returns `{}` if absent or invalid)."""
    cfg_path = (codex_home or codex_home_dir()) / "config.toml"
    if not cfg_path.is_file():
        return {}
    try:
        data = tomllib.loads(cfg_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def build_clean_subprocess_env(base_env: dict[str, str] | None = None) -> dict[str, str]:
    """
    Prepare an isolated child environment for headless CLI peer calls:
    - Enforces UTF-8 stdio on Windows.
    - Strips `CLAUDECODE` and `CLAUDE_CODE_ENTRYPOINT` so summoning the council *inside*
      Claude Code never triggers Claude CLI's nested-session block.
    """
    env = dict(base_env if base_env is not None else os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env.pop("CLAUDECODE", None)
    env.pop("CLAUDE_CODE_ENTRYPOINT", None)
    return env


def locate_cli_binary(executable_name: str) -> str | None:
    """
    Find CLI executable on PATH or standard Windows/macOS/Linux install locations,
    including ChatGPT Desktop (Codex) bundled Windows binaries and standalone CLI installers.
    """
    if not executable_name:
        return None

    expanded = Path(executable_name).expanduser()
    if expanded.is_file():
        return str(expanded)

    direct = shutil.which(executable_name)
    if direct:
        return direct

    stem = executable_name[:-4] if executable_name.lower().endswith(".exe") else executable_name
    home = Path.home()
    appdata = Path(os.environ.get("APPDATA", "")) if os.environ.get("APPDATA") else home / "AppData" / "Roaming"
    localappdata = (
        Path(os.environ.get("LOCALAPPDATA", ""))
        if os.environ.get("LOCALAPPDATA")
        else home / "AppData" / "Local"
    )

    candidates: list[Path] = [
        home / ".local" / "bin" / f"{stem}.exe",
        home / ".local" / "bin" / stem,
        appdata / "npm" / f"{stem}.cmd",
        appdata / "npm" / stem,
        localappdata / "Programs" / stem / f"{stem}.exe",
    ]

    if stem.lower() == "codex":
        # 1. Official Windows Codex CLI standalone installer
        candidates.append(localappdata / "Programs" / "OpenAI" / "Codex" / "bin" / "codex.exe")
        # 2. Direct binary under %LOCALAPPDATA%\OpenAI\Codex\bin
        codex_app_bin = localappdata / "OpenAI" / "Codex" / "bin"
        candidates.append(codex_app_bin / "codex.exe")
        # 3. ChatGPT Desktop (Codex) unpacked hashed directory: %LOCALAPPDATA%\OpenAI\Codex\bin\<hash>\codex.exe
        if codex_app_bin.is_dir():
            hashed_bins = [
                p for p in codex_app_bin.glob("*/codex.exe") if p.is_file()
            ]
            hashed_bins.sort(key=lambda p: p.stat().st_mtime, reverse=True)
            candidates.extend(hashed_bins)
        # 4. macOS ChatGPT Desktop / Codex app bundles
        candidates.extend(
            [
                Path("/Applications/ChatGPT.app/Contents/Resources/codex"),
                Path("/Applications/Codex.app/Contents/Resources/codex"),
            ]
        )

    candidates.extend(
        [
            Path("/opt/homebrew/bin") / stem,
            Path("/usr/local/bin") / stem,
        ]
    )

    for cand in candidates:
        try:
            if cand.is_file():
                return str(cand)
        except OSError:
            continue
    return None


class CLISubprocessAdapter(PeerAdapter):
    """
    Runs subscription-authenticated CLI agents (`claude -p`, `codex exec`, `gemini -p`)
    in strictly read-only, ephemeral, recursion-free mode with `cwd=workspace_path`
    and UTF-8 stdin piping (avoiding Windows 8191-char command-line limits).
    """

    def __init__(
        self,
        peer_config: PeerConfig,
        timeout_seconds: int = 180,
        research_config: ResearchConfig | None = None,
    ) -> None:
        super().__init__(peer_config)
        self.timeout_seconds = timeout_seconds
        self.research_config = research_config

    def _provider(self) -> str:
        return (self.peer_config.cli_provider or self.peer_config.cli_executable or "claude").lower()

    def _exe_name(self) -> str:
        return self.peer_config.cli_executable or self._provider()

    def effective_model_label(self) -> str:
        """Resolve human-readable model label for doctor output, live feed, and leaderboard tracking."""
        if not is_default_model_token(self.peer_config.model):
            return self.peer_config.model.strip()
        if self._provider() == "codex":
            cfg_model = read_codex_config().get("model")
            if isinstance(cfg_model, str) and cfg_model.strip():
                return cfg_model.strip()
        return "default"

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
                "--no-session-persistence",
                "--disallowedTools",
                "mcp__*",
                *claude_deny_rules(),
                "--tools",
                tools_csv,
            ]
            if not is_default_model_token(self.peer_config.model):
                cmd.extend(["--model", self.peer_config.model.strip()])
            return cmd

        if provider == "codex":
            cmd = [
                binary_path,
                "exec",
                "--ephemeral",
                "--sandbox",
                "read-only",
                "--skip-git-repo-check",
            ]
            # Disable all configured MCP servers (always including ai-peer-council) during peer turns
            # so summoning inside ChatGPT Desktop never recursively boots MCP servers inside the peer.
            mcp_names: set[str] = {"ai-peer-council"}
            cfg_mcp = read_codex_config().get("mcp_servers")
            if isinstance(cfg_mcp, dict):
                for server_name in cfg_mcp:
                    if isinstance(server_name, str) and server_name.strip():
                        mcp_names.add(server_name.strip())
            for server_name in sorted(mcp_names):
                if re.fullmatch(r"[A-Za-z0-9_-]+", server_name):
                    cmd.extend(["-c", f"mcp_servers.{server_name}.enabled=false"])
                else:
                    escaped = server_name.replace("\\", "\\\\").replace('"', '\\"')
                    cmd.extend(["-c", f'mcp_servers."{escaped}".enabled=false'])

            if not is_default_model_token(self.peer_config.model):
                cmd.extend(["-m", self.peer_config.model.strip()])
            cmd.append("-")
            return cmd

        if provider == "gemini":
            cmd = [binary_path, "-p", ""]
            if not is_default_model_token(self.peer_config.model):
                cmd.extend(["-m", self.peer_config.model.strip()])
            return cmd

        return [binary_path]

    def _build_fallback_adapter(self) -> PeerAdapter | None:
        fb_type = (self.peer_config.fallback_adapter or "").strip().lower()
        if not fb_type:
            return None

        is_local_ollama = fb_type == "openai_compat" and "localhost" in (self.peer_config.base_url or "")
        if not is_local_ollama and not resolve_api_key(self.peer_config):
            return None

        fb_model = (
            self.peer_config.fallback_model.strip()
            if is_default_model_token(self.peer_config.model) and self.peer_config.fallback_model
            else self.peer_config.model.strip()
        )
        if not fb_model:
            return None

        fb_peer = replace(self.peer_config, adapter=fb_type, model=fb_model)
        if fb_type == "anthropic":
            from council.adapters.anthropic_api import AnthropicAdapter

            return AnthropicAdapter(fb_peer, research_config=self.research_config)
        if fb_type == "openai_compat":
            from council.adapters.openai_compat import OpenAICompatAdapter

            return OpenAICompatAdapter(fb_peer, research_config=self.research_config)
        if fb_type == "gemini":
            from council.adapters.gemini_api import GeminiAdapter

            return GeminiAdapter(fb_peer, research_config=self.research_config)
        return None

    @staticmethod
    def _check_codex_login_status(binary_path: str) -> tuple[bool, str | None]:
        """
        Fast pre-flight login check for `codex` CLI (`codex login status`).
        Returns `(is_authenticated, failure_reason_or_None)`.
        Tolerates custom wrappers or older versions that lack the `login status` subcommand.
        """
        try:
            proc = subprocess.run(
                [binary_path, "login", "status"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=3,
                env=build_clean_subprocess_env(),
            )
        except (subprocess.TimeoutExpired, OSError):
            return True, None

        combined = f"{proc.stdout or ''}\n{proc.stderr or ''}".strip()
        lower = combined.lower()
        if any(tok in lower for tok in ("unknown subcommand", "unrecognized subcommand", "invalid subcommand")):
            return True, None
        if "not logged in" in lower or "not authenticated" in lower or "logged out" in lower:
            return False, combined.splitlines()[0] if combined else "Not logged in"
        if proc.returncode != 0 and ("login" in lower or "auth" in lower):
            return False, combined.splitlines()[0] if combined else f"Exit code {proc.returncode}"
        return True, None

    async def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        workspace_path: str | None = None,
        max_words: int | None = None,
    ) -> AdapterResponse:
        binary = locate_cli_binary(self._exe_name())
        if not binary:
            fallback = self._build_fallback_adapter()
            if fallback is not None:
                return await fallback.generate(system_prompt, user_prompt, workspace_path, max_words)
            guide_hint = "docs/codex_integration.md" if self._provider() == "codex" else "docs/claude_integration.md"
            raise RuntimeError(
                f"CLI binary '{self._exe_name()}' not found for seat '{self.peer_config.seat}'. "
                f"See {guide_hint} or configure an API adapter in council.config.json."
            )

        combined_stdin = f"<SYSTEM_INSTRUCTIONS>\n{system_prompt}\n</SYSTEM_INSTRUCTIONS>\n\n{user_prompt}"
        cwd = str(Path(workspace_path).resolve()) if workspace_path and Path(workspace_path).is_dir() else None
        cmd = self._build_command(binary, has_workspace=bool(cwd))

        def _run_sync() -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                cmd,
                input=combined_stdin,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                cwd=cwd,
                timeout=self.timeout_seconds,
                env=build_clean_subprocess_env(),
            )

        try:
            proc = await asyncio.to_thread(_run_sync)
            if proc.returncode != 0:
                err_msg = (proc.stderr or proc.stdout or "").strip()[:500]
                raise RuntimeError(
                    f"CLI peer '{self.peer_config.seat}' ({binary}) exited with code {proc.returncode}: {err_msg}"
                )
            output = (proc.stdout or "").strip()
            if not output:
                err_hint = (proc.stderr or "").strip()[:300]
                suffix = f" ({err_hint})" if err_hint else ""
                raise RuntimeError(
                    f"CLI peer '{self.peer_config.seat}' ({binary}) returned empty output{suffix}"
                )
        except Exception:
            if self.peer_config.fallback_on_runtime_error:
                fallback = self._build_fallback_adapter()
                if fallback is not None:
                    return await fallback.generate(system_prompt, user_prompt, workspace_path, max_words)
            raise

        return AdapterResponse(
            peer_seat=self.peer_config.seat,
            model_id=f"{self._provider()}-cli:{self.effective_model_label()}",
            content=output,
        )

    def healthcheck(self) -> tuple[bool, str]:
        binary = locate_cli_binary(self._exe_name())
        model_label = self.effective_model_label()
        if binary:
            if self._provider() == "codex":
                logged_in, reason = self._check_codex_login_status(binary)
                if not logged_in:
                    if self.peer_config.fallback_on_runtime_error and self._build_fallback_adapter() is not None:
                        return (
                            True,
                            f"Codex CLI not signed in ({reason}), using fallback `{self.peer_config.fallback_adapter}`",
                        )
                    return (
                        False,
                        f"Codex CLI found at `{binary}` but not signed in ({reason}). "
                        "Sign in via ChatGPT Desktop or `codex login`.",
                    )
            return True, f"Ready (CLI binary found at `{binary}`, model `{model_label}`)"

        fallback = self._build_fallback_adapter()
        if fallback is not None:
            fb_model = self.peer_config.fallback_model or self.peer_config.model
            return (
                True,
                f"CLI `{self._exe_name()}` missing, using fallback `{self.peer_config.fallback_adapter}` (`{fb_model}`)",
            )
        return False, f"CLI binary `{self._exe_name()}` not found (and no fallback API key set)"
