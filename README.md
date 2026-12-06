# AI Peer Council (`ai-peer-council`)

A structured, chat-native **Multi-Agent Council** where three independent AI models (**Gemini**, **ChatGPT**, and **Claude**) collaborate as equal peers — starting with parallel blind proposals, debating concisely with explicit epistemic & convergence tags, arbitrating workspace facts, and holding blind Session MVP votes — right inside **Antigravity**, **Claude Code / Desktop**, or **VS Code**.

---

## Key Features

- **Blind Round 1A → Interactive Peer Chat (1B):** Eliminates early-speaker anchoring via parallel blind initial proposals (`asyncio.gather`), then transitions into short iterative refinement.
- **Neutral Host Moderator:** Your active IDE chat AI acts strictly as Chairperson & Scribe (clarifies the brief, proposes the budget, delivers Round Reports, and never competes or votes).
- **Mechanical Budget Enforcement:** Tracks exact word and turn counts, injecting an **~80% soft wrap-up warning** and enforcing a **100% hard stop**.
- **Fact-Grounded Workspace Access:** Every peer receives **read-only access** to whichever project folder you currently have open (`workspace_path`), citing verified files (`per file.py:42`) or marking unchecked claims `[Assumed]`.
- **Organic Convergence, Deadlock Voting & Blind MVP Leaderboard:** Tracks `ENDORSE` / `CONCERN` / `BLOCK` stances, runs Deadlock Votes only when needed, validates blind MVP votes (no self-voting, 1-sentence justification, 1-sentence winner celebration), and maintains an Owner-only SQLite leaderboard (`👑 "The Boss"`, `⭐ "The Star"`).
- **Hot-Reloaded Model Roster (`council.config.json`):** Swap models or switch between HTTP APIs and subscription CLIs anytime with zero server restart.

---

## Quick Start (Windows 11 PowerShell)

### 1. Configure Credentials
- **Claude (Subscription CLI — Default):** Uses your Claude Pro/Max subscription via the standalone `claude` CLI. See [claude_integration.md](./claude_integration.md) (run `claude auth login` once if not yet signed in).
- **Gemini & ChatGPT (API Keys or OpenRouter):** Copy `.env.example` to `.env` and set your keys:
  ```powershell
  Copy-Item .env.example .env
  notepad .env
  ```
  *(Tip: You can also route both Gemini and ChatGPT through a single `OPENROUTER_API_KEY` by setting `"adapter": "openai_compat"` and `"base_url": "https://openrouter.ai/api/v1"` in `council.config.json`.)*

### 2. Verify Peer Connectivity
```powershell
python -m council doctor
```

### 3. Install & Enable Across Antigravity, Claude Code, and VS Code
```powershell
python install.py --all
python install.py --status
```

Toggle active/inactive at any time via IDE UI switches or CLI:
```powershell
python install.py --disable          # Disable in all 3 hosts
python install.py --enable           # Re-enable in all 3 hosts
python install.py --disable --vscode # Toggle a single host
```

---

## Customizing Council Models (`council.config.json`)

Edit `council.config.json` (or create a gitignored `council.local.json`) at any time — changes apply automatically on the very next session:

```json
{
  "peers": [
    { "seat": "Gemini",  "adapter": "gemini",        "model": "gemini-2.5-pro", "api_key_env": "GEMINI_API_KEY" },
    { "seat": "ChatGPT", "adapter": "openai_compat", "model": "gpt-4.1",        "api_key_env": "OPENAI_API_KEY" },
    { "seat": "Claude",  "adapter": "cli",           "cli_provider": "claude",  "cli_executable": "claude", "model": "sonnet" }
  ]
}
```

---

## Owner Controls Cheat Sheet

| Action | How You Do It in Chat | What Happens |
| :--- | :--- | :--- |
| **Summon the Council** | *"Convene the council on [topic]"* (or `/council` in VS Code) | Moderator clarifies brief → proposes budget → runs Blind Round 1 after your OK |
| **Pure collaborative mode** | Include `/novote` in your opening prompt | Skips MVP rubric and Phase 4 voting |
| **Ask general follow-up** | Ask without naming a model | Neutral Moderator answers |
| **Ask a specific peer** | `@Claude why did you flag that risk?` | Target peer answers directly |
| **Run next round** | Share steering remarks + ask for Round 2 | Compresses state into Living Brief and runs Round *N+1* |
| **Conclude & Vote** | Type `/vote` or `/end` | Runs blind MVP vote, 1-line winner celebration, and shows All-Time Standings |
| **Override / Break Tie** | `/ai_winner ChatGPT` or *"the winner is ..."* | Directly awards the session trophy |

---

## Running Tests
```powershell
python -m unittest discover -s tests -v
```
