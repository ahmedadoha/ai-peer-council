"""Cross-IDE Installer & Active/Inactive Toggler for `ai-peer-council`.

Supports all 4 AI coding hosts (where each host's active native model acts as Neutral Moderator):
  - Antigravity (`~/.gemini/config/plugins/ai-peer-council/` + `config.json` toggle)
  - ChatGPT Desktop / Codex (`~/.codex/config.toml` + `~/.agents/skills/` & `~/.codex/skills/`)
  - Claude Code / Claude Desktop (`~/.claude.json` + `~/.claude/skills/multi-agent-council/`)
  - VS Code (`<VS Code user dir>/mcp.json` + `prompts/council.prompt.md`)

Usage (PowerShell / Bash):
  python install.py --all
  python install.py --codex
  python install.py --status
  python install.py --disable
  python install.py --enable
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tomllib
from typing import Any

PLUGIN_NAME = "ai-peer-council"
REPO_ROOT = Path(__file__).resolve().parent
PYTHON_EXE = str(Path(sys.executable).resolve())

_CODEX_MARKER_START = "# >>> ai-peer-council >>>"
_CODEX_MARKER_END = "# <<< ai-peer-council <<<"


def _backup_file(path: Path) -> None:
    if path.is_file():
        bak = path.with_suffix(path.suffix + ".bak")
        shutil.copy2(path, bak)


def _load_json_safe(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    text = path.read_text(encoding="utf-8").strip()
    return json.loads(text) if text else {}


def _write_json_safe(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _backup_file(path)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _mcp_entry_standard() -> dict[str, Any]:
    return {
        "command": PYTHON_EXE,
        "args": ["-m", "council", "mcp"],
        "env": {
            "PYTHONPATH": str(REPO_ROOT),
            "COUNCIL_REPO_ROOT": str(REPO_ROOT),
        },
    }


# ---------------------------------------------------------------------------
# 1. Antigravity (`~/.gemini/config/plugins/ai-peer-council`)
# ---------------------------------------------------------------------------
def antigravity_paths() -> tuple[Path, Path]:
    base = Path.home() / ".gemini" / "config"
    return base / "plugins" / PLUGIN_NAME, base / "config.json"


def install_antigravity(enable: bool = True) -> str:
    plugin_dir, config_path = antigravity_paths()
    src_dir = REPO_ROOT / "integrations" / "antigravity"

    plugin_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src_dir / "plugin.json", plugin_dir / "plugin.json")

    mcp_template = (src_dir / "mcp_config.json").read_text(encoding="utf-8")
    mcp_rendered = mcp_template.replace(
        "__PYTHON_EXE__", PYTHON_EXE.replace("\\", "\\\\")
    ).replace(
        "__REPO_ROOT__", str(REPO_ROOT).replace("\\", "\\\\")
    )
    (plugin_dir / "mcp_config.json").write_text(mcp_rendered, encoding="utf-8")

    rules_dst = plugin_dir / "rules"
    rules_dst.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src_dir / "rules" / "AGENTS.md", rules_dst / "AGENTS.md")

    skill_dst = plugin_dir / "skills" / "multi-agent-council"
    skill_dst.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src_dir / "skills" / "multi-agent-council" / "SKILL.md", skill_dst / "SKILL.md")

    cfg = _load_json_safe(config_path)
    cfg.setdefault("plugins", {})[PLUGIN_NAME] = {"enabled": enable}
    _write_json_safe(config_path, cfg)
    state = "ENABLED" if enable else "DISABLED"
    return f"[Antigravity]     {state} -> {plugin_dir}"


def toggle_antigravity(enable: bool) -> str:
    plugin_dir, config_path = antigravity_paths()
    if enable and not (plugin_dir / "plugin.json").is_file():
        return install_antigravity(enable=True)
    cfg = _load_json_safe(config_path)
    cfg.setdefault("plugins", {})[PLUGIN_NAME] = {"enabled": enable}
    _write_json_safe(config_path, cfg)
    return f"[Antigravity]     {'ENABLED' if enable else 'DISABLED'} in {config_path}"


def status_antigravity() -> str:
    plugin_dir, config_path = antigravity_paths()
    installed = (plugin_dir / "plugin.json").is_file()
    cfg = _load_json_safe(config_path)
    enabled = cfg.get("plugins", {}).get(PLUGIN_NAME, {}).get("enabled", installed)
    if not installed:
        return "[Antigravity]     NOT INSTALLED"
    return f"[Antigravity]     {'ACTIVE' if enabled else 'INACTIVE'} ({plugin_dir})"


# ---------------------------------------------------------------------------
# 2. ChatGPT Desktop / Codex (`~/.codex/config.toml` + `~/.agents/skills/` & `~/.codex/skills/`)
# ---------------------------------------------------------------------------
def codex_paths() -> tuple[Path, Path, Path]:
    home = Path.home()
    codex_home = Path(os.environ["CODEX_HOME"]).expanduser() if os.environ.get("CODEX_HOME") else (home / ".codex")
    return (
        codex_home / "config.toml",
        home / ".agents" / "skills" / "multi-agent-council" / "SKILL.md",
        codex_home / "skills" / "multi-agent-council" / "SKILL.md",
    )


def _strip_existing_codex_mcp_block(toml_text: str) -> str:
    """Remove any previous `ai-peer-council` block or `[mcp_servers.ai-peer-council*]` sections cleanly."""
    # 1. Strip marker-delimited block
    marker_re = re.compile(
        rf"^[ \t]*{re.escape(_CODEX_MARKER_START)}.*?^[ \t]*{re.escape(_CODEX_MARKER_END)}[ \t]*\r?\n?",
        re.MULTILINE | re.DOTALL,
    )
    cleaned = marker_re.sub("", toml_text)

    # 2. Strip any manual `[mcp_servers.ai-peer-council]` or `[mcp_servers."ai-peer-council"]` (+ subtables)
    header_re = re.compile(r"^[ \t]*\[([^\]]+)\][ \t]*$")
    out_lines: list[str] = []
    skipping = False
    for line in cleaned.splitlines():
        m = header_re.match(line)
        if m:
            table_name = m.group(1).strip().replace('"', "").replace("'", "")
            if table_name == f"mcp_servers.{PLUGIN_NAME}" or table_name.startswith(f"mcp_servers.{PLUGIN_NAME}."):
                skipping = True
                continue
            skipping = False
        if not skipping:
            out_lines.append(line)

    result = "\n".join(out_lines).rstrip()
    return (result + "\n") if result else ""


def _render_codex_mcp_block(python_exe: str = PYTHON_EXE, repo_root: Path = REPO_ROOT) -> str:
    """Render Windows-safe TOML `[mcp_servers.ai-peer-council]` using JSON/TOML-escaped double-quoted strings."""
    cmd_escaped = json.dumps(str(python_exe))
    repo_escaped = json.dumps(str(repo_root))
    lines = [
        _CODEX_MARKER_START,
        f"[mcp_servers.{PLUGIN_NAME}]",
        f"command = {cmd_escaped}",
        'args = ["-m", "council", "mcp"]',
        "enabled = true",
        "startup_timeout_sec = 20",
        "tool_timeout_sec = 600",
        "",
        f"[mcp_servers.{PLUGIN_NAME}.env]",
        f"PYTHONPATH = {repo_escaped}",
        f"COUNCIL_REPO_ROOT = {repo_escaped}",
        'PYTHONIOENCODING = "utf-8"',
        _CODEX_MARKER_END,
    ]
    return "\n".join(lines) + "\n"


def install_codex(enable: bool = True) -> str:
    config_toml, agents_skill_dst, codex_skill_dst = codex_paths()
    src_skill = REPO_ROOT / "integrations" / "codex" / "SKILL.md"

    existing_text = config_toml.read_text(encoding="utf-8") if config_toml.is_file() else ""
    stripped = _strip_existing_codex_mcp_block(existing_text)

    if enable:
        block = _render_codex_mcp_block()
        new_toml = f"{stripped}\n{block}" if stripped else block
        # Validate resulting TOML via stdlib tomllib so Windows paths never corrupt config.toml
        tomllib.loads(new_toml)
        config_toml.parent.mkdir(parents=True, exist_ok=True)
        _backup_file(config_toml)
        config_toml.write_text(new_toml, encoding="utf-8")

        for dst in (agents_skill_dst, codex_skill_dst):
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_skill, dst)
    else:
        if config_toml.is_file():
            if stripped:
                tomllib.loads(stripped)
            _backup_file(config_toml)
            config_toml.write_text(stripped, encoding="utf-8")
        for dst in (agents_skill_dst, codex_skill_dst):
            if dst.is_file():
                dst.unlink()

    return f"[ChatGPT / Codex] {'ENABLED' if enable else 'DISABLED'} in {config_toml}"


def status_codex() -> str:
    config_toml, agents_skill_dst, codex_skill_dst = codex_paths()
    active = False
    if config_toml.is_file():
        try:
            parsed = tomllib.loads(config_toml.read_text(encoding="utf-8"))
            srv = parsed.get("mcp_servers", {}).get(PLUGIN_NAME)
            if isinstance(srv, dict) and srv.get("enabled", True) is not False:
                active = True
        except Exception:
            active = False
    skill_ok = agents_skill_dst.is_file() or codex_skill_dst.is_file()
    if active:
        return f"[ChatGPT / Codex] ACTIVE (MCP in {config_toml}, skill={'yes' if skill_ok else 'no'})"
    return "[ChatGPT / Codex] INACTIVE / NOT REGISTERED"


# ---------------------------------------------------------------------------
# 3. Claude Code / Claude Desktop (`~/.claude.json` + `~/.claude/skills/`)
# ---------------------------------------------------------------------------
def claude_paths() -> tuple[Path, Path]:
    home = Path.home()
    return home / ".claude.json", home / ".claude" / "skills" / "multi-agent-council" / "SKILL.md"


def install_claude(enable: bool = True) -> str:
    claude_json, skill_dst = claude_paths()
    src_skill = REPO_ROOT / "integrations" / "claude" / "SKILL.md"

    data = _load_json_safe(claude_json)
    mcp_servers = data.setdefault("mcpServers", {})
    if enable:
        mcp_servers[PLUGIN_NAME] = _mcp_entry_standard()
        skill_dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_skill, skill_dst)
    else:
        mcp_servers.pop(PLUGIN_NAME, None)
        if skill_dst.is_file():
            skill_dst.unlink()
    _write_json_safe(claude_json, data)
    return f"[Claude Code]     {'ENABLED' if enable else 'DISABLED'} in {claude_json}"


def status_claude() -> str:
    claude_json, skill_dst = claude_paths()
    data = _load_json_safe(claude_json)
    active = PLUGIN_NAME in data.get("mcpServers", {})
    skill_ok = skill_dst.is_file()
    if active:
        return f"[Claude Code]     ACTIVE (MCP in {claude_json}, skill={'yes' if skill_ok else 'no'})"
    return "[Claude Code]     INACTIVE / NOT REGISTERED"


# ---------------------------------------------------------------------------
# 4. VS Code (`%APPDATA%\Code\User\mcp.json` + `prompts/council.prompt.md`)
# ---------------------------------------------------------------------------
def vscode_user_dir(platform: str | None = None) -> Path:
    """VS Code's per-user settings folder for the current OS."""
    platform = platform or sys.platform
    home = Path.home()
    if platform.startswith("win"):
        base = Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
    elif platform == "darwin":
        base = home / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
    return base / "Code" / "User"


