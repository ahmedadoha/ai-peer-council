# Claude Subscription Integration Guide (`ai-peer-council`)

This guide explains how **Claude** connects to the Multi-Agent Council on your **Windows 11 Pro** PC using your existing **Claude Pro / Max subscription** (zero Anthropic API billing required).

---

## Status on Your PC

- [x] **Claude CLI Installed:** `C:\Users\ahmed\.local\bin\claude.exe` (`v2.1.337`) is already installed and automatically detected by `python -m council doctor` (even without changing system `PATH`).
- [x] **Claude Code MCP & Skill Registered:** Active in `C:\Users\ahmed\.claude.json` and `C:\Users\ahmed\.claude\skills\multi-agent-council\SKILL.md`.
- [x] **One-Time Subscription Sign-In Completed:** Verified live with `claude-cli:sonnet` reading workspace files in parallel Round 1 smoke test.

---

## One-Time Subscription Login (10 Seconds)

Open PowerShell and run:

```powershell
& "$env:USERPROFILE\.local\bin\claude.exe" auth login
```

1. Your browser will open — sign in with your **Claude Pro / Max subscription** account.
2. Verify it works headlessly:
   ```powershell
   "Reply with READY" | & "$env:USERPROFILE\.local\bin\claude.exe" -p --output-format text --tools "Read,Glob,Grep" --model sonnet
   ```
   Once it prints `READY`, Claude is 100% live as a Council Peer using your subscription!

*(Optional: If you also want `claude` available directly by name in any PowerShell window, add `$env:USERPROFILE\.local\bin` to your User `PATH`.)*

---

## How `council.config.json` Uses Your Subscription

In `C:\Repos\ai-peer-council\council.config.json`, the **Claude** council seat is pre-configured to use `"adapter": "cli"`:

```json
{
  "seat": "Claude",
  "display_name": "Claude",
  "adapter": "cli",
  "cli_provider": "claude",
  "cli_executable": "claude",
  "model": "sonnet",
  "read_only_tools": ["Read", "Glob", "Grep"],
  "fallback_adapter": "anthropic",
  "api_key_env": "ANTHROPIC_API_KEY",
  "enabled": true
}
```

- Every time a Council meeting starts, `CLISubprocessAdapter` runs `claude.exe` in your active `workspace_path` with **strictly read-only tools** (`Read,Glob,Grep`), `--no-session-persistence`, and `--disallowedTools "mcp__*"` (plus `CLAUDECODE` automatically unset in the child process so summoning the council *inside* **Claude Code** works with zero nested-session conflicts).
- **Per-Session Model Override:** Switch `"model"` between `"sonnet"` and `"opus"` anytime in `council.config.json`, or override on the fly for a single session by asking the Moderator (*"use opus for Claude"*) or adding `/claude opus` in your opening prompt.
- **Automatic Exclusion If Subscription Expires:** If your Claude subscription is inactive or `claude.exe` fails to respond (and `fallback_on_runtime_error` is `false`), the Orchestrator automatically excludes the `Claude` seat for that session and continues smoothly with your remaining active council models (`Gemini` + `ChatGPT`).

