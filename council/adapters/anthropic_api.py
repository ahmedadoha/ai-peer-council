"""Anthropic Messages HTTP REST adapter with optional read-only workspace tool loop."""

from __future__ import annotations

import asyncio
from typing import Any

from council.adapters.base import AdapterResponse, PeerAdapter
from council.adapters.openai_compat import _post_json
from council.config import resolve_api_key
from council.models import PeerConfig, ResearchConfig
from council.research import WorkspaceResearchSandbox


class AnthropicAdapter(PeerAdapter):
    """Calls `https://api.anthropic.com/v1/messages` using pure Python stdlib."""

    def __init__(
        self,
        peer_config: PeerConfig,
        research_config: ResearchConfig | None = None,
        max_tool_rounds: int = 3,
    ) -> None:
        super().__init__(peer_config)
        self.research_config = research_config or ResearchConfig()
        self.max_tool_rounds = max_tool_rounds

    @property
    def endpoint(self) -> str:
        base = (self.peer_config.base_url or "https://api.anthropic.com").rstrip("/")
        return f"{base}/v1/messages"

    async def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        workspace_path: str | None = None,
        max_words: int | None = None,
    ) -> AdapterResponse:
        api_key = resolve_api_key(self.peer_config)
        if not api_key:
            raise RuntimeError(
                f"Missing API key for seat '{self.peer_config.seat}': "
                f"set `{self.peer_config.api_key_env}` in `.env` or environment."
            )

        headers = {
            "Content-Type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "User-Agent": "ai-peer-council/0.1",
        }
        messages: list[dict[str, Any]] = [{"role": "user", "content": user_prompt}]
        sandbox = (
            WorkspaceResearchSandbox(workspace_path, self.research_config)
            if (workspace_path and self.research_config.peer_workspace_read_only)
            else None
        )
        tool_calls_made: list[str] = []

        for round_idx in range(self.max_tool_rounds + 1):
            payload: dict[str, Any] = {
                "model": self.peer_config.model,
                "max_tokens": max(256, int((max_words or 250) * 2.2)),
                "system": system_prompt,
                "messages": messages,
            }
            if sandbox and round_idx < self.max_tool_rounds:
                payload["tools"] = sandbox.anthropic_tools_schema()

            data = await asyncio.to_thread(_post_json, self.endpoint, headers, payload)
            blocks = data.get("content") or []
            tool_uses = [b for b in blocks if b.get("type") == "tool_use"]

            if not tool_uses or not sandbox:
                text_parts = [b.get("text", "") for b in blocks if b.get("type") == "text"]
                return AdapterResponse(
                    peer_seat=self.peer_config.seat,
                    model_id=data.get("model", self.peer_config.model),
                    content="\n".join(text_parts).strip(),
                    tool_calls_made=tool_calls_made,
                )

            messages.append({"role": "assistant", "content": blocks})
            tool_results = []
            for tu in tool_uses:
                fn_name = tu["name"]
                fn_args = tu.get("input") or {}
                tool_calls_made.append(fn_name)
                out = sandbox.execute_tool(fn_name, fn_args)
                tool_results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": tu["id"],
                        "content": out,
                    }
                )
            messages.append({"role": "user", "content": tool_results})

        return AdapterResponse(
            peer_seat=self.peer_config.seat,
            model_id=self.peer_config.model,
            content="[Error: Exceeded max read-only tool rounds]",
            tool_calls_made=tool_calls_made,
        )

    def healthcheck(self) -> tuple[bool, str]:
        if resolve_api_key(self.peer_config):
            return True, f"Ready ({self.peer_config.model} via Anthropic API)"
        return (
            False,
            f"Missing `{self.peer_config.api_key_env}` for {self.peer_config.seat} ({self.peer_config.model})",
        )
