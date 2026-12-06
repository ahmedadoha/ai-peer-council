# Implementation Plan: Multi-Agent Council (`ai-peer-council`)

Implements the system specified in [MULTI_AGENT_COUNCIL_CONCEPT.md](file:///C:/Repos/ai-peer-council/MULTI_AGENT_COUNCIL_CONCEPT.md) as a chat-native, multi-host **MCP Server + Python Orchestrator + Plugin/Skill bundle** that works across **Antigravity**, **Claude Code / Claude Desktop**, and **VS Code** from any workspace.

> **Status Legend:** `- [x]` Done | `- [/]` Ongoing | `- [ ]` Pending

---

## 0. Discovery & Architecture Planning

- [x] Review requirements in `MULTI_AGENT_COUNCIL_CONCEPT.md` (roles, phases 0–4, epistemic rules, budget rules, voting, scoreboard).
- [x] Audit local Windows 11 environment (`Python 3.15.2`, `git`, `agy`, Claude Desktop/Code `~/.claude`, and VS Code `%APPDATA%\Code\User\mcp.json` verified).
- [x] Verify customization/MCP schemas for Antigravity, Claude Code/Desktop, and VS Code.
- [x] Draft initial architecture and phased implementation plan (`IMPLEMENTATION_PLAN.md`).
- [x] **Decision 1 Confirmed:** Support **both** HTTP REST API adapters and CLI subprocess adapters (`claude` subscription CLI default for Claude; see `claude_integration.md`).
- [x] **Decision 2 Confirmed:** **Hybrid Research Arbitration** — dynamic `workspace_path` gives both CLI and HTTP API peers read-only access to the active chat workspace, while external web lookups are arbitrated by the Host Moderator.
- [x] **Decision 3 Confirmed:** Repository named `ai-peer-council` at `C:\Repos\ai-peer-council`, synced to GitHub, with toggleable global installation across **Antigravity + Claude Code Desktop + VS Code**.

---

## 1. Repository Layout (`C:\Repos\ai-peer-council`)

```text
C:\Repos\ai-peer-council\
├── README.md                             # Setup, multi-IDE toggle guide, owner cheat sheet
├── MULTI_AGENT_COUNCIL_CONCEPT.md        # Core concept & protocol specification
├── IMPLEMENTATION_PLAN.md                # Live implementation checklist
├── claude_integration.md                 # Step-by-step Claude subscription CLI setup guide
├── .gitignore                            # Excludes .env, council.local.json, data/, __pycache__/
├── .env.example                          # API key placeholders
├── council.config.json                   # Default 3-peer roster (hot-reloaded every session)
├── install.py                            # Cross-IDE installer & toggler (--antigravity, --claude, --vscode)
├── council\                              # Python Orchestrator package
│   ├── __init__.py
│   ├── __main__.py                       # CLI entry: `python -m council doctor | status | mcp`
│   ├── config.py                         # Hot-reloads council.config.json + council.local.json + .env
│   ├── models.py                         # Dataclasses: Session, Round, Turn, Stance, Vote, LivingBrief
│   ├── commands.py                       # Deterministic parser: /novote, /vote, /end, /ai_winner, @Model
│   ├── budget.py                         # Word & turn counter, ~80% soft-warning & 100% hard-stop
│   ├── prompts.py                        # Phase 1A/1B/3/4 prompts, epistemic rules, MVP rubric
│   ├── compression.py                    # Living Brief + Open Questions state compressor
│   ├── voting.py                         # Deadlock vote + blind MVP vote + tie/override rules
│   ├── ledger.py                         # SQLite scoreboard (by seat & model ID) + MD session archive
│   ├── research.py                       # Read-only file/search tools bound dynamically to `workspace_path`
│   ├── orchestrator.py                   # Core state machine coordinating all phases & parallel fan-out
│   ├── adapters\
│   │   ├── __init__.py
│   │   ├── base.py                       # PeerAdapter protocol (generate, healthcheck)
│   │   ├── openai_compat.py              # OpenAI / OpenRouter / FreeLLMAPI / Ollama HTTP REST + tool loop
│   │   ├── anthropic_api.py              # Anthropic Messages HTTP REST + tool loop
│   │   ├── gemini_api.py                 # Google Gemini HTTP REST + tool loop
│   │   ├── cli_subprocess.py             # CLI wrapper (`claude -p`, `codex exec`, `gemini -p`)
│   │   └── mock.py                       # Deterministic mock peers for offline tests
│   └── mcp_server.py                     # Stdio JSON-RPC 2.0 MCP Server
├── integrations\                         # Host-specific plugin/prompt templates installed by `install.py`
├── data\                                 # Runtime storage (gitignored; single shared scoreboard)
└── tests\                                # Unit, sandbox, E2E, and MCP protocol tests
```

---

## 2. Phased Implementation Checklist

### Phase 1 — Core Domain, Config, Budget, Commands & Ledger (COMPLETED)
- [x] Initialize `C:\Repos\ai-peer-council`, `.gitignore`, `.env.example`, `claude_integration.md`, and default `council.config.json`.
- [x] Create `council/__init__.py` and `council/models.py` (Session, Round, Turn, Stance, Vote, BudgetConfig, LivingBrief).
- [x] Implement `council/config.py` (hot-reloading `council.config.json` + `council.local.json` + `.env`).
- [x] Implement `council/commands.py` (`/novote`, `/vote`, `/end`, `/ai_winner <model>`, *"the winner is ..."*, `@Model`, stance tag parser, 1-sentence trimmer).
- [x] Implement `council/budget.py` (exact word/turn counter, ≥80% soft-warning trigger, 100% hard-stop enforcement).
- [x] Implement `council/voting.py` (stance convergence check, deadlock vote tally + minority view, blind MVP tally, self-vote rejection, 1–1–1 tie detection).
- [x] Implement `council/ledger.py` (Windows-safe SQLite connection handling, dual seat + model version tracking, `👑 "The Boss"` / `⭐ "The Star"` titles, Markdown session archive).
- [x] Implement `council/adapters/base.py` and `council/adapters/mock.py`.
- [x] Write and pass Phase 1 unit tests — **18/18 passing** (`tests/test_commands.py`, `tests/test_budget.py`, `tests/test_voting.py`, `tests/test_ledger.py`).

### Phase 2 — Orchestrator State Machine & Context Compression (NEXT)
- [ ] Implement `council/prompts.py` (Phase 1A/1B/3/4 prompts, epistemic rules, MVP rubric without historical standings).
- [ ] Implement `council/compression.py` (`LivingBrief + Open Questions` state compressor).
- [ ] Implement `council/orchestrator.py` (dynamic `workspace_path`, parallel blind Round 1A, interactive rounds, `@Model` Q&A, deadlock & MVP voting, 1-sentence celebration).
- [ ] Write and pass end-to-end simulation tests (`tests/test_orchestrator_e2e.py`).

### Phase 3 — Cross-Vendor Peer Adapters & Read-Only Workspace Tools
- [ ] Implement `council/research.py` (path-jailed read-only `list_files`, `read_file`, `search_text` bound to session `workspace_path`) + `tests/test_research_sandbox.py`.
- [ ] Implement `council/adapters/openai_compat.py` (OpenAI / ChatGPT / OpenRouter / FreeLLMAPI / Ollama + read-only tool loop).
- [ ] Implement `council/adapters/anthropic_api.py` (Anthropic Messages API + read-only tool loop).
- [ ] Implement `council/adapters/gemini_api.py` (Google Gemini API + read-only tool loop).
- [ ] Implement `council/adapters/cli_subprocess.py` (`claude`, `codex`, `gemini` CLI adapter with `cwd=workspace_path` and read-only flags).
- [ ] Implement `council/__main__.py` (`python -m council doctor` & `status`).

### Phase 4 — MCP Server, Multi-IDE Installer & GitHub Sync
- [ ] Implement `council/mcp_server.py` (JSON-RPC 2.0 Stdio MCP server exposing the 8 council tools).
- [ ] Write and pass `tests/test_mcp_stdio.py`.
- [ ] Create host integration bundles under `integrations/antigravity/`, `integrations/claude/`, and `integrations/vscode/`.
- [ ] Implement `install.py` to install/enable/disable global registrations safely across Antigravity, Claude Code/Desktop, and VS Code.
- [ ] Write `README.md` documenting setup, model customization in `council.config.json`, and multi-IDE usage.
- [/] Connect `C:\Repos\ai-peer-council` to remote GitHub repository `ai-peer-council` and push commits.

---

## 3. Verification Checklist

- [x] Pass Phase 1 unit tests (`python -m unittest discover -s tests` — 18/18 OK).
- [ ] Pass full Phase 0→4 mock 3-peer council end-to-end tests (`tests/test_orchestrator_e2e.py`).
- [ ] Pass Stdio MCP handshake, `tools/list`, and `tools/call` integration test (`tests/test_mcp_stdio.py`).
- [ ] Run `python -m council doctor` and `python install.py --status` across Antigravity, Claude, and VS Code configs.
- [ ] Verify live council invocation inside Antigravity.
