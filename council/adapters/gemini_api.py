"""Google Gemini GenerateContent HTTP REST adapter with read-only workspace tool loop."""

from __future__ import annotations

import asyncio
import urllib.parse
from typing import Any

from council.adapters.base import AdapterResponse, PeerAdapter
from council.adapters.openai_compat import _post_json
from council.config import resolve_api_key
from council.models import PeerConfig, ResearchConfig
from council.research import WorkspaceResearchSandbox


class GeminiAdapter(PeerAdapter):
    """Calls Gemini `generateContent` REST endpoint using pure Python stdlib."""

    def __init__(
        self,
        peer_config: PeerConfig,
        research_config: ResearchConfig | None = None,
        max_tool_rounds: int = 3,
    ) -> None:
        super().__init__(peer_config)
        self.research_config = research_config or ResearchConfig()
        self.max_tool_rounds = max_tool_rounds

    def _endpoint(self, api_key: str) -> str:
        base = (
            self.peer_config.base_url
            or "https://generativelanguage.googleapis.com/v1beta"
        ).rstrip("/")
        safe_key = urllib.parse.quote(api_key, safe="")
        return f"{base}/models/{self.peer_config.model}:generateContent?key={safe_key}"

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
            "User-Agent": "ai-peer-council/0.1",
        }
        contents: list[dict[str, Any]] = [
            {"role": "user", "parts": [{"text": user_prompt}]}
        ]
        sandbox = (
            WorkspaceResearchSandbox(workspace_path, self.research_config)
            if (workspace_path and self.research_config.peer_workspace_read_only)
            else None
        )
        tool_calls_made: list[str] = []
        url = self._endpoint(api_key)

        for round_idx in range(self.max_tool_rounds + 1):
            is_short_lightweight = (workspace_path is None) and bool(max_words and max_words <= 95)
            max_out = 640 if is_short_lightweight else max(2048, int((max_words or 250) * 10))
            payload: dict[str, Any] = {
                "systemInstruction": {"parts": [{"text": system_prompt}]},
                "contents": contents,
                "generationConfig": {
                    # Allow ample token budget for Gemini 3 thinking tokens; visible word cap is enforced by prompts + budget.py
                    "maxOutputTokens": max_out,
                },
            }
            if sandbox and round_idx < self.max_tool_rounds:
                payload["tools"] = sandbox.gemini_tools_schema()

            data = await asyncio.to_thread(_post_json, url, headers, payload)
            candidates = data.get("candidates") or []
            if not candidates:
                return AdapterResponse(
                    peer_seat=self.peer_config.seat,
                    model_id=self.peer_config.model,
                    content="[Gemini returned no candidates]",
                    tool_calls_made=tool_calls_made,
                )

            model_content = candidates[0].get("content") or {}
            parts = model_content.get("parts") or []
            fn_calls = [p["functionCall"] for p in parts if "functionCall" in p]

            if not fn_calls or not sandbox:
                text_out = "\n".join(p.get("text", "") for p in parts if "text" in p).strip()
                return AdapterResponse(
                    peer_seat=self.peer_config.seat,
                    model_id=self.peer_config.model,
                    content=text_out,
                    tool_calls_made=tool_calls_made,
                )

            contents.append({"role": "model", "parts": parts})
            resp_parts = []
            for fc in fn_calls:
                fn_name = fc["name"]
                fn_args = fc.get("args") or {}
                tool_calls_made.append(fn_name)
                result_str = sandbox.execute_tool(fn_name, fn_args)
                resp_parts.append(
                    {
                        "functionResponse": {
                            "name": fn_name,
                            "response": {"result": result_str},
                        }
                    }
                )
            contents.append({"role": "user", "parts": resp_parts})

        return AdapterResponse(
            peer_seat=self.peer_config.seat,
            model_id=self.peer_config.model,
            content="[Error: Exceeded max read-only tool rounds]",
            tool_calls_made=tool_calls_made,
        )

    def healthcheck(self) -> tuple[bool, str]:
        if resolve_api_key(self.peer_config):
            return True, f"Ready ({self.peer_config.model} via Gemini API)"
        return (
            False,
            f"Missing `{self.peer_config.api_key_env}` for {self.peer_config.seat} ({self.peer_config.model})",
        )
