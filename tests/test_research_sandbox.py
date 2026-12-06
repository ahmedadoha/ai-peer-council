"""Security and functional tests for WorkspaceResearchSandbox."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from council.research import WorkspaceResearchSandbox


class TestResearchSandbox(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.ws = Path(self.tmp_dir.name)
        (self.ws / "docs").mkdir()
        (self.ws / "docs" / "architecture.md").write_text(
            "Line 1: Intro\nLine 2: SQLite WAL mode selected\nLine 3: End\n",
            encoding="utf-8",
        )
        (self.ws / ".env").write_text("OPENAI_API_KEY=super-secret-value\n", encoding="utf-8")

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_list_read_and_search_workspace_files(self) -> None:
        sb = WorkspaceResearchSandbox(self.ws)
        listing = sb.list_workspace_files()
        self.assertIn("docs/architecture.md", listing)
        # .env must be hidden from listings!
        self.assertNotIn(".env", listing)

        content = sb.read_workspace_file("docs/architecture.md", 1, 10)
        self.assertIn("2: Line 2: SQLite WAL mode selected", content)

        hits = sb.search_workspace_text("WAL mode")
        self.assertIn("docs/architecture.md:2:", hits)
        # .env secrets must never appear in text search!
        secret_hits = sb.search_workspace_text("super-secret")
        self.assertIn("No matches", secret_hits)

    def test_blocks_path_traversal_and_sensitive_files(self) -> None:
        sb = WorkspaceResearchSandbox(self.ws)
        out_traversal = sb.execute_tool("read_workspace_file", {"relative_path": "../../Windows/win.ini"})
        self.assertIn("Access denied", out_traversal)

        out_env = sb.execute_tool("read_workspace_file", {"relative_path": ".env"})
        self.assertIn("Access denied", out_env)


if __name__ == "__main__":
    unittest.main()
