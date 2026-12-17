"""Live exchange stream writer and final Markdown deliverable formatters."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path

from council.models import (
    MvpBallot,
    SessionRecord,
    Stance,
    TurnRecord,
)

SEAT_BADGES: dict[str, str] = {
    "gemini": "🟦 Gemini",
    "chatgpt": "🟩 ChatGPT",
    "claude": "🟧 Claude",
}

STANCE_BADGES: dict[Stance, str] = {
    Stance.ENDORSE: "✅ ENDORSE",
    Stance.CONCERN: "⚠️ CONCERN",
    Stance.BLOCK: "🛑 BLOCK",
    Stance.NONE: "",
}

LIVE_EXCHANGE_FILENAME = "live_exchange.md"


def slugify(text: str, max_len: int = 42) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", text.strip().lower()).strip("-")
    return (slug[:max_len].rstrip("-")) or "council-session"


def seat_badge(seat: str) -> str:
    key = seat.strip().lower()
    if key not in SEAT_BADGES and "-" in key:  # role seat such as "Claude-Skeptic"
        base = SEAT_BADGES.get(key.split("-", 1)[0])
        if base:
            return base.split(" ", 1)[0] + " " + seat
    return SEAT_BADGES.get(key, f"🟪 {seat}")


def stance_badge(stance: Stance) -> str:
    return STANCE_BADGES.get(stance, "")


def _is_inside_path(candidate: Path, forbidden_root: Path) -> bool:
    try:
        candidate.resolve().relative_to(forbidden_root.resolve())
        return True
    except ValueError:
        return False


PACKAGE_REPO_ROOT = Path(__file__).resolve().parent.parent


def is_council_plugin_repo(path: Path | None) -> bool:
    """Detect whether `path` is the actual `ai-peer-council` codebase repository."""
    if not path:
        return False
    resolved = path.resolve()
    return (resolved / "council" / "orchestrator.py").is_file() and (
        resolved / "council" / "mcp_server.py"
    ).is_file()


def _is_forbidden_plugin_dir(candidate: Path, council_repo_root: Path | None = None) -> bool:
    roots: list[Path] = []
    if is_council_plugin_repo(PACKAGE_REPO_ROOT):
        roots.append(PACKAGE_REPO_ROOT)
    if council_repo_root and is_council_plugin_repo(council_repo_root):
        roots.append(council_repo_root.resolve())
    return any(_is_inside_path(candidate, r) for r in roots)


def resolve_safe_output_dir(
    workspace_path: str | Path,
    council_repo_root: Path | None = None,
    explicit_output_dir: str | Path | None = None,
) -> Path:
    """
    Resolve where live & final `.md` session files should be saved:
    - Uses `explicit_output_dir` if provided (unless it points inside the `ai-peer-council` repo).
    - Otherwise uses `<active_workspace>/.council` (unless `active_workspace` IS inside `ai-peer-council`,
      in which case it redirects to `~/.council/sessions` so the plugin repo is NEVER polluted).
    """
    if explicit_output_dir:
        cand = Path(explicit_output_dir).expanduser().resolve()
        if not _is_forbidden_plugin_dir(cand, council_repo_root):
            cand.mkdir(parents=True, exist_ok=True)
            return cand

    ws = Path(workspace_path).expanduser().resolve()
    if _is_forbidden_plugin_dir(ws, council_repo_root):
        fallback = Path.home() / ".council" / "sessions"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback

    target = ws / ".council"
    target.mkdir(parents=True, exist_ok=True)
    _ensure_self_gitignore(target)
    return target


def _ensure_self_gitignore(folder: Path) -> None:
    """Write `<folder>/.gitignore` containing `*` so transcripts are never committed by accident.

    Only created when missing, so a user who deletes it (to commit outputs) is not overridden
    unless the folder is recreated. Never touches the project's own `.gitignore`.
    """
    gitignore = folder / ".gitignore"
    if not gitignore.exists():
        try:
            gitignore.write_text(
                "# Created by AI Peer Council: session transcripts may quote project files.\n"
                "# Delete this file if you want to commit them.\n*\n",
                encoding="utf-8",
            )
        except OSError:
            pass


def live_exchange_path(session: SessionRecord) -> Path:
    out_dir = Path(session.output_dir) if session.output_dir else Path(session.workspace_path) / ".council"
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir / LIVE_EXCHANGE_FILENAME


def _append_and_flush(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(text)
        fh.flush()


def _peer_model_display(model: str) -> str:
    return model.strip() if model and model.strip() else "default"


def init_live_exchange_file(
    session: SessionRecord,
    excluded_peers: list[dict[str, str]] | None = None,
    warnings: list[str] | None = None,
) -> Path:
    """Create or reset `live_exchange.md` when a new session starts."""
    path = live_exchange_path(session)
    peers_line = " · ".join(
        f"{seat_badge(p.seat)} (`{_peer_model_display(p.model)}`)" for p in session.peers
    )
    lines = [
        f"# 🏛️ AI Peer Council — {session.topic}",
        "",
        "> 🟢 **Live Exchange Feed** — Keep this file open in a side tab to watch each model's turn appear live as it completes.",
        "",
        "> ⏳ **Status:** Starting… *(this line updates while the council works)*",
        "",
        f"- **Session ID:** `{session.id}`",
        f"- **Peers:** {peers_line}",
    ]
    mod_note = moderator_note(session.moderator, session.peers)
    if mod_note:
        lines.append(f"- **Moderator:** {mod_note}")
    if excluded_peers:
        excl_line = "; ".join(f"**{e['seat']}** ({e['reason']})" for e in excluded_peers)
        lines.append(f"- **Excluded / Inactive Seats:** {excl_line}")
    for warning in warnings or []:
        lines.append(f"- ⚠️ **Warning:** {warning}")
    lines.extend(
        [
            f"- **Voting Mode:** `{'Collaborative (/novote)' if session.novote else 'Blind Peer Vote Enabled'}`",
            "",
            "## 📋 Problem Brief",
            session.enhanced_brief.strip(),
            "",
            "---",
            "",
        ]
    )
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def append_live_notice(session: SessionRecord, message: str) -> None:
    """Append an immediate warning/exclusion notice to `live_exchange.md`."""
    path = live_exchange_path(session)
    _append_and_flush(path, f"> ⚠️ {message.strip()}\n\n")


def append_live_section_header(
    session: SessionRecord,
    heading: str,
    subtitle: str | None = None,
) -> None:
    path = live_exchange_path(session)
    lines = [f"## {heading}", ""]
    if subtitle:
        lines.extend([subtitle.strip(), ""])
    _append_and_flush(path, "\n".join(lines) + "\n")


def append_live_turn(
    session: SessionRecord,
    turn: TurnRecord,
    turn_index: int | None = None,
) -> None:
    """Immediately append and flush a single completed peer turn to `live_exchange.md`."""
    path = live_exchange_path(session)
    s_badge = stance_badge(turn.stance)
    stance_suffix = f" — **{s_badge}**" if s_badge else ""
    prefix = f"Turn {turn_index}: " if turn_index is not None else ""

    block = "\n".join(
        [
            f"### {prefix}{seat_badge(turn.peer_seat)} *(`{turn.model_id}`)*{stance_suffix}",
            "",
            turn.content.strip(),
            "",
            "---",
            "",
        ]
    )
    _append_and_flush(path, block + "\n")


def append_live_round_footer(
    session: SessionRecord,
    round_number: int,
    converged: bool,
    convergence_note: str,
    stances: dict[str, str],
) -> None:
    path = live_exchange_path(session)
    icon = "✅" if converged else "⚖️"
    stance_str = " · ".join(
        f"**{seat}**: {stance_badge(Stance(val)) or val}"
        for seat, val in stances.items()
    )
    block = "\n".join(
        [
            f"> {icon} **End of Round {round_number}** — {convergence_note}  ",
            f"> **Peer Stances:** {stance_str}",
            "",
            "---",
            "",
        ]
    )
    _append_and_flush(path, block + "\n")


def cleanup_live_exchange_file(session: SessionRecord) -> None:
    """Remove temporary `live_exchange.md` once final session files are written at `/end` or `/vote`."""
    if not session.output_dir:
        return
    path = Path(session.output_dir) / LIVE_EXCHANGE_FILENAME
    if path.is_file():
        try:
            path.unlink()
        except OSError:
            pass


def _session_minutes(session: SessionRecord) -> str:
    try:
        start = datetime.fromisoformat(session.created_at)
        end = datetime.fromisoformat(session.closed_at) if session.closed_at else datetime.now(start.tzinfo)
    except (TypeError, ValueError):
        return ""
    secs = max(0, int((end - start).total_seconds()))
    return f"{secs // 60} min {secs % 60:02d} s" if secs >= 60 else f"{secs} s"


def format_usage_lines(session: SessionRecord, turns: list[TurnRecord]) -> list[str]:
    """Actual model calls and words per peer, from recorded turns (token counts are not reported by CLI peers)."""
    stats: dict[str, list[int]] = {}
    for t in turns:
        row = stats.setdefault(t.peer_seat, [0, 0])
        row[0] += 1
        row[1] += t.word_count
    if not stats:
        return []
    lines = [
        f"  - {seat_badge(seat)}: {calls} call(s), {words} words"
        for seat, (calls, words) in stats.items()
    ]
    total_calls = sum(c for c, _ in stats.values())
    total_words = sum(w for _, w in stats.values())
    duration = _session_minutes(session)
    tail = f", session open {duration}" if duration else ""
    lines.append(f"  - **Total:** {total_calls} call(s), {total_words} words{tail}")
    return lines


def format_discussion_markdown(
    session: SessionRecord,
    turns: list[TurnRecord],
    ballots: list[MvpBallot],
) -> str:
    """Build a clean, readable reference Markdown file of the entire council exchange."""
    peers_line = " · ".join(
        f"{seat_badge(p.seat)} (`{_peer_model_display(p.model)}`)" for p in session.peers
    )
    md: list[str] = [
        f"# 🏛️ Council Discussion — {session.topic}",
        "",
        f"- **Date:** `{(session.created_at or '')[:19].replace('T', ' ')} UTC`",
        f"- **Session ID:** `{session.id}`",
        f"- **Workspace:** `{session.workspace_path}`",
        f"- **Council Peers:** {peers_line}",
        f"- **Mode:** `{'Collaborative (/novote)' if session.novote else 'MVP Vote'}`",
    ]
    _mod = moderator_note(session.moderator, session.peers)
    if _mod:
        md.append(f"- **Moderator:** {_mod}")
    if session.winner_seat:
        md.append(
            f"- **Session MVP Winner:** 🏆 **{session.winner_seat}** "
            f"(`{session.winner_model_id or 'model'}` via `{session.win_source.value if session.win_source else ''}`)"
        )
    if session.celebration_line:
        md.append(f"- **Winner Quote:** *\"{session.celebration_line}\"*")

    usage = format_usage_lines(session, turns)
    if usage:
        md.extend(["", "- **Usage:**", *usage])

    md.extend(
        [
            "",
            "---",
            "",
            "## 📋 Confirmed Problem Brief",
            "",
            session.enhanced_brief.strip(),
            "",
        ]
    )

    # Group turns cleanly by round & phase (excluding internal fallback vote/celebration noise)
    visible_phases = ("round_1_blind", "interactive", "peer_qa")
    visible_turns = [t for t in turns if t.phase in visible_phases]

    rounds_seen = sorted({t.round_number for t in visible_turns})
    for r_num in rounds_seen:
        r_turns = [t for t in visible_turns if t.round_number == r_num]
        blind_turns = [t for t in r_turns if t.phase == "round_1_blind"]
        chat_turns = [t for t in r_turns if t.phase == "interactive"]
        qa_turns = [t for t in r_turns if t.phase == "peer_qa"]

        if blind_turns:
            md.extend(
                [
                    "---",
                    "",
                    "## 🔒 Round 1A — Independent Blind Proposals",
                    "*Submitted simultaneously in parallel with zero cross-visibility.*",
                    "",
                ]
            )
            for t in blind_turns:
                md.extend(
                    [
                        f"### {seat_badge(t.peer_seat)} *(`{t.model_id}`)*",
                        "",
                        t.content.strip(),
                        "",
                    ]
                )

        if chat_turns:
            heading = (
                "## 💬 Round 1B — Interactive Peer Discussion"
                if r_num == 1
                else f"## 💬 Round {r_num} — Interactive Peer Discussion"
            )
            md.extend(["---", "", heading, ""])
            for idx, t in enumerate(chat_turns, start=1):
                s_badge = stance_badge(t.stance)
                stance_str = f" — **{s_badge}**" if s_badge else ""
                md.extend(
                    [
                        f"### Turn {idx}: {seat_badge(t.peer_seat)} *(`{t.model_id}`)*{stance_str}",
                        "",
                        t.content.strip(),
                        "",
                    ]
                )

        if qa_turns:
            md.extend(["---", "", f"## ❓ Direct `@Peer` Q&A (After Round {r_num})", ""])
            for t in qa_turns:
                md.extend(
                    [
                        f"### {seat_badge(t.peer_seat)} *(`{t.model_id}`)*",
                        "",
                        t.content.strip(),
                        "",
                    ]
                )

    if ballots and not session.novote:
        md.extend(["---", "", "## 🗳️ Secret Session MVP Ballots", ""])
        for b in ballots:
            validity = "" if b.valid else f" *(Rejected: {b.invalid_reason})*"
            md.append(f"- **{b.voter_seat}** → **{b.voted_for_seat}**: {b.justification}{validity}")
        md.append("")

    return "\n".join(md).strip() + "\n"


def format_proposal_and_prompt_markdown(session: SessionRecord) -> str:
    """
    Build the Two-Part Deliverable Markdown file:
    1. Part 1 — For the Owner: clear, readable, plain-language recommendation & rationale.
    2. Part 2 — AI Implementation Prompt: detailed specification + risks ready to hand off to a coding AI.
    """
    owner_part = (session.final_summary or "").strip()
    if not owner_part:
        owner_part = (
            session.living_brief.current_leading_proposal.strip()
            or "See discussion transcript for the council's recommendation."
        )

    impl_part = (session.implementation_prompt or "").strip()
    if not impl_part:
        # Fallback synthesis from LivingBrief if caller only supplied `final_summary`
        fallback_lines = [
            "Implement the approved recommendation described in Part 1 above.",
            "",
            "### Goal & Scope",
            session.living_brief.goal_and_scope.strip(),
        ]
        if session.living_brief.confirmed_facts:
            fallback_lines.extend(
                ["", "### Verified Workspace Facts", *(f"- {f}" for f in session.living_brief.confirmed_facts)]
            )
        if session.living_brief.minority_risks:
            fallback_lines.extend(
                ["", "### Risks & Edge Cases to Mitigate", *(f"- {r}" for r in session.living_brief.minority_risks)]
            )
        impl_part = "\n".join(fallback_lines).strip()

    md = [
        f"# 🎯 Council Recommendation & Implementation Handoff — {session.topic}",
        "",
        f"- **Date:** `{(session.created_at or '')[:19].replace('T', ' ')} UTC`",
        f"- **Workspace:** `{session.workspace_path}`",
        *([f"- **Moderator:** {_mod_line}"] if (_mod_line := moderator_note(session.moderator, session.peers)) else []),
        "",
        "---",
        "",
        "## Part 1 — Executive Summary (For the Owner)",
        "",
        owner_part,
        "",
        "---",
        "",
        "## Part 2 — AI Implementation Prompt (For Next Coding Model)",
        "",
        '> 💡 **How to use:** Tell your coding AI: *"Follow the instructions in Part 2 of this file to implement the proposal."*',
        "",
        impl_part,
        "",
    ]
    return "\n".join(md).strip() + "\n"


# ---------------------------------------------------------------------------
# Moderator disclosure (#12) and live status line (#7)
# ---------------------------------------------------------------------------
_HOST_VENDOR_HINTS = (
    (("claude",), "Claude"),
    (("codex", "chatgpt", "openai"), "ChatGPT"),
    (("antigravity", "gemini"), "Gemini"),
)


def moderator_note(moderator: str, peers: list) -> str:
    """One-line disclosure of who moderates, flagging a same-vendor peer when we can tell."""
    if not moderator.strip():
        return ""
    note = f"**{moderator.strip()}** (host app; summarizes and does not vote)"
    low = moderator.lower()
    seats = {p.seat.lower(): p.seat for p in peers}
    for hints, seat in _HOST_VENDOR_HINTS:
        if any(h in low for h in hints) and seat.lower() in seats:
            note += f". Same vendor as the **{seats[seat.lower()]}** seat, so weigh its summary with that in mind"
            break
    return note


_STATUS_LINE_RE = re.compile(r"^> (?:⏳|✅) \*\*Status:\*\*.*$", re.MULTILINE)


def set_live_status(session: SessionRecord, text: str, done: bool = False) -> None:
    """Rewrite the single status line near the top of `live_exchange.md` (no growth, no LLM calls)."""
    path = live_exchange_path(session)
    if not path.is_file():
        return
    icon = "✅" if done else "⏳"
    stamp = datetime.now(timezone.utc).strftime("%H:%M:%S UTC")
    line = f"> {icon} **Status:** {text.strip()} *(updated {stamp})*"
    try:
        content = path.read_text(encoding="utf-8")
        if _STATUS_LINE_RE.search(content):
            content = _STATUS_LINE_RE.sub(lambda _m: line, content, count=1)
        else:
            return
        path.write_text(content, encoding="utf-8")
    except OSError:
        pass
