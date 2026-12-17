"""Single source of truth for files that peers must never read.

Used by the HTTP-API research sandbox and by the Claude CLI adapter (as deny rules).
The Codex CLI has no per-file deny flag, so for Codex the council warns instead
(see `CODEX_SECRET_WARNING`).
"""

from __future__ import annotations

import re
from pathlib import Path, PurePosixPath

# Exact file names / glob-like suffixes (case-insensitive) treated as secrets.
SENSITIVE_FILE_PATTERNS = re.compile(
    r"^(?:"
    r"\.env(?:\..+)?"
    r"|.+\.(?:pem|key|pfx|p12|jks|keystore|tfvars|tfstate)"
    r"|council\.local\.json"
    r"|id_(?:rsa|dsa|ecdsa|ed25519)"
    r"|credentials(?:\.json)?"
    r"|secrets?(?:\..+)?"
    r"|\.npmrc|\.pypirc|\.netrc|\.htpasswd"
    r")$",
    re.IGNORECASE,
)

# Directories whose whole contents are secret.
SENSITIVE_DIR_NAMES = frozenset({".ssh", ".aws", ".gnupg", ".kube", ".docker"})

# Glob rules for the Claude CLI (`--disallowedTools "Read(<glob>)"`), built from the same list.
CLAUDE_DENY_GLOBS: tuple[str, ...] = (
    "**/.env",
    "**/.env.*",
    "**/*.pem",
    "**/*.key",
    "**/*.pfx",
    "**/*.p12",
    "**/*.jks",
    "**/*.keystore",
    "**/*.tfvars",
    "**/*.tfstate",
    "**/council.local.json",
    "**/id_rsa",
    "**/id_dsa",
    "**/id_ecdsa",
    "**/id_ed25519",
    "**/credentials",
    "**/credentials.json",
    "**/secret",
    "**/secrets",
    "**/secret.*",
    "**/secrets.*",
    "**/.npmrc",
    "**/.pypirc",
    "**/.netrc",
    "**/.htpasswd",
    "**/.ssh/**",
    "**/.aws/**",
    "**/.gnupg/**",
    "**/.kube/**",
    "**/.docker/**",
)

CODEX_SECRET_WARNING = (
    "The ChatGPT (Codex) CLI peer cannot be restricted per file: it can read every file in the "
    "workspace, including .env and key files. Remove secrets from the folder or exclude that seat "
    "(`/exclude ChatGPT`) before running the council on a sensitive project."
)


def is_sensitive_name(name: str) -> bool:
    """True if a single file name looks like a secret file."""
    return bool(SENSITIVE_FILE_PATTERNS.match(name))


def is_sensitive_path(relative_path: str) -> bool:
    """True if any part of a workspace-relative path is a secret file or secret directory."""
    parts = PurePosixPath(relative_path.replace("\\", "/")).parts
    if any(p.lower() in SENSITIVE_DIR_NAMES for p in parts[:-1]):
        return True
    return bool(parts) and (is_sensitive_name(parts[-1]) or parts[-1].lower() in SENSITIVE_DIR_NAMES)


def claude_deny_rules() -> list[str]:
    return [f"Read({g})" for g in CLAUDE_DENY_GLOBS]


def find_sensitive_files(workspace: str | Path, limit: int = 5, max_scanned: int = 5000) -> list[str]:
    """Return up to `limit` workspace-relative secret files (cheap, bounded scan)."""
    import os

    root = Path(workspace)
    skip = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".council"}
    found: list[str] = []
    scanned = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in skip]
        rel_dir = Path(dirpath).relative_to(root)
        for d in list(dirnames):
            if d.lower() in SENSITIVE_DIR_NAMES:
                found.append((rel_dir / d).as_posix() + "/")
                dirnames.remove(d)
        for fname in filenames:
            scanned += 1
            if is_sensitive_name(fname):
                found.append((rel_dir / fname).as_posix())
        if len(found) >= limit or scanned >= max_scanned:
            break
    return found[:limit]
