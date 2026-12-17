"""Pure-Python Stdio JSON-RPC 2.0 MCP Server for Antigravity, ChatGPT Desktop (Codex), Claude Code, and VS Code."""

from __future__ import annotations

import asyncio
import json
import sys
import traceback
from collections.abc import Callable
from typing import Any

from council import __version__
from council.config import load_config
from council.orchestrator import CouncilOrchestrator

MCP_TOOLS_SCHEMA: list[dict[str, Any]] = [
    {
        "name": "council_start_session",
        "description": (
            "Initialize a new Multi-Agent Council session after Phase 0 calibration "
            "once the Owner confirms the Enhanced Problem Brief and communication budget. "
            "Supports optional per-session model overrides or peer exclusions via `peer_overrides` "
            "(or inline flags like `/gpt <model>`, `/claude <model>`, `/exclude <peer>` in `topic`), "
            "auto-excludes any inactive/unauthenticated seats, and opens `live_exchange.md` in the active workspace."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "topic": {
                    "type": "string",
                    "description": (
                        "Original Owner topic (may contain `/novote`, `/gpt <model>`, "
                        "`/model <seat>=<model>`, or `/exclude <peer>`)."
                    ),
                },
                "enhanced_brief": {
                    "type": "string",
                    "description": "Clarified Enhanced Problem Brief confirmed by the Owner.",
                },
                "workspace_path": {
                    "type": "string",
                    "description": "Absolute path of the Owner's active project/workspace folder.",
                },
                "output_dir": {
                    "type": "string",
                    "description": (
                        "Optional folder where `live_exchange.md` and final `.md` files should be saved "
                        "(defaults to `<workspace_path>/.council`; NEVER pass the `ai-peer-council` repo)."
                    ),
                },
                "novote": {
                    "type": "boolean",
                    "description": "Set true if /novote was requested to skip MVP voting.",
                },
                "budget": {
                    "type": "object",
                    "description": "Optional custom budget overrides (max_words_per_turn, max_exchanges_per_round, max_words_per_round).",
                    "properties": {
                        "max_words_per_turn": {"type": "integer"},
                        "max_exchanges_per_round": {"type": "integer"},
                        "max_words_per_round": {"type": "integer"},
                    },
                },
                "roles": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": (
                        "Only when exactly one model is available: split it into one seat per role "
                        "(e.g. [\"skeptic\", \"security\", \"cost\"]) so the council can debate. "
                        "Use after the Owner agrees to the `role_suggestion` from a previous start result."
                    ),
                },
                "peer_overrides": {
                    "type": "array",
                    "description": (
                        "Optional per-session model overrides or seat exclusions requested by the Owner "
                        "(e.g., `[{\"seat\": \"ChatGPT\", \"model\": \"gpt-6.2-sol\"}]` or "
                        "`[{\"seat\": \"Claude\", \"enabled\": false}]`)."
                    ),
                    "items": {
                        "type": "object",
                        "properties": {
                            "seat": {
                                "type": "string",
                                "description": "Council seat or alias (e.g., 'ChatGPT', 'Claude', 'Gemini').",
                            },
                            "model": {
                                "type": "string",
                                "description": "Requested model ID override for this session.",
                            },
                            "enabled": {
                                "type": "boolean",
                                "description": "Set false to exclude this seat for this session.",
                            },
                        },
                        "required": ["seat"],
                    },
                },
            },
            "required": ["topic", "enhanced_brief", "workspace_path"],
        },
    },
    {
        "name": "council_run_round_1",
        "description": (
            "Execute full Round 1 (Step 1A parallel blind proposals + Step 1B interactive peer discussion) "
            "in one call while streaming every peer response live to `live_exchange.md`. It can take a few minutes: "
            "before calling it, tell the Owner to open `live_exchange_path` in a side tab to watch live."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string", "description": "Active council session ID."}
            },
            "required": ["session_id"],
        },
    },
    {
        "name": "council_run_round_1_blind",
        "description": (
            "Execute Step 1A only: Send the confirmed brief simultaneously in parallel to all active peers "
            "with zero cross-visibility (prefer `council_run_round_1` to run 1A + 1B without extra Moderator latency)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string", "description": "Active council session ID."}
            },
            "required": ["session_id"],
        },
    },
    {
        "name": "council_run_interactive_chat",
        "description": (
            "Execute Round N+1 (or standalone Step 1B) interactive peer discussion. "
            "IMPORTANT: NEVER call this for Round 2+ when the Owner asks a clarification question! "
            "Round 2+ is allowed ONLY when the Owner explicitly requests starting another round (`owner_confirmed_next_round=true`)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string", "description": "Active council session ID."},
                "round_number": {"type": "integer", "description": "Round number (2+ for subsequent rounds)."},
                "owner_confirmed_next_round": {
                    "type": "boolean",
                    "description": (
                        "MUST be true for Round 2+. Set true ONLY when the Owner explicitly confirmed or requested "
                        "starting a new discussion round. NEVER set true to answer Owner clarification questions."
                    ),
                },
                "steering_prompt": {
                    "type": "string",
                    "description": "Owner steering instructions, verified Moderator research facts, or constraints for Round N+1.",
                },
            },
            "required": ["session_id"],
        },
    },
    {
        "name": "council_ask_peer",
        "description": "Route an `@Model <question>` follow-up from the Owner directly to that specific council peer.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string"},
                "target_peer": {"type": "string", "description": "Target peer seat or alias (e.g., Claude, ChatGPT, Gemini)."},
                "question": {"type": "string", "description": "Owner's direct question for that peer."},
            },
            "required": ["session_id", "target_peer", "question"],
        },
    },
    {
        "name": "council_run_mvp_vote",
        "description": (
            "Execute Phase 4 instant MVP Vote tally using the secret ballots peers already cast during discussion "
            "(0 extra LLM calls in normal sessions; handles 1-1-1 tie detection and winner quote)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string"}
            },
            "required": ["session_id"],
        },
    },
    {
        "name": "council_award_winner",
        "description": "Handle Owner winner override (`/ai_winner <model>`) or arbitrate/decline a 1-1-1 MVP tie.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string"},
                "winner_peer": {"type": "string", "description": "Winning peer seat/alias (omit if decline_tie=true)."},
                "reason": {"type": "string", "description": "Reason label (e.g., owner_override or tie_break)."},
                "decline_tie": {"type": "boolean", "description": "True if Owner declines to break a tie (awards no winner)."},
            },
            "required": ["session_id"],
        },
    },
    {
        "name": "council_close_session",
        "description": (
            "Called ONLY when closing the session (`/end` or `/vote`). Generates two well-formatted `.md` files "
            "in the active workspace (never in `ai-peer-council`): "
            "(1) `<topic>-discussion.md` (full formatted peer exchange) and "
            "(2) `<topic>-proposal-and-prompt.md` (Part 1: plain Owner Summary; Part 2: detailed AI Implementation Prompt & risks), "
            "then returns the All-Time Council Standings."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string"},
                "owner_summary": {
                    "type": "string",
                    "description": (
                        "Part 1 — For the Owner: Readable, concise, plain-language explanation of the recommendation, "
                        "why it was chosen (simple rationale), and key trade-offs (no AI-to-AI jargon)."
                    ),
                },
                "implementation_prompt": {
                    "type": "string",
                    "description": (
                        "Part 2 — Ready-to-Use AI Implementation Prompt: Detailed, self-contained specification, "
                        "architecture decisions, target files/components, step-by-step plan, verification criteria, "
                        "and risks to mitigate—ready for the next coding AI to follow directly."
                    ),
                },
                "output_dir": {
                    "type": "string",
                    "description": "Optional target folder in the active project or discussion artifact directory.",
                },
                "final_summary": {
                    "type": "string",
                    "description": "Legacy alias for `owner_summary`.",
                },
            },
            "required": ["session_id", "owner_summary", "implementation_prompt"],
        },
    },
    {
        "name": "council_get_scoreboard",
        "description": "Return the persistent All-Time Council MVP Standings & Champion Titles (for Owner viewing only).",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
]


