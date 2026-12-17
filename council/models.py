"""Core domain dataclasses and enums for the Multi-Agent Council."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class Stance(str, Enum):
    ENDORSE = "ENDORSE"
    CONCERN = "CONCERN"
    BLOCK = "BLOCK"
    NONE = "NONE"


class SessionStatus(str, Enum):
    ACTIVE = "ACTIVE"
    AWAITING_TIE_BREAK = "AWAITING_TIE_BREAK"
    CLOSED = "CLOSED"


class WinSource(str, Enum):
    PEER_VOTE = "peer_vote"
    OWNER_OVERRIDE = "owner_override"
    TIE_ARBITRATED = "tie_arbitrated"
    TIE_DECLINED = "tie_declined"
    NOVOTE = "novote"


@dataclass
class BudgetConfig:
    max_words_per_turn: int = 180
    max_exchanges_per_round: int = 6
    max_words_per_round: int = 1200
    soft_warning_ratio: float = 0.8

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> BudgetConfig:
        if not data:
            return cls()
        return cls(
            max_words_per_turn=int(data.get("max_words_per_turn", 180)),
            max_exchanges_per_round=int(data.get("max_exchanges_per_round", 6)),
            max_words_per_round=int(data.get("max_words_per_round", 1200)),
            soft_warning_ratio=float(data.get("soft_warning_ratio", 0.8)),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ResearchConfig:
    peer_workspace_read_only: bool = True
    moderator_web_arbitration: bool = True
    max_file_read_bytes: int = 32768
    max_search_matches: int = 40

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> ResearchConfig:
        if not data:
            return cls()
        return cls(
            peer_workspace_read_only=bool(data.get("peer_workspace_read_only", True)),
            moderator_web_arbitration=bool(data.get("moderator_web_arbitration", True)),
            max_file_read_bytes=int(data.get("max_file_read_bytes", 32768)),
            max_search_matches=int(data.get("max_search_matches", 40)),
        )


@dataclass
class PeerConfig:
    seat: str
    display_name: str
    adapter: str  # "openai_compat" | "anthropic" | "gemini" | "cli" | "mock"
    model: str
    base_url: str | None = None
    api_key_env: str | None = None
    cli_provider: str | None = None
    cli_executable: str | None = None
    read_only_tools: list[str] = field(default_factory=lambda: ["Read", "Glob", "Grep"])
    fallback_adapter: str | None = None
    fallback_model: str | None = None
    fallback_on_runtime_error: bool = False
    enabled: bool = True
    role: str | None = None  # optional viewpoint, e.g. "skeptic" (see prompts.ROLE_PRESETS)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PeerConfig:
        seat = str(data["seat"])
        return cls(
            seat=seat,
            display_name=str(data.get("display_name", seat)),
            adapter=str(data.get("adapter", "openai_compat")),
            model=str(data.get("model", "")),
            base_url=data.get("base_url"),
            api_key_env=data.get("api_key_env"),
            cli_provider=data.get("cli_provider"),
            cli_executable=data.get("cli_executable"),
            read_only_tools=list(data.get("read_only_tools", ["Read", "Glob", "Grep"])),
            fallback_adapter=data.get("fallback_adapter"),
            fallback_model=data.get("fallback_model"),
            fallback_on_runtime_error=bool(data.get("fallback_on_runtime_error", False)),
            enabled=bool(data.get("enabled", True)),
            role=(str(data["role"]).strip() or None) if data.get("role") else None,
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class LivingBrief:
    goal_and_scope: str
    confirmed_facts: list[str] = field(default_factory=list)
    current_leading_proposal: str = ""
    peer_stances: dict[str, str] = field(default_factory=dict)
    open_questions: list[str] = field(default_factory=list)
    minority_risks: list[str] = field(default_factory=list)
    steering_notes: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> LivingBrief:
        return cls(
            goal_and_scope=str(data.get("goal_and_scope", "")),
            confirmed_facts=list(data.get("confirmed_facts", [])),
            current_leading_proposal=str(data.get("current_leading_proposal", "")),
            peer_stances=dict(data.get("peer_stances", {})),
            open_questions=list(data.get("open_questions", [])),
            minority_risks=list(data.get("minority_risks", [])),
            steering_notes=list(data.get("steering_notes", [])),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_prompt_block(self) -> str:
        lines = [f"### Goal & Scope\n{self.goal_and_scope.strip()}"]
        if self.confirmed_facts:
            lines.append("### Verified Facts\n" + "\n".join(f"- {f}" for f in self.confirmed_facts))
        if self.current_leading_proposal:
            lines.append(f"### Current Leading Proposal\n{self.current_leading_proposal.strip()}")
        if self.peer_stances:
            stances_str = ", ".join(f"{k}: {v}" for k, v in self.peer_stances.items())
            lines.append(f"### Latest Peer Stances\n{stances_str}")
        if self.minority_risks:
            lines.append("### Minority Risks & Caveats\n" + "\n".join(f"- {r}" for r in self.minority_risks))
        if self.open_questions:
            lines.append("### Open Questions / Unverified Claims\n" + "\n".join(f"- {q}" for q in self.open_questions))
        if self.steering_notes:
            lines.append("### Owner Steering Directives\n" + "\n".join(f"- {s}" for s in self.steering_notes))
        return "\n\n".join(lines)


@dataclass
class TurnRecord:
    session_id: str
    round_number: int
    phase: str  # "round_1_blind" | "interactive" | "peer_qa" | "deadlock_vote" | "mvp_vote" | "celebration"
    peer_seat: str
    model_id: str
    content: str
    stance: Stance = Stance.NONE
    word_count: int = 0
    created_at: str = ""
    id: int | None = None


@dataclass
class DeadlockBallot:
    voter_seat: str
    preferred_seat_or_option: str
    rationale: str


@dataclass
class DeadlockResolution:
    deadlocked: bool
    majority_recommendation: str
    minority_opinion: str
    ballots: list[DeadlockBallot] = field(default_factory=list)
    tally: dict[str, int] = field(default_factory=dict)


@dataclass
class MvpBallot:
    voter_seat: str
    voted_for_seat: str
    justification: str
    valid: bool = True
    invalid_reason: str | None = None
    win_quote: str = ""


@dataclass
class MvpVoteOutcome:
    status: str  # "winner" | "tie_needs_arbitration" | "no_valid_votes"
    winner_seat: str | None
    tally: dict[str, int]
    ballots: list[MvpBallot]
    celebration_line: str | None = None


@dataclass
class SessionRecord:
    id: str
    topic: str
    enhanced_brief: str
    workspace_path: str
    novote: bool
    budget: BudgetConfig
    living_brief: LivingBrief
    peers: list[PeerConfig]
    status: SessionStatus = SessionStatus.ACTIVE
    current_round: int = 0
    output_dir: str = ""
    winner_seat: str | None = None
    winner_model_id: str | None = None
    win_source: WinSource | None = None
    celebration_line: str | None = None
    final_summary: str | None = None
    implementation_prompt: str | None = None
    created_at: str = ""
    closed_at: str | None = None
    moderator: str = ""  # host app that moderates (from MCP clientInfo), e.g. "claude-code 2.1"
