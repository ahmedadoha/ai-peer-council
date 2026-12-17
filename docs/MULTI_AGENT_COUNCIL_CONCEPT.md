# Multi-Agent Council — Concept & Requirements Specification (v2)

> **Purpose:** Establish a structured, interactive "peer meeting room" where multiple AI models (e.g., Gemini, ChatGPT, Claude) collaborate, evaluate ideas honestly, conduct research, and converge on high-quality recommendations—with **you (the Owner)** always in control, right inside your preferred AI chat (**Google Antigravity**, **ChatGPT Desktop / Codex**, **Claude Code / Desktop**, or **VS Code**).

---

## 1. Core Philosophy

- **North Star — Serving the Owner's Best Interest:** Every participant's highest priority is delivering the **best possible advice, solution, and outcome for the Owner**—not winning an argument or protecting an original proposal.
- **Honesty First, Organic Convergence Preferred:** Honest evaluation and independent opinion outrank both agreement and disagreement. Models should never fake consensus just to be polite, nor manufacture conflict just to debate. The ideal outcome is **genuine convergence**—either one model persuades the others with stronger reasoning, or the peers co-create an improved solution everyone endorses.
- **Blind Start, Interactive Peer Chat:** Round 1 opens with independent, blind proposals to eliminate anchoring, then transitions into a live, short-turn chat to refine ideas and arbitrate facts.
- **Fact-Grounded, Low-Token Efficiency:** Zero filler, no empty praise, no repetition, and explicit separation between verified facts and unchecked assumptions.
- **Human-in-the-Loop Steering:** You calibrate the problem upfront, control whether MVP voting is enabled (`/novote` to opt out), optionally override peer models per session (`/gpt <model>`, `/claude <model>`, `/model <seat>=<model>`), steer or question specific models between rounds, and decide when to conclude.

---

## 2. Roles & Responsibilities

| Role | Who | Responsibilities |
| :--- | :--- | :--- |
| **Owner** | **You** | Sets the initial question (and optional `/novote`, model override, or `/exclude` flags), confirms the clarified brief and budget limits, reviews round reports, asks follow-ups, steers between rounds, and ends/awards the meeting. |
| **Orchestrator** | **Deterministic Script / MCP Bridge** | Runs mechanical bookkeeping reliably in code:<br>• Tracks exact word/token counts and exchange limits.<br>• Injects an ~80% soft-warning before limits hit and enforces the 100% hard stop.<br>• Auto-excludes inactive, expired-subscription, or unresponsive peers pre-flight and at runtime so meetings continue seamlessly with the remaining active models.<br>• Executes parallel blind Round 1 fan-out and blind simultaneous MVP voting.<br>• Parses commands (`/novote`, `/vote`, `/end`, `/ai_winner`, `/gpt`, `/claude`, `/gemini`, `/model`, `/exclude`, `@Model`).<br>• Compresses round history and updates the persistent scoreboard file. |
| **Moderator** | **Active Native Model of Your Host App** *(Antigravity → Gemini, ChatGPT Desktop → GPT, Claude Code → Claude, or VS Code — Pure Facilitator)* | Acts strictly as a neutral Chairperson and Scribe inside whichever app you summon the council from:<br>• Clarifies the Owner's question before kickoff and proposes budget limits.<br>• Wraps up rounds gracefully when the Orchestrator triggers the soft warning.<br>• Writes concise end-of-round reports.<br>• Answers general Owner questions (when no specific peer is addressed).<br>• **Never** submits competing proposals, **never** votes, and **cannot** win the MVP trophy. |
| **Peers** | **Up to 3 Equal AI Models** *(Default: Gemini, ChatGPT via Codex CLI, Claude via Claude CLI)* | Fresh, isolated council instances spawned via API or subscription CLI (with recursive MCP loading and nested-session guards stripped). Submit blind proposals, run read-only workspace research, use stance tags (`ENDORSE`, `CONCERN`, `BLOCK`), vote on deadlocks, and (if enabled) vote for Session MVP. |

---

## 3. Meeting Lifecycle (End-to-End Flow)

