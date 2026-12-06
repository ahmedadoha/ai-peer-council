"""Pure-Python Stdio JSON-RPC 2.0 MCP Server for Antigravity, Claude Code, and VS Code."""

from __future__ import annotations

import asyncio
import json
import sys
import traceback
from typing import Any

from council import __version__
from council.config import load_config
from council.orchestrator import CouncilOrchestrator

MCP_TOOLS_SCHEMA: list[dict[str, Any]] = [
    {
        "name": "council_start_session",
        "description": (
            "Initialize a new 3-model Multi-Agent Council session after Phase 0 calibration "
            "once the Owner confirms the Enhanced Problem Brief and communication budget."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "topic": {"type": "string", "description": "Original Owner topic (may contain /novote)."},
                "enhanced_brief": {
                    "type": "string",
                    "description": "Clarified Enhanced Problem Brief confirmed by the Owner.",
                },
                "workspace_path": {
                    "type": "string",
                    "description": "Absolute path of the Owner's active workspace folder so peers have read-only file access.",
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
                "peer_overrides": {
                    "type": "array",
                    "description": "Optional one-off model overrides for this session.",
                    "items": {"type": "object"},
                },
            },
            "required": ["topic", "enhanced_brief"],
        },
    },
    {
        "name": "council_run_round_1_blind",
        "description": (
            "Execute Step 1A: Send the confirmed brief simultaneously in parallel to all 3 peers "
            "with zero cross-visibility to prevent early-speaker anchoring."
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
            "Execute Step 1B or Round N+1 interactive peer discussion with ~80% budget warnings, "
            "100% hard cutoff, stance tracking (ENDORSE/CONCERN/BLOCK), automatic Deadlock Vote if needed, "
            "and Living Brief context compression."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string", "description": "Active council session ID."},
                "round_number": {"type": "integer", "description": "Round number (1 for Round 1B, 2+ for subsequent rounds)."},
                "steering_prompt": {
                    "type": "string",
                    "description": "Optional Owner steering instructions, verified Moderator research facts, or constraints for Round N+1.",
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
            "Execute Phase 4 simultaneous blind MVP voting across all 3 peers (no self-voting, "
            "1-sentence justification, 1-sentence winner celebration, or 1-1-1 tie detection)."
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
            "Save the Final Summary & Markdown transcript archive, close the session, "
            "and return the persistent All-Time Standings & Champion Titles to show to the Owner."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string"},
                "final_summary": {"type": "string", "description": "Concise final synthesis of the council's recommendation."},
            },
            "required": ["session_id", "final_summary"],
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

    def __init__(self, orchestrator: CouncilOrchestrator | None = None) -> None:
        self.orchestrator = orchestrator or CouncilOrchestrator()

    async def handle_tool_call(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name == "council_start_session":
            return self.orchestrator.start_session(
                topic=str(args["topic"]),
                enhanced_brief=str(args["enhanced_brief"]),
                workspace_path=args.get("workspace_path"),
                budget_dict=args.get("budget"),
                novote=bool(args.get("novote", False)),
                peer_overrides=args.get("peer_overrides"),
            )
        if name == "council_run_round_1_blind":
            return await self.orchestrator.run_round_1_blind(str(args["session_id"]))
        if name == "council_run_interactive_chat":
            return await self.orchestrator.run_interactive_round(
                session_id=str(args["session_id"]),
                round_number=int(args["round_number"]) if args.get("round_number") is not None else None,
                steering_prompt=args.get("steering_prompt"),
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
                final_summary=str(args["final_summary"]),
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
            client_proto = (msg.get("params") or {}).get("protocolVersion") or "2024-11-05"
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
