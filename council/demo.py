"""`python -m council demo`: a full council session with scripted peers (no keys, no CLIs, no network).

It exercises the real orchestrator (blind round, debate, stances, hidden votes, tally, export), so the
generated files have exactly the shape of a real session. Only the model replies are canned.
"""

from __future__ import annotations

import asyncio
import json
import tempfile
from pathlib import Path

from council.adapters.mock import MockPeerAdapter
from council.config import CouncilConfig
from council.models import PeerConfig
from council.orchestrator import CouncilOrchestrator

TOPIC = "SQLite vs Postgres for a small SaaS MVP"
BRIEF = (
    "We are a two-person team shipping a B2B SaaS MVP (about 200 customers in year one, mostly reads, "
    "one app server). Should the primary database be SQLite or Postgres?"
)

_BLIND = {
    "Gemini": (
        "Start with **Postgres**. Even at MVP scale, managed Postgres gives backups, point-in-time "
        "recovery and zero migration pain when you add a second app server. The monthly cost is small "
        "compared with a data-loss incident. [Assumed: you will deploy to a managed cloud.]\n"
        "Stance: ENDORSE"
    ),
    "ChatGPT": (
        "**SQLite in WAL mode** is enough for one app server and ~200 customers: no network hop, "
        "no ops, trivial local testing. Keep SQL portable so a move to Postgres later is a config "
        "change, not a rewrite. [Assumed: single writer process.]\n"
        "Stance: ENDORSE"
    ),
    "Claude": (
        "Decide on **how many app servers you will run**. One server: SQLite is simplest. Two or "
        "more, or any background worker on another machine: Postgres. Whatever you pick, write "
        "migrations from day one and test restores, not just backups. [Assumed: no HA requirement yet.]\n"
        "Stance: ENDORSE"
    ),
}

# (stance, text, vote_for, vote_reason) keyed by (seat, interactive_turn_number_for_that_seat)
_TURNS = {
    ("Gemini", 1): (
        "ENDORSE",
        "Claude's one-vs-many-servers test is the right fork. I accept SQLite for a single server if "
        "restores are rehearsed.",
        "Claude",
        "Gave the decisive criterion that settles the choice.",
    ),
    ("ChatGPT", 1): (
        "CONCERN",
        "Risk: a single SQLite file on one disk is one failure from data loss. I would only accept "
        "SQLite with continuous off-box replication.",
        "Claude",
        "Framed the decision around a testable condition.",
    ),
    ("Claude", 1): (
        "ENDORSE",
        "Addressing that concern: run SQLite in WAL mode with continuous replication (for example "
        "Litestream) to object storage, and rehearse a restore monthly. Switch to Postgres when a "
        "second app server appears.",
        "ChatGPT",
        "Raised the replication risk that made the plan safe.",
    ),
    ("Gemini", 2): (
        "ENDORSE",
        "With replication and a stated trigger for moving to Postgres, I endorse SQLite for the MVP.",
        "Claude",
        "Combined both views into one actionable plan.",
    ),
    ("ChatGPT", 2): (
        "ENDORSE",
        "Concern resolved by replication plus the restore drill. Endorse.",
        "Claude",
        "Turned a concern into a concrete mitigation.",
    ),
}

_WIN_QUOTES = {
    "Gemini": "Glad the plan keeps data safe and the stack simple.",
    "ChatGPT": "Happy to have turned a risk into a checklist.",
    "Claude": "Delighted that a clear trigger beat a blanket rule.",
}