```mermaid
flowchart TD
    A["1. Owner submits topic (+ optional /novote)"] --> B["2. Pre-Meeting Calibration (Moderator)"]
    B --> C{"Owner confirms brief\n& word/budget limit?"}
    C -- "Refinements needed" --> B
    C -- "Confirmed" --> D1["3a. Round 1A: Parallel Blind Proposals\n(No cross-visibility, prevents anchoring)"]
    D1 --> D2["3b. Round N Interactive Peer Chat\n(Discuss, research, apply stance tags)"]
    D2 --> W["Orchestrator tracks budget\n(80% soft warning -> 100% stop)"]
    W --> E{"Consensus or Deadlock?"}
    E -- "Deadlock" --> F["Peers hold Deadlock Vote\n(Record Majority + Minority View)"]
    E -- "Converged" --> G["Moderator delivers Round Report\n& waits for Owner"]
    F --> G
    G --> H{"Owner Decision"}
    H -- "Ask general question" --> I["Moderator answers"] --> H
    H -- "Ask specific model" --> J["Target peer answers"] --> H
    H -- "Steer & request next round" --> D2
    H -- "Type /end or /vote" --> V{"MVP Voting Enabled?"}
    V -- "Yes (default)" --> K["4a. Blind MVP Vote -> Trophy + 1-Line Celebration\n& Scoreboard Update (shown to Owner)"]
    V -- "No (/novote)" --> L["4b. Save Final Summary & Close"]
```

---

## 4. Detailed Phase Breakdown

### Phase 0 — Pre-Meeting Calibration (Before Round 1)
1. **Question Intake:** You share your initial problem or question. Add **`/novote`** anywhere in the opening prompt if you want a purely collaborative session without MVP voting.
2. **Clarification:** The Moderator asks targeted questions (only if anything is ambiguous) and produces an **Enhanced Problem Brief** summarizing the exact goal, scope, and constraints.
3. **Brief Confirmation:** You confirm or adjust the Moderator's brief.
4. **Budget Proposal:** The Moderator proposes a **communication budget** (e.g., max words per peer message, max exchanges per round). Once confirmed, the Orchestrator enforces it mechanically.
5. **Kickoff:** The Moderator opens Round 1. If MVP voting is enabled, the kickoff prompt states the **Session MVP rubric** (motivating high-impact contributions for *this* meeting) **without** announcing past all-time standings or champions, preventing deference bias.

---

### Phase 1 — Round Discussion (Blind Start → Interactive Chat)

#### Step 1A — Blind Initial Proposals (Round 1 Only)
- All 3 peers receive the confirmed brief simultaneously in parallel and write concise opening proposals **without seeing each other's outputs**.
- This guarantees independent thinking and prevents early-speaker anchoring.

#### Step 1B — Interactive Peer Chat & Convergence
Once initial proposals are revealed together, peers hold short, iterative exchanges governed by these rules:
- **Lightweight Epistemic & Honesty Rules:**
  - Never invent facts, numbers, APIs, or tool results.
  - **Opinions & trade-offs** need no special tag—just clear reasoning.
  - **Concrete factual claims** (files, specs, pricing, benchmarks, API behavior) must either cite briefly inline when verified via tools/search (e.g., `per config.py:42`, `per docs`) or carry a one-word **`[Assumed]`** marker if unchecked.
  - `[Assumed]` claims cannot override verified findings; factual disputes trigger tool/research arbitration.
- **Explicit Convergence Tags:** Peers tag their round stance concisely—**`ENDORSE`** (agree), **`CONCERN`** (agree with caveat/risk), or **`BLOCK`** (unacceptable flaw)—so convergence vs. deadlock is unambiguous.
- **Budget Enforcement (Soft Warning + Hard Stop):** The Orchestrator tracks exact word and turn counts. At ~80% of the budget, it injects a wrap-up warning so the Moderator guides peers toward convergence or a deadlock vote before the 100% hard cutoff.
- **Vote Only on Deadlock:** Peers aim for genuine convergence first. Only if `BLOCK` or unresolved disagreement remains at round end does a **deadlock vote** run, recording both the **majority recommendation** and the **minority opinion**.
- **Context Compression Across Rounds:** Between rounds, the Orchestrator/Moderator compresses prior turns into a compact **Living Brief + Open Questions** state rather than re-sending raw full transcripts across all 3 models.

---

### Phase 2 — Round Report & Owner Checkpoint
At the end of each round, the Moderator presents a concise **Round Report**:
1. **Key Ideas & Evolution:** How the leading proposal evolved during the round.
2. **Collective Recommendation:** The consensus or majority-voted advice (with peer stance summary).
3. **Minority Opinion / Open Risks:** Any `CONCERN` / `BLOCK` views or trade-offs to weigh.
4. **Suggested Next Paths:** Whether another round is worthwhile or a decision is ready.

The meeting pauses for you to:
- **Stop here** if the answer is ready.
- **Ask a general question** → **Moderator answers**.
- **Ask a specific peer** (e.g., `@Claude why did you flag that risk?`) → **That peer answers directly**.
- **Steer into Round *N+1*** with new constraints, follow-up questions, or research targets.

---

### Phase 3 — Subsequent Rounds (Optional Loop)
Rounds 2+ skip the blind step and jump directly into focused interactive refinement using the compressed **Living Brief** plus your new steering instructions.

---

### Phase 4 — Closing, MVP Vote, Celebration & Scoreboard

