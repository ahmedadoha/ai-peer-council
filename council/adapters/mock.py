"""Deterministic MockPeerAdapter for unit and end-to-end simulation tests."""

from __future__ import annotations

from collections.abc import Callable

from council.adapters.base import AdapterResponse, PeerAdapter
from council.models import PeerConfig

ResponderFn = Callable[[PeerConfig, str, str, int], str]


class MockPeerAdapter(PeerAdapter):
    """Scripted or callable in-memory peer adapter requiring zero network calls."""

    def __init__(
        self,
        peer_config: PeerConfig,
        scripted_replies: list[str] | None = None,
        responder: ResponderFn | None = None,
    ) -> None:
        super().__init__(peer_config)
        self.scripted_replies = list(scripted_replies or [])
        self.responder = responder
        self.call_count = 0
        self.seen_prompts: list[tuple[str, str]] = []

    async def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        workspace_path: str | None = None,
        max_words: int | None = None,
    ) -> AdapterResponse:
        self.call_count += 1
        self.seen_prompts.append((system_prompt, user_prompt))

        if self.scripted_replies:
            reply = self.scripted_replies.pop(0)
        elif self.responder is not None:
            reply = self.responder(self.peer_config, system_prompt, user_prompt, self.call_count)
        else:
            reply = (
                f"[{self.peer_config.seat}] Proposal grounded in brief [Assumed].\n"
                "Stance: ENDORSE"
            )

        return AdapterResponse(
            peer_seat=self.peer_config.seat,
            model_id=self.peer_config.model,
            content=reply,
        )

    def healthcheck(self) -> tuple[bool, str]:
        return True, f"Mock adapter ready for {self.peer_config.seat} ({self.peer_config.model})"
