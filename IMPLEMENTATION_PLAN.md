# Implementation Plan: Multi-Agent Council (`ai-peer-council`)

Implements the system specified in [MULTI_AGENT_COUNCIL_CONCEPT.md](./MULTI_AGENT_COUNCIL_CONCEPT.md) as a chat-native, multi-host **MCP Server + Python Orchestrator + Plugin/Skill bundle** active across **Antigravity**, **ChatGPT Desktop (Codex)**, **Claude Code / Claude Desktop**, and **VS Code** from any workspace.

> **Status Legend:** `- [x]` Done | `- [/]` Ongoing | `- [ ]` Pending

---

## 0. Discovery & Architecture Planning

- [x] Review requirements in `MULTI_AGENT_COUNCIL_CONCEPT.md` (roles, phases 0–4, epistemic rules, budget rules, voting, scoreboard).
- [x] Audit local Windows 11 environment (`Python 3.15.2`, `git`, `agy`, `gh 2.106.1`, `claude 2.1.337`, and VS Code `mcp.json`).
- [x] Verify customization/MCP schemas for Antigravity, Claude Code/Desktop, and VS Code.
- [x] Draft architecture and phased implementation plan (`IMPLEMENTATION_PLAN.md`).
- [x] **Decision 1 Confirmed:** Dual HTTP REST API + CLI subprocess adapters (`claude` CLI installed at `C:\Users\ahmed\.local\bin\claude.exe`).
- [x] **Decision 2 Confirmed:** **Hybrid Research Arbitration** — dynamic `workspace_path` read-only access for peers + Moderator web arbitration.
- [x] **Decision 3 Confirmed:** Repository `ai-peer-council` initialized at `C:\Repos\ai-peer-council` with toggleable global installation active in **Antigravity, Claude Code Desktop, and VS Code**.

---

## Phase 1 — Core Domain, Config, Budget, Commands & Ledger (DONE)

- [x] Initialize `C:\Repos\ai-peer-council`, `.gitignore`, `.env.example`, `claude_integration.md`, and default `council.config.json`.
- [x] Create `council/__init__.py` and `council/models.py`.
- [x] Implement `council/config.py` (hot-reloading `council.config.json` + `council.local.json` + `.env`).
- [x] Implement `council/commands.py` (`/novote`, `/vote`, `/end`, `/ai_winner <model>`, *"the winner is ..."*, `@Model`, stance parser, 1-sentence trimmer).
- [x] Implement `council/budget.py` (exact word/turn counter, ≥80% soft-warning trigger, 100% hard-stop enforcement).
- [x] Implement `council/voting.py` (stance convergence check, deadlock vote tally + minority view, blind MVP tally, self-vote rejection, 1–1–1 tie detection).
- [x] Implement `council/ledger.py` (Windows-safe SQLite scoreboard tracking seat + model version, `👑 "The Boss"` / `⭐ "The Star"` titles, Markdown session archive).
- [x] Implement `council/adapters/base.py` and `council/adapters/mock.py`.
- [x] Write and pass Phase 1 unit tests (`tests/test_commands.py`, `tests/test_budget.py`, `tests/test_voting.py`, `tests/test_ledger.py`).

## Phase 2 — Orchestrator State Machine & Context Compression (DONE)

- [x] Implement `council/prompts.py` (Phase 1A/1B/3/4 prompts, epistemic rules, MVP rubric strictly excluding historical standings).
- [x] Implement `council/compression.py` (`LivingBrief + Open Questions` state compressor).
- [x] Implement `council/orchestrator.py` (dynamic `workspace_path`, parallel blind Round 1A, interactive rounds, `@Model` Q&A, deadlock & MVP voting, 1-sentence celebration).
- [x] Write and pass end-to-end simulation tests (`tests/test_orchestrator_e2e.py`).

## Phase 3 — Cross-Vendor Peer Adapters & Read-Only Workspace Tools (DONE)

- [x] Implement `council/research.py` (path-jailed read-only `list_workspace_files`, `read_workspace_file`, `search_workspace_text` hiding `.env`/secrets) + `tests/test_research_sandbox.py`.
- [x] Implement `council/adapters/openai_compat.py` (OpenAI / ChatGPT / OpenRouter / FreeLLMAPI / Ollama + read-only tool loop).
- [x] Implement `council/adapters/anthropic_api.py` (Anthropic Messages API + read-only tool loop).
- [x] Implement `council/adapters/gemini_api.py` (Google Gemini API + read-only tool loop).
- [x] Implement `council/adapters/cli_subprocess.py` (`claude`, `codex`, `gemini` CLI adapter with UTF-8 stdin piping, auto-discovery of `~/.local/bin/claude.exe`, and `cwd=workspace_path`).
- [x] Implement `council/__main__.py` (`python -m council doctor | scoreboard | mcp`).

