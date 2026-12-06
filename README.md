# AI Peer Council (`ai-peer-council`)

**Author:** Ahmed Adoha ([@ahmedadoha](https://github.com/ahmedadoha))

> **Turn your favorite AI IDE chat into a structured, multi-vendor "Peer Meeting Room."**  
> Summon **Gemini**, **ChatGPT**, and **Claude** simultaneously inside **Google Antigravity**, **Claude Code / Desktop**, or **VS Code** — starting with independent blind proposals, debating concisely with strict fact-checking and word budgets, and converging on high-signal recommendations with **you (the Owner)** always in the driver's seat.

---

## Table of Contents

1. [What Is AI Peer Council?](#1-what-is-ai-peer-council)
2. [Key Benefits — Why Use a Peer Council?](#2-key-benefits--why-use-a-peer-council)
3. [How a Council Meeting Works (Lifecycle)](#3-how-a-council-meeting-works-lifecycle)
4. [Installation & Credentials Setup](#4-installation--credentials-setup)
   - [Install on Google Antigravity](#43-install-on-google-antigravity)
   - [Install on Claude Code / Claude Desktop](#44-install-on-claude-code--claude-desktop)
   - [Install on VS Code](#45-install-on-vs-code)
   - [Toggling Active / Inactive Anytime](#46-toggling-active--inactive-anytime)
5. [How to Use (Step-by-Step Example)](#5-how-to-use-step-by-step-example)
6. [Keywords, Commands & Tags Reference](#6-keywords-commands--tags-reference)
7. [Customizing Council Models (`council.config.json`)](#7-customizing-council-models-councilconfigjson)
8. [Workspace Access, Epistemic Honesty & Security](#8-workspace-access-epistemic-honesty--security)
9. [Repository Structure & Automated Tests](#9-repository-structure--automated-tests)
10. [Author](#10-author)

---

## 1. What Is AI Peer Council?

**AI Peer Council** is a lightweight, zero-dependency Python **Model Context Protocol (MCP) Server + Deterministic Orchestrator + Multi-IDE Plugin Bundle**. Instead of copy-pasting the same architecture doc or tough decision across three browser tabs—or watching a single AI model agree with its own blind spots—you convene three independent AI models right inside your daily chat UI.

### Separation of Roles

| Role | Who Plays It | Responsibility |
| :--- | :--- | :--- |
| **Owner** | **You** | Sets the topic, confirms the clarified brief and word budget, asks follow-ups (`@Claude ...`), steers between rounds, and decides when to conclude. |
| **Moderator** | **Your Active Chat AI** *(Antigravity, Claude Code, or VS Code)* | Acts strictly as a **neutral Chairperson & Scribe**. Clarifies ambiguities upfront, proposes budget limits, delivers concise 4-part Round Reports, and answers general questions. **Never** submits competing proposals and **never** votes. |
| **Orchestrator** | **Python MCP Server (`council`)** | Enforces mechanical rules in code: parallel blind Round 1 fan-out, exact word/turn tracking (`~80%` soft warning → `100%` hard cutoff), stance parsing, context compression, deadlock ballots, blind MVP vote validation, and SQLite scoreboard persistence. |
| **Council Peers** | **3 Independent Models** *(Default: Gemini, ChatGPT, Claude)* | Fresh, equal peer instances with **read-only access** to your active workspace files. Submit blind opening proposals, critique/co-create honestly, apply stance tags (`ENDORSE`, `CONCERN`, `BLOCK`), arbitrate facts, and vote blindly for Session MVP. |

---

## 2. Key Benefits — Why Use a Peer Council?

- **Zero Anchoring Bias (Blind Round 1A):** All 3 models receive the confirmed brief simultaneously in parallel (`asyncio.gather`) without seeing each other's answers first—guaranteeing genuinely independent initial thinking.
- **Honesty Over Fake Consensus or Pointless Debate:** Peers are instructed to prioritize *your* best outcome—adopting a stronger peer idea openly when persuaded, or flagging a real flaw with `CONCERN` / `BLOCK` without manufacturing artificial conflict.
- **Fact-Grounded Workspace Inspection:** Every peer automatically gets **strictly read-only access** to whichever workspace folder you have open (`workspace_path`), citing real files inline (`per config.py:42`) or labeling unchecked claims `[Assumed]`.
- **Predictable, Low-Token Cost:** Mechanical word caps (default `180 words/turn`, `6 exchanges/round`) plus between-round **Living Brief** context compression prevent runaway agent loops and bloated transcripts.
- **Works Across All Your IDEs with One Shared Scoreboard:** Use the exact same Council and persistent SQLite leaderboard (`👑 "The Boss"`, `⭐ "The Star"`) whether you're working in **Antigravity**, **Claude Code**, or **VS Code**.
- **Mix API Keys, Free Tiers & Existing Subscriptions:** Run Claude on your flat-rate **Claude Pro/Max subscription CLI**, Gemini on Google AI Studio, and ChatGPT on Groq Free (`openai/gpt-oss-120b`), OpenRouter, OpenAI API, or local Ollama—editable anytime in a single JSON file.

---

## 3. How a Council Meeting Works (Lifecycle)

```mermaid
flowchart TD
    A["1. Owner submits topic (+ optional /novote)"] --> B["2. Phase 0 Calibration (Neutral Moderator)"]
    B --> C{"Owner confirms Brief\n& Word Budget?"}
    C -- "Adjustments" --> B
    C -- "Confirmed" --> D1["3a. Round 1A: Parallel Blind Proposals\n(Streams each model live to .council/live_exchange.md)"]
    D1 --> D2["3b. Interactive Peer Chat\n(Critique, tag ENDORSE/CONCERN/BLOCK + hidden secret vote)"]
    D2 --> W["Orchestrator tracks word & turn budget\n(80% soft wrap-up warning -> 100% hard stop)"]
    W --> G["4. Moderator delivers Plain-Language Owner Summary"]
    G --> H{"Owner Checkpoint (Strict Hold)"}
    H -- "Clarifying question" --> I["Moderator answers directly (NO auto-Round 2)"] --> H
    H -- "@Peer question" --> J["Named peer answers directly"] --> H
    H -- "Explicit request for Round N+1" --> K["Compress to Living Brief"] --> D2
    H -- "/vote or /end" --> V{"MVP Voting Active?"}
    V -- "Yes (default)" --> M["5a. Instant 0-Call Hidden Vote Tally -> Celebration\n+ 2 Workspace .md Files & All-Time Standings"]
    V -- "No (/novote)" --> N["5b. Generate Discussion .md + 2-Part Proposal/Prompt .md & Close"]
```

---

## 4. Installation & Credentials Setup

### Prerequisites
- **OS:** Windows 11 (macOS / Linux also supported via standard Python paths)
- **Python:** Python `3.11+` (tested through Python `3.15` — **zero third-party pip packages or Node.js required**)
- **Git:** Installed for cloning and updates

### 4.1 Clone the Repository

```powershell
git clone https://github.com/ahmedadoha/ai-peer-council.git C:\Repos\ai-peer-council
Set-Location C:\Repos\ai-peer-council
```

### 4.2 Configure Peer Credentials (`.env` & Optional Subscription CLIs)

1. Copy the example environment file (`.env` is gitignored so your keys are never committed):
   ```powershell
   Copy-Item .env.example .env
   notepad .env
   ```
2. Fill in the credentials matching your chosen adapters in `council.config.json`:
   - **Gemini (Default Seat 1):** Add `GEMINI_API_KEY=...` (from Google AI Studio).
   - **ChatGPT / OpenAI-Compatible (Default Seat 2):**
     - **Free option (Groq):** Add `GROQ_API_KEY=...` (uses `openai/gpt-oss-120b` out of the box).
     - **OpenAI / OpenRouter:** Or set `OPENAI_API_KEY=...` / `OPENROUTER_API_KEY=...` and adjust `base_url` + `model` in `council.config.json`.
   - **Claude (Default Seat 3 — Subscription CLI):**
     - Uses your existing **Claude Pro / Max subscription** at zero API cost via Anthropic's standalone CLI:
       ```powershell
       irm https://claude.ai/install.ps1 | iex
       & "$env:USERPROFILE\.local\bin\claude.exe" auth login
       ```
       *(See [claude_integration.md](./claude_integration.md) for full details, or set `ANTHROPIC_API_KEY` if you prefer API billing.)*

3. Verify all 3 council seats report `[OK]`:
   ```powershell
   python -m council doctor
   ```

---

### 4.3 Install on Google Antigravity

```powershell
python C:\Repos\ai-peer-council\install.py --antigravity
```

- **What it installs:** Creates `~/.gemini/config/plugins/ai-peer-council/` containing `plugin.json`, `mcp_config.json`, Neutral Moderator guardrails (`rules/AGENTS.md`), and the Phase 0–4 workflow skill (`skills/multi-agent-council/SKILL.md`).
- **Start a new chat** in Antigravity (in **any** workspace folder) and ask to convene the council.

### 4.4 Install on Claude Code / Claude Desktop

```powershell
python C:\Repos\ai-peer-council\install.py --claude
```

- **What it installs:** Registers the `ai-peer-council` stdio MCP server in `~/.claude.json` and installs `~/.claude/skills/multi-agent-council/SKILL.md` (automatically backing up `~/.claude.json` to `~/.claude.json.bak` first).
- Open Claude Code in any project directory and ask to summon the council.

### 4.5 Install on VS Code

```powershell
python C:\Repos\ai-peer-council\install.py --vscode
```

- **What it installs:** Registers `ai-peer-council` in `%APPDATA%\Code\User\mcp.json` (backing up to `.bak` first) and adds the `/council` slash prompt at `%APPDATA%\Code\User\prompts\council.prompt.md`.
- In VS Code Copilot Chat (**Agent Mode**), type **`/council`** followed by your topic (or ask naturally to convene the council).

> **Install Everywhere at Once:** Run `python C:\Repos\ai-peer-council\install.py --all` to configure Antigravity, Claude Code, and VS Code in one command.

---

### 4.6 Toggling Active / Inactive Anytime

You can enable or disable the plugin either inside each IDE's UI or from PowerShell:

- **In Antigravity UI:** **Settings / Plugins** → toggle `ai-peer-council` ON/OFF (or `agy plugin disable ai-peer-council`).
- **In Claude Code:** Run `/mcp` to manage connected MCP servers.
- **In VS Code:** Open **MCP: List Servers** from the Command Palette (`Ctrl+Shift+P`) → click **Stop / Start**.
- **Via Unified PowerShell Script:**
  ```powershell
  python C:\Repos\ai-peer-council\install.py --status            # Check status in all 3 IDEs
  python C:\Repos\ai-peer-council\install.py --disable           # Disable everywhere
  python C:\Repos\ai-peer-council\install.py --enable            # Re-enable everywhere
  python C:\Repos\ai-peer-council\install.py --disable --vscode  # Disable in VS Code only
  ```

---

## 5. How to Use (Step-by-Step Example)

1. **Open any project workspace** in Antigravity, Claude Code, or VS Code and prompt:
   > *"Convene the council to review `AI_Project_Management_Initial_Architecture_Brief.md` and recommend the simplest reliable MVP stack."*  
   > *(Add `/novote` anywhere in that prompt if you want a pure collaborative session with no MVP trophy vote.)*
2. **Confirm Calibration (Phase 0):** The Host Moderator presents a crisp **Enhanced Problem Brief** + **Communication Budget** (e.g., `180 words/turn`, `6 exchanges/round`). Reply *"Confirmed"* (or tweak constraints).
3. **Live-Streamed Round 1 Execution (Phases 1A & 1B):**
   - Open `<active_workspace>/.council/live_exchange.md` in a side pane to watch every peer's response appear live the instant each model finishes speaking (`0` extra Moderator tokens).
   - **Blind Round 1A:** Gemini, ChatGPT, and Claude inspect your workspace files in parallel (`asyncio.as_completed`) and submit independent proposals with zero cross-visibility.
   - **Interactive Round 1B:** Peers critique, verify file citations, adopt better ideas, tag their stance (`ENDORSE`, `CONCERN`, or `BLOCK`), and submit a stripped secret ballot (`HiddenVote` + `WinQuote`) while context is hot.
4. **Review the Plain-Language Owner Report & Ask Questions (Phase 2):** The Moderator translates the technical exchange into a clear, plain-English **Owner Summary** (*Recommended Decision*, *Why / Simple Rationale*, *Key Trade-offs & Stances*). Round 2 **never** starts automatically:
   - Ask any clarifying question → **Moderator answers directly and waits**.
   - Ask a specific peer: `@Claude why did you prefer SQLite over Postgres?` → **Claude answers directly**.
   - Explicitly request **Round 2** (*"Run round 2 with constraint X"*) → Orchestrator compresses prior turns into a compact **Living Brief** and runs focused refinement.
5. **Conclude, Instant Vote Tally & Two-Part Deliverables (Phase 4):**
   - Type **`/vote`** or **`/end`**.
   - Unless `/novote` was set, the Orchestrator **instantly tallies** the secret in-round ballots (`0` extra LLM calls) and displays the winner's 1-sentence celebration + **All-Time Council Standings** (`👑 "The Boss"`, `⭐ "The Star"`).
   - Two clean Markdown files are saved in your **active workspace** (`<workspace>/.council/`, never inside `ai-peer-council`):
     1. **`<topic>-discussion.md`** — Well-formatted reference transcript of the entire peer exchange.
     2. **`<topic>-proposal-and-prompt.md`** — **Part 1:** Plain-language Owner Summary & Rationale; **Part 2:** Ready-to-run AI Implementation Prompt (including details & risks) so you can simply tell the next coding AI: *"Follow the instructions in this file."*

---

## 6. Keywords, Commands & Tags Reference

### Owner Chat Commands

| Keyword / Syntax | Where to Use It | Effect |
| :--- | :--- | :--- |
| **`/novote`** | Anywhere in your opening prompt | Runs in pure collaborative mode — omits MVP rubric and skips Phase 4 voting & scoreboard. |
| **`@Gemini <question>`**<br>**`@ChatGPT <question>`**<br>**`@Claude <question>`** | After any Round Report | Routes your question directly to that specific Council Peer (`@gpt`, `@openai`, `@sonnet`, `@opus` aliases also work). |
| **`/vote`** or **`/end`** | When ready to close the meeting | Instantly tallies secret MVP ballots (if enabled), generates the two workspace `.md` deliverables, and displays standings. |
| **`/ai_winner <Peer>`** *(or `"the winner is <Peer>"`)* | At closing or after a `1–1–1` tie | Directly awards or overrides the Session MVP trophy (or breaks a 3-way tie). |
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
| `python -m council doctor` | Verifies config syntax, API keys, and CLI binaries across all active seats. |
| `python -m council scoreboard` | Prints the All-Time Council Standings & Champion Titles table in PowerShell. |
| `python -m council mcp` | Starts the JSON-RPC 2.0 Stdio MCP server (invoked automatically by IDEs). |

---

## 7. Customizing Council Models (`council.config.json`)

You control which models participate via [`council.config.json`](./council.config.json) (or create a gitignored `council.local.json` for personal machine overrides).

- **Hot-Reloaded Every Session:** Edit `council.config.json` at any time — **no IDE or MCP server restart required**. The very next `council_start_session` call loads your new model roster automatically.
- **Dual-Level Leaderboard Continuity:** Wins are tracked both by **Seat** (`Gemini`, `ChatGPT`, `Claude`) and by **Exact Model ID** (`gemini-3.1-pro-preview`, `openai/gpt-oss-120b`, `claude-cli:sonnet`), so upgrading model versions never resets your standings.

### Supported Adapter Examples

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
      "adapter": "openai_compat",
      "model": "openai/gpt-oss-120b",
      "base_url": "https://api.groq.com/openai/v1",
      "api_key_env": "GROQ_API_KEY"
    },
    {
      "seat": "Claude",
      "adapter": "cli",
      "cli_provider": "claude",
      "cli_executable": "claude",
      "model": "sonnet",
      "read_only_tools": ["Read", "Glob", "Grep"]
    }
  ]
}
```

Other supported `adapter` configurations:
- **OpenAI Direct:** `"adapter": "openai_compat"`, `"base_url": "https://api.openai.com/v1"`, `"model": "gpt-4.1"`, `"api_key_env": "OPENAI_API_KEY"`
- **OpenRouter (Any Model):** `"adapter": "openai_compat"`, `"base_url": "https://openrouter.ai/api/v1"`, `"model": "deepseek/deepseek-r1"`, `"api_key_env": "OPENROUTER_API_KEY"`
- **Local Ollama (Offline):** `"adapter": "openai_compat"`, `"base_url": "http://localhost:11434/v1"`, `"model": "qwen3:32b"` *(no API key needed)*
- **Anthropic API Direct:** `"adapter": "anthropic"`, `"model": "claude-sonnet-4-20250514"`, `"api_key_env": "ANTHROPIC_API_KEY"`
- **OpenAI Codex Subscription CLI:** `"adapter": "cli"`, `"cli_provider": "codex"`, `"cli_executable": "codex"`, `"model": "o3"`

---

## 8. Workspace Access, Epistemic Honesty & Security

- **Strict Read-Only Sandbox (`council/research.py`):** HTTP API peers receive only three read-only tools (`list_workspace_files`, `read_workspace_file`, `search_workspace_text`) path-jailed via `Path.is_relative_to(workspace_path)`. Any `../` path traversal outside the workspace is blocked.
- **Automatic Secret Hiding:** Sensitive files (`.env`, `.env.*`, `*.pem`, `*.key`, `*.pfx`, `council.local.json`) are hidden from file listings, blocked from reads, and skipped during text searches.
- **Read-Only CLI Execution:** Subscription CLI peers run with write/bash tools disabled (`--tools Read,Glob,Grep` for Claude; `--sandbox read-only` for Codex).
- **Anti-Deference Leaderboard Isolation:** All-time standings and titles (`👑 "The Boss"`, `⭐ "The Star"`) are stored locally in `data/council_ledger.db` and **never** injected into Round 1 prompts, ensuring past winners receive zero unfair deference in new meetings.

---

## 9. Repository Structure & Automated Tests

```text
ai-peer-council/
├── README.md                          # Documentation & setup guide
├── MULTI_AGENT_COUNCIL_CONCEPT.md     # Core philosophy & protocol specification
├── IMPLEMENTATION_PLAN.md             # Completed implementation checklist
├── claude_integration.md              # Claude subscription CLI guide
├── council.config.json                # Hot-reloaded 3-peer model roster & budgets
├── .env.example                       # API key template
├── install.py                         # Cross-IDE installer & enable/disable toggler
├── council/                           # Core Python package (stdlib-only)
│   ├── __main__.py                    # CLI (`doctor`, `scoreboard`, `mcp`)
│   ├── orchestrator.py                # Phase 0–4 state machine, live stream, & Round 2 gate
│   ├── mcp_server.py                  # JSON-RPC 2.0 Stdio MCP server (9 tools)
│   ├── formatting.py                  # Live exchange stream & 2-part Markdown exporters
│   ├── prompts.py                     # Epistemic, stance, & hidden ballot prompt builders
│   ├── budget.py                      # Word/turn counter (~80% warning & 100% stop)
│   ├── compression.py                 # Living Brief + Open Questions compressor
│   ├── voting.py                      # Convergence, hidden ballot parser, & MVP tallying
│   ├── commands.py                    # /novote, /vote, /end, /ai_winner, @Peer parser
│   ├── research.py                    # Path-jailed read-only workspace tools
│   ├── ledger.py                      # SQLite scoreboard & session persistence
│   └── adapters/                      # Gemini, OpenAI-compat, Anthropic, CLI, & Mock
├── integrations/                      # Antigravity, Claude Code, & VS Code bundles
└── tests/                             # 27 unit, sandbox, E2E, & stdio MCP tests
```

Run the full automated test suite anytime:

```powershell
python -m unittest discover -s tests -v
```

---

## 10. Author

Created and maintained by **Ahmed Adoha** ([@ahmedadoha](https://github.com/ahmedadoha)).