#### Triggering the End
- Type **`/end`** or **`/vote`** to conclude the session.
- If **`/novote`** was set at kickoff, Phase 4 skips the award vote and saves the final summary immediately.

#### Best Contributor ("MVP") Vote *(when enabled)*
The 3 peers vote **simultaneously and blindly** on who delivered the most value to the Owner.

- **Tiered Voting Rubric:**
  1. **Primary Criterion (What Wins):** Who originated the core winning solution, delivered the highest-impact improvement, or uncovered the decisive blind spot? *(Impact size matters: major architectural/strategic breakthroughs outweigh minor polish.)*
  2. **Anti-Stubbornness Guardrail:** Digging in on a disproven idea loses votes; upgrading or adopting a stronger peer idea is respected (though agreeing alone never beats originating or materially improving the solution).
- **Voting Mechanics & Tie-Breaking:**
  - **No Self-Voting:** Each peer must vote for one of the other two peers and include a **1-sentence justification**.
  - **Draw Handling:** If the vote ties (e.g., 1–1–1), the **Owner arbitrates**. If the Owner declines to arbitrate, **no winner is awarded** for that session.
  - **Owner Override:** You can directly name or override the winner at any time via **`/ai_winner <model>`** or *"the winner is ..."*.

#### Winner Celebration & Persistent Leaderboard
- **Trophy Announcement & 1-Line Celebration:** The Moderator congratulates the winning model and shares the peer highlights. The winner then gets **one brief turn (1-sentence limit)** for a celebratory closing line.
- **Persistent Scoreboard File (Owner Telemetry):** The Orchestrator updates the persistent win ledger (JSON/SQLite) and displays the **All-Time Standings & Champion Title** (e.g., **👑 "The Boss"** / **⭐ "The Star"**) **to you at the close of the session**. Standings are kept out of future Round 1 prompts so every meeting stays fair and unbiased.

---

## 5. Implementation Architecture (Chat-Native Across All Hosts)

Designed to run inside your daily AI chat (**Antigravity**, **ChatGPT Desktop / Codex**, **Claude Code**, or **VS Code**) with zero separate web app required, where the native active model of whichever app you open acts as the **Neutral Moderator**:

```text
Owner (You)
   ↕ natural chat (/novote, /gpt <model>, /exclude <peer>, @Claude, /vote, /end)
Host Chat AI (Active Native Model in Antigravity, ChatGPT Desktop, Claude Code, or VS Code = Neutral Moderator)
   ↕ invokes local MCP Server (Fault-Tolerant Python Orchestrator)
┌──────────────────────┬──────────────────────────┬──────────────────────────┐
│   Peer 1 (Gemini)    │     Peer 2 (ChatGPT)     │     Peer 3 (Claude)      │
│   Gemini REST API    │ Codex CLI (Subscription) │ Claude CLI (Subscription)│
└──────────────────────┴──────────────────────────┴──────────────────────────┘
```

- **Host Chat AI:** Owns user-facing conversation, Phase 0 calibration, Round Reports, and general Q&A using the active model in the host app.
- **Local MCP Server / Python Orchestrator:** Owns parallel blind Round 1 execution, isolated read-only CLI/API peer calls, automatic exclusion of inactive or expired-subscription models, word/turn tracking with 80% warnings, context compression, blind MVP voting, and scoreboard persistence.

---

## 6. Summary of Controls & Keywords (Owner Cheat Sheet)

| Action | How You Do It | What Happens |
| :--- | :--- | :--- |
| **Start a topic** | Describe your question to the Moderator | Moderator clarifies → proposes budget → starts Blind Round 1 after your OK |
| **Override peer model(s)** | Add `/gpt <model>`, `/claude <model>`, `/gemini <model>`, or `/model <seat>=<model>` (or ask naturally) | Runs that exact model ID for this session without editing `council.config.json` |
| **Exclude a peer** | Add `/exclude <peer>` (or automatic if a subscription is inactive) | Skips that seat cleanly and runs the meeting with the remaining active models |
| **Disable MVP voting** | Include `/novote` in your opening prompt | Runs in pure collaborative mode; skips MVP framing and Phase 4 voting |
| **Ask general follow-up** | Ask a question without naming a peer | Neutral Moderator answers (never auto-starts Round 2) |
| **Ask specific peer** | Address a peer by name (e.g., `@ChatGPT ...`) | That specific peer answers directly |
| **Continue discussion** | Give remarks/directions + explicitly request next round | Moderator compresses state and opens Round *N+1* |
| **Hold MVP vote / End** | Type `/vote` or `/end` | Tallies blind peer votes, congratulates winner (+ 1-line celebration), updates ledger |
| **Override / name winner** | Type `/ai_winner <model>` or *"the winner is ..."* | Owner directly awards the session win (overrides peer vote or breaks a draw) |

