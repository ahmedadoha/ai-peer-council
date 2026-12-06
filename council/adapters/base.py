"""Base protocol for cross-vendor Council Peer Adapters."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from council.models import PeerConfig


@dataclass
class AdapterResponse:
    peer_seat: str
    model_id: str
    content: str
    tool_calls_made: list[str] = field(default_factory=list)
    raw_metadata: dict[str, Any] = field(default_factory=dict)


class PeerAdapter(ABC):
    """Abstract interface implemented by HTTP API, CLI subprocess, and Mock adapters."""

    def __init__(self, peer_config: PeerConfig) -> None:
        self.peer_config = peer_config

    @abstractmethod
    async def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        workspace_path: str | None = None,
        max_words: int | None = None,
    ) -> AdapterResponse:
        """Generate a single response turn for this council peer."""

    @abstractmethod
    def healthcheck(self) -> tuple[bool, str]:
        """Check whether credentials or CLI binaries for this peer are available."""
