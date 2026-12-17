# AI Peer Council

[![tests](https://github.com/ahmedadoha/ai-peer-council/actions/workflows/tests.yml/badge.svg)](https://github.com/ahmedadoha/ai-peer-council/actions/workflows/tests.yml) [![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](./LICENSE)

**Ask Gemini, ChatGPT and Claude the same question from inside your AI app. They answer separately, debate briefly, and you get a written recommendation plus a prompt you can hand to your coding AI.**

Works inside **Claude Code**, **ChatGPT Desktop (Codex)**, **Google Antigravity** and **VS Code (Copilot Agent Mode)**. Pure Python 3.11+, no extra packages.

> Created by Ahmed Adoha ([@ahmedadoha](https://github.com/ahmedadoha))

---

## Why use it?

One AI model tends to agree with its own blind spots. Copy-pasting the same question into three browser tabs is slow and messy. AI Peer Council runs that comparison for you, inside the app you already use:

- **No copying:** each model writes its first answer *before* seeing the others.
- **Honest disagreement:** each model ends with `ENDORSE`, `CONCERN` or `BLOCK`. If they don't agree, you see the majority view *and* the minority view. Nothing is smoothed over.
- **Short and predictable:** word and turn limits (default 180 words per turn, 6 turns per round) keep sessions focused.
- **Useful output:** two Markdown files land in your project: the full discussion, and a summary plus a ready-to-run implementation prompt.
- **Uses your subscriptions:** ChatGPT and Claude run through their official CLIs on your existing subscriptions, so there's no extra API billing (normal subscription limits still apply). Gemini uses a free or paid Google AI Studio key.

---

## What a session looks like

Example: you open your project in Claude Code and type:

> *Convene the council to review `architecture.md` and recommend the simplest reliable MVP stack.*

1. **Clarify.** Your app's own model acts as a neutral **moderator**. It restates your question as a short brief and proposes a word budget with an estimate of model calls and time (for example "up to 13 model calls, about 6 min"). You reply *"Confirmed"* or adjust it.
2. **Blind answers.** Gemini, ChatGPT and Claude read your project files (read-only) and each write a proposal at the same time, without seeing the others.
3. **Short debate.** They take turns: critique, adopt better ideas, and tag their stance. You can watch it live: open `.council/live_exchange.md` in a side tab (see [Watching a session live](#watching-a-session-live)).
4. **Plain summary.** The moderator gives you a plain-English summary: the recommendation, why, and the trade-offs. Nothing more runs until you say so.
5. **Your call.** Ask a follow-up (`@Claude why not Postgres?`), request another round, or type `/end`.
6. **Files saved** in `<your project>/.council/`:
   - `<topic>-discussion.md`: the full exchange, with actual calls and words per model
   - `<topic>-proposal-and-prompt.md`: Part 1 is the summary for you; Part 2 is a prompt for your next coding AI

```mermaid
flowchart LR
    A[Your question] --> B[Moderator clarifies<br/>you confirm]
    B --> C[Blind answers<br/>in parallel]
    C --> D[Short debate<br/>+ stances]
    D --> E[Plain summary]
    E -->|follow-up or<br/>new round| D
    E -->|/end| F[2 Markdown files<br/>+ optional MVP vote]
```

**See the output:** [`examples/sqlite-vs-postgres/`](./examples/sqlite-vs-postgres/) has the two files from a sample session ([discussion](./examples/sqlite-vs-postgres/sqlite-vs-postgres-discussion.md), [recommendation + prompt](./examples/sqlite-vs-postgres/sqlite-vs-postgres-proposal-and-prompt.md)). The replies in that sample are scripted by the `demo` command; the structure is exactly what a real session writes.

### Who does what

| Role | Who | Job |
| :--- | :--- | :--- |
| **Owner** | You | Ask the question, confirm the brief, steer, decide when to stop. |
| **Moderator** | Your host app's model (e.g. Claude inside Claude Code) | Clarifies, summarizes, routes your questions. Never proposes and never votes. Its name is shown at the top of the session files, with a note when it shares a vendor with one of the peers. |
| **Peers** | Up to 3 models (default: Gemini, ChatGPT, Claude) | Propose, debate, tag stances, and optionally vote for a session MVP. |
| **Orchestrator** | This Python MCP server | Runs the rounds, enforces limits, drops unavailable models, saves results. |

---

## Quick start

### Requirements

- Python **3.11+** and Git
- At least **one** peer you can use (all three is best):
  - **Gemini:** an API key from [Google AI Studio](https://aistudio.google.com/)
  - **ChatGPT:** ChatGPT Desktop or the Codex CLI, signed in (see [codex_integration.md](./docs/codex_integration.md))
  - **Claude:** the Claude Code CLI, signed in with a Pro/Max plan (see [claude_integration.md](./docs/claude_integration.md))

A peer that isn't set up is simply skipped, so you can start with one or two.

### 1. Clone and add your keys

**macOS / Linux**

```bash
git clone https://github.com/ahmedadoha/ai-peer-council.git
cd ai-peer-council
cp .env.example .env    # then edit .env and fill in only the keys you use
```

**Windows (PowerShell)**

```powershell
git clone https://github.com/ahmedadoha/ai-peer-council.git
cd ai-peer-council
Copy-Item .env.example .env    # then edit .env and fill in only the keys you use
```

`.env` is gitignored, so your keys are never committed.

**Want to see it first?** After cloning, run `python -m council demo`. It needs no keys and takes a few seconds. It plays a scripted session through the real engine and prints the two result files, so you can see what you would get.

### 2. Check which peers are ready

```bash
python -m council doctor
```

Example output (shortened):

```text
Configured Council Peers:
  [OK]      Gemini     (adapter=gemini  model=gemini-3.1-pro-preview) -> Ready
  [MISSING] ChatGPT    (adapter=cli     model=default) -> CLI binary `codex` not found
  [OK]      Claude     (adapter=cli     model=sonnet) -> Ready
```

### 3. Install into your AI app

Run from the repo folder (use `python3` on macOS/Linux if `python` isn't found):

| App | Command | Then |
| :--- | :--- | :--- |
| Claude Code | `python install.py --claude` | Open Claude Code in any project and ask it to *convene the council*. |
| ChatGPT Desktop / Codex | `python install.py --codex` | Restart the app, then ask to *convene the council* (or use `$multi-agent-council`). |
| Google Antigravity | `python install.py --antigravity` | Start a new chat and ask to *convene the council*. |
| VS Code (Copilot Agent Mode) | `python install.py --vscode` | Type `/council <your topic>`. *Currently Windows only, see [#4](https://github.com/ahmedadoha/ai-peer-council/issues/4).* |
| All of the above | `python install.py --all` | |

The installer backs up every config file it changes (`.bak`).

---

## Using it

### Commands you can type in chat

| Command | When | What it does |
| :--- | :--- | :--- |
| `/gpt <model>`, `/claude <model>`, `/gemini <model>`, `/model <Seat>=<model>` | In your opening prompt | Use a different model for this session only (e.g. `/claude opus`). |
| `/exclude <peer>` or `/skip <peer>` | In your opening prompt | Leave a peer out this time (e.g. `/exclude claude`). |
| `/role <peer>=<role>` | In your opening prompt | Give a seat a viewpoint this time (e.g. `/role claude=skeptic`). Roles: `skeptic`, `security`, `cost`, `builder`. |
| `/novote` | In your opening prompt | Collaborative mode, no MVP vote or scoreboard. |
| `@Gemini`, `@ChatGPT`, `@Claude <question>` | After a summary | Ask one peer directly. Aliases like `@gpt`, `@codex`, `@opus` also work. |
| *"Run round 2 with constraint X"* | After a summary | Starts another round. Rounds never start on their own. |
| `/vote` or `/end` | When done | Tallies the MVP vote (if enabled), saves both files, shows standings. |
| `/ai_winner <peer>` | At the end | Pick or override the MVP yourself (also breaks ties). |

You can also just say these things in plain words, for example *"use opus for Claude and skip Gemini"*.

### Stance and evidence tags (written by the peers)

| Tag | Meaning |
| :--- | :--- |
| `Stance: ENDORSE` | Agrees with the current recommendation. |
| `Stance: CONCERN` | Agrees overall, but flags a risk. |
| `Stance: BLOCK` | Sees a serious flaw. If it isn't resolved, majority and minority views are both recorded. |
| `per <file>:<line>` | A fact checked against your project files. |
| `[Assumed]` | A claim the peer did not verify. |
| `[Needs Verification: ...]` | Something the moderator should check on the web. |

### Terminal commands

| Command | What it does |
| :--- | :--- |
| `python -m council demo` | Runs a full scripted session with **no keys or CLIs** and shows the files a real session creates. Add `--out <folder>` to choose where they go. |
| `python -m council doctor` | Checks config, keys, CLIs and sign-in status. |
| `python -m council scoreboard` | Shows all-time MVP standings. |
| `python -m council mcp` | Starts the MCP server (your app does this automatically). |
| `python install.py --status` / `--disable` / `--enable` | Shows or toggles the plugin in all apps (add `--codex`, `--claude`, etc. for one app). |

---

## Configuration

Peers and limits live in [`council.config.json`](./council.config.json). Changes apply to the next session, with no restart needed. For personal settings, create `council.local.json` (gitignored).

```json
{
  "default_budget": { "max_words_per_turn": 180, "max_exchanges_per_round": 6, "max_words_per_round": 1200 },
  "peers": [
    { "seat": "Gemini",  "adapter": "gemini", "model": "gemini-3.1-pro-preview", "api_key_env": "GEMINI_API_KEY" },
    { "seat": "ChatGPT", "adapter": "cli", "cli_provider": "codex",  "model": "" },
    { "seat": "Claude",  "adapter": "cli", "cli_provider": "claude", "model": "sonnet" }
  ]
}
```

- `"model": ""` on the ChatGPT seat means *use whatever model is selected in ChatGPT Desktop / Codex*.
- The scoreboard tracks wins by seat *and* by exact model, so upgrading a model doesn't reset history.

### Roles and one-model councils

A seat can have an optional `"role"` that adds one line to its prompt, so the model argues from that angle. Built-in roles are `skeptic`, `security`, `cost` and `builder`; any other text is used as written (e.g. `"role": "accessibility reviewer"`). Roles also work next to normal vendor seats.

**Only one subscription?** Copy [`council.config.single-model.example.json`](./council.config.single-model.example.json) to `council.local.json`. It turns the three vendor seats off and adds three Claude seats (Builder, Skeptic, Security) that run on the same model. Or do nothing: when only one model is available, the moderator offers to split it into role seats for you. All seats share one model, so the debate is about perspective, not independent vendors.

**Other peer types** (set `adapter` and the fields shown):

| Provider | Settings |
| :--- | :--- |
| Groq (free tier) | `"adapter": "openai_compat"`, `"base_url": "https://api.groq.com/openai/v1"`, `"model": "openai/gpt-oss-120b"`, `"api_key_env": "GROQ_API_KEY"` |
| OpenAI API | `"adapter": "openai_compat"`, `"base_url": "https://api.openai.com/v1"`, `"model": "gpt-4.1"`, `"api_key_env": "OPENAI_API_KEY"` |
| OpenRouter | `"adapter": "openai_compat"`, `"base_url": "https://openrouter.ai/api/v1"`, `"model": "deepseek/deepseek-r1"`, `"api_key_env": "OPENROUTER_API_KEY"` |
| Ollama (local, offline) | `"adapter": "openai_compat"`, `"base_url": "http://localhost:11434/v1"`, `"model": "qwen3:32b"` |
| Anthropic API | `"adapter": "anthropic"`, `"model": "claude-sonnet-4-20250514"`, `"api_key_env": "ANTHROPIC_API_KEY"` |

---

## Watching a session live

A round can take a few minutes, because each model is a separate call. To see what is going on:

1. **Open `.council/live_exchange.md` in a side tab.** It is written as each model finishes, so it reads like a live chat. Its **Status** line near the top says who is working right now (for example *"turn 3/6: Claude is replying…"*) and when it last changed.
2. **Your app may also show progress.** The council sends short progress messages ("Gemini proposed (1/3)"). Whether and how they appear depends on your host app.
3. Your moderator is asked to tell you about the live file before a round starts.

If a host cuts off long tool calls, call `council_run_round_1_blind` and then `council_run_interactive_chat` separately: each is shorter than the combined `council_run_round_1`. If your editor does not refresh the file by itself, reopen it or use *File > Revert File*.

---

## Security and privacy

- **Read-only.** Peers can read your project files but cannot change them. API peers get three read-only tools locked to your project folder. Claude runs with `Read, Glob, Grep` only, and Codex runs with `--sandbox read-only`.
- **Secret files.** `.env*`, `*.pem`, `*.key`, `*.pfx`, `*.p12`, `id_rsa`/`id_ed25519`, `credentials.json`, `.npmrc`, `.pypirc`, `*.tfvars`, `secrets.*`, `council.local.json` and the `.ssh/`, `.aws/`, `.gnupg/` folders are hidden from API peers and denied to the Claude CLI peer. **The ChatGPT (Codex) CLI has no per-file deny option**, so it can still read them: the council warns you at session start (and in `python -m council doctor`) when it finds such files, and you can drop that seat with `/exclude ChatGPT`.
- **Your files go to the providers.** Anything a peer reads is sent to that model's company (Google, OpenAI, Anthropic), under your account's terms.
- **Session files are git-ignored.** The council creates `.council/.gitignore` (containing `*`) so transcripts are never committed by accident. Delete that file if you want to commit them.
- **No recursion.** When peers run inside Claude Code or Codex, MCP tools are turned off for them, so the council can't call itself.

---

## Troubleshooting

| Symptom | What to do |
| :--- | :--- |
| A peer says `[MISSING]` in `doctor` | Add its key to `.env`, or install and sign in to its CLI. |
| A peer was "excluded" during a session | It wasn't signed in, timed out or returned nothing. The session continues with the others. Run `doctor`. |
| Nothing happens for minutes | A round can take several minutes with CLI peers. Open `.council/live_exchange.md`: its Status line shows who is working. See [Watching a session live](#watching-a-session-live). |
| `/council` missing in VS Code on macOS/Linux | Known bug [#4](https://github.com/ahmedadoha/ai-peer-council/issues/4). |

---

## Project layout and tests

```text
docs/               Setup guides, protocol concept and implementation log
examples/           Sample session output
council/            Python package: orchestrator, MCP server, prompts, voting, ledger, adapters
integrations/       Skill / prompt files for Claude Code, Codex, Antigravity and VS Code
tests/              Unit, sandbox, installer and end-to-end tests
install.py          Installer and on/off switch for all four apps
council.config.json Peers and limits
```

Run the tests (no keys needed):

```bash
python -m unittest discover -s tests -v
```

More detail: [concept and protocol](./docs/MULTI_AGENT_COUNCIL_CONCEPT.md) · [implementation log](./docs/IMPLEMENTATION_PLAN.md) · [Claude setup](./docs/claude_integration.md) · [Codex setup](./docs/codex_integration.md)

---

## Roadmap

The full ranked list is in [#21](https://github.com/ahmedadoha/ai-peer-council/issues/21). Top items:

1. Role-based seats and single-model councils ([#15](https://github.com/ahmedadoha/ai-peer-council/issues/15))
2. Session presets ([#16](https://github.com/ahmedadoha/ai-peer-council/issues/16)) and session history ([#18](https://github.com/ahmedadoha/ai-peer-council/issues/18))

Ideas and bug reports are welcome. Please [open an issue](https://github.com/ahmedadoha/ai-peer-council/issues).

---

## License

[MIT](./LICENSE)
