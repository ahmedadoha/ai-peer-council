"""Prompt templates for Phases 1A, 1B, 2 (@Model Q&A), 3 (Round N+1), and 4 (Voting & Celebration).

Strictly enforces:
- Serving the Owner's best interest (honesty > agreement/disagreement).
- Lightweight epistemic tags (inline citations vs `[Assumed]`).
- Convergence stance tags (`ENDORSE`, `CONCERN`, `BLOCK`).
- Anti-deference rule: NEVER injects all-time standings or champion titles into Round 1 prompts.
"""

from __future__ import annotations

from council.models import LivingBrief, PeerConfig, TurnRecord

# Built-in viewpoints. Any other `role` text in the config is used as written.
ROLE_PRESETS: dict[str, str] = {
    "skeptic": "Challenge assumptions, look for what could go wrong, and ask for evidence before accepting a claim.",
    "security": "Review everything for security, privacy and abuse risks, and name the worst realistic attack.",
    "cost": "Weigh money, time and maintenance effort; prefer the cheapest option that meets the goal.",
    "builder": "Favour the simplest thing that can ship soon; flag over-engineering.",
}

ROLE_SUGGESTION = (
    "Only one model is available, so this council has one seat and no debate. To get a real discussion from "
    "one model, offer the Owner role seats (for example skeptic, security, cost). If they agree, call "
    "`council_start_session` again with `roles` (e.g. [\"skeptic\", \"security\"])."
)


def role_instruction(role: str | None) -> str:
    """One prompt line for a seat's role (empty when the seat has none)."""
    if not role or not role.strip():
        return ""
    key = role.strip().lower()
    detail = ROLE_PRESETS.get(key, role.strip())
    return (
        f"- **Your role: {key.title() if key in ROLE_PRESETS else role.strip()}.** {detail} "
        "Argue from this angle, stay honest, and still endorse a better idea when you see one."
    )


_MVP_RUBRIC_TEMPLATE = """### Session MVP Rubric (Active for This Meeting)
At the conclusion of this session, the {peer_count} peers will vote blindly (no self-voting) on who delivered the highest value to the Owner:
1. **Primary Criterion:** Originating the core winning solution, delivering the highest-impact architectural/strategic improvement, or uncovering a decisive blind spot.
2. **Anti-Stubbornness Guardrail:** Digging in on a disproven idea loses votes; upgrading or adopting a stronger peer idea is respected (though agreeing alone never beats originating or materially improving the solution)."""


def build_mvp_rubric_block(peer_count: int) -> str:
    """MVP rubric text with the real number of active voters (never a hardcoded 3)."""
    return _MVP_RUBRIC_TEMPLATE.format(peer_count=peer_count)


def build_peer_system_prompt(
    peer: PeerConfig,
    all_seats: list[str],
    novote: bool,
    max_words_per_turn: int,
    has_workspace_tools: bool = True,
) -> str:
    other_seats = [s for s in all_seats if s.lower() != peer.seat.lower()]
    tools_line = (
        "- You have read-only access to the Owner's active workspace files. Verify file contents before asserting code/doc facts."
        if has_workspace_tools
        else "- If a factual dispute requires external verification, flag `[Needs Verification: <item>]` for Moderator arbitration."
    )
    sections = [
        f"You are **{peer.display_name}** (seat: `{peer.seat}`), an equal peer in a {len(all_seats)}-model AI Council alongside {', '.join(other_seats)}.",
        "The Host Chat AI is a strictly neutral, non-voting Moderator.",
        "",
        "### Core Operating Principles",
        "- **North Star:** Deliver the highest-value, most honest advice and solution for the Owner — never defend a weak proposal just to win.",
        "- **Honesty First, Organic Convergence Preferred:** Do not fake consensus out of politeness, and do not manufacture conflict just to debate. Adopt stronger peer ideas openly or co-create a better synthesis.",
        f"- **Token Efficiency:** Zero filler, zero empty praise ('Great point!'), no repetition. Stay strictly under **{max_words_per_turn} words** per turn.",
        "",
        "### Lightweight Epistemic Rules",
        "- Never invent facts, file contents, benchmarks, pricing, APIs, or tool outputs.",
        "- Opinions and architectural trade-offs need no special marker — just clear reasoning.",
        "- Concrete factual claims MUST either cite verified evidence inline (e.g., `per brief.md:42`, `per docs`) OR carry `[Assumed]` if unchecked.",
        "- `[Assumed]` claims never override verified citations.",
        tools_line,
    ]
    role_line = role_instruction(peer.role)
    if role_line:
        sections.extend(["", "### Your Role", role_line])
    if not novote:
        sections.extend(["", build_mvp_rubric_block(len(all_seats))])
    return "\n".join(sections)


