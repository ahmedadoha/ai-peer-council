"""Stdio integration test for `council.mcp_server` over real child-process pipes."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class TestMCPStdioServer(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.test_repo_root = Path(self.tmp_dir.name)
        (self.test_repo_root / "council.config.json").write_text(
            json.dumps(
                {
                    "council_name": "MCP Test Council",
                    "peers": [
                        {"seat": "Gemini", "adapter": "mock", "model": "gemini-mock"},
                        {"seat": "ChatGPT", "adapter": "mock", "model": "gpt-mock"},
                        {"seat": "Claude", "adapter": "mock", "model": "claude-mock"},
                    ],
                }
            ),
            encoding="utf-8",
        )
        self.code_root = Path(__file__).resolve().parent.parent

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_stdio_initialize_list_and_session_lifecycle(self) -> None:
        env = os.environ.copy()
        env["PYTHONPATH"] = str(self.code_root)
        env["COUNCIL_REPO_ROOT"] = str(self.test_repo_root)

        proc = subprocess.Popen(
            [sys.executable, "-m", "council", "mcp"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            env=env,
        )
        assert proc.stdin is not None and proc.stdout is not None

        def rpc(payload: dict) -> dict:
            proc.stdin.write(json.dumps(payload) + "\n")
            proc.stdin.flush()
            line = proc.stdout.readline()
            self.assertTrue(line, "Expected JSON-RPC response line from MCP server")
            return json.loads(line)

        try:
            init_resp = rpc(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {"protocolVersion": "2025-03-26", "capabilities": {}},
                }
            )
            self.assertEqual(init_resp["result"]["serverInfo"]["name"], "ai-peer-council")

            # Notification (no id -> no response)
            proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
            proc.stdin.flush()

            tools_resp = rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
            tool_names = [t["name"] for t in tools_resp["result"]["tools"]]
            self.assertEqual(len(tool_names), 8)
            self.assertIn("council_start_session", tool_names)
            self.assertIn("council_run_round_1_blind", tool_names)

            start_resp = rpc(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {
                        "name": "council_start_session",
                        "arguments": {
                            "topic": "MCP Smoke Test",
                            "enhanced_brief": "Verify full stdio round trip.",
                            "workspace_path": str(self.test_repo_root),
                        },
                    },
                }
            )
            self.assertFalse(start_resp["result"]["isError"])
            started_data = json.loads(start_resp["result"]["content"][0]["text"])
            sid = started_data["session_id"]

            blind_resp = rpc(
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {
                        "name": "council_run_round_1_blind",
                        "arguments": {"session_id": sid},
                    },
                }
            )
            self.assertFalse(blind_resp["result"]["isError"])
            blind_data = json.loads(blind_resp["result"]["content"][0]["text"])
            self.assertEqual(len(blind_data["proposals"]), 3)
        finally:
            proc.stdin.close()
            proc.stdout.close()
            if proc.stderr is not None:
                proc.stderr.close()
            proc.wait(timeout=10)


if __name__ == "__main__":
    unittest.main()
