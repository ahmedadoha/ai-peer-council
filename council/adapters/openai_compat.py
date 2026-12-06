"""OpenAI / OpenAI-compatible HTTP REST adapter (ChatGPT, OpenRouter, FreeLLMAPI, Ollama)."""

from __future__ import annotations

import asyncio
import json
import urllib.error
import urllib.request
from typing import Any

from council.adapters.base import AdapterResponse, PeerAdapter
from council.config import resolve_api_key
from council.models import PeerConfig, ResearchConfig
from council.research import WorkspaceResearchSandbox


def _post_json(url: str, headers: dict[str, str], payload: dict[str, Any], timeout: int = 120) -> dict[str, Any]:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        detail = err.read().decode("utf-8", errors="replace")[:500]
        raise RuntimeError(f"HTTP {err.code} from {url}: {detail}") from err


class OpenAICompatAdapter(PeerAdapter):
    """Calls `/chat/completions` with an optional read-only workspace tool loop."""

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
        base = (self.peer_config.base_url or "https://api.openai.com/v1").rstrip("/")
        return f"{base}/chat/completions"

    async def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        workspace_path: str | None = None,
        max_words: int | None = None,
    ) -> AdapterResponse:
        api_key = resolve_api_key(self.peer_config)
        is_local = "localhost" in self.endpoint or "127.0.0.1" in self.endpoint
        if not api_key and not is_local:
            raise RuntimeError(
                f"Missing API key for seat '{self.peer_config.seat}': "
                f"set `{self.peer_config.api_key_env}` in `.env` or environment."
            )

        headers = {
            "Content-Type": "application/json",
            "User-Agent": "ai-peer-council/0.1",
        }
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        sandbox = (
            WorkspaceResearchSandbox(workspace_path, self.research_config)
            if (workspace_path and self.research_config.peer_workspace_read_only)
            else None
        )
        tool_calls_made: list[str] = []

        for round_idx in range(self.max_tool_rounds + 1):
            payload: dict[str, Any] = {
                "model": self.peer_config.model,
                "messages": messages,
            }
            if max_words:
                is_short_lightweight = (workspace_path is None) and (max_words <= 95)
                # Allow headroom for reasoning-model internal tokens (e.g. gpt-oss-120b / o3); visible words are capped in budget.py
                payload["max_tokens"] = 640 if is_short_lightweight else max(1536, int(max_words * 8))
            if sandbox and round_idx < self.max_tool_rounds:
                payload["tools"] = sandbox.openai_tools_schema()

            data = await asyncio.to_thread(_post_json, self.endpoint, headers, payload)
            choice = data["choices"][0]["message"]
            tool_calls = choice.get("tool_calls") or []

            if not tool_calls or not sandbox:
                content = choice.get("content") or ""
                return AdapterResponse(
                    peer_seat=self.peer_config.seat,
                    model_id=data.get("model", self.peer_config.model),
                    content=str(content).strip(),
                    tool_calls_made=tool_calls_made,
                )

            messages.append(choice)
            for tc in tool_calls:
                fn_name = tc["function"]["name"]
                try:
                    fn_args = json.loads(tc["function"].get("arguments") or "{}")
                except json.JSONDecodeError:
                    fn_args = {}
                tool_calls_made.append(fn_name)
                tool_output = sandbox.execute_tool(fn_name, fn_args)
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc["id"],
                        "content": tool_output,
                    }
                )

        return AdapterResponse(
            peer_seat=self.peer_config.seat,
            model_id=self.peer_config.model,
            content="[Error: Exceeded max read-only tool rounds]",
            tool_calls_made=tool_calls_made,
        )

    def healthcheck(self) -> tuple[bool, str]:
        api_key = resolve_api_key(self.peer_config)
        is_local = "localhost" in self.endpoint or "127.0.0.1" in self.endpoint
        if api_key or is_local:
            return True, f"Ready ({self.peer_config.model} via {self.endpoint})"
        return (
            False,
            f"Missing `{self.peer_config.api_key_env}` for {self.peer_config.seat} ({self.peer_config.model})",
        )
