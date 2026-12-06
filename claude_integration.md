# Claude Subscription Integration Guide (`ai-peer-council`)

This guide explains how to connect **Claude** to the Multi-Agent Council on **Windows 11 Pro** using your existing **Claude Pro / Max subscription** (zero Anthropic API billing required), and how to use Claude both as a **Council Peer** and as a **Host Moderator**.

---

## 1. Why a Standalone CLI Install Is Needed

On your PC, **Claude Desktop** is installed via the Microsoft Store (`WindowsApps\Claude_*`), and your Claude Code profile already exists at `C:\Users\ahmed\.claude\`.

- **Claude Desktop (`Claude.exe`)** is the graphical app for *you* chatting interactively.
- **Claude Code CLI (`claude`)** is Anthropic's lightweight command-line binary that allows our Python Orchestrator to invoke Claude in the background (`claude -p "..."`) using your **existing Claude subscription** and giving it **read-only access** to whichever workspace folder you have open.

Because it shares the exact same `C:\Users\ahmed\.claude\` credentials folder, installing the CLI **reuses your existing subscription login**.

---

## 2. Step-by-Step Setup (Windows 11 PowerShell)

### Step 1 — Install the Native Windows Claude CLI (No Node.js Needed)
Open **PowerShell** and run Anthropic's official native installer:

```powershell
irm https://claude.ai/install.ps1 | iex
```

This installs `claude.exe` into `$env:USERPROFILE\.local\bin\claude.exe`.

### Step 2 — Ensure `.local\bin` Is on Your User `PATH`
Close and reopen PowerShell, then test:

```powershell
claude --version
```

If PowerShell says `claude is not recognized`, add `.local\bin` permanently to your Windows User `PATH` and reload it in your current window:

```powershell
$binPath = "$env:USERPROFILE\.local\bin"
$currentUserPath = [Environment]::GetEnvironmentVariable("Path", "User")
if ($currentUserPath -notlike "*$binPath*") {
    [Environment]::SetEnvironmentVariable("Path", "$currentUserPath;$binPath", "User")
}
$env:Path = "$env:Path;$binPath"
claude --version
```

### Step 3 — Verify Subscription Authentication
Because `C:\Users\ahmed\.claude\` already exists from Claude Code, authentication should already be active. Test a single non-interactive turn:

```powershell
claude -p "Reply with the single word: READY"
```

- If it replies `READY`, your subscription is connected and ready for the Council!
- If it asks you to sign in, run `claude` interactively once, select **Claude account with subscription**, complete browser sign-in, and type `/exit`.

---

## 3. How `council.config.json` Uses Your Subscription

In `C:\Repos\ai-peer-council\council.config.json`, the **Claude** council seat is pre-configured to use the `"cli"` adapter out of the box:

```json
{
  "seat": "Claude",
  "adapter": "cli",
  "cli_provider": "claude",
  "model": "sonnet",
  "cli_executable": "claude",
  "read_only_tools": ["Read", "Glob", "Grep"]
}
```

### How Workspace Access & Safety Work Automatically
1. Whenever you start a Council meeting in **Antigravity**, **Claude Code Desktop**, or **VS Code**, the Moderator passes your current project's `workspace_path` to the Orchestrator.
2. When calling Claude, the Orchestrator runs `claude -p` with:
   - Working directory (`cwd`) set to that `workspace_path`.
   - Tools restricted strictly to **read-only** (`Read,Glob,Grep`) so Claude can inspect and cite project files (`per config.py:42`) during Council rounds without ever editing or deleting files on its own.
3. You can change `"model"` anytime in `council.config.json` (for example `"sonnet"` or `"opus"`) and the very next Council session picks it up immediately with no restart.

> **Optional Fallback to API Key:** If you ever want to switch Claude to an API key temporarily, just change `"adapter": "cli"` to `"adapter": "anthropic"` (or `"openai_compat"` for OpenRouter) in `council.config.json`.

---

## 4. Using Claude Desktop / Claude Code as the Host Moderator

Once Phase 4 (`install.py`) is run:

```powershell
python C:\Repos\ai-peer-council\install.py --claude
```

- It registers the `ai-peer-council` MCP server in `C:\Users\ahmed\.claude.json` and installs the Moderator skill into `C:\Users\ahmed\.claude\skills\multi-agent-council\SKILL.md`.
- Inside **Claude Code / Claude Desktop**, you can summon the Council in any workspace folder just like in Antigravity, and toggle the MCP server ON/OFF anytime via `/mcp` (or `python C:\Repos\ai-peer-council\install.py --disable --claude`).

---

## 5. Quick Health Check

Once the Council package is installed, you can verify Claude CLI discovery and connectivity at any time from PowerShell:

```powershell
python -m council doctor
```
