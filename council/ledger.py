"""SQLite persistent scoreboard, session state storage, and Markdown exporter."""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from council.formatting import (
    cleanup_live_exchange_file,
    format_discussion_markdown,
    format_proposal_and_prompt_markdown,
    resolve_safe_output_dir,
    slugify,
)
from council.models import (
    BudgetConfig,
    LivingBrief,
    MvpBallot,
    PeerConfig,
    SessionRecord,
    SessionStatus,
    Stance,
    TurnRecord,
    WinSource,
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@dataclass
class SeatStanding:
    seat: str
    wins: int
    peer_vote_wins: int
    owner_override_wins: int
    sessions_participated: int
    title: str
    models_used: dict[str, int]  # model_id -> wins with that exact model


class CouncilLedger:
    """Manages SQLite persistence for sessions, rounds, turns, MVP ballots, and all-time standings."""

    def __init__(self, db_path: Path, sessions_dir: Path | None = None) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        # Never create a `data/sessions` folder inside the ai-peer-council repo; `.md` exports go to active workspace.
        self.sessions_dir = Path(sessions_dir) if sessions_dir else None
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    @staticmethod
    def _ensure_column(conn: sqlite3.Connection, table: str, column: str, ddl_type: str) -> None:
        existing = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        if column not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl_type}")

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    topic TEXT NOT NULL,
                    enhanced_brief TEXT NOT NULL,
                    workspace_path TEXT NOT NULL,
                    output_dir TEXT NOT NULL DEFAULT '',
                    novote INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'ACTIVE',
                    current_round INTEGER NOT NULL DEFAULT 0,
                    budget_json TEXT NOT NULL,
                    living_brief_json TEXT NOT NULL,
                    peers_json TEXT NOT NULL,
                    winner_seat TEXT,
                    winner_model_id TEXT,
                    win_source TEXT,
                    celebration_line TEXT,
                    final_summary TEXT,
                    implementation_prompt TEXT,
                    created_at TEXT NOT NULL,
                    closed_at TEXT
                );

                CREATE TABLE IF NOT EXISTS rounds (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                    round_number INTEGER NOT NULL,
                    living_brief_json TEXT NOT NULL,
                    converged INTEGER NOT NULL DEFAULT 0,
                    convergence_note TEXT NOT NULL DEFAULT '',
                    majority_view TEXT NOT NULL DEFAULT '',
                    minority_view TEXT NOT NULL DEFAULT '',
                    words_used INTEGER NOT NULL DEFAULT 0,
                    turns_used INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    UNIQUE(session_id, round_number)
                );

                CREATE TABLE IF NOT EXISTS turns (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                    round_number INTEGER NOT NULL,
                    phase TEXT NOT NULL,
                    peer_seat TEXT NOT NULL,
                    model_id TEXT NOT NULL,
                    content TEXT NOT NULL,
                    stance TEXT NOT NULL DEFAULT 'NONE',
                    word_count INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS mvp_votes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                    voter_seat TEXT NOT NULL,
                    voted_for_seat TEXT NOT NULL,
                    justification TEXT NOT NULL,
                    valid INTEGER NOT NULL DEFAULT 1,
                    invalid_reason TEXT,
                    win_quote TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                """
            )
            self._ensure_column(conn, "sessions", "output_dir", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "sessions", "implementation_prompt", "TEXT")
            self._ensure_column(conn, "sessions", "moderator", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "mvp_votes", "win_quote", "TEXT NOT NULL DEFAULT ''")

    def create_session(self, session: SessionRecord) -> SessionRecord:
        if not session.created_at:
            session.created_at = utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO sessions (
                    id, topic, enhanced_brief, workspace_path, output_dir, novote, status,
                    current_round, budget_json, living_brief_json, peers_json,
                    winner_seat, winner_model_id, win_source, celebration_line,
                    final_summary, implementation_prompt, created_at, closed_at, moderator
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session.id,
                    session.topic,
                    session.enhanced_brief,
                    session.workspace_path,
                    session.output_dir,
                    1 if session.novote else 0,
                    session.status.value,
                    session.current_round,
                    json.dumps(session.budget.to_dict()),
                    json.dumps(session.living_brief.to_dict()),
                    json.dumps([p.to_dict() for p in session.peers]),
                    session.winner_seat,
                    session.winner_model_id,
                    session.win_source.value if session.win_source else None,
                    session.celebration_line,
                    session.final_summary,
                    session.implementation_prompt,
                    session.created_at,
                    session.closed_at,
                    session.moderator,
                ),
            )
        return session

    def get_session(self, session_id: str) -> SessionRecord | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
        if not row:
            return None
        return SessionRecord(
            id=row["id"],
            topic=row["topic"],
            enhanced_brief=row["enhanced_brief"],
            workspace_path=row["workspace_path"],
            output_dir=row["output_dir"] or "",
            novote=bool(row["novote"]),
            status=SessionStatus(row["status"]),
            current_round=int(row["current_round"]),
            budget=BudgetConfig.from_dict(json.loads(row["budget_json"])),
            living_brief=LivingBrief.from_dict(json.loads(row["living_brief_json"])),
            peers=[PeerConfig.from_dict(p) for p in json.loads(row["peers_json"])],
            winner_seat=row["winner_seat"],
            winner_model_id=row["winner_model_id"],
            win_source=WinSource(row["win_source"]) if row["win_source"] else None,
            celebration_line=row["celebration_line"],
            final_summary=row["final_summary"],
            implementation_prompt=row["implementation_prompt"],
            created_at=row["created_at"],
            closed_at=row["closed_at"],
            moderator=row["moderator"] or "",
        )

    def update_session(self, session: SessionRecord) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE sessions
                SET output_dir = ?,
                    status = ?,
                    current_round = ?,
                    living_brief_json = ?,
                    peers_json = ?,
                    winner_seat = ?,
                    winner_model_id = ?,
                    win_source = ?,
                    celebration_line = ?,
                    final_summary = ?,
                    implementation_prompt = ?,
                    closed_at = ?
                WHERE id = ?
                """,
                (
                    session.output_dir,
                    session.status.value,
                    session.current_round,
                    json.dumps(session.living_brief.to_dict()),
                    json.dumps([p.to_dict() for p in session.peers]),
                    session.winner_seat,
                    session.winner_model_id,
                    session.win_source.value if session.win_source else None,
                    session.celebration_line,
                    session.final_summary,
                    session.implementation_prompt,
                    session.closed_at,
                    session.id,
                ),
            )

    def record_turn(self, turn: TurnRecord) -> TurnRecord:
        if not turn.created_at:
            turn.created_at = utc_now_iso()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO turns (
                    session_id, round_number, phase, peer_seat, model_id,
                    content, stance, word_count, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    turn.session_id,
                    turn.round_number,
                    turn.phase,
                    turn.peer_seat,
                    turn.model_id,
                    turn.content,
                    turn.stance.value,
                    turn.word_count,
                    turn.created_at,
                ),
            )
            turn.id = cur.lastrowid
        return turn

    def get_turns(
        self,
        session_id: str,
        round_number: int | None = None,
        phase: str | None = None,
    ) -> list[TurnRecord]:
        query = "SELECT * FROM turns WHERE session_id = ?"
        params: list[Any] = [session_id]
        if round_number is not None:
            query += " AND round_number = ?"
            params.append(round_number)
        if phase is not None:
            query += " AND phase = ?"
            params.append(phase)
        query += " ORDER BY id ASC"

        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()

        return [
            TurnRecord(
                id=r["id"],
                session_id=r["session_id"],
                round_number=r["round_number"],
                phase=r["phase"],
                peer_seat=r["peer_seat"],
                model_id=r["model_id"],
                content=r["content"],
                stance=Stance(r["stance"]),
                word_count=r["word_count"],
                created_at=r["created_at"],
            )
            for r in rows
        ]

    def has_completed_round(self, session_id: str, round_number: int) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM rounds WHERE session_id = ? AND round_number = ?",
                (session_id, round_number),
            ).fetchone()
        return row is not None

    def save_round_summary(
        self,
        session_id: str,
        round_number: int,
        living_brief: LivingBrief,
        converged: bool,
        convergence_note: str,
        majority_view: str,
        minority_view: str,
        words_used: int,
        turns_used: int,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO rounds (
                    session_id, round_number, living_brief_json, converged,
                    convergence_note, majority_view, minority_view,
                    words_used, turns_used, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(session_id, round_number) DO UPDATE SET
                    living_brief_json = excluded.living_brief_json,
                    converged = excluded.converged,
                    convergence_note = excluded.convergence_note,
                    majority_view = excluded.majority_view,
                    minority_view = excluded.minority_view,
                    words_used = excluded.words_used,
                    turns_used = excluded.turns_used
                """,
                (
                    session_id,
                    round_number,
                    json.dumps(living_brief.to_dict()),
                    1 if converged else 0,
                    convergence_note,
                    majority_view,
                    minority_view,
                    words_used,
                    turns_used,
                    utc_now_iso(),
                ),
            )

    def upsert_mvp_ballot(self, session_id: str, ballot: MvpBallot) -> None:
        """
        Store or update a single peer's rolling secret ballot captured during discussion:
        - Valid ballots overwrite any previous ballot for that voter (preserving an earlier win_quote if omitted).
        - Invalid ballots (e.g., accidental self-vote on a later turn) NEVER overwrite an earlier valid ballot.
        """
        now = utc_now_iso()
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM mvp_votes WHERE session_id = ? AND LOWER(voter_seat) = LOWER(?)",
                (session_id, ballot.voter_seat),
            ).fetchone()

            if existing:
                prior_valid = bool(existing["valid"])
                merged_quote = ballot.win_quote or existing["win_quote"] or ""
                if not ballot.valid and prior_valid:
                    if merged_quote != (existing["win_quote"] or ""):
                        conn.execute(
                            "UPDATE mvp_votes SET win_quote = ? WHERE id = ?",
                            (merged_quote, existing["id"]),
                        )
                    return

                conn.execute(
                    """
                    UPDATE mvp_votes
                    SET voter_seat = ?,
                        voted_for_seat = ?,
                        justification = ?,
                        valid = ?,
                        invalid_reason = ?,
                        win_quote = ?,
                        created_at = ?
                    WHERE id = ?
                    """,
                    (
                        ballot.voter_seat,
                        ballot.voted_for_seat,
                        ballot.justification,
                        1 if ballot.valid else 0,
                        ballot.invalid_reason,
                        merged_quote,
                        now,
                        existing["id"],
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO mvp_votes (
                        session_id, voter_seat, voted_for_seat,
                        justification, valid, invalid_reason, win_quote, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        session_id,
                        ballot.voter_seat,
                        ballot.voted_for_seat,
                        ballot.justification,
                        1 if ballot.valid else 0,
                        ballot.invalid_reason,
                        ballot.win_quote or "",
                        now,
                    ),
                )

    def save_mvp_ballots(self, session_id: str, ballots: list[MvpBallot]) -> None:
        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute("DELETE FROM mvp_votes WHERE session_id = ?", (session_id,))
            for b in ballots:
                conn.execute(
                    """
                    INSERT INTO mvp_votes (
                        session_id, voter_seat, voted_for_seat,
                        justification, valid, invalid_reason, win_quote, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        session_id,
                        b.voter_seat,
                        b.voted_for_seat,
                        b.justification,
                        1 if b.valid else 0,
                        b.invalid_reason,
                        b.win_quote or "",
                        now,
                    ),
                )

    def get_mvp_ballots(self, session_id: str) -> list[MvpBallot]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM mvp_votes WHERE session_id = ? ORDER BY id ASC",
                (session_id,),
            ).fetchall()
        return [
            MvpBallot(
                voter_seat=r["voter_seat"],
                voted_for_seat=r["voted_for_seat"],
                justification=r["justification"],
                valid=bool(r["valid"]),
                invalid_reason=r["invalid_reason"],
                win_quote=r["win_quote"] or "",
            )
            for r in rows
        ]

    def get_scoreboard(self, known_seats: list[str] | None = None) -> dict[str, Any]:
        """
        Compute All-Time Standings & Champion Titles across closed sessions.
        Note: Exposed ONLY at session close or explicit Owner request — never injected into Round 1 prompts.
        """
        with self._connect() as conn:
            closed_rows = conn.execute(
                "SELECT * FROM sessions WHERE status = 'CLOSED'"
            ).fetchall()

        stats: dict[str, dict[str, Any]] = {}
        for seat in (known_seats or ["Gemini", "ChatGPT", "Claude"]):
            stats[seat] = {
                "wins": 0,
                "peer_vote_wins": 0,
                "owner_override_wins": 0,
                "sessions_participated": 0,
                "models_used": {},
            }

        total_closed = len(closed_rows)
        novote_sessions = 0
        tie_declined_sessions = 0

        for row in closed_rows:
            if row["novote"]:
                novote_sessions += 1
            if row["win_source"] == WinSource.TIE_DECLINED.value:
                tie_declined_sessions += 1

            peers_data = json.loads(row["peers_json"])
            for p in peers_data:
                s_name = p["seat"]
                stats.setdefault(
                    s_name,
                    {
                        "wins": 0,
                        "peer_vote_wins": 0,
                        "owner_override_wins": 0,
                        "sessions_participated": 0,
                        "models_used": {},
                    },
                )
                stats[s_name]["sessions_participated"] += 1

            winner = row["winner_seat"]
            if winner:
                stats.setdefault(
                    winner,
                    {
                        "wins": 0,
                        "peer_vote_wins": 0,
                        "owner_override_wins": 0,
                        "sessions_participated": 0,
                        "models_used": {},
                    },
                )
                stats[winner]["wins"] += 1
                src = row["win_source"]
                if src == WinSource.PEER_VOTE.value:
                    stats[winner]["peer_vote_wins"] += 1
                elif src in (WinSource.OWNER_OVERRIDE.value, WinSource.TIE_ARBITRATED.value):
                    stats[winner]["owner_override_wins"] += 1

                model_id = row["winner_model_id"] or "unknown"
                stats[winner]["models_used"][model_id] = (
                    stats[winner]["models_used"].get(model_id, 0) + 1
                )

        sorted_seats = sorted(
            stats.items(),
            key=lambda kv: (kv[1]["wins"], kv[1]["peer_vote_wins"], kv[0]),
            reverse=True,
        )

        win_values = [kv[1]["wins"] for kv in sorted_seats]
        max_wins = max(win_values) if win_values else 0
        top_count = sum(1 for w in win_values if w == max_wins and w > 0)
        distinct_nonzero = sorted({w for w in win_values if w > 0}, reverse=True)
        second_wins = distinct_nonzero[1] if len(distinct_nonzero) > 1 else None

        standings: list[SeatStanding] = []
        for seat, data in sorted_seats:
            w = data["wins"]
            if w > 0 and w == max_wins:
                title = '👑 "The Boss"' if top_count == 1 else '⚔️ "Co-Boss"'
            elif second_wins is not None and w == second_wins:
                title = '⭐ "The Star"'
            else:
                title = '🛡️ "Council Peer"'

            standings.append(
                SeatStanding(
                    seat=seat,
                    wins=w,
                    peer_vote_wins=data["peer_vote_wins"],
                    owner_override_wins=data["owner_override_wins"],
                    sessions_participated=data["sessions_participated"],
                    title=title,
                    models_used=data["models_used"],
                )
            )

        return {
            "total_closed_sessions": total_closed,
            "novote_sessions": novote_sessions,
            "tie_declined_sessions": tie_declined_sessions,
            "standings": [
                {
                    "seat": s.seat,
                    "title": s.title,
                    "wins": s.wins,
                    "peer_vote_wins": s.peer_vote_wins,
                    "owner_override_wins": s.owner_override_wins,
                    "sessions_participated": s.sessions_participated,
                    "models_used": s.models_used,
                }
                for s in standings
            ],
        }

    def format_scoreboard_markdown(self, known_seats: list[str] | None = None) -> str:
        board = self.get_scoreboard(known_seats)
        lines = [
            "### Trophy & All-Time Council Standings",
            f"*Completed Sessions: {board['total_closed_sessions']} "
            f"(Collaborative `/novote`: {board['novote_sessions']}, Unresolved Draws: {board['tie_declined_sessions']})*",
            "",
            "| Rank | Council Seat | Title | Total Wins | Peer-Voted | Owner-Awarded | Winning Model Breakdown |",
            "| :--- | :--- | :--- | :---: | :---: | :---: | :--- |",
        ]
        for idx, entry in enumerate(board["standings"], start=1):
            models_str = (
                ", ".join(f"`{m}` ({c})" for m, c in entry["models_used"].items())
                if entry["models_used"]
                else "—"
            )
            lines.append(
                f"| {idx} | **{entry['seat']}** | {entry['title']} | **{entry['wins']}** | "
                f"{entry['peer_vote_wins']} | {entry['owner_override_wins']} | {models_str} |"
            )
        return "\n".join(lines)

    def export_session_files(
        self,
        session_id: str,
        output_dir: str | Path | None = None,
        council_repo_root: Path | None = None,
    ) -> tuple[Path, Path]:
        """
        Export the two well-formatted session `.md` files upon closing (`/end` or `/vote`):
        1. `<date>_<slug>-discussion.md` — Clean, readable reference record of the peer-to-peer exchange.
        2. `<date>_<slug>-proposal-and-prompt.md` — Part 1 (Owner Summary) + Part 2 (Ready-to-Use AI Implementation Prompt).
        Saved strictly in the active workspace / session artifact directory (never inside `ai-peer-council`).
        """
        session = self.get_session(session_id)
        if not session:
            raise ValueError(f"Unknown session_id: {session_id}")

        turns = self.get_turns(session_id)
        ballots = self.get_mvp_ballots(session_id)

        preferred_dir = output_dir or session.output_dir or self.sessions_dir
        target_dir = resolve_safe_output_dir(
            workspace_path=session.workspace_path,
            council_repo_root=council_repo_root,
            explicit_output_dir=preferred_dir,
        )

        ts_prefix = (session.created_at or utc_now_iso())[:19].replace(":", "").replace("-", "").replace("T", "_")
        slug = slugify(session.topic)

        discussion_path = target_dir / f"{ts_prefix}_{slug}-discussion.md"
        proposal_prompt_path = target_dir / f"{ts_prefix}_{slug}-proposal-and-prompt.md"

        discussion_path.write_text(
            format_discussion_markdown(session, turns, ballots),
            encoding="utf-8",
        )
        proposal_prompt_path.write_text(
            format_proposal_and_prompt_markdown(session),
            encoding="utf-8",
        )

        cleanup_live_exchange_file(session)
        return discussion_path, proposal_prompt_path

    def export_session_markdown(self, session_id: str) -> Path:
        discussion_path, _ = self.export_session_files(session_id)
        return discussion_path
