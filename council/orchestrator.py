"""Core Multi-Agent Council state machine coordinating Phases 0–4."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from council.adapters.base import PeerAdapter
from council.adapters.mock import MockPeerAdapter
from council.budget import RoundBudgetTracker, count_words, truncate_to_word_limit
from council.commands import (
    enforce_one_sentence,
    extract_stance,
    parse_owner_input,
    resolve_seat_name,
)
from council.compression import compress_round_to_living_brief
from council.config import CouncilConfig, load_config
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
    build_celebration_prompt,
    build_deadlock_vote_prompt,
    build_interactive_turn_prompt,
    build_mvp_vote_prompt,
    build_peer_qa_prompt,
    build_peer_system_prompt,
    build_round_1_blind_prompt,
)
from council.voting import (
    evaluate_convergence,
    parse_deadlock_ballot,
    parse_mvp_ballot,
    tally_deadlock_votes,
    tally_mvp_votes,
)

AdapterFactory = Callable[[PeerConfig, CouncilConfig], PeerAdapter]


class CouncilOrchestrator:
    """
    Deterministic Orchestrator for the Multi-Agent Council:
    - Hot-reloads `council.config.json` on every new session.
    - Runs parallel Blind Round 1A fan-out (`asyncio.gather`).
    - Tracks exact word & exchange limits (~80% soft warning + 100% hard stop).
    - Parses stances (`ENDORSE`, `CONCERN`, `BLOCK`) and triggers Deadlock Votes only when needed.
    - Compresses round context into `LivingBrief + Open Questions`.
    - Executes simultaneous Blind MVP Voting (rejecting self-votes), 1-sentence celebration, and SQLite scoreboard updates.
    """

    def __init__(
        self,
        repo_root: Path | str | None = None,
        adapter_factory: AdapterFactory | None = None,
    ) -> None:
        self.repo_root = Path(repo_root).resolve() if repo_root else None
        self._adapter_factory = adapter_factory or self._default_adapter_factory
        cfg = load_config(self.repo_root)
        self.ledger = CouncilLedger(cfg.db_path, cfg.sessions_dir)

    def _default_adapter_factory(self, peer: PeerConfig, config: CouncilConfig) -> PeerAdapter:
        # Lazy imports so Phase 2 works before and after Phase 3 HTTP/CLI adapters are loaded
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

            return CLISubprocessAdapter(peer)
        raise ValueError(f"Unsupported peer adapter '{peer.adapter}' for seat '{peer.seat}'")

    def _build_adapters(
        self, peers: list[PeerConfig], config: CouncilConfig
    ) -> dict[str, PeerAdapter]:
        return {p.seat: self._adapter_factory(p, config) for p in peers if p.enabled}

    def start_session(
        self,
        topic: str,
        enhanced_brief: str,
        workspace_path: str | None = None,
        budget_dict: dict[str, Any] | None = None,
        novote: bool = False,
        peer_overrides: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Initialize a new council session (hot-reloading council.config.json)."""
        config = load_config(self.repo_root, peer_overrides=peer_overrides)
        active_peers = config.active_peers()
        known_seats = [p.seat for p in active_peers]

        parsed_topic = parse_owner_input(topic, known_seats)
        effective_novote = bool(novote or parsed_topic.has_novote)
        budget = BudgetConfig.from_dict(budget_dict) if budget_dict else config.default_budget
        ws = str(Path(workspace_path).resolve()) if workspace_path else str(Path.cwd())

        session_id = uuid.uuid4().hex[:12]
        living_brief = LivingBrief(goal_and_scope=enhanced_brief.strip())

        session = SessionRecord(
            id=session_id,
            topic=parsed_topic.cleaned_text or topic.strip(),
            enhanced_brief=enhanced_brief.strip(),
            workspace_path=ws,
            novote=effective_novote,
            budget=budget,
            living_brief=living_brief,
            peers=active_peers,
            status=SessionStatus.ACTIVE,
            current_round=0,
        )
        self.ledger.create_session(session)

        return {
            "session_id": session.id,
            "topic": session.topic,
            "workspace_path": session.workspace_path,
            "novote": session.novote,
            "budget": session.budget.to_dict(),
            "peers": [{"seat": p.seat, "model": p.model, "adapter": p.adapter} for p in active_peers],
        }

    async def run_round_1_blind(self, session_id: str) -> dict[str, Any]:
        """Phase 1A: Simultaneous parallel blind initial proposals with zero cross-visibility."""
        session = self._require_session(session_id)
        config = load_config(self.repo_root)
        adapters = self._build_adapters(session.peers, config)
        all_seats = [p.seat for p in session.peers]

        prompt = build_round_1_blind_prompt(
            enhanced_brief=session.enhanced_brief,
            workspace_path=session.workspace_path,
            max_words=session.budget.max_words_per_turn,
        )

        async def _call_peer(peer: PeerConfig) -> TurnRecord:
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
            capped_text, _ = truncate_to_word_limit(resp.content, session.budget.max_words_per_turn)
            stance = extract_stance(capped_text)
            if stance == Stance.NONE:
                stance = Stance.ENDORSE
            return TurnRecord(
                session_id=session.id,
                round_number=1,
                phase="round_1_blind",
                peer_seat=peer.seat,
                model_id=resp.model_id,
                content=capped_text,
                stance=stance,
                word_count=count_words(capped_text),
            )

        # True parallel execution — peers cannot see each other's initial outputs
        blind_turns = list(await asyncio.gather(*(_call_peer(p) for p in session.peers)))
        for t in blind_turns:
            self.ledger.record_turn(t)

        session.current_round = max(session.current_round, 1)
        self.ledger.update_session(session)

        return {
            "session_id": session.id,
            "round_number": 1,
            "phase": "round_1_blind",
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

    async def run_interactive_round(
        self,
        session_id: str,
        round_number: int | None = None,
        steering_prompt: str | None = None,
    ) -> dict[str, Any]:
        """
        Phase 1B / Phase 3: Interactive Peer Chat with:
        - Mechanical word/turn budget tracking (~80% soft warning + 100% hard cutoff)
        - Explicit convergence tag extraction (`ENDORSE`, `CONCERN`, `BLOCK`)
        - Automatic Deadlock Vote if unresolved `BLOCK` or disagreement remains at round end
        - Context compression into `LivingBrief + Open Questions`
        """
        session = self._require_session(session_id)
        config = load_config(self.repo_root)
        adapters = self._build_adapters(session.peers, config)
        all_seats = [p.seat for p in session.peers]

        r_num = round_number if round_number is not None else max(1, session.current_round or 1)
        tracker = RoundBudgetTracker(session.budget)

        # For Round 1B, seed round context with the revealed Blind 1A proposals (without charging interactive budget)
        prior_round_turns = (
            self.ledger.get_turns(session.id, round_number=1, phase="round_1_blind")
            if r_num == 1
            else []
        )
        interactive_turns: list[TurnRecord] = []
        latest_stances: dict[str, Stance] = {s: Stance.NONE for s in all_seats}
        soft_warnings_injected = 0

        # Iterate through peers in passes until budget hits 100% or council achieves clean unanimous convergence
        peer_idx = 0
        completed_full_pass = False
        while tracker.can_accept_turn():
            peer = session.peers[peer_idx % len(session.peers)]
            peer_idx += 1

            warning_str = None
            if tracker.should_inject_soft_warning:
                warning_str = tracker.soft_warning_directive()
                soft_warnings_injected += 1

            allowed_turn_words = min(session.budget.max_words_per_turn, tracker.remaining_words)
            sys_prompt = build_peer_system_prompt(
                peer=peer,
                all_seats=all_seats,
                novote=session.novote,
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
            )

            resp = await adapters[peer.seat].generate(
                system_prompt=sys_prompt,
                user_prompt=turn_prompt,
                workspace_path=session.workspace_path,
                max_words=allowed_turn_words,
            )

            recorded_text, used_words, _ = tracker.record_turn(resp.content, enforce_per_turn_cap=True)
            stance = extract_stance(resp.content)
            if stance != Stance.NONE:
                latest_stances[peer.seat] = stance

            turn_rec = TurnRecord(
                session_id=session.id,
                round_number=r_num,
                phase="interactive",
                peer_seat=peer.seat,
                model_id=resp.model_id,
                content=recorded_text,
                stance=stance,
                word_count=used_words,
            )
            self.ledger.record_turn(turn_rec)
            interactive_turns.append(turn_rec)

            if peer_idx >= len(session.peers):
                completed_full_pass = True

            # Early stop if every peer has spoken in this round and all explicitly ENDORSE with zero BLOCK/CONCERN
            if completed_full_pass and all(latest_stances[s] == Stance.ENDORSE for s in all_seats):
                break

        converged, convergence_note = evaluate_convergence(latest_stances, all_seats)
        deadlock_res: DeadlockResolution | None = None

        if not converged:
            deadlock_res = await self._run_deadlock_vote(
                session=session,
                round_number=r_num,
                round_turns=prior_round_turns + interactive_turns,
                adapters=adapters,
                config=config,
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

        snap = tracker.snapshot()
        return {
            "session_id": session.id,
            "round_number": r_num,
            "converged": converged,
            "convergence_note": convergence_note,
            "stances": {k: v.value for k, v in latest_stances.items()},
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

    async def _run_deadlock_vote(
        self,
        session: SessionRecord,
        round_number: int,
        round_turns: list[TurnRecord],
        adapters: dict[str, PeerAdapter],
        config: CouncilConfig,
    ) -> DeadlockResolution:
        all_seats = [p.seat for p in session.peers]

        async def _cast(peer: PeerConfig):
            sys_prompt = build_peer_system_prompt(
                peer=peer,
                all_seats=all_seats,
                novote=session.novote,
                max_words_per_turn=80,
                has_workspace_tools=False,
            )
            prompt = build_deadlock_vote_prompt(peer.seat, session.living_brief, round_turns)
            resp = await adapters[peer.seat].generate(
                system_prompt=sys_prompt,
                user_prompt=prompt,
                workspace_path=session.workspace_path,
                max_words=80,
            )
            self.ledger.record_turn(
                TurnRecord(
                    session_id=session.id,
                    round_number=round_number,
                    phase="deadlock_vote",
                    peer_seat=peer.seat,
                    model_id=resp.model_id,
                    content=resp.content,
                    word_count=count_words(resp.content),
                )
            )
            return parse_deadlock_ballot(peer.seat, resp.content, all_seats)

        ballots = list(await asyncio.gather(*(_cast(p) for p in session.peers)))
        return tally_deadlock_votes(ballots)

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
            raise ValueError(f"Unknown council peer '{target_peer}'. Active peers: {', '.join(all_seats)}")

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
        capped, _ = truncate_to_word_limit(resp.content, session.budget.max_words_per_turn)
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
        return {
            "session_id": session.id,
            "seat": peer.seat,
            "model": resp.model_id,
            "word_count": turn.word_count,
            "answer": capped,
        }

    async def run_mvp_vote(self, session_id: str, max_retries: int = 2) -> dict[str, Any]:
        """
        Phase 4: Simultaneous Blind MVP Vote across all 3 peers.
        - Skips automatically if `/novote` is enabled on the session.
        - Rejects self-votes and retries up to `max_retries`.
        - Requests 1-sentence celebration turn from winner if majority achieved.
        """
        session = self._require_session(session_id)
        if session.novote:
            return {
                "session_id": session.id,
                "status": "skipped_novote",
                "message": "Session started with /novote; MVP voting skipped.",
            }

        config = load_config(self.repo_root)
        adapters = self._build_adapters(session.peers, config)
        all_seats = [p.seat for p in session.peers]
        all_turns = self.ledger.get_turns(session.id)

        async def _vote_with_retry(peer: PeerConfig) -> MvpBallot:
            other_seats = [s for s in all_seats if s.lower() != peer.seat.lower()]
            sys_prompt = build_peer_system_prompt(
                peer=peer,
                all_seats=all_seats,
                novote=False,
                max_words_per_turn=80,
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
                resp = await adapters[peer.seat].generate(
                    system_prompt=sys_prompt,
                    user_prompt=v_prompt,
                    workspace_path=session.workspace_path,
                    max_words=80,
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
                last_ballot = ballot
                if ballot.valid:
                    return ballot
                retry_err = ballot.invalid_reason or "invalid_ballot"

            assert last_ballot is not None
            return last_ballot

        ballots = list(await asyncio.gather(*(_vote_with_retry(p) for p in session.peers)))
        self.ledger.save_mvp_ballots(session.id, ballots)
        outcome: MvpVoteOutcome = tally_mvp_votes(ballots)

        if outcome.status == "winner" and outcome.winner_seat:
            winner_peer = next(p for p in session.peers if p.seat == outcome.winner_seat)
            highlights = [
                f"{b.voter_seat}: {b.justification}"
                for b in ballots
                if b.valid and b.voted_for_seat == outcome.winner_seat
            ]
            celebration = await self._request_celebration_line(
                session=session,
                winner_peer=winner_peer,
                highlights=highlights,
                adapter=adapters[winner_peer.seat],
            )
            session.winner_seat = winner_peer.seat
            session.winner_model_id = winner_peer.model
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
            "ballots": [
                {
                    "voter": b.voter_seat,
                    "voted_for": b.voted_for_seat,
                    "justification": b.justification,
                    "valid": b.valid,
                    "invalid_reason": b.invalid_reason,
                }
                for b in ballots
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

        config = load_config(self.repo_root)
        peer = next(p for p in session.peers if p.seat == resolved)
        adapter = self._adapter_factory(peer, config)

        was_tie = session.status == SessionStatus.AWAITING_TIE_BREAK
        win_src = WinSource.TIE_ARBITRATED if was_tie else WinSource.OWNER_OVERRIDE

        celebration = await self._request_celebration_line(
            session=session,
            winner_peer=peer,
            highlights=[f"Awarded by Owner ({reason})."],
            adapter=adapter,
        )

        session.winner_seat = peer.seat
        session.winner_model_id = peer.model
        session.win_source = win_src
        session.celebration_line = celebration
        session.status = SessionStatus.ACTIVE
        self.ledger.update_session(session)

        return {
            "session_id": session.id,
            "status": "winner_awarded",
            "winner_seat": peer.seat,
            "winner_model": peer.model,
            "win_source": win_src.value,
            "celebration_line": celebration,
        }

    def close_session(
        self,
        session_id: str,
        final_summary: str,
    ) -> dict[str, Any]:
        """Finalize session, write Markdown archive, and return Owner-only All-Time Standings."""
        session = self._require_session(session_id)
        if session.novote and session.win_source is None:
            session.win_source = WinSource.NOVOTE

        session.final_summary = final_summary.strip()
        session.status = SessionStatus.CLOSED
        session.closed_at = utc_now_iso()
        self.ledger.update_session(session)

        archive_path = self.ledger.export_session_markdown(session.id)
        all_seats = [p.seat for p in session.peers]
        scoreboard_data = self.ledger.get_scoreboard(all_seats)
        scoreboard_md = self.ledger.format_scoreboard_markdown(all_seats)

        return {
            "session_id": session.id,
            "status": session.status.value,
            "novote": session.novote,
            "winner_seat": session.winner_seat,
            "winner_model": session.winner_model_id,
            "win_source": session.win_source.value if session.win_source else None,
            "celebration_line": session.celebration_line,
            "archive_path": str(archive_path),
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
        resp = await adapter.generate(
            system_prompt=sys_prompt,
            user_prompt=prompt,
            workspace_path=session.workspace_path,
            max_words=35,
        )
        one_line = enforce_one_sentence(resp.content, max_words=30)
        self.ledger.record_turn(
            TurnRecord(
                session_id=session.id,
                round_number=max(1, session.current_round),
                phase="celebration",
                peer_seat=winner_peer.seat,
                model_id=resp.model_id,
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