def build_round_1_blind_prompt(
    enhanced_brief: str,
    workspace_path: str,
    max_words: int,
) -> str:
    return (
        "## Phase 1A — Blind Initial Proposal (Independent, Zero Cross-Visibility)\n"
        f"Active Workspace: `{workspace_path}`\n\n"
        "### Confirmed Problem Brief\n"
        f"{enhanced_brief.strip()}\n\n"
        "### Instructions\n"
        f"Submit your concise, independent opening recommendation (max **{max_words} words**).\n"
        "- Lead directly with your recommended architecture/solution and key trade-offs.\n"
        "- Cite verified workspace files inline (`per <file>:<line>`) or mark unchecked factual assumptions with `[Assumed]`.\n"
        "- End your response with `Stance: ENDORSE` (for your initial proposal)."
    )


def build_interactive_turn_prompt(
    round_number: int,
    peer_seat: str,
    living_brief: LivingBrief,
    round_turns_so_far: list[TurnRecord],
    max_words: int,
    steering_prompt: str | None = None,
    soft_warning_directive: str | None = None,
    novote: bool = False,
    eligible_other_seats: list[str] | None = None,
) -> str:
    parts = [f"## Round {round_number} — Interactive Peer Discussion (Your Seat: `{peer_seat}`)"]

    if soft_warning_directive:
        parts.append(soft_warning_directive)

    parts.append("### Compressed Living Brief")
    parts.append(living_brief.to_prompt_block())

    if steering_prompt:
        parts.append(f"### New Owner Steering for Round {round_number}\n{steering_prompt.strip()}")

    if round_turns_so_far:
        transcript_lines = []
        for t in round_turns_so_far:
            tag = f" [Stance: {t.stance.value}]" if t.stance.value != "NONE" else ""
            transcript_lines.append(f"**{t.peer_seat}** ({t.phase}){tag}:\n{t.content}")
        parts.append("### Current Round Peer Exchanges\n" + "\n\n".join(transcript_lines))

    instructions = [
        "### Your Turn Instructions",
        f"- Critique, refine, or synthesize peer ideas honestly in **≤ {max_words} words** (no pleasantries or repetition).",
        "- Upgrade your proposal if a peer uncovered a real flaw or better design; push back clearly if you spot a genuine risk.",
        "- Mark unverified factual claims `[Assumed]` or cite verified sources inline (`per <file>:<line>`).",
        "- **Mandatory Stance Line:** End your visible discussion with exactly one convergence tag:",
        "  - `Stance: ENDORSE` (endorse the emerging collective recommendation)",
        "  - `Stance: CONCERN` (agree overall, but record a specific caveat/risk)",
        "  - `Stance: BLOCK` (unacceptable flaw remains; explain the exact blocker)",
    ]
    if not novote and eligible_other_seats:
        candidates_str = " | ".join(eligible_other_seats)
        instructions.extend(
            [
                "- **Mandatory Secret Ballot Footer (stripped automatically before other peers or live viewers see your turn; excluded from word cap; NO self-voting):**",
                f"  `HiddenVote: <{candidates_str}> | <1 short sentence on why their contribution helped the Owner most so far>`",
                "  `WinQuote: <1 short celebratory sentence (max 25 words) in case peers elect you Session MVP>`",
            ]
        )

    parts.append("\n".join(instructions))
    return "\n\n".join(parts)


def build_peer_qa_prompt(
    peer_seat: str,
    living_brief: LivingBrief,
    recent_turns: list[TurnRecord],
    owner_question: str,
    max_words: int,
) -> str:
    recent_block = "\n\n".join(
        f"**{t.peer_seat}** (Round {t.round_number}):\n{t.content}"
        for t in recent_turns[-6:]
    )
    return (
        f"## Direct Owner Question to `{peer_seat}`\n\n"
        "### Living Brief\n"
        f"{living_brief.to_prompt_block()}\n\n"
        f"### Recent Council Context\n{recent_block or 'None yet.'}\n\n"
        f"### Owner's Question for You\n{owner_question.strip()}\n\n"
        f"Answer directly, honestly, and concisely (max **{max_words} words**), separating verified facts from `[Assumed]` claims."
    )


