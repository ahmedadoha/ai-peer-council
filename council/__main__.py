"""CLI entrypoint: `python -m council doctor | scoreboard | demo | mcp`."""

from __future__ import annotations

import argparse
import sys

from council.config import load_config
from council.ledger import CouncilLedger
from council.orchestrator import CouncilOrchestrator
from council.secrets import CODEX_SECRET_WARNING


def run_doctor() -> int:
    cfg = load_config()
    orch = CouncilOrchestrator(repo_root=cfg.repo_root)
    print(f"=== {cfg.council_name} — Healthcheck ===")
    print(f"Repo Root : {cfg.repo_root}")
    print(f"Config    : {cfg.repo_root / 'council.config.json'}")
    print(f"Ledger DB : {cfg.db_path}")
    print(
        f"Budget    : {cfg.default_budget.max_words_per_turn} words/turn, "
        f"{cfg.default_budget.max_exchanges_per_round} exchanges/round, "
        f"{cfg.default_budget.max_words_per_round} words/round "
        f"(soft warning @ {int(cfg.default_budget.soft_warning_ratio * 100)}%)"
    )
    print("\nConfigured Council Peers:")
    all_ready = True
    for peer in cfg.active_peers():
        adapter = orch._default_adapter_factory(peer, cfg)
        ok, detail = adapter.healthcheck()
        badge = "[OK]     " if ok else "[MISSING]"
        if not ok:
            all_ready = False
        model_label = orch._effective_peer_model(peer, adapter)
        print(f"  {badge} {peer.seat:<10} (adapter={peer.adapter:<13} model={model_label}) -> {detail}")

    if any(
        p.adapter == "cli" and (p.cli_provider or p.cli_executable or "").lower() == "codex"
        for p in cfg.active_peers()
    ):
        print(f"\n[NOTE] {CODEX_SECRET_WARNING}")

    return 0 if all_ready else 1


def run_scoreboard() -> int:
    cfg = load_config()
    ledger = CouncilLedger(cfg.db_path)
    seats = [p.seat for p in cfg.active_peers()]
    print(ledger.format_scoreboard_markdown(seats))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m council", description="Multi-Agent Council CLI")
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("doctor", help="Check configured council peers, CLI binaries, and API keys")
    sub.add_parser("scoreboard", help="Display all-time council MVP standings")
    sub.add_parser("mcp", help="Run the Stdio JSON-RPC 2.0 MCP server")
    demo_p = sub.add_parser("demo", help="Run a full scripted session (no keys, no CLIs) and show the output files")
    demo_p.add_argument("--out", help="Folder for the generated files (default: a new temp folder)")

    args = parser.parse_args(argv)
    if args.command == "scoreboard":
        return run_scoreboard()
    if args.command == "demo":
        from council.demo import run_demo

        return run_demo(args.out)
    if args.command == "mcp":
        from council.mcp_server import run_stdio_server

        run_stdio_server()
        return 0
    return run_doctor()


if __name__ == "__main__":
    sys.exit(main())
