"""Hot-reloading configuration and .env loader for the Multi-Agent Council."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from council.models import BudgetConfig, PeerConfig, ResearchConfig


@dataclass
class CouncilConfig:
    council_name: str
    default_budget: BudgetConfig
    research: ResearchConfig
    peers: list[PeerConfig]
    repo_root: Path

    @property
    def data_dir(self) -> Path:
        return self.repo_root / "data"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "council_ledger.db"

    @property
    def sessions_dir(self) -> Path:
        return self.data_dir / "sessions"

    def active_peers(self) -> list[PeerConfig]:
        return [p for p in self.peers if p.enabled]

    def get_peer(self, seat_or_alias: str) -> PeerConfig | None:
        key = seat_or_alias.strip().lower()
        for p in self.peers:
            if p.seat.lower() == key or p.display_name.lower() == key:
                return p
        return None


def default_repo_root() -> Path:
    env_root = os.environ.get("COUNCIL_REPO_ROOT")
    if env_root:
        return Path(env_root).resolve()
    return Path(__file__).resolve().parent.parent


def load_dotenv_file(dotenv_path: Path, override: bool = False) -> dict[str, str]:
    """Minimal pure-Python .env loader (no python-dotenv dependency required)."""
    loaded: dict[str, str] = {}
    if not dotenv_path.is_file():
        return loaded

    for raw_line in dotenv_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if not key:
            continue
        loaded[key] = value
        if override or not os.environ.get(key):
            if value:
                os.environ[key] = value
    return loaded


def _merge_peer_lists(
    base_peers: list[dict[str, Any]], override_peers: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    merged_by_seat: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for peer in base_peers:
        seat_key = str(peer["seat"]).lower()
        merged_by_seat[seat_key] = dict(peer)
        order.append(seat_key)

    for override in override_peers:
        seat_key = str(override["seat"]).lower()
        if seat_key in merged_by_seat:
            merged_by_seat[seat_key].update(override)
        else:
            merged_by_seat[seat_key] = dict(override)
            order.append(seat_key)

    return [merged_by_seat[k] for k in order]


def load_config(
    repo_root: Path | str | None = None,
    peer_overrides: list[dict[str, Any]] | None = None,
) -> CouncilConfig:
    """Hot-reload council.config.json + optional council.local.json + .env on every call."""
    root = Path(repo_root).resolve() if repo_root else default_repo_root()
    load_dotenv_file(root / ".env")

    base_path = root / "council.config.json"
    if base_path.is_file():
        raw: dict[str, Any] = json.loads(base_path.read_text(encoding="utf-8"))
    else:
        raw = {
            "council_name": "AI Peer Council",
            "default_budget": {},
            "research": {},
            "peers": [
                {"seat": "Gemini", "adapter": "gemini", "model": "gemini-2.5-pro", "api_key_env": "GEMINI_API_KEY"},
                {"seat": "ChatGPT", "adapter": "openai_compat", "model": "gpt-4.1", "api_key_env": "OPENAI_API_KEY"},
                {"seat": "Claude", "adapter": "cli", "cli_provider": "claude", "cli_executable": "claude", "model": "sonnet"},
            ],
        }

    local_path = root / "council.local.json"
    if local_path.is_file():
        local_raw: dict[str, Any] = json.loads(local_path.read_text(encoding="utf-8"))
        if "council_name" in local_raw:
            raw["council_name"] = local_raw["council_name"]
        if "default_budget" in local_raw:
            raw.setdefault("default_budget", {}).update(local_raw["default_budget"])
        if "research" in local_raw:
            raw.setdefault("research", {}).update(local_raw["research"])
        if "peers" in local_raw:
            raw["peers"] = _merge_peer_lists(raw.get("peers", []), local_raw["peers"])

    peers_raw = raw.get("peers", [])
    if peer_overrides:
        peers_raw = _merge_peer_lists(peers_raw, peer_overrides)

    return CouncilConfig(
        council_name=str(raw.get("council_name", "AI Peer Council")),
        default_budget=BudgetConfig.from_dict(raw.get("default_budget")),
        research=ResearchConfig.from_dict(raw.get("research")),
        peers=[PeerConfig.from_dict(p) for p in peers_raw],
        repo_root=root,
    )


def resolve_api_key(peer: PeerConfig) -> str | None:
    if not peer.api_key_env:
        return None
    val = os.environ.get(peer.api_key_env, "").strip()
    return val or None
