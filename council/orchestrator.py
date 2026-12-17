"""Core Multi-Agent Council state machine coordinating Phases 0–4."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any
import uuid
from dataclasses import replace

from council.adapters.base import PeerAdapter
from council.adapters.mock import MockPeerAdapter
from council.budget import RoundBudgetTracker, count_words, estimate_session, truncate_to_word_limit
from council.commands import (
    enforce_one_sentence,
    extract_stance,
    parse_owner_input,
    resolve_seat_name,
)
from council.compression import compress_round_to_living_brief
from council.config import CouncilConfig, load_config
from council.secrets import CODEX_SECRET_WARNING, find_sensitive_files
from council.formatting import (
    append_live_notice,
    append_live_round_footer,
    append_live_section_header,
    append_live_turn,
    init_live_exchange_file,
    set_live_status,
    live_exchange_path,
    resolve_safe_output_dir,
)
from council.ledger import CouncilLedger, utc_now_iso
from council.models import (
    BudgetConfig,
    DeadlockResolution,
    LivingBrief,
    MvpBallot,
    MvpVoteOutcome,
    PeerConfig,
    SessionRecord,
    SessionStatus,
    Stance,
    TurnRecord,
    WinSource,
)
from council.prompts import (
    ROLE_SUGGESTION,
    build_celebration_prompt,
    build_interactive_turn_prompt,
    build_mvp_vote_prompt,
    build_peer_qa_prompt,
    build_peer_system_prompt,
    build_round_1_blind_prompt,
)
from council.voting import (
    evaluate_convergence,
    extract_and_strip_hidden_ballot,
    parse_mvp_ballot,
    synthesize_deadlock_from_turns,
    tally_mvp_votes,
)

AdapterFactory = Callable[[PeerConfig, CouncilConfig], PeerAdapter]


class CouncilOrchestrator:
    """
    Deterministic Orchestrator for the Multi-Agent Council:
    - Hot-reloads `council.config.json` on every new session (+ per-session model overrides).
    - Auto-excludes inactive, expired-subscription, or unresponsive peers pre-flight and at runtime.
    - Streams live peer turns immediately to `<active_workspace>/.council/live_exchange.md` (0 extra tokens).
    - Runs parallel Blind Round 1A fan-out (`asyncio.as_completed` live flush).
    - Tracks exact word & exchange limits (~80% soft warning + 100% hard stop).
    - Enforces explicit Owner confirmation before Round 2+ can run.
    - Captures & strips hidden in-round MVP votes (`HiddenVote` + `WinQuote`) for instant 0-token tallying at `/vote`.
    - Exports two clean `.md` files in the active workspace at `/end` or `/vote` (never inside `ai-peer-council`).
    """

    def __init__(
        self,
        repo_root: Path | str | None = None,
        adapter_factory: AdapterFactory | None = None,
    ) -> None:
        self.repo_root = Path(repo_root).resolve() if repo_root else None
        self._adapter_factory = adapter_factory or self._default_adapter_factory
        cfg = load_config(self.repo_root)
        self.ledger = CouncilLedger(cfg.db_path)
        # Host app name (e.g. "claude-code 2.1"), set by the MCP server from `initialize.clientInfo`.
        self.host_name: str = ""
        # Optional hook the MCP server sets per tool call to emit `notifications/progress`.
        self.progress_callback: Callable[[str], None] | None = None

    def _report(self, session: SessionRecord, message: str, *, done: bool = False) -> None:
        """Tell the user what is happening: live-file status line + host progress notification.

        Costs zero model calls and never raises (a UI nicety must not break a round).
        """
        try:
            set_live_status(session, message, done=done)
            if self.progress_callback is not None:
                self.progress_callback(message)
        except Exception:
            pass

    def _default_adapter_factory(self, peer: PeerConfig, config: CouncilConfig) -> PeerAdapter:
        adapter_type = peer.adapter.lower()
        if adapter_type == "mock":
            return MockPeerAdapter(peer)
        if adapter_type == "openai_compat":
            from council.adapters.openai_compat import OpenAICompatAdapter

            return OpenAICompatAdapter(peer, research_config=config.research)
        if adapter_type == "anthropic":
            from council.adapters.anthropic_api import AnthropicAdapter

            return AnthropicAdapter(peer, research_config=config.research)
        if adapter_type == "gemini":
            from council.adapters.gemini_api import GeminiAdapter

            return GeminiAdapter(peer, research_config=config.research)
        if adapter_type == "cli":
            from council.adapters.cli_subprocess import CLISubprocessAdapter

            return CLISubprocessAdapter(peer, research_config=config.research)
        raise ValueError(f"Unsupported peer adapter '{peer.adapter}' for seat '{peer.seat}'")

    def _build_adapters(
        self, peers: list[PeerConfig], config: CouncilConfig
    ) -> dict[str, PeerAdapter]:
        return {p.seat: self._adapter_factory(p, config) for p in peers if p.enabled}

    @staticmethod
    def _normalize_peer_overrides(
        raw_overrides: list[dict[str, Any]] | None,
        known_seats: list[str],
    ) -> list[dict[str, Any]]:
        """Normalize seat aliases (e.g. 'gpt' -> 'ChatGPT', 'sonnet' -> 'Claude') in MCP peer_overrides."""
        if not raw_overrides:
            return []
        normalized: list[dict[str, Any]] = []
        for item in raw_overrides:
            if not isinstance(item, dict) or "seat" not in item:
                continue
            entry = dict(item)
            raw_seat = str(entry["seat"]).strip()
            canonical = resolve_seat_name(raw_seat, known_seats) or raw_seat
            entry["seat"] = canonical
            normalized.append(entry)
        return normalized

    @staticmethod
    def _effective_peer_model(peer: PeerConfig, adapter: PeerAdapter) -> str:
        if peer.model and peer.model.strip():
            return peer.model.strip()
        label_fn = getattr(adapter, "effective_model_label", None)
        if callable(label_fn):
            return str(label_fn())
        return "default"

    def _resolve_winner_model_id(self, session_id: str, winner_peer: PeerConfig) -> str:
        """Look up the actual model_id recorded in session turns (e.g. `codex-cli:gpt-6.2-sol`)."""
        for t in reversed(self.ledger.get_turns(session_id)):
            if t.peer_seat.lower() == winner_peer.seat.lower() and t.model_id:
                return t.model_id
        return winner_peer.model.strip() or "default"

    def start_session(
        self,
        topic: str,
        enhanced_brief: str,
        workspace_path: str | None = None,
        output_dir: str | None = None,
        budget_dict: dict[str, Any] | None = None,
        novote: bool = False,
        peer_overrides: list[dict[str, Any]] | None = None,
        roles: list[str] | None = None,
    ) -> dict[str, Any]:
        """
        Initialize a new council session:
        - Applies both MCP `peer_overrides` and inline topic overrides (`/gpt <model>`, `/exclude <peer>`).
        - Runs pre-flight `healthcheck()` on enabled seats and auto-excludes inactive/unavailable peers.
        - Opens `live_exchange.md` in the active workspace.
        """
        base_config = load_config(self.repo_root)
        base_known_seats = [p.seat for p in base_config.peers]
        parsed_topic = parse_owner_input(topic, base_known_seats)

        combined_overrides = self._normalize_peer_overrides(peer_overrides, base_known_seats)
        for seat, model_val in parsed_topic.model_overrides.items():
            combined_overrides.append({"seat": seat, "model": model_val, "enabled": True})
        for seat in parsed_topic.excluded_seats:
            combined_overrides.append({"seat": seat, "enabled": False})
        for seat, role in parsed_topic.role_overrides.items():
            combined_overrides.append({"seat": seat, "role": role})

        config = load_config(self.repo_root, peer_overrides=combined_overrides or None)
        explicitly_disabled = {
            str(ov["seat"]).lower()
            for ov in combined_overrides
            if ov.get("enabled") is False
        }

        excluded_peers: list[dict[str, str]] = []
        healthy_peers: list[PeerConfig] = []
        peer_summaries: list[dict[str, str]] = []

        for peer in config.peers:
            if not peer.enabled:
                reason = (
                    "Excluded for this session by Owner"
                    if peer.seat.lower() in explicitly_disabled
                    else "Disabled in configuration"
                )
                excluded_peers.append({"seat": peer.seat, "reason": reason})
                continue

            try:
                adapter = self._adapter_factory(peer, config)
                ok, detail = adapter.healthcheck()
            except Exception as exc:
                ok, detail = False, str(exc)

            if not ok:
                excluded_peers.append({"seat": peer.seat, "reason": detail})
                continue

            healthy_peers.append(peer)
            peer_summaries.append(
                {
                    "seat": peer.seat,
                    "model": self._effective_peer_model(peer, adapter),
                    "adapter": peer.adapter,
                }
            )

        if not healthy_peers:
            reasons = "; ".join(f"{e['seat']}: {e['reason']}" for e in excluded_peers) or "no peers configured"
            raise RuntimeError(f"Cannot start council session — no active peers are ready ({reasons}).")

        role_warnings: list[str] = []
        role_suggestion: str | None = None
        wanted_roles = [r.strip() for r in (roles or []) if r and r.strip()]
        if wanted_roles and len(healthy_peers) == 1:
            base = healthy_peers[0]
            healthy_peers = [
                replace(
                    base,
                    seat=f"{base.seat}-{role.title()}",
                    display_name=f"{base.display_name} ({role.title()})",
                    role=role,
                )
                for role in dict.fromkeys(wanted_roles)
            ]
            peer_summaries = [
                {**peer_summaries[0], "seat": p.seat, "role": p.role or ""} for p in healthy_peers
            ]
        elif wanted_roles:
            role_warnings.append(
                "`roles` only applies when exactly one model is available; use `/role <seat>=<role>` "
                "or the `role` field in the config to give seats roles."
            )
        elif len(healthy_peers) == 1 and not healthy_peers[0].role:
            role_suggestion = ROLE_SUGGESTION
        for summary, peer in zip(peer_summaries, healthy_peers):
            if peer.role:
                summary["role"] = peer.role

        effective_novote = bool(novote or parsed_topic.has_novote)
        budget = BudgetConfig.from_dict(budget_dict) if budget_dict else config.default_budget
        ws = str(Path(workspace_path).resolve()) if workspace_path else str(Path.cwd())
        safe_out_dir = resolve_safe_output_dir(
            workspace_path=ws,
            council_repo_root=config.repo_root,
            explicit_output_dir=output_dir,
        )

        session_id = uuid.uuid4().hex[:12]
        living_brief = LivingBrief(goal_and_scope=enhanced_brief.strip())

        session = SessionRecord(
            id=session_id,
            topic=parsed_topic.cleaned_text or topic.strip(),
            enhanced_brief=enhanced_brief.strip(),
            workspace_path=ws,
            output_dir=str(safe_out_dir),
            novote=effective_novote,
            budget=budget,
            living_brief=living_brief,
            peers=healthy_peers,
            status=SessionStatus.ACTIVE,
            current_round=0,
            moderator=self.host_name,
        )
        self.ledger.create_session(session)
        warnings = self._secret_exposure_warnings(healthy_peers, ws) + role_warnings
        live_path = init_live_exchange_file(
            session, excluded_peers=excluded_peers or None, warnings=warnings or None
        )
        set_live_status(session, "Ready. Waiting for Round 1 to start.")

        estimate = estimate_session(len(healthy_peers), budget, effective_novote)
        return {
            "session_id": session.id,
            "topic": session.topic,
            "workspace_path": session.workspace_path,
            "output_dir": session.output_dir,
            "live_exchange_path": str(live_path),
            "novote": session.novote,
            "budget": session.budget.to_dict(),
            "estimate": estimate,
            "peers": peer_summaries,
            "excluded_peers": excluded_peers,
            "warnings": warnings,
            "moderator": self.host_name or None,
            "role_suggestion": role_suggestion,
            "tell_the_owner": (
                f"The council is about to run: {estimate['text']}. To follow the conversation live, "
                f"open `{live_path}` in a side tab; it updates as each model finishes, and its Status line "
                f"shows who is working now."
            ),
        }

    @staticmethod
    def _secret_exposure_warnings(peers: list[PeerConfig], workspace: str) -> list[str]:
        """Warn when a Codex CLI seat is active and the workspace holds files that look like secrets."""
        has_codex = any(
            p.adapter == "cli"
            and (p.cli_provider or p.cli_executable or "").lower() == "codex"
            for p in peers
        )
        if not has_codex:
            return []
        found = find_sensitive_files(workspace)
        if not found:
            return []
        return [f"{CODEX_SECRET_WARNING} Found: {', '.join(found)}."]

    async def run_round_1_blind(self, session_id: str) -> dict[str, Any]:
        """
        Phase 1A: Simultaneous parallel blind initial proposals streamed to `live_exchange.md`.
        Automatically excludes any peer that fails or does not respond (e.g., expired subscription).
        """
        session = self._require_session(session_id)
        config = load_config(self.repo_root)
        adapters = self._build_adapters(session.peers, config)
        all_seats = [p.seat for p in session.peers]

        append_live_section_header(
            session,
            "🔒 Round 1A — Independent Blind Proposals",
            "*Running all active council models in parallel with zero cross-visibility...*",
        )

        prompt = build_round_1_blind_prompt(
            enhanced_brief=session.enhanced_brief,
            workspace_path=session.workspace_path,
            max_words=session.budget.max_words_per_turn,
        )

        async def _call_peer_safe(peer: PeerConfig) -> tuple[PeerConfig, TurnRecord | None, str | None]:
            try:
                sys_prompt = build_peer_system_prompt(
                    peer=peer,
                    all_seats=all_seats,
                    novote=session.novote,
                    max_words_per_turn=session.budget.max_words_per_turn,
                    has_workspace_tools=config.research.peer_workspace_read_only,
                )
                resp = await adapters[peer.seat].generate(
                    system_prompt=sys_prompt,
                    user_prompt=prompt,
                    workspace_path=session.workspace_path,
                    max_words=session.budget.max_words_per_turn,
                )
                cleaned_raw, _ = extract_and_strip_hidden_ballot(peer.seat, resp.content, all_seats)
                if not cleaned_raw.strip():
                    raise RuntimeError(f"Peer '{peer.seat}' returned an empty proposal.")
                # Read the stance BEFORE truncation so a cut-off footer cannot flip BLOCK/CONCERN to ENDORSE.
                stance = extract_stance(cleaned_raw)
                capped_text, _ = truncate_to_word_limit(cleaned_raw, session.budget.max_words_per_turn)
                if stance == Stance.NONE:
                    stance = Stance.ENDORSE
                turn = TurnRecord(
                    session_id=session.id,
                    round_number=1,
                    phase="round_1_blind",
                    peer_seat=peer.seat,
                    model_id=resp.model_id,
                    content=capped_text,
                    stance=stance,
                    word_count=count_words(capped_text),
                )
                return peer, turn, None
            except Exception as exc:
                return peer, None, str(exc).strip()[:240] or "Peer failed to respond"

        tasks = [asyncio.create_task(_call_peer_safe(p)) for p in session.peers]
        turns_by_seat: dict[str, TurnRecord] = {}
        excluded_in_round: list[dict[str, str]] = []
        total_blind = len(tasks)
        done_blind = 0
        pending_seats = [p.seat for p in session.peers]
        self._report(session, f"Round 1A: {', '.join(pending_seats)} are writing independent proposals…")

        for finished in asyncio.as_completed(tasks):
            peer, turn_rec, err_msg = await finished
            done_blind += 1
            pending_seats = [x for x in pending_seats if x != peer.seat]
            waiting = f" Still waiting for {', '.join(pending_seats)}." if pending_seats else ""
            self._report(
                session,
                f"Round 1A: {peer.seat} {'proposed' if err_msg is None else 'did not respond'} "
                f"({done_blind}/{total_blind}).{waiting}",
            )
            if err_msg is not None or turn_rec is None:
                reason = err_msg or "Unresponsive peer"
                excluded_in_round.append({"seat": peer.seat, "reason": reason})
                append_live_notice(
                    session,
                    f"**{peer.seat}** excluded from this session (not responding / inactive: `{reason}`)",
                )
            else:
                turns_by_seat[turn_rec.peer_seat] = turn_rec
                append_live_turn(session, turn_rec)

        if excluded_in_round:
            failed_seats = {e["seat"].lower() for e in excluded_in_round}
            session.peers = [p for p in session.peers if p.seat.lower() not in failed_seats]

        if not turns_by_seat:
            reasons = "; ".join(f"{e['seat']}: {e['reason']}" for e in excluded_in_round)
            raise RuntimeError(f"All council peers failed to respond in Round 1A ({reasons}).")

        # Record in deterministic seat order for DB & prompts
        blind_turns = [turns_by_seat[p.seat] for p in session.peers if p.seat in turns_by_seat]
        for t in blind_turns:
            self.ledger.record_turn(t)

        session.current_round = max(session.current_round, 1)
        self.ledger.update_session(session)

        return {
            "session_id": session.id,
            "round_number": 1,
            "phase": "round_1_blind",
            "live_exchange_path": str(live_exchange_path(session)),
            "excluded_peers": excluded_in_round,
            "proposals": [
                {
                    "seat": t.peer_seat,
                    "model": t.model_id,
                    "word_count": t.word_count,
                    "content": t.content,
                }
                for t in blind_turns
            ],
        }

    async def run_round_1(self, session_id: str) -> dict[str, Any]:
        """
        Execute full Round 1 (Blind 1A parallel proposals + Interactive 1B peer debate)
        in a single MCP call to eliminate extra Moderator round-trips while streaming live to disk.
        """
        blind_res = await self.run_round_1_blind(session_id)
        chat_res = await self.run_interactive_round(session_id, round_number=1)
        combined_excluded = list(blind_res.get("excluded_peers", [])) + list(
            chat_res.get("excluded_peers", [])
        )
        return {
            **chat_res,
            "blind_proposals": blind_res["proposals"],
            "excluded_peers": combined_excluded,
        }

    async def run_interactive_round(
        self,
        session_id: str,
        round_number: int | None = None,
        steering_prompt: str | None = None,
        owner_confirmed_next_round: bool = False,
    ) -> dict[str, Any]:
        """
        Phase 1B / Phase 3: Interactive Peer Chat with:
        - Strict Owner confirmation guardrail for Round 2+ (prevents accidental Round 2 on clarifying questions)
        - Automatic runtime exclusion of unresponsive/expired peers (adapting gracefully to 2 or 1 active peers)
        - Live per-turn Markdown streaming (`live_exchange.md`)
        - Secret ballot footer extraction & stripping (`HiddenVote` + `WinQuote`)
        - Mechanical word/turn budget tracking (~80% soft warning + 100% hard cutoff)
        - Zero-LLM-call deterministic deadlock summary if `BLOCK` remains at cutoff
        """
        session = self._require_session(session_id)
        round_1_completed = self.ledger.has_completed_round(session.id, 1)

        if round_number is not None:
            r_num = round_number
        else:
            r_num = (session.current_round + 1) if round_1_completed else 1

        if (r_num >= 2 or round_1_completed) and not owner_confirmed_next_round:
            raise ValueError(
                f"Cannot start Round {max(2, r_num)} without explicit Owner confirmation "
                "(`owner_confirmed_next_round=True`). When the Owner asks a clarifying question, "
                "answer it directly (or call `council_ask_peer` for `@Model`) instead of starting a new round."
            )

        config = load_config(self.repo_root)
        adapters = self._build_adapters(session.peers, config)
        all_seats = [p.seat for p in session.peers]
        tracker = RoundBudgetTracker(session.budget)
        excluded_in_round: list[dict[str, str]] = []

        prior_round_turns = (
            [
                t
                for t in self.ledger.get_turns(session.id, round_number=1, phase="round_1_blind")
                if t.peer_seat in all_seats
            ]
            if r_num == 1
            else []
        )
        interactive_turns: list[TurnRecord] = []
        latest_stances: dict[str, Stance] = {s: Stance.NONE for s in all_seats}
        soft_warnings_injected = 0

        # If only 1 active peer remains (e.g. two other seats were excluded), skip self-debate in Round 1B
        # while still allowing a single surviving peer to respond to Owner steering in Round 2+.
        if len(session.peers) == 1 and r_num == 1 and prior_round_turns:
            sole_seat = session.peers[0].seat
            sole_stance = prior_round_turns[-1].stance
            latest_stances[sole_seat] = sole_stance if sole_stance != Stance.NONE else Stance.ENDORSE
            append_live_notice(
                session,
                f"Only **{sole_seat}** is active in this session — skipping multi-peer debate in Round 1B.",
            )
        else:
            heading = (
                "💬 Round 1B — Interactive Peer Discussion"
                if r_num == 1
                else f"💬 Round {r_num} — Interactive Peer Discussion"
            )
            subtitle = f"**Owner Steering:** {steering_prompt.strip()}" if steering_prompt else None
            append_live_section_header(session, heading, subtitle)

            max_turns_this_round = 1 if len(session.peers) == 1 else session.budget.max_exchanges_per_round
            peer_idx = 0
            turns_attempted_in_pass = 0
            completed_full_pass = False

            while tracker.can_accept_turn() and tracker.turns_used < max_turns_this_round and session.peers:
                peer = session.peers[peer_idx % len(session.peers)]

                warning_str = None
                if tracker.should_inject_soft_warning and len(session.peers) >= 2:
                    warning_str = tracker.soft_warning_directive()
                    soft_warnings_injected += 1

                allowed_turn_words = min(session.budget.max_words_per_turn, tracker.remaining_words)
                eligible_others = [s for s in all_seats if s.lower() != peer.seat.lower()]
                effective_novote = session.novote or len(eligible_others) == 0

                sys_prompt = build_peer_system_prompt(
                    peer=peer,
                    all_seats=all_seats,
                    novote=effective_novote,
                    max_words_per_turn=allowed_turn_words,
                    has_workspace_tools=config.research.peer_workspace_read_only,
                )
                turn_prompt = build_interactive_turn_prompt(
                    round_number=r_num,
                    peer_seat=peer.seat,
                    living_brief=session.living_brief,
                    round_turns_so_far=prior_round_turns + interactive_turns,
                    max_words=allowed_turn_words,
                    steering_prompt=steering_prompt,
                    soft_warning_directive=warning_str,
                    novote=effective_novote,
                    eligible_other_seats=eligible_others,
                )

                self._report(
                    session,
                    f"Round {r_num} discussion, turn {tracker.turns_used + 1}/{max_turns_this_round}: "
                    f"{peer.seat} is replying…",
                )
                try:
                    # Give ~40 extra words of adapter headroom so secret footer lines are never cut off mid-sentence
                    resp = await adapters[peer.seat].generate(
                        system_prompt=sys_prompt,
                        user_prompt=turn_prompt,
                        workspace_path=session.workspace_path,
                        max_words=allowed_turn_words + (0 if effective_novote else 40),
                    )
                    if not resp.content.strip():
                        raise RuntimeError(f"Peer '{peer.seat}' returned an empty response.")
                except Exception as exc:
                    reason = str(exc).strip()[:240] or "Peer failed to respond"
                    excluded_in_round.append({"seat": peer.seat, "reason": reason})
                    append_live_notice(
                        session,
                        f"**{peer.seat}** excluded mid-round (not responding / inactive: `{reason}`)",
                    )
                    session.peers = [p for p in session.peers if p.seat != peer.seat]
                    all_seats = [p.seat for p in session.peers]
                    latest_stances.pop(peer.seat, None)
                    prior_round_turns = [t for t in prior_round_turns if t.peer_seat in all_seats]
                    self.ledger.update_session(session)

                    if not session.peers:
                        reasons = "; ".join(f"{e['seat']}: {e['reason']}" for e in excluded_in_round)
                        raise RuntimeError(
                            f"All council peers stopped responding during Round {r_num} ({reasons})."
                        ) from exc

                    if len(session.peers) == 1:
                        sole_seat = session.peers[0].seat
                        if latest_stances.get(sole_seat, Stance.NONE) == Stance.NONE:
                            # Seed stance from latest interactive or blind turn if already spoken
                            prior_for_sole = [
                                t
                                for t in (prior_round_turns + interactive_turns)
                                if t.peer_seat == sole_seat and t.stance != Stance.NONE
                            ]
                            if prior_for_sole:
                                latest_stances[sole_seat] = prior_for_sole[-1].stance
                                break
                        else:
                            break
                    continue

                peer_idx += 1
                turns_attempted_in_pass += 1

                # 1. Strip secret ballot lines BEFORE visible truncation, peer sharing, or live streaming
                if not effective_novote:
                    cleaned_visible, hidden_ballot = extract_and_strip_hidden_ballot(
                        peer.seat, resp.content, all_seats
                    )
                    if hidden_ballot is not None:
                        self.ledger.upsert_mvp_ballot(session.id, hidden_ballot)
                else:
                    cleaned_visible = resp.content

                # 2. Enforce visible word cap and stance extraction on cleaned discussion text
                recorded_text, used_words, _ = tracker.record_turn(
                    cleaned_visible, enforce_per_turn_cap=True
                )
                stance = extract_stance(cleaned_visible)
                if stance != Stance.NONE:
                    latest_stances[peer.seat] = stance
                elif len(session.peers) == 1:
                    latest_stances[peer.seat] = Stance.ENDORSE

                turn_rec = TurnRecord(
                    session_id=session.id,
                    round_number=r_num,
                    phase="interactive",
                    peer_seat=peer.seat,
                    model_id=resp.model_id,
                    content=recorded_text,
                    stance=latest_stances[peer.seat] if stance == Stance.NONE else stance,
                    word_count=used_words,
                )
                self.ledger.record_turn(turn_rec)
                interactive_turns.append(turn_rec)

                # 3. Flush immediately to live_exchange.md so Owner sees the turn right away
                append_live_turn(session, turn_rec, turn_index=len(interactive_turns))

                if turns_attempted_in_pass >= len(session.peers):
                    completed_full_pass = True

                if completed_full_pass and all(latest_stances[s] == Stance.ENDORSE for s in all_seats):
                    break

        converged, convergence_note = evaluate_convergence(latest_stances, all_seats)
        if len(all_seats) == 1 and converged:
            convergence_note = f"Single active peer ({all_seats[0]}) recommendation"

        deadlock_res: DeadlockResolution | None = None
        if not converged:
            deadlock_res = synthesize_deadlock_from_turns(
                round_turns=prior_round_turns + interactive_turns,
                latest_stances=latest_stances,
                required_seats=all_seats,
            )

        updated_brief = compress_round_to_living_brief(
            prior_brief=session.living_brief,
            round_turns=prior_round_turns + interactive_turns,
            latest_stances=latest_stances,
            steering_prompt=steering_prompt,
            deadlock_resolution=deadlock_res,
        )
        session.living_brief = updated_brief
        session.current_round = r_num
        self.ledger.update_session(session)

        majority_view = (
            deadlock_res.majority_recommendation
            if deadlock_res
            else updated_brief.current_leading_proposal
        )
        minority_view = (
            deadlock_res.minority_opinion
            if deadlock_res
            else ("; ".join(updated_brief.minority_risks) or "None.")
        )

        self.ledger.save_round_summary(
            session_id=session.id,
            round_number=r_num,
            living_brief=updated_brief,
            converged=converged,
            convergence_note=convergence_note,
            majority_view=majority_view,
            minority_view=minority_view,
            words_used=tracker.words_used,
            turns_used=tracker.turns_used,
        )

        stances_dict = {k: v.value for k, v in latest_stances.items()}
        append_live_round_footer(session, r_num, converged, convergence_note, stances_dict)
        self._report(
            session,
            f"Round {r_num} finished. {convergence_note.rstrip('. ')}. Waiting for the Owner's next step.",
            done=True,
        )

        snap = tracker.snapshot()
        return {
            "session_id": session.id,
            "round_number": r_num,
            "live_exchange_path": str(live_exchange_path(session)),
            "active_peers": all_seats,
            "excluded_peers": excluded_in_round,
            "converged": converged,
            "convergence_note": convergence_note,
            "stances": stances_dict,
            "budget_usage": {
                "turns_used": snap.turns_used,
                "max_exchanges": snap.max_exchanges,
                "words_used": snap.words_used,
                "max_words": snap.max_words,
                "soft_warnings_injected": soft_warnings_injected,
                "hard_stop_reached": snap.hard_stop_reached,
            },
            "deadlock_resolution": (
                {
                    "majority_recommendation": deadlock_res.majority_recommendation,
                    "minority_opinion": deadlock_res.minority_opinion,
                    "tally": deadlock_res.tally,
                }
                if deadlock_res
                else None
            ),
            "living_brief": updated_brief.to_dict(),
            "exchanges": [
                {
                    "seat": t.peer_seat,
                    "model": t.model_id,
                    "stance": t.stance.value,
                    "word_count": t.word_count,
                    "content": t.content,
                }
                for t in interactive_turns
            ],
        }

    async def ask_peer(
        self,
        session_id: str,
        target_peer: str,
        question: str,
    ) -> dict[str, Any]:
        """Phase 2 Checkpoint: Route `@Model <question>` directly to the named peer."""
        session = self._require_session(session_id)
        config = load_config(self.repo_root)
        all_seats = [p.seat for p in session.peers]

        resolved_seat = resolve_seat_name(target_peer, all_seats)
        if not resolved_seat:
            raise ValueError(
                f"Peer '{target_peer}' is not active in this session. Active peers: {', '.join(all_seats)}"
            )

        peer = next(p for p in session.peers if p.seat == resolved_seat)
        adapter = self._adapter_factory(peer, config)

        recent_turns = self.ledger.get_turns(session.id)
        sys_prompt = build_peer_system_prompt(
            peer=peer,
            all_seats=all_seats,
            novote=session.novote,
            max_words_per_turn=session.budget.max_words_per_turn,
            has_workspace_tools=config.research.peer_workspace_read_only,
        )
        user_prompt = build_peer_qa_prompt(
            peer_seat=peer.seat,
            living_brief=session.living_brief,
            recent_turns=recent_turns,
            owner_question=question,
            max_words=session.budget.max_words_per_turn,
        )

        resp = await adapter.generate(
            system_prompt=sys_prompt,
            user_prompt=user_prompt,
            workspace_path=session.workspace_path,
            max_words=session.budget.max_words_per_turn,
        )
        cleaned, _ = extract_and_strip_hidden_ballot(peer.seat, resp.content, all_seats)
        capped, _ = truncate_to_word_limit(cleaned, session.budget.max_words_per_turn)
        turn = self.ledger.record_turn(
            TurnRecord(
                session_id=session.id,
                round_number=max(1, session.current_round),
                phase="peer_qa",
                peer_seat=peer.seat,
                model_id=resp.model_id,
                content=capped,
                stance=extract_stance(capped),
                word_count=count_words(capped),
            )
        )
        append_live_section_header(
            session,
            f"❓ Direct Question to @{peer.seat}",
            f"**Owner:** {question.strip()}",
        )
        append_live_turn(session, turn)

        return {
            "session_id": session.id,
            "seat": peer.seat,
            "model": resp.model_id,
            "word_count": turn.word_count,
            "answer": capped,
            "live_exchange_path": str(live_exchange_path(session)),
        }

    async def run_mvp_vote(self, session_id: str, max_retries: int = 1) -> dict[str, Any]:
        """
        Phase 4: Ultra-fast Blind MVP Vote Tally.
        - Uses hidden ballots (`HiddenVote` + `WinQuote`) already submitted by peers during discussion -> 0 LLM calls!
        - Gracefully skips if <2 active peers participated, and tolerates unresponsive peers on fallback vote calls.
        """
        session = self._require_session(session_id)
        if session.novote:
            return {
                "session_id": session.id,
                "status": "skipped_novote",
                "message": "Session started with /novote; MVP voting skipped.",
            }

        all_seats = [p.seat for p in session.peers]
        if len(all_seats) < 2:
            return {
                "session_id": session.id,
                "status": "single_active_peer_no_vote",
                "winner_seat": None,
                "tally": {},
                "ballots": [],
                "message": "Fewer than 2 active peers participated; MVP voting skipped.",
            }

        active_lower = {s.lower() for s in all_seats}
        stored_ballots = [
            b for b in self.ledger.get_mvp_ballots(session.id) if b.voter_seat.lower() in active_lower
        ]
        valid_by_voter = {
            b.voter_seat.lower(): b
            for b in stored_ballots
            if b.valid and b.voted_for_seat.lower() in active_lower
        }
        quotes_by_seat = {
            b.voter_seat.lower(): b.win_quote
            for b in stored_ballots
            if b.win_quote
        }

        missing_peers = [p for p in session.peers if p.seat.lower() not in valid_by_voter]

        if missing_peers:
            config = load_config(self.repo_root)
            adapters = self._build_adapters(missing_peers, config)
            all_turns = self.ledger.get_turns(session.id)

            async def _lightweight_fallback_vote(peer: PeerConfig) -> MvpBallot:
                other_seats = [s for s in all_seats if s.lower() != peer.seat.lower()]
                sys_prompt = build_peer_system_prompt(
                    peer=peer,
                    all_seats=all_seats,
                    novote=False,
                    max_words_per_turn=70,
                    has_workspace_tools=False,
                )
                retry_err: str | None = None
                last_ballot: MvpBallot | None = None

                for _ in range(max_retries + 1):
                    v_prompt = build_mvp_vote_prompt(
                        voter_seat=peer.seat,
                        eligible_other_seats=other_seats,
                        living_brief=session.living_brief,
                        session_turns=all_turns,
                        retry_error=retry_err,
                    )
                    try:
                        # Note: workspace_path=None disables all file-research tools & agentic loops
                        resp = await adapters[peer.seat].generate(
                            system_prompt=sys_prompt,
                            user_prompt=v_prompt,
                            workspace_path=None,
                            max_words=75,
                        )
                    except Exception:
                        return MvpBallot(
                            voter_seat=peer.seat,
                            voted_for_seat="",
                            justification="Peer did not respond during MVP vote.",
                            valid=False,
                            invalid_reason="peer_unresponsive",
                            win_quote=quotes_by_seat.get(peer.seat.lower(), ""),
                        )

                    self.ledger.record_turn(
                        TurnRecord(
                            session_id=session.id,
                            round_number=max(1, session.current_round),
                            phase="mvp_vote",
                            peer_seat=peer.seat,
                            model_id=resp.model_id,
                            content=resp.content,
                            word_count=count_words(resp.content),
                        )
                    )
                    ballot = parse_mvp_ballot(peer.seat, resp.content, all_seats)
                    if not ballot.win_quote and peer.seat.lower() in quotes_by_seat:
                        ballot.win_quote = quotes_by_seat[peer.seat.lower()]
                    last_ballot = ballot
                    if ballot.valid:
                        return ballot
                    retry_err = ballot.invalid_reason or "invalid_ballot"

                assert last_ballot is not None
                return last_ballot

            fetched = list(await asyncio.gather(*(_lightweight_fallback_vote(p) for p in missing_peers)))
            for b in fetched:
                self.ledger.upsert_mvp_ballot(session.id, b)
                if b.win_quote:
                    quotes_by_seat[b.voter_seat.lower()] = b.win_quote

        ballots = [
            b for b in self.ledger.get_mvp_ballots(session.id) if b.voter_seat.lower() in active_lower
        ]
        for b in ballots:
            if b.valid and b.voted_for_seat.lower() not in active_lower:
                b.valid = False
                b.invalid_reason = "candidate_excluded"

        # Keep deterministic seat order matching session.peers
        ballot_map = {b.voter_seat.lower(): b for b in ballots}
        ordered_ballots = [ballot_map[p.seat.lower()] for p in session.peers if p.seat.lower() in ballot_map]
        outcome: MvpVoteOutcome = tally_mvp_votes(ordered_ballots)

        if outcome.status == "winner" and outcome.winner_seat:
            winner_peer = next(p for p in session.peers if p.seat == outcome.winner_seat)
            pre_submitted_quote = quotes_by_seat.get(winner_peer.seat.lower(), "")
            if pre_submitted_quote:
                celebration = pre_submitted_quote
            else:
                config = load_config(self.repo_root)
                winner_adapter = self._adapter_factory(winner_peer, config)
                highlights = [
                    f"{b.voter_seat}: {b.justification}"
                    for b in ordered_ballots
                    if b.valid and b.voted_for_seat == outcome.winner_seat
                ]
                celebration = await self._request_celebration_line(
                    session=session,
                    winner_peer=winner_peer,
                    highlights=highlights,
                    adapter=winner_adapter,
                )

            session.winner_seat = winner_peer.seat
            session.winner_model_id = self._resolve_winner_model_id(session.id, winner_peer)
            session.win_source = WinSource.PEER_VOTE
            session.celebration_line = celebration
            self.ledger.update_session(session)
            outcome.celebration_line = celebration
        elif outcome.status == "tie_needs_arbitration":
            session.status = SessionStatus.AWAITING_TIE_BREAK
            self.ledger.update_session(session)

        return {
            "session_id": session.id,
            "status": outcome.status,
            "winner_seat": outcome.winner_seat,
            "tally": outcome.tally,
            "celebration_line": outcome.celebration_line,
            "used_cached_hidden_votes": len(missing_peers) == 0,
            "ballots": [
                {
                    "voter": b.voter_seat,
                    "voted_for": b.voted_for_seat,
                    "justification": b.justification,
                    "valid": b.valid,
                    "invalid_reason": b.invalid_reason,
                }
                for b in ordered_ballots
            ],
        }

    async def award_winner(
        self,
        session_id: str,
        winner_peer: str | None = None,
        reason: str = "owner_override",
        decline_tie: bool = False,
    ) -> dict[str, Any]:
        """Owner override (`/ai_winner <model>`) or tie-break arbitration."""
        session = self._require_session(session_id)
        all_seats = [p.seat for p in session.peers]

        if decline_tie:
            session.winner_seat = None
            session.winner_model_id = None
            session.win_source = WinSource.TIE_DECLINED
            session.celebration_line = None
            session.status = SessionStatus.ACTIVE
            self.ledger.update_session(session)
            return {
                "session_id": session.id,
                "status": "tie_declined_no_winner",
                "winner_seat": None,
            }

        if not winner_peer:
            raise ValueError("Specify `winner_peer` or set `decline_tie=True`.")

        resolved = resolve_seat_name(winner_peer, all_seats)
        if not resolved:
            raise ValueError(f"Unknown council peer '{winner_peer}'. Active peers: {', '.join(all_seats)}")

        peer = next(p for p in session.peers if p.seat == resolved)
        was_tie = session.status == SessionStatus.AWAITING_TIE_BREAK
        win_src = WinSource.TIE_ARBITRATED if was_tie else WinSource.OWNER_OVERRIDE

        stored_quotes = {
            b.voter_seat.lower(): b.win_quote
            for b in self.ledger.get_mvp_ballots(session.id)
            if b.win_quote
        }
        if peer.seat.lower() in stored_quotes:
            celebration = stored_quotes[peer.seat.lower()]
        else:
            config = load_config(self.repo_root)
            adapter = self._adapter_factory(peer, config)
            celebration = await self._request_celebration_line(
                session=session,
                winner_peer=peer,
                highlights=[f"Awarded by Owner ({reason})."],
                adapter=adapter,
            )

        winner_model_id = self._resolve_winner_model_id(session.id, peer)
        session.winner_seat = peer.seat
        session.winner_model_id = winner_model_id
        session.win_source = win_src
        session.celebration_line = celebration
        session.status = SessionStatus.ACTIVE
        self.ledger.update_session(session)

        return {
            "session_id": session.id,
            "status": "winner_awarded",
            "winner_seat": peer.seat,
            "winner_model": winner_model_id,
            "win_source": win_src.value,
            "celebration_line": celebration,
        }

    def close_session(
        self,
        session_id: str,
        final_summary: str = "",
        owner_summary: str | None = None,
        implementation_prompt: str | None = None,
        output_dir: str | None = None,
    ) -> dict[str, Any]:
        """
        Finalize session at `/end` or `/vote`, generate the two formatted Markdown files in the
        active workspace (never in `ai-peer-council`), and return All-Time Standings.
        """
        session = self._require_session(session_id)
        config = load_config(self.repo_root)

        if session.novote and session.win_source is None:
            session.win_source = WinSource.NOVOTE

        effective_owner_summary = (owner_summary or final_summary or "").strip()
        session.final_summary = effective_owner_summary
        if implementation_prompt is not None:
            session.implementation_prompt = implementation_prompt.strip()
        if output_dir:
            safe_out = resolve_safe_output_dir(
                workspace_path=session.workspace_path,
                council_repo_root=config.repo_root,
                explicit_output_dir=output_dir,
            )
            session.output_dir = str(safe_out)

        session.status = SessionStatus.CLOSED
        session.closed_at = utc_now_iso()
        self.ledger.update_session(session)

        discussion_path, proposal_prompt_path = self.ledger.export_session_files(
            session.id,
            output_dir=session.output_dir or None,
            council_repo_root=config.repo_root,
        )
        # Always include all configured seats in standings display even if one was excluded this session
        standings_seats = [p.seat for p in config.peers] or [p.seat for p in session.peers]
        scoreboard_data = self.ledger.get_scoreboard(standings_seats)
        scoreboard_md = self.ledger.format_scoreboard_markdown(standings_seats)

        return {
            "session_id": session.id,
            "status": session.status.value,
            "novote": session.novote,
            "winner_seat": session.winner_seat,
            "winner_model": session.winner_model_id,
            "win_source": session.win_source.value if session.win_source else None,
            "celebration_line": session.celebration_line,
            "discussion_path": str(discussion_path),
            "proposal_prompt_path": str(proposal_prompt_path),
            "archive_path": str(discussion_path),
            "scoreboard": scoreboard_data if not session.novote else None,
            "scoreboard_markdown": scoreboard_md if not session.novote else None,
        }

    async def _request_celebration_line(
        self,
        session: SessionRecord,
        winner_peer: PeerConfig,
        highlights: list[str],
        adapter: PeerAdapter,
    ) -> str:
        sys_prompt = (
            f"You are **{winner_peer.display_name}**. "
            "Respond with strictly ONE celebratory closing sentence (max 30 words)."
        )
        prompt = build_celebration_prompt(winner_peer.seat, highlights)
        try:
            # Note: workspace_path=None prevents tool schema injection on celebration quote calls
            resp = await adapter.generate(
                system_prompt=sys_prompt,
                user_prompt=prompt,
                workspace_path=None,
                max_words=35,
            )
            one_line = enforce_one_sentence(resp.content, max_words=30)
            model_id = resp.model_id
        except Exception:
            one_line = "Honored to collaborate with the council and deliver the best solution for the Owner!"
            model_id = winner_peer.model or "default"

        self.ledger.record_turn(
            TurnRecord(
                session_id=session.id,
                round_number=max(1, session.current_round),
                phase="celebration",
                peer_seat=winner_peer.seat,
                model_id=model_id,
                content=one_line,
                word_count=count_words(one_line),
            )
        )
        return one_line

    def _require_session(self, session_id: str) -> SessionRecord:
        session = self.ledger.get_session(session_id)
        if not session:
            raise ValueError(f"Unknown session_id: {session_id}")
        return session