## Phase 4 — MCP Server, Multi-IDE Installer & GitHub Sync (DONE)

- [x] Implement `council/mcp_server.py` (JSON-RPC 2.0 Stdio MCP server exposing the council tools).
- [x] Write and pass `tests/test_mcp_stdio.py`.
- [x] Create host integration bundles under `integrations/antigravity/`, `integrations/claude/`, and `integrations/vscode/`.
- [x] Implement and run `install.py --all` across Antigravity, Claude Code/Desktop, and VS Code.
- [x] Write `README.md` documenting setup, model customization in `council.config.json`, and multi-IDE usage.
- [x] Install `gh` (`2.106.1`) and native `claude` CLI (`2.1.337`) on Windows 11.
- [x] Authenticate `gh` and create/push GitHub repo `https://github.com/ahmedadoha/ai-peer-council`.
- [x] Configure & verify live `GEMINI_API_KEY` (`gemini-3.1-pro-preview`) and `GROQ_API_KEY` (`openai/gpt-oss-120b`) with workspace sandbox tool calling (`python -m council doctor` 3/3 `[OK]`).
- [x] Complete one-time `& "$env:USERPROFILE\.local\bin\claude.exe" auth login` in PowerShell for Claude subscription OAuth.

## Phase 5 — ChatGPT Desktop (Codex), Multi-Host Native Moderator & Fault-Tolerant Peer Exclusion (DONE)

- [x] Upgrade `council/adapters/cli_subprocess.py` to auto-discover Windows **ChatGPT Desktop (Codex)** bundled `codex.exe` (`%LOCALAPPDATA%\OpenAI\Codex\bin\*\codex.exe`) and standalone Codex CLI (`%LOCALAPPDATA%\Programs\OpenAI\Codex\bin\codex.exe`), run `codex exec --ephemeral --sandbox read-only --skip-git-repo-check`, auto-detect default model from `~/.codex/config.toml`, and verify `codex login status`.
- [x] Add **Nested-Host Isolation Safeguards** (`CLAUDECODE` / `CLAUDE_CODE_ENTRYPOINT` env stripping for `claude -p`, `--no-session-persistence`, `--disallowedTools "mcp__*"`, and `-c mcp_servers.<name>.enabled=false` for `codex exec`) so summoning inside Claude Code or ChatGPT Desktop never triggers nested-session errors or recursive MCP loading.
- [x] Add **Dynamic Per-Session Model Overrides & Inline Exclusions** (`/gpt <model>`, `/claude <model>`, `/gemini <model>`, `/model <seat>=<model>`, `/exclude <seat>`, plus structured MCP `peer_overrides`).
- [x] Implement **Automatic Pre-Flight & Runtime Peer Exclusion** in `council/orchestrator.py` so inactive, expired-subscription, or unresponsive models drop out cleanly (logging a notice to `live_exchange.md`) while the remaining 2 (or 1) active peers complete the session.
- [x] Extend `install.py` with `--codex` (`~/.codex/config.toml` `tomllib`-validated `[mcp_servers.ai-peer-council]` + `integrations/codex/SKILL.md` installed to `~/.agents/skills/` and `~/.codex/skills/`) so the Council can be summoned natively in **Antigravity**, **ChatGPT Desktop (Codex)**, **Claude Code**, and **VS Code**.
- [x] Switch default `ChatGPT` seat in `council.config.json` to Codex CLI (`"model": ""` using active ChatGPT Desktop default model, with binary-missing Groq fallback and `fallback_on_runtime_error: false`), add `codex_integration.md`, update all repo documentation, and expand automated unit/E2E tests.

---

## Verification Checklist

- [x] Pass all unit, sandbox, CLI adapter, fault-tolerance, TOML installer, E2E, and MCP Stdio tests (`python -m unittest discover -s tests -v`).
- [x] Verify `python install.py --status` supports all 4 hosts: Antigravity, ChatGPT Desktop (Codex), Claude Code, and VS Code.
- [x] Push verified code and updated documentation to `https://github.com/ahmedadoha/ai-peer-council`.

