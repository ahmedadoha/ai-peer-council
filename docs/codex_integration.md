# ChatGPT Desktop (Codex) Subscription Integration Guide (`ai-peer-council`)

This guide explains how **ChatGPT Desktop (Codex)** connects to **AI Peer Council** on **Windows 11** (and macOS/Linux) in **both roles** using your existing **ChatGPT subscription** (zero per-token OpenAI API billing required):

1. **As a Council Peer (`ChatGPT` Seat):** Runs real GPT models headlessly via `codex exec` in strictly read-only, ephemeral mode using your ChatGPT Desktop sign-in.
2. **As a Council Host (`install.py --codex`):** Lets you summon the full Multi-Agent Council *inside* the ChatGPT Desktop app (where your active GPT model in the app acts as the **Neutral Moderator**).

---

## 1. How Authentication Sharing Works

OpenAI's **ChatGPT Desktop (Codex)** app and the **Codex CLI (`codex.exe`)** share the exact same local login cache (`%USERPROFILE%\.codex\auth.json` / Windows credential store) and configuration (`%USERPROFILE%\.codex\config.toml`):

- If you are already signed into **ChatGPT Desktop (Codex)**, `codex.exe` reuses your ChatGPT subscription session automatically.
- `ai-peer-council` automatically detects `codex.exe` across:
  - `PATH`
  - `%LOCALAPPDATA%\OpenAI\Codex\bin\*\codex.exe` *(native binary unpacked by the **ChatGPT Desktop** app on Windows)*
  - `%LOCALAPPDATA%\Programs\OpenAI\Codex\bin\codex.exe` *(OpenAI's standalone Windows CLI installer)*
  - `%APPDATA%\npm\codex.cmd` and `~/.local/bin/codex(.exe)`

### Quick Verification (10 Seconds in PowerShell)

1. Pull the latest repo changes and run the healthcheck:
   ```powershell
   Set-Location C:\Repos\ai-peer-council
   git pull
   python -m council doctor
   ```
2. If `python -m council doctor` reports `[OK] ChatGPT (adapter=cli ...)`, you are **100% ready**—no extra CLI install needed!
3. *(Only if your Microsoft Store package keeps its binary locked inside `WindowsApps`):* Run OpenAI's official 1-line standalone CLI installer in PowerShell (it automatically picks up your existing ChatGPT Desktop login):
   ```powershell
   powershell -ExecutionPolicy ByPass -c "irm https://chatgpt.com/codex/install.ps1 | iex"
   codex login status
   ```
   *(If `codex login status` says not logged in, run `codex login` once to complete browser sign-in with your ChatGPT account.)*

---

## 2. Summoning the Council *Inside* ChatGPT Desktop (Codex)

Run the unified installer to register the `ai-peer-council` MCP server and Neutral Moderator skill across **Antigravity**, **ChatGPT Desktop (Codex)**, **Claude Code**, and **VS Code**:

```powershell
python C:\Repos\ai-peer-council\install.py --all
# Or target ChatGPT Desktop (Codex) specifically:
python C:\Repos\ai-peer-council\install.py --codex
```

What `install.py --codex` configures:
- Adds `[mcp_servers.ai-peer-council]` to `%USERPROFILE%\.codex\config.toml` (backing up to `config.toml.bak` first and validating with Python `tomllib`), with `tool_timeout_sec = 600` so multi-turn council rounds never time out.
- Installs the `multi-agent-council` Moderator skill to `%USERPROFILE%\.agents\skills\multi-agent-council\SKILL.md` and `%USERPROFILE%\.codex\skills\multi-agent-council\SKILL.md`.
- **Restart ChatGPT Desktop** (or open a new **Work / Codex** thread in your project folder) and prompt:
  > *"Convene the council to review this architecture and recommend the cleanest design."*  
  > *(Or invoke `$multi-agent-council` / `@multi-agent-council` directly.)*

When summoned inside ChatGPT Desktop, **your active GPT model in the app acts as the Neutral Moderator**, while spawning fresh, isolated peer sessions for `Gemini`, `ChatGPT`, and `Claude` underneath (with recursive MCP loading automatically disabled inside peer calls).

---

## 3. Default Model vs. Per-Session Model Overrides

In [`council.config.json`](../council.config.json), the `ChatGPT` seat uses `"model": ""` by default:

```json
{
  "seat": "ChatGPT",
  "display_name": "ChatGPT (Codex)",
  "adapter": "cli",
  "cli_provider": "codex",
  "cli_executable": "codex",
  "model": "",
  "fallback_adapter": "openai_compat",
  "fallback_model": "openai/gpt-oss-120b",
  "fallback_on_runtime_error": false,
  "base_url": "https://api.groq.com/openai/v1",
  "api_key_env": "GROQ_API_KEY",
  "enabled": true
}
```

- **Default Behavior (`"model": ""`):** Automatically uses whichever default GPT model is currently selected in your ChatGPT Desktop / `~/.codex/config.toml`.
- **Override Any Model On the Fly When Starting a Session:**
  - **Natural language:** *"Convene the council and use `gpt-6.2-sol` for ChatGPT (and `opus` for Claude)."*
  - **Inline slash shorthand:** Include `/gpt <model>`, `/claude <model>`, `/gemini <model>`, or `/model ChatGPT=<model>` anywhere in your opening topic:
    > *"Convene the council to review `auth.py` /gpt gpt-6.2-sol /claude opus"*

---

## 4. Automatic Exclusion If Subscription Expires or a Peer Doesn't Respond

- `fallback_on_runtime_error` is `false` by default: if `codex.exe` (or `claude.exe`) is installed on your PC and stops responding because you didn't renew that subscription (or hit a plan limit / logged out), **the council will NOT crash and will NOT silently impersonate the seat**.
- Instead, the Orchestrator **automatically excludes** the inactive seat (either pre-flight or mid-round), logs a `⚠️ ChatGPT excluded from this session (...)` notice in `.council/live_exchange.md`, and completes the meeting seamlessly with the remaining active models (e.g., `Gemini` + `Claude`, or even a single active peer).
- You can also manually skip any seat for a single meeting with `/exclude codex` or `/exclude claude`.