class CouncilMCPServer:
    """Handles MCP JSON-RPC 2.0 requests and dispatches them to CouncilOrchestrator."""

    def __init__(
        self,
        orchestrator: CouncilOrchestrator | None = None,
        send: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.orchestrator = orchestrator or CouncilOrchestrator()
        # Writer for out-of-band JSON-RPC notifications (progress); injectable for tests.
        self._send = send or _write_rpc_message

    def _make_progress_callback(self, token: Any) -> Callable[[str], None]:
        """Build a callback that emits MCP `notifications/progress` for this tool call."""
        counter = {"n": 0}

        def _emit(message: str) -> None:
            counter["n"] += 1
            self._send(
                {
                    "jsonrpc": "2.0",
                    "method": "notifications/progress",
                    "params": {"progressToken": token, "progress": counter["n"], "message": message},
                }
            )

        return _emit

    async def handle_tool_call(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name == "council_start_session":
            return self.orchestrator.start_session(
                topic=str(args["topic"]),
                enhanced_brief=str(args["enhanced_brief"]),
                workspace_path=args.get("workspace_path"),
                output_dir=args.get("output_dir"),
                budget_dict=args.get("budget"),
                novote=bool(args.get("novote", False)),
                peer_overrides=args.get("peer_overrides"),
                roles=args.get("roles"),
            )
        if name == "council_run_round_1":
            return await self.orchestrator.run_round_1(str(args["session_id"]))
        if name == "council_run_round_1_blind":
            return await self.orchestrator.run_round_1_blind(str(args["session_id"]))
        if name == "council_run_interactive_chat":
            return await self.orchestrator.run_interactive_round(
                session_id=str(args["session_id"]),
                round_number=int(args["round_number"]) if args.get("round_number") is not None else None,
                steering_prompt=args.get("steering_prompt"),
                owner_confirmed_next_round=bool(args.get("owner_confirmed_next_round", False)),
            )
        if name == "council_ask_peer":
            return await self.orchestrator.ask_peer(
                session_id=str(args["session_id"]),
                target_peer=str(args["target_peer"]),
                question=str(args["question"]),
            )
        if name == "council_run_mvp_vote":
            return await self.orchestrator.run_mvp_vote(str(args["session_id"]))
        if name == "council_award_winner":
            return await self.orchestrator.award_winner(
                session_id=str(args["session_id"]),
                winner_peer=args.get("winner_peer"),
                reason=str(args.get("reason", "owner_override")),
                decline_tie=bool(args.get("decline_tie", False)),
            )
        if name == "council_close_session":
            return self.orchestrator.close_session(
                session_id=str(args["session_id"]),
                final_summary=str(args.get("final_summary", "")),
                owner_summary=args.get("owner_summary"),
                implementation_prompt=args.get("implementation_prompt"),
                output_dir=args.get("output_dir"),
            )
        if name == "council_get_scoreboard":
            cfg = load_config(self.orchestrator.repo_root)
            seats = [p.seat for p in cfg.active_peers()]
            return {
                "scoreboard": self.orchestrator.ledger.get_scoreboard(seats),
                "scoreboard_markdown": self.orchestrator.ledger.format_scoreboard_markdown(seats),
            }
        raise ValueError(f"Unknown tool: {name}")

    async def handle_jsonrpc(self, msg: dict[str, Any]) -> dict[str, Any] | None:
        method = msg.get("method", "")
        msg_id = msg.get("id")

        # Notifications (no id) require no response
        if msg_id is None:
            return None

        if method == "initialize":
            init_params = msg.get("params") or {}
            client_proto = init_params.get("protocolVersion") or "2024-11-05"
            client_info = init_params.get("clientInfo") or {}
            if isinstance(client_info, dict) and client_info.get("name"):
                host = str(client_info["name"]).strip()
                if client_info.get("version"):
                    host = f"{host} {str(client_info['version']).strip()}"
                self.orchestrator.host_name = host
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "protocolVersion": client_proto,
                    "capabilities": {"tools": {}},
                    "serverInfo": {
                        "name": "ai-peer-council",
                        "version": __version__,
                    },
                },
            }

        if method == "ping":
            return {"jsonrpc": "2.0", "id": msg_id, "result": {}}

        if method == "tools/list":
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {"tools": MCP_TOOLS_SCHEMA},
            }

        if method == "tools/call":
            params = msg.get("params") or {}
            tool_name = str(params.get("name", ""))
            tool_args = params.get("arguments") or {}
            token = (params.get("_meta") or {}).get("progressToken")
            self.orchestrator.progress_callback = (
                self._make_progress_callback(token) if token is not None else None
            )
            try:
                result_obj = await self.handle_tool_call(tool_name, tool_args)
                return {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "result": {
                        "content": [
                            {
                                "type": "text",
                                "text": json.dumps(result_obj, indent=2, ensure_ascii=False),
                            }
                        ],
                        "isError": False,
                    },
                }
            except Exception as exc:
                self.orchestrator.progress_callback = None
                err_text = f"Council tool error in `{tool_name}`: {exc}\n{traceback.format_exc(limit=3)}"
                return {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "result": {
                        "content": [{"type": "text", "text": err_text}],
                        "isError": True,
                    },
                }

        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }


def _read_next_rpc_message() -> dict[str, Any] | None:
    """Read either newline-delimited JSON-RPC (MCP standard) or Content-Length framed JSON-RPC."""
    while True:
        line = sys.stdin.buffer.readline()
        if not line:
            return None
        stripped = line.strip()
        if not stripped:
            continue

        if stripped.lower().startswith(b"content-length:"):
            length = int(stripped.split(b":", 1)[1].strip())
            # Consume remaining headers up to blank line
            while True:
                hdr = sys.stdin.buffer.readline()
                if not hdr or hdr.strip() == b"":
                    break
            body = sys.stdin.buffer.read(length)
            return json.loads(body.decode("utf-8"))

        return json.loads(stripped.decode("utf-8"))


def _write_rpc_message(payload: dict[str, Any]) -> None:
    encoded = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
    sys.stdout.buffer.write(encoded)
    sys.stdout.buffer.flush()


def run_stdio_server() -> None:
    server = CouncilMCPServer()
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        while True:
            msg = _read_next_rpc_message()
            if msg is None:
                break
            resp = loop.run_until_complete(server.handle_jsonrpc(msg))
            if resp is not None:
                _write_rpc_message(resp)
    finally:
        loop.close()


if __name__ == "__main__":
    run_stdio_server()