OWNER_SUMMARY = (
    "**Recommended decision:** start with **SQLite in WAL mode** on your single app server, with "
    "continuous replication to object storage and a monthly restore drill.\n\n"
    "**Why:** at ~200 customers and one server it is the simplest thing that works, and the council "
    "agreed once the single-disk risk was mitigated.\n\n"
    "**Trade-offs:** one writer process, and a planned move to Postgres when you add a second app "
    "server or a worker on another machine.\n\n"
    "*(This is a scripted demo. A real session answers your own question.)*"
)
IMPLEMENTATION_PROMPT = (
    "1. Use SQLite with `PRAGMA journal_mode=WAL;` and keep all SQL portable.\n"
    "2. Add continuous replication of the database file to object storage.\n"
    "3. Write migrations from day one and add a monthly automated restore test.\n"
    "4. Risk: a second app server or remote worker means it is time to move to Postgres."
)


def _responder_factory():
    def responder(peer: PeerConfig, system_prompt: str, user_prompt: str, call_num: int) -> str:
        if "Blind Initial Proposal" in user_prompt:
            return _BLIND[peer.seat]
        stance, text, vote_for, reason = _TURNS.get((peer.seat, call_num - 1), _TURNS[(peer.seat, 1)])
        return (
            f"{text}\nStance: {stance}\n"
            f"HiddenVote: {vote_for} | {reason}\n"
            f"WinQuote: {_WIN_QUOTES[peer.seat]}"
        )

    return responder


def _write_demo_config(root: Path) -> None:
    (root / "council.config.json").write_text(
        json.dumps(
            {
                "council_name": "Demo Council",
                "default_budget": {
                    "max_words_per_turn": 120,
                    "max_exchanges_per_round": 6,
                    "max_words_per_round": 900,
                },
                "peers": [
                    {"seat": "Gemini", "adapter": "mock", "model": "demo-gemini"},
                    {"seat": "ChatGPT", "adapter": "mock", "model": "demo-chatgpt"},
                    {"seat": "Claude", "adapter": "mock", "model": "demo-claude"},
                ],
            }
        ),
        encoding="utf-8",
    )


async def _run(out_dir: Path, say) -> dict:
    with tempfile.TemporaryDirectory(prefix="council-demo-") as tmp:
        root = Path(tmp)
        _write_demo_config(root)
        adapters: dict[str, MockPeerAdapter] = {}
        responder = _responder_factory()

        def factory(peer: PeerConfig, cfg: CouncilConfig) -> MockPeerAdapter:
            if peer.seat not in adapters:
                adapters[peer.seat] = MockPeerAdapter(peer, responder=responder)
            return adapters[peer.seat]

        orch = CouncilOrchestrator(repo_root=root, adapter_factory=factory)
        orch.host_name = "scripted demo (no real moderator)"
        orch.progress_callback = lambda msg: say(f"  . {msg}")

        started = orch.start_session(topic=TOPIC, enhanced_brief=BRIEF, workspace_path=str(out_dir))
        sid = started["session_id"]
        say(f"Live view while it runs: {started['live_exchange_path']}")
        r1 = await orch.run_round_1(sid)
        say(f"  . Round 1 done: {r1['convergence_note']}")
        vote = await orch.run_mvp_vote(sid)
        closed = orch.close_session(
            sid, owner_summary=OWNER_SUMMARY, implementation_prompt=IMPLEMENTATION_PROMPT
        )
        return {"vote": vote, "closed": closed}


def run_demo(out: str | None = None, say=print) -> int:
    out_dir = Path(out).expanduser().resolve() if out else Path(tempfile.mkdtemp(prefix="council-demo-out-"))
    out_dir.mkdir(parents=True, exist_ok=True)
    say("AI Peer Council demo: scripted replies, no AI calls, no keys needed.")
    say(f"Topic: {TOPIC}\n")
    result = asyncio.run(_run(out_dir, say))
    closed = result["closed"]
    say("\nDone. A real session produces exactly these files:")
    say(f"  Discussion transcript : {closed['discussion_path']}")
    say(f"  Recommendation + prompt: {closed['proposal_prompt_path']}")
    say(f"\nSession MVP (demo vote): {closed['winner_seat']}")
    say("Open the two files above to see what you would get from a real council.")
    say("Next: run `python -m council doctor`, then install a host with `python install.py --help`.")
    return 0