def build_deadlock_vote_prompt(
    voter_seat: str,
    living_brief: LivingBrief,
    round_turns: list[TurnRecord],
) -> str:
    turns_text = "\n\n".join(
        f"**{t.peer_seat}** [Stance: {t.stance.value}]:\n{t.content}"
        for t in round_turns[-6:]
    )
    return (
        f"## Deadlock Resolution Vote (Voter: `{voter_seat}`)\n"
        "The round ended with unresolved disagreement or a `BLOCK`. Cast a structured deadlock vote so both Majority and Minority views are recorded for the Owner.\n\n"
        f"### Living Brief\n{living_brief.to_prompt_block()}\n\n"
        f"### Final Round Exchanges\n{turns_text}\n\n"
        "Respond strictly as JSON:\n"
        '```json\n{"choice": "<short name of preferred option or peer proposal>", "rationale": "<1 concise sentence explaining why>"}\n```'
    )


def _compact_peer_digest(session_turns: list[TurnRecord], max_chars_per_peer: int = 320) -> str:
    """Build a compact ~150-word per-peer contribution digest instead of re-sending full raw transcripts."""
    by_seat: dict[str, list[TurnRecord]] = {}
    for t in session_turns:
        if t.phase in ("round_1_blind", "interactive"):
            by_seat.setdefault(t.peer_seat, []).append(t)

    if not by_seat:
        return "See Living Brief above."

    lines = []
    for seat, turns in by_seat.items():
        first_snippet = " ".join(turns[0].content.split())[: max_chars_per_peer // 2]
        last_turn = turns[-1]
        last_snippet = " ".join(last_turn.content.split())[: max_chars_per_peer // 2]
        if len(turns) == 1:
            lines.append(f"- **{seat}** [Stance: {last_turn.stance.value}]: {first_snippet}")
        else:
            lines.append(
                f"- **{seat}** [Final Stance: {last_turn.stance.value}]: "
                f"Opened with: {first_snippet} ... Latest: {last_snippet}"
            )
    return "\n".join(lines)


def build_mvp_vote_prompt(
    voter_seat: str,
    eligible_other_seats: list[str],
    living_brief: LivingBrief,
    session_turns: list[TurnRecord],
    retry_error: str | None = None,
) -> str:
    digest = _compact_peer_digest(session_turns)
    retry_banner = (
        f"\n> **CORRECTION REQUIRED:** Your previous ballot was rejected (`{retry_error}`). "
        f"You MUST vote for one of: {', '.join(eligible_other_seats)} (self-voting is strictly forbidden).\n"
        if retry_error
        else ""
    )
    return (
        f"## Phase 4 — Blind Session MVP Vote (Voter: `{voter_seat}`)\n"
        f"{retry_banner}\n"
        f"**Eligible Candidates (No Self-Voting):** {', '.join(eligible_other_seats)}\n\n"
        f"{build_mvp_rubric_block(len(eligible_other_seats) + 1)}\n\n"
        f"### Final Living Brief\n{living_brief.to_prompt_block()}\n\n"
        f"### Compact Peer Digest\n{digest}\n\n"
        "Respond strictly as JSON with a 1-sentence justification and a 1-sentence win quote:\n"
        f'```json\n{{"vote": "<{" | ".join(eligible_other_seats)}>", "justification": "<1 concise sentence citing their decisive contribution>", "win_quote": "<1 celebratory closing sentence (max 25 words) if you win>"}}\n```'
    )


def build_celebration_prompt(
    winner_seat: str,
    voter_justifications: list[str],
) -> str:
    highlights = "\n".join(f"- {j}" for j in voter_justifications) or "- Awarded Session MVP."
    return (
        f"Congratulations **{winner_seat}** — you won the Council Session MVP trophy!\n"
        f"Peer / Owner Highlights:\n{highlights}\n\n"
        "Give **one brief celebratory closing sentence** (strictly 1 sentence, max 30 words)."
    )
