# AI Peer Council (`ai-peer-council`)

**Author:** Ahmed Adoha ([@ahmedadoha](https://github.com/ahmedadoha))

> **Turn your favorite AI IDE or Desktop App into a structured, multi-vendor "Peer Meeting Room."**  
> Summon **Gemini**, **ChatGPT**, and **Claude** simultaneously inside **Google Antigravity**, **ChatGPT Desktop (Codex)**, **Claude Code / Desktop**, or **VS Code** — where the **active native model of whichever app you open acts as the Neutral Moderator**, convening blind initial proposals, concise fact-checked debate, and high-signal recommendations with **you (the Owner)** always in the driver's seat.

---

## Table of Contents

1. [What Is AI Peer Council?](#1-what-is-ai-peer-council)
2. [Key Benefits — Why Use a Peer Council?](#2-key-benefits--why-use-a-peer-council)
3. [How a Council Meeting Works (Lifecycle)](#3-how-a-council-meeting-works-lifecycle)
4. [Installation & Credentials Setup](#4-installation--credentials-setup)
   - [Install on Google Antigravity](#43-install-on-google-antigravity)
   - [Install on ChatGPT Desktop (Codex) & Codex CLI](#44-install-on-chatgpt-desktop-codex--codex-cli)
   - [Install on Claude Code / Claude Desktop](#45-install-on-claude-code--claude-desktop)
   - [Install on VS Code](#46-install-on-vs-code)
   - [Toggling Active / Inactive Anytime](#47-toggling-active--inactive-anytime)
5. [How to Use (Step-by-Step Example)](#5-how-to-use-step-by-step-example)
6. [Keywords, Commands & Tags Reference](#6-keywords-commands--tags-reference)
7. [Customizing Council Models & Dynamic Per-Session Overrides](#7-customizing-council-models--dynamic-per-session-overrides)
8. [Fault Tolerance, Epistemic Honesty & Nested-Host Security](#8-fault-tolerance-epistemic-honesty--nested-host-security)
9. [Repository Structure & Automated Tests](#9-repository-structure--automated-tests)
10. [Author](#10-author)

---

## 1. What Is AI Peer Council?

**AI Peer Council** is a lightweight, zero-dependency Python **Model Context Protocol (MCP) Server + Fault-Tolerant Deterministic Orchestrator + Multi-Host Plugin/Skill Bundle**. Instead of copy-pasting the same architecture doc or tough decision across three browser tabs—or watching a single AI model agree with its own blind spots—you convene independent AI models right inside whichever AI app you're working in today.

### Separation of Roles & Multi-Host Native Moderator

| Role | Who Plays It | Responsibility |
| :--- | :--- | :--- |
| **Owner** | **You** | Sets the topic (plus optional `/novote`, per-session model overrides like `/gpt o3`, or `/exclude`), confirms the clarified brief and word budget, asks follow-ups (`@Claude ...`), steers between rounds, and decides when to conclude. |
| **Moderator** | **Native Active Model of Your Host App** | Acts strictly as a **neutral Chairperson & Scribe** inside the app where you summon the council:<br>• **In Antigravity** → your active Gemini / Antigravity model<br>• **In ChatGPT Desktop (Codex)** → your active GPT model<br>• **In Claude Code / Desktop** → your active Claude model<br>• **In VS Code** → your active Copilot Agent model<br>**Never** submits competing proposals and **never** votes. |
| **Orchestrator** | **Python MCP Server (`council`)** | Enforces mechanical rules in code: parallel blind Round 1 fan-out, automatic exclusion of inactive or expired-subscription seats, exact word/turn tracking (`~80%` soft warning → `100%` hard cutoff), stance parsing, context compression, blind MVP vote validation, and SQLite scoreboard persistence. |
| **Council Peers** | **Up to 3 Independent Models** *(Default: Gemini, ChatGPT via Codex, Claude via Claude CLI)* | Fresh, isolated peer instances with **read-only access** to your active workspace files. Submit blind opening proposals, critique/co-create honestly, apply stance tags (`ENDORSE`, `CONCERN`, `BLOCK`), arbitrate facts, and vote blindly for Session MVP. |

---

## 2. Key Benefits — Why Use a Peer Council?

- **Summon Anywhere with One Shared Scoreboard:** Convene the exact same Council and persistent SQLite leaderboard (`👑 "The Boss"`, `⭐ "The Star"`) from **Google Antigravity**, **ChatGPT Desktop (Codex)**, **Claude Code**, or **VS Code**.
- **Zero-API-Cost Subscriptions Out of the Box:** Run **ChatGPT** on your existing **ChatGPT Desktop / Codex subscription** (`codex exec`) and **Claude** on your **Claude Pro / Max subscription** (`claude -p`), alongside **Gemini** on Google AI Studio (or mix Groq, OpenAI API, OpenRouter, or local Ollama anytime).
- **Dynamic Per-Session Model Overrides:** Use your ChatGPT Desktop / Codex active default model automatically, or override any seat on the fly when starting a meeting (e.g., `/gpt gpt-6.2-sol`, `/claude opus`, or *"start the council using o3 for ChatGPT"*).
- **Fault-Tolerant Auto-Exclusion (Zero Crashes on Expired Subscriptions):** If you don't renew a Claude or Codex subscription—or a model is logged out or unresponsive—the Orchestrator **automatically excludes** that inactive seat (pre-flight or mid-round), logs a clean notice in `live_exchange.md`, and finishes the session seamlessly with the remaining active models.
- **Zero Anchoring Bias (Blind Round 1A):** All active models receive the confirmed brief simultaneously in parallel (`asyncio.as_completed`) without seeing each other's answers first.
- **Honesty Over Fake Consensus + Predictable Token Cost:** Strict word caps (default `180 words/turn`, `6 exchanges/round`) plus between-round **Living Brief** compression prevent runaway loops.

---

## 3. How a Council Meeting Works (Lifecycle)

```mermaid
flowchart TD
    A["1. Owner submits topic in Antigravity, ChatGPT Desktop, Claude Code, or VS Code\n(+ optional /novote, /gpt <model>, /exclude <peer>)"] --> B["2. Phase 0 Calibration\n(Host App's Active Model = Neutral Moderator)"]
    B --> C{"Owner confirms Brief\n& Word Budget?"}
    C -- "Adjustments" --> B
    C -- "Confirmed" --> D0["3. Pre-Flight Check & Model Overrides\n(Auto-excludes any offline / logged-out seat)"]
    D0 --> D1["3a. Round 1A: Parallel Blind Proposals\n(Streams live to .council/live_exchange.md; drops unresponsive peers cleanly)"]
    D1 --> D2["3b. Interactive Peer Chat\n(Critique, tag ENDORSE/CONCERN/BLOCK + hidden secret vote)"]
    D2 --> W["Orchestrator tracks word & turn budget\n(80% soft wrap-up warning -> 100% hard stop)"]
    W --> G["4. Moderator delivers Plain-Language Owner Summary"]
    G --> H{"Owner Checkpoint (Strict Hold)"}
    H -- "Clarifying question" --> I["Moderator answers directly (NO auto-Round 2)"] --> H
    H -- "@Peer question" --> J["Named peer answers directly"] --> H
    H -- "Explicit request for Round N+1" --> K["Compress to Living Brief"] --> D2
    H -- "/vote or /end" --> V{"MVP Voting Active?"}
    V -- "Yes (default)" --> M["5a. Instant 0-Call Hidden Vote Tally -> Celebration\n+ 2 Workspace .md Files & All-Time Standings"]
    V -- "No (/novote or 1 peer)" --> N["5b. Generate Discussion .md + 2-Part Proposal/Prompt .md & Close"]
```

---

## 4. Installation & Credentials Setup

### Prerequisites
- **OS:** Windows 11 (macOS / Linux also supported via standard Python paths)
- **Python:** Python `3.11+` (tested through Python `3.15` — **zero third-party pip packages required**)
- **Git:** Installed for cloning and updates

### 4.1 Clone the Repository

```powershell
git clone https://github.com/ahmedadoha/ai-peer-council.git C:\Repos\ai-peer-council
Set-Location C:\Repos\ai-peer-council
```

### 4.2 Configure Peer Credentials (`.env` & Subscription CLIs)

1. Copy the example environment file (`.env` is gitignored so your keys are never committed):
   ```powershell
   Copy-Item .env.example .env
   notepad .env
   ```
2. Configure your council seats (matching [`council.config.json`](./council.config.json)):
   - **Gemini (Default Seat 1):** Add `GEMINI_API_KEY=...` (from Google AI Studio).
   - **ChatGPT (Default Seat 2 — ChatGPT Desktop / Codex Subscription):**
     - Automatically reuses your **ChatGPT Desktop (Codex)** subscription login (`~/.codex/auth.json`) and active default GPT model at **zero OpenAI API cost** (auto-detecting `codex.exe` from ChatGPT Desktop or the standalone installer `irm https://chatgpt.com/codex/install.ps1 | iex`).
     - *(See [codex_integration.md](./codex_integration.md) for full details, or set `GROQ_API_KEY` / `OPENAI_API_KEY` if you prefer HTTP API adapters.)*
   - **Claude (Default Seat 3 — Claude Subscription CLI):**
     - Uses your existing **Claude Pro / Max subscription** at zero API cost via Anthropic's standalone CLI:
       ```powershell
       irm https://claude.ai/install.ps1 | iex
       & "$env:USERPROFILE\.local\bin\claude.exe" auth login
       ```
       *(See [claude_integration.md](./claude_integration.md) for full details.)*
   - *(Note: You don't even need all 3 subscriptions active at all times—any unrenewed or inactive seat is automatically excluded when a session runs!)*

3. Check the health of all configured seats:
   ```powershell
   python -m council doctor
   ```

---

### 4.3 Install on Google Antigravity

```powershell
python C:\Repos\ai-peer-council\install.py --antigravity
```

- **What it installs:** Creates `~/.gemini/config/plugins/ai-peer-council/` containing `plugin.json`, `mcp_config.json`, Neutral Moderator guardrails (`rules/AGENTS.md`), and the Phase 0–4 workflow skill (`skills/multi-agent-council/SKILL.md`).
- **Start a new chat** in Antigravity (in **any** workspace folder) and ask to convene the council — your active Antigravity model acts as Moderator.

### 4.4 Install on ChatGPT Desktop (Codex) & Codex CLI

```powershell
python C:\Repos\ai-peer-council\install.py --codex
```

- **What it installs:** Safely registers `[mcp_servers.ai-peer-council]` in `~/.codex/config.toml` (backing up to `config.toml.bak`, validating TOML via Python's `tomllib`, and setting `tool_timeout_sec = 600` for multi-turn council rounds) and installs the Neutral Moderator skill in `~/.agents/skills/multi-agent-council/SKILL.md` and `~/.codex/skills/multi-agent-council/SKILL.md`.
- **Restart ChatGPT Desktop** (or open a new **Work / Codex** thread in your project folder) and ask to convene the council (or mention `$multi-agent-council`) — your active GPT model in ChatGPT Desktop acts as Moderator.

### 4.5 Install on Claude Code / Claude Desktop

```powershell
python C:\Repos\ai-peer-council\install.py --claude
```

- **What it installs:** Registers the `ai-peer-council` stdio MCP server in `~/.claude.json` and installs `~/.claude/skills/multi-agent-council/SKILL.md` (backing up `~/.claude.json` to `.bak` first).
- Open Claude Code in any project directory and ask to summon the council — your active Claude model acts as Moderator.

### 4.6 Install on VS Code

```powershell
python C:\Repos\ai-peer-council\install.py --vscode
```

- **What it installs:** Registers `ai-peer-council` in `%APPDATA%\Code\User\mcp.json` (backing up to `.bak` first) and adds the `/council` slash prompt at `%APPDATA%\Code\User\prompts\council.prompt.md`.
- In VS Code Copilot Chat (**Agent Mode**), type **`/council`** followed by your topic.

> **Install Everywhere at Once:** Run `python C:\Repos\ai-peer-council\install.py --all` to configure Antigravity, ChatGPT Desktop (Codex), Claude Code, and VS Code in one command.

---

### 4.7 Toggling Active / Inactive Anytime

You can enable or disable the plugin either inside each app's UI or from PowerShell:

- **In Antigravity UI:** **Settings / Plugins** → toggle `ai-peer-council` ON/OFF (or `agy plugin disable ai-peer-council`).
- **In ChatGPT Desktop (Codex):** **Settings → Plugins → MCPs** (or run `/mcp` in Codex CLI).
- **In Claude Code:** Run `/mcp` to manage connected MCP servers.
- **In VS Code:** Open **MCP: List Servers** from the Command Palette (`Ctrl+Shift+P`) → click **Stop / Start**.
- **Via Unified PowerShell Script:**
  ```powershell
  python C:\Repos\ai-peer-council\install.py --status            # Check status across all 4 hosts
  python C:\Repos\ai-peer-council\install.py --disable           # Disable everywhere
  python C:\Repos\ai-peer-council\install.py --enable            # Re-enable everywhere
  python C:\Repos\ai-peer-council\install.py --disable --codex   # Disable in ChatGPT Desktop only
  ```

---

## 5. How to Use (Step-by-Step Example)

1. **Open any project workspace** in **Antigravity**, **ChatGPT Desktop (Codex)**, **Claude Code**, or **VS Code** and prompt:
   > *"Convene the council to review `AI_Project_Management_Initial_Architecture_Brief.md` and recommend the simplest reliable MVP stack."*  
   > *(Optional: add `/gpt gpt-6.2-sol` or *"use opus for Claude"* to override models for this session, `/exclude claude` to skip a seat, or `/novote` to skip MVP voting.)*
2. **Confirm Calibration (Phase 0):** The Host Moderator (your app's active native model) presents a crisp **Enhanced Problem Brief** + **Communication Budget** (e.g., `180 words/turn`, `6 exchanges/round`). Reply *"Confirmed"* (or tweak constraints).
3. **Live-Streamed Round 1 Execution (Phases 1A & 1B):**
   - Open `<active_workspace>/.council/live_exchange.md` in a side pane to watch every peer's response appear live the instant each model finishes speaking (`0` extra Moderator tokens).
   - **Blind Round 1A:** Gemini, ChatGPT (Codex), and Claude inspect your workspace files in parallel (`asyncio.as_completed`) and submit independent proposals with zero cross-visibility. Any inactive/expired seat is automatically excluded with a clean notice.
   - **Interactive Round 1B:** Active peers critique, verify file citations, adopt better ideas, tag their stance (`ENDORSE`, `CONCERN`, or `BLOCK`), and submit a stripped secret ballot (`HiddenVote` + `WinQuote`) while context is hot.
4. **Review the Plain-Language Owner Report & Ask Questions (Phase 2):** The Moderator translates the technical exchange into a clear, plain-English **Owner Summary**. Round 2 **never** starts automatically:
   - Ask any clarifying question → **Moderator answers directly and waits**.
   - Ask a specific peer: `@ChatGPT why did you prefer SQLite over Postgres?` → **ChatGPT answers directly**.
   - Explicitly request **Round 2** (*"Run round 2 with constraint X"*) → Orchestrator compresses prior turns into a compact **Living Brief** and runs focused refinement.
5. **Conclude, Instant Vote Tally & Two-Part Deliverables (Phase 4):**
   - Type **`/vote`** or **`/end`**.
   - Unless `/novote` was set (or `<2` peers were active), the Orchestrator **instantly tallies** the secret in-round ballots (`0` extra LLM calls) and displays the winner's 1-sentence celebration + **All-Time Council Standings** (`👑 "The Boss"`, `⭐ "The Star"`).
   - Two clean Markdown files are saved in your **active workspace** (`<workspace>/.council/`, never inside `ai-peer-council`):
     1. **`<topic>-discussion.md`** — Formatted reference transcript of the entire peer exchange.
     2. **`<topic>-proposal-and-prompt.md`** — **Part 1:** Plain-language Owner Summary & Rationale; **Part 2:** Ready-to-run AI Implementation Prompt (including details & risks).

---

## 6. Keywords, Commands & Tags Reference

### Owner Chat Commands

| Keyword / Syntax | Where to Use It | Effect |
| :--- | :--- | :--- |
| **`/gpt <model>`**<br>**`/claude <model>`**<br>**`/gemini <model>`**<br>**`/model <Seat>=<model>`** | Opening prompt *(or ask Moderator naturally)* | Overrides that seat's model for this session only (e.g., `/gpt gpt-6.2-sol`, `/claude opus`, `/model ChatGPT=o3`). |
| **`/exclude <Peer>`** *(or `/skip <Peer>`)* | Opening prompt *(or ask Moderator naturally)* | Excludes one or more seats for this session (e.g., `/exclude claude` or `/skip codex,claude`). |
| **`/novote`** | Anywhere in your opening prompt | Runs in pure collaborative mode — omits MVP rubric and skips Phase 4 voting & scoreboard. |
| **`@Gemini <question>`**<br>**`@ChatGPT <question>`**<br>**`@Claude <question>`** | After any Round Report | Routes your question directly to that specific Council Peer (`@gpt`, `@codex`, `@openai`, `@sonnet`, `@opus` aliases also work). |
| **`/vote`** or **`/end`** | When ready to close the meeting | Instantly tallies secret MVP ballots (if enabled), generates the two workspace `.md` deliverables, and displays standings. |
| **`/ai_winner <Peer>`** *(or `"the winner is <Peer>"`)* | At closing or after a tie | Directly awards or overrides the Session MVP trophy (or breaks a tie). |
| **`$multi-agent-council`** | ChatGPT Desktop (Codex) / Codex CLI | Explicitly activates the Neutral Moderator skill in Codex. |
| **`/council`** | VS Code Copilot Chat | Loads the Neutral Moderator prompt workflow in VS Code Agent Mode. |

### Peer Stance & Epistemic Tags (Enforced by Orchestrator)

| Tag | Meaning |
| :--- | :--- |
| **`Stance: ENDORSE`** | Peer endorses the emerging collective recommendation. |
| **`Stance: CONCERN`** | Peer agrees overall, but records a specific caveat or risk for the Owner. |
| **`Stance: BLOCK`** | Peer flags an unacceptable flaw; deterministically records Majority vs. Minority positions if unresolved by round cutoff. |
| **`per <file>:<line>`** | Inline citation to a verified file/line or source inspected via read-only tools. |
| **`[Assumed]`** | Marks an unchecked factual claim so assumptions never masquerade as verified facts. |
| **`[Needs Verification: ...]`** | Flags an external web fact for the Host Moderator to verify using web search between rounds. |

### CLI Utility Commands (`C:\Repos\ai-peer-council`)

| Command | Description |
| :--- | :--- |
| `python -m council doctor` | Verifies config syntax, API keys, CLI binaries (`codex`, `claude`), and Codex sign-in status across all active seats. |
| `python -m council scoreboard` | Prints the All-Time Council Standings & Champion Titles table in PowerShell. |
| `python -m council mcp` | Starts the JSON-RPC 2.0 Stdio MCP server (invoked automatically by host apps). |

---

## 7. Customizing Council Models & Dynamic Per-Session Overrides

You control the default roster via [`council.config.json`](./council.config.json) (or create a gitignored `council.local.json` for personal machine overrides):

- **Hot-Reloaded Every Session:** Edit `council.config.json` at any time — **no IDE or MCP server restart required**.
- **Automatic Default Model for Codex (`"model": ""`):** Leaving `"model": ""` on the `ChatGPT` Codex seat automatically uses whichever GPT model is currently selected in your ChatGPT Desktop / `~/.codex/config.toml`—while still allowing one-off overrides via `/gpt <model>` or `peer_overrides` at kickoff.
- **Dual-Level Leaderboard Continuity:** Wins are tracked both by **Seat** (`Gemini`, `ChatGPT`, `Claude`) and by **Exact Model ID** (`gemini-3.1-pro-preview`, `codex-cli:gpt-6.2-sol`, `claude-cli:sonnet`), so upgrading model versions never resets your standings.

### Default [`council.config.json`](./council.config.json)

```json
{
  "default_budget": {
    "max_words_per_turn": 180,
    "max_exchanges_per_round": 6,
    "max_words_per_round": 1200,
    "soft_warning_ratio": 0.8
  },
  "peers": [
    {
      "seat": "Gemini",
      "adapter": "gemini",
      "model": "gemini-3.1-pro-preview",
      "api_key_env": "GEMINI_API_KEY"
    },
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
      "api_key_env": "GROQ_API_KEY"
    },
    {
      "seat": "Claude",
      "adapter": "cli",
      "cli_provider": "claude",
      "cli_executable": "claude",
      "model": "sonnet",
      "read_only_tools": ["Read", "Glob", "Grep"],
      "fallback_adapter": "anthropic",
      "fallback_on_runtime_error": false,
      "api_key_env": "ANTHROPIC_API_KEY"
    }
  ]
}
```

Other supported `adapter` configurations:
- **Groq Free (`gpt-oss-120b`):** `"adapter": "openai_compat"`, `"base_url": "https://api.groq.com/openai/v1"`, `"model": "openai/gpt-oss-120b"`, `"api_key_env": "GROQ_API_KEY"`
- **OpenAI API Direct:** `"adapter": "openai_compat"`, `"base_url": "https://api.openai.com/v1"`, `"model": "gpt-4.1"`, `"api_key_env": "OPENAI_API_KEY"`
- **OpenRouter (Any Model):** `"adapter": "openai_compat"`, `"base_url": "https://openrouter.ai/api/v1"`, `"model": "deepseek/deepseek-r1"`, `"api_key_env": "OPENROUTER_API_KEY"`
- **Local Ollama (Offline):** `"adapter": "openai_compat"`, `"base_url": "http://localhost:11434/v1"`, `"model": "qwen3:32b"` *(no API key needed)*
- **Anthropic API Direct:** `"adapter": "anthropic"`, `"model": "claude-sonnet-4-20250514"`, `"api_key_env": "ANTHROPIC_API_KEY"`

---

## 8. Fault Tolerance, Epistemic Honesty & Nested-Host Security

- **Automatic Exclusion of Inactive or Expired-Subscription Models:** If you don't renew your Claude or ChatGPT/Codex subscription—or a peer times out or isn't logged in—`CouncilOrchestrator` automatically excludes that unresponsive seat (both during pre-flight healthchecks and mid-round), logs a `⚠️ <Seat> excluded` alert to `live_exchange.md`, and completes the meeting cleanly with the remaining 2 (or 1) active models.
- **Nested-Host Subprocess Isolation:**
  - When summoned *inside* **Claude Code**, `CLISubprocessAdapter` automatically strips `CLAUDECODE` / `CLAUDE_CODE_ENTRYPOINT` and passes `--no-session-persistence --disallowedTools "mcp__*"` so the isolated `claude -p` peer never hits Claude's nested-session guard or loads recursive MCP tools.
  - When summoned *inside* **ChatGPT Desktop (Codex)**, `CLISubprocessAdapter` runs `codex exec --ephemeral --sandbox read-only --skip-git-repo-check` and disables configured MCP servers (`-c mcp_servers.<name>.enabled=false`) for that single peer invocation so `ai-peer-council` is never loaded recursively and Desktop chat history stays uncluttered.
- **Strict Read-Only Sandbox (`council/research.py`):** HTTP API peers receive only three path-jailed read-only tools (`list_workspace_files`, `read_workspace_file`, `search_workspace_text`), while CLI peers execute in read-only mode (`--tools Read,Glob,Grep` for Claude; `--sandbox read-only` for Codex).
- **Automatic Secret Hiding & Anti-Deference Isolation:** `.env`, keys/certs, and `council.local.json` are hidden from peer workspace tools, and all-time standings are never injected into Round 1 prompts.

---

## 9. Repository Structure & Automated Tests

```text
ai-peer-council/
├── README.md                          # Main documentation & multi-host setup guide
├── MULTI_AGENT_COUNCIL_CONCEPT.md     # Core philosophy, roles & protocol specification
├── IMPLEMENTATION_PLAN.md             # Phased implementation log (Phases 1–5)
├── codex_integration.md               # ChatGPT Desktop (Codex) peer + host guide
├── claude_integration.md              # Claude subscription CLI guide
├── council.config.json                # Hot-reloaded 3-peer model roster & budgets
├── .env.example                       # API key template
├── install.py                         # 4-host installer & toggler (Antigravity, Codex, Claude, VS Code)
├── council/                           # Core Python package (stdlib-only)
│   ├── __main__.py                    # CLI (`doctor`, `scoreboard`, `mcp`)
│   ├── orchestrator.py                # Fault-tolerant Phase 0–4 state machine & model overrides
│   ├── mcp_server.py                  # JSON-RPC 2.0 Stdio MCP server (9 tools)
│   ├── formatting.py                  # Live exchange stream & 2-part Markdown exporters
│   ├── prompts.py                     # Epistemic, stance, & hidden ballot prompt builders
│   ├── budget.py                      # Word/turn counter (~80% warning & 100% stop)
│   ├── compression.py                 # Living Brief + Open Questions compressor
│   ├── voting.py                      # Convergence, hidden ballot parser, & MVP tallying
│   ├── commands.py                    # /novote, /vote, /end, /ai_winner, /gpt, /exclude, @Peer parser
│   ├── research.py                    # Path-jailed read-only workspace tools
│   ├── ledger.py                      # SQLite scoreboard & session persistence
│   └── adapters/                      # Gemini, OpenAI-compat, Anthropic, CLI (Claude/Codex), & Mock
├── integrations/                      # Antigravity, ChatGPT Desktop (Codex), Claude Code, & VS Code bundles
└── tests/                             # Automated unit, sandbox, CLI, fault-tolerance, installer, & E2E tests
```

Run the full automated test suite anytime:

```powershell
python -m unittest discover -s tests -v
```

---

## 10. Author

Created and maintained by **Ahmed Adoha** ([@ahmedadoha](https://github.com/ahmedadoha)).
