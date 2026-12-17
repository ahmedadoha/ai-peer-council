"""Path-jailed, strictly read-only workspace tools for HTTP API Council Peers."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from council.models import ResearchConfig
from council.secrets import SENSITIVE_DIR_NAMES, is_sensitive_name, is_sensitive_path

IGNORED_DIRS = {
    ".git",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
    ".pytest_cache",
    "dist",
    "build",
    ".idea",
    ".vscode",
}


class WorkspaceResearchSandbox:
    """
    Provides strictly read-only file discovery, reading, and text search
    jailed inside `workspace_path`, blocking path traversal and secret files.
    """

    def __init__(
        self,
        workspace_path: str | Path,
        config: ResearchConfig | None = None,
    ) -> None:
        self.root = Path(workspace_path).resolve()
        self.config = config or ResearchConfig()

    def _resolve_safe_path(self, relative_path: str) -> Path:
        cleaned = relative_path.strip().lstrip("/\\") or "."
        candidate = (self.root / cleaned).resolve()
        if not candidate.is_relative_to(self.root):
            raise PermissionError(f"Access denied: '{relative_path}' escapes workspace root.")
        rel = candidate.relative_to(self.root).as_posix()
        if rel != "." and is_sensitive_path(rel):
            raise PermissionError(f"Access denied: '{candidate.name}' is a protected secret file.")
        return candidate

    def list_workspace_files(self, subdir: str = ".", max_entries: int = 120) -> str:
        target = self._resolve_safe_path(subdir)
        if not target.exists():
            return f"Directory not found: {subdir}"
        if target.is_file():
            return str(target.relative_to(self.root)).replace("\\", "/")

        results: list[str] = []
        for dirpath, dirnames, filenames in os.walk(target):
            dirnames[:] = [
                d for d in sorted(dirnames) if d not in IGNORED_DIRS and d.lower() not in SENSITIVE_DIR_NAMES
            ]
            for fname in sorted(filenames):
                if is_sensitive_name(fname):
                    continue
                full = Path(dirpath) / fname
                rel = str(full.relative_to(self.root)).replace("\\", "/")
                results.append(rel)
                if len(results) >= max_entries:
                    results.append(f"... (truncated at {max_entries} files)")
                    return "\n".join(results)
        return "\n".join(results) if results else "(No files found)"

    def read_workspace_file(
        self,
        relative_path: str,
        start_line: int = 1,
        end_line: int = 200,
    ) -> str:
        target = self._resolve_safe_path(relative_path)
        if not target.is_file():
            return f"File not found: {relative_path}"

        raw_bytes = target.read_bytes()[: self.config.max_file_read_bytes]
        text = raw_bytes.decode("utf-8", errors="replace")
        lines = text.splitlines()

        s_idx = max(1, int(start_line))
        e_idx = min(len(lines), max(s_idx, int(end_line)))
        numbered = [f"{i}: {lines[i - 1]}" for i in range(s_idx, e_idx + 1)]
        header = f"File: {relative_path} (lines {s_idx}-{e_idx} of {len(lines)})"
        return header + "\n" + "\n".join(numbered)

    def search_workspace_text(self, pattern: str, subdir: str = ".") -> str:
        if not pattern.strip():
            return "Empty search pattern."
        target = self._resolve_safe_path(subdir)
        if not target.exists():
            return f"Path not found: {subdir}"

        try:
            regex = re.compile(pattern, re.IGNORECASE)
        except re.error:
            regex = re.compile(re.escape(pattern), re.IGNORECASE)

        hits: list[str] = []
        files_to_scan: list[Path] = []
        if target.is_file():
            files_to_scan.append(target)
        else:
            for dirpath, dirnames, filenames in os.walk(target):
                dirnames[:] = [
                d for d in sorted(dirnames) if d not in IGNORED_DIRS and d.lower() not in SENSITIVE_DIR_NAMES
            ]
                for fname in sorted(filenames):
                    if not is_sensitive_name(fname):
                        files_to_scan.append(Path(dirpath) / fname)

        for fpath in files_to_scan:
            try:
                if fpath.stat().st_size > 512_000:
                    continue
                content = fpath.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue

            rel = str(fpath.relative_to(self.root)).replace("\\", "/")
            for idx, line in enumerate(content.splitlines(), start=1):
                if regex.search(line):
                    hits.append(f"{rel}:{idx}: {line.strip()[:180]}")
                    if len(hits) >= self.config.max_search_matches:
                        hits.append(f"... (truncated at {self.config.max_search_matches} matches)")
                        return "\n".join(hits)

        return "\n".join(hits) if hits else f"No matches for '{pattern}'."

    def execute_tool(self, tool_name: str, arguments: dict[str, Any]) -> str:
        try:
            if tool_name == "list_workspace_files":
                return self.list_workspace_files(subdir=str(arguments.get("subdir", ".")))
            if tool_name == "read_workspace_file":
                return self.read_workspace_file(
                    relative_path=str(arguments.get("relative_path", "")),
                    start_line=int(arguments.get("start_line", 1)),
                    end_line=int(arguments.get("end_line", 200)),
                )
            if tool_name == "search_workspace_text":
                return self.search_workspace_text(
                    pattern=str(arguments.get("pattern", "")),
                    subdir=str(arguments.get("subdir", ".")),
                )
            return f"Unknown read-only tool: {tool_name}"
        except Exception as exc:
            return f"Tool error ({tool_name}): {exc}"

    @staticmethod
    def openai_tools_schema() -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": "list_workspace_files",
                    "description": "List non-ignored files in the Owner's active workspace directory (read-only).",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "subdir": {"type": "string", "description": "Relative subdirectory (default '.')"}
                        },
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "read_workspace_file",
                    "description": "Read numbered lines from a file inside the active workspace (read-only).",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "relative_path": {"type": "string", "description": "Relative path from workspace root"},
                            "start_line": {"type": "integer", "description": "1-based start line (default 1)"},
                            "end_line": {"type": "integer", "description": "1-based end line (default 200)"},
                        },
                        "required": ["relative_path"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "search_workspace_text",
                    "description": "Search text/regex across files in the active workspace (read-only).",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "pattern": {"type": "string", "description": "Keyword or regex to search"},
                            "subdir": {"type": "string", "description": "Optional relative subdirectory"},
                        },
                        "required": ["pattern"],
                    },
                },
            },
        ]

    @classmethod
    def anthropic_tools_schema(cls) -> list[dict[str, Any]]:
        return [
            {
                "name": item["function"]["name"],
                "description": item["function"]["description"],
                "input_schema": item["function"]["parameters"],
            }
            for item in cls.openai_tools_schema()
        ]

    @classmethod
    def gemini_tools_schema(cls) -> list[dict[str, Any]]:
        return [
            {
                "functionDeclarations": [
                    {
                        "name": item["function"]["name"],
                        "description": item["function"]["description"],
                        "parameters": item["function"]["parameters"],
                    }
                    for item in cls.openai_tools_schema()
                ]
            }
        ]