def vscode_paths() -> tuple[Path, Path]:
    user_dir = vscode_user_dir()
    return user_dir / "mcp.json", user_dir / "prompts" / "council.prompt.md"


def install_vscode(enable: bool = True) -> str:
    mcp_json, prompt_dst = vscode_paths()
    src_prompt = REPO_ROOT / "integrations" / "vscode" / "council.prompt.md"

    data = _load_json_safe(mcp_json)
    servers = data.setdefault("servers", {})
    if enable:
        entry = {"type": "stdio", **_mcp_entry_standard()}
        servers[PLUGIN_NAME] = entry
        prompt_dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_prompt, prompt_dst)
    else:
        servers.pop(PLUGIN_NAME, None)
        if prompt_dst.is_file():
            prompt_dst.unlink()
    _write_json_safe(mcp_json, data)
    return f"[VS Code]         {'ENABLED' if enable else 'DISABLED'} in {mcp_json}"


def status_vscode() -> str:
    mcp_json, prompt_dst = vscode_paths()
    data = _load_json_safe(mcp_json)
    active = PLUGIN_NAME in data.get("servers", {})
    prompt_ok = prompt_dst.is_file()
    if active:
        return f"[VS Code]         ACTIVE (MCP in {mcp_json}, /council prompt={'yes' if prompt_ok else 'no'})"
    return "[VS Code]         INACTIVE / NOT REGISTERED"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Install or toggle ai-peer-council across IDEs & Desktop Apps")
    parser.add_argument(
        "--all",
        action="store_true",
        help="Target Antigravity, ChatGPT Desktop (Codex), Claude Code, and VS Code",
    )
    parser.add_argument("--antigravity", action="store_true", help="Target Antigravity only")
    parser.add_argument("--codex", action="store_true", help="Target ChatGPT Desktop (Codex) & Codex CLI only")
    parser.add_argument("--claude", action="store_true", help="Target Claude Code / Desktop only")
    parser.add_argument("--vscode", action="store_true", help="Target VS Code only")
    parser.add_argument("--enable", action="store_true", help="Enable the plugin/MCP registration")
    parser.add_argument("--disable", action="store_true", help="Disable the plugin/MCP registration")
    parser.add_argument("--status", action="store_true", help="Show current status across all 4 hosts")

    args = parser.parse_args(argv)

    if args.status:
        print(status_antigravity())
        print(status_codex())
        print(status_claude())
        print(status_vscode())
        return 0

    targets_specified = args.antigravity or args.codex or args.claude or args.vscode
    do_agy = args.all or args.antigravity or not targets_specified
    do_codex = args.all or args.codex or not targets_specified
    do_claude = args.all or args.claude or not targets_specified
    do_vscode = args.all or args.vscode or not targets_specified

    enable = False if args.disable else True

    if do_agy:
        print(toggle_antigravity(enable) if (args.enable or args.disable) else install_antigravity(enable))
    if do_codex:
        print(install_codex(enable))
    if do_claude:
        print(install_claude(enable))
    if do_vscode:
        print(install_vscode(enable))

    return 0


if __name__ == "__main__":
    sys.exit(main())
