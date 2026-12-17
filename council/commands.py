"""Deterministic parser for Owner commands, @Model routing, model overrides, exclusions, and stances."""

from __future__ import annotations

from dataclasses import dataclass, field
import re

from council.models import Stance

DEFAULT_ALIASES: dict[str, str] = {
    "gemini": "Gemini",
    "google": "Gemini",
    "chatgpt": "ChatGPT",
    "gpt": "ChatGPT",
    "openai": "ChatGPT",
    "codex": "ChatGPT",
    "claude": "Claude",
    "anthropic": "Claude",
    "sonnet": "Claude",
    "opus": "Claude",
}

_NOVOTE_RE = re.compile(r"(?<!\S)/novote(?!\S)", re.IGNORECASE)
_END_RE = re.compile(r"(?<!\S)/end(?!\S)", re.IGNORECASE)
_VOTE_RE = re.compile(r"(?<!\S)/vote(?!\S)", re.IGNORECASE)
_AI_WINNER_CMD_RE = re.compile(r"(?<!\S)/ai_winner\s+@?([A-Za-z0-9_.\-]+)", re.IGNORECASE)
_WINNER_PHRASE_RE = re.compile(
    r"\b(?:the\s+)?winner\s+is\s+@?([A-Za-z0-9_.\-]+)\b",
    re.IGNORECASE,
)
# Per-session model overrides:
#   - `/model ChatGPT=gpt-6.2-sol` or `/model claude:opus` or `/model gemini gemini-2.5-flash`
#   - `/gpt gpt-6.2-sol`, `/chatgpt o3`, `/codex gpt-6.2-astra`, `/claude opus`, `/gemini gemini-2.5-flash`
_MODEL_KV_CMD_RE = re.compile(
    r"(?<!\S)/model\s+@?([A-Za-z0-9_.\-]+)(?:\s*[=:]\s*|\s+)([A-Za-z0-9][A-Za-z0-9_.\-/:]*)",
    re.IGNORECASE,
)
_SEAT_MODEL_SHORT_RE = re.compile(
    r"(?<!\S)/(gpt|chatgpt|codex|openai|claude|anthropic|gemini|google)(?:\s*[=:]\s*|\s+)([A-Za-z0-9][A-Za-z0-9_.\-/:]*)",
    re.IGNORECASE,
)
# Per-session peer exclusion: `/exclude claude` or `/skip codex,claude`
_EXCLUDE_CMD_RE = re.compile(
    r"(?<!\S)/(?:exclude|skip)\s+([@A-Za-z0-9_.\-,]+)",
    re.IGNORECASE,
)
# Per-session role: `/role claude=skeptic` (preset name or one word)
_ROLE_CMD_RE = re.compile(
    r"(?<!\S)/role\s+@?([A-Za-z0-9_.\-]+)\s*[=:]\s*([A-Za-z][A-Za-z0-9_\-]*)",
    re.IGNORECASE,
)
_AT_MENTION_RE = re.compile(r"^\s*@([A-Za-z0-9_.\-]+)[\s,:;\-]*(.+)$", re.DOTALL)

# Explicit stance patterns (prioritizing structured stance tags over casual words)
_EXPLICIT_STANCE_PATTERNS = [
    re.compile(r"(?:stance|verdict|position)\s*[:=\-]\s*\*{0,2}\[?(ENDORSE|CONCERN|BLOCK)\]?\*{0,2}", re.IGNORECASE),
    re.compile(r"\[(ENDORSE|CONCERN|BLOCK)\]", re.IGNORECASE),
    re.compile(r"\*\*(ENDORSE|CONCERN|BLOCK)\*\*", re.IGNORECASE),
    re.compile(r"(?m)^\s*(ENDORSE|CONCERN|BLOCK)\b\s*[:\-—]"),
    re.compile(r"\b(ENDORSE|CONCERN|BLOCK)\b"),  # Case-sensitive uppercase fallback
]


@dataclass
class ParsedOwnerInput:
    raw_text: str
    cleaned_text: str
    has_novote: bool = False
    has_vote: bool = False
    has_end: bool = False
    override_winner: str | None = None
    target_peer: str | None = None
    peer_question: str | None = None
    model_overrides: dict[str, str] = field(default_factory=dict)
    excluded_seats: list[str] = field(default_factory=list)
    role_overrides: dict[str, str] = field(default_factory=dict)


def resolve_seat_name(raw_name: str, known_seats: list[str] | None = None) -> str | None:
    """Resolve a model/seat token (e.g. 'claude', 'gpt', 'codex', 'Gemini') to canonical seat name."""
    token = raw_name.strip().lstrip("@").rstrip(".,!?:;")
    if not token:
        return None
    lower = token.lower()

    if known_seats:
        for seat in known_seats:
            if seat.lower() == lower:
                return seat

    mapped = DEFAULT_ALIASES.get(lower)
    if mapped:
        if not known_seats:
            return mapped
        for seat in known_seats:
            if seat.lower() == mapped.lower():
                return seat
    return None


def parse_owner_input(text: str, known_seats: list[str] | None = None) -> ParsedOwnerInput:
    has_novote = bool(_NOVOTE_RE.search(text))
    has_vote = bool(_VOTE_RE.search(text))
    has_end = bool(_END_RE.search(text))

    override_winner: str | None = None
    cmd_match = _AI_WINNER_CMD_RE.search(text)
    if cmd_match:
        override_winner = resolve_seat_name(cmd_match.group(1), known_seats) or cmd_match.group(1)
    else:
        phrase_match = _WINNER_PHRASE_RE.search(text)
        if phrase_match:
            resolved = resolve_seat_name(phrase_match.group(1), known_seats)
            if resolved:
                override_winner = resolved

    model_overrides: dict[str, str] = {}
    for m in _MODEL_KV_CMD_RE.finditer(text):
        seat = resolve_seat_name(m.group(1), known_seats)
        model_val = m.group(2).strip().rstrip(".,;:")
        if seat and model_val:
            model_overrides[seat] = model_val

    for m in _SEAT_MODEL_SHORT_RE.finditer(text):
        seat = resolve_seat_name(m.group(1), known_seats)
        model_val = m.group(2).strip().rstrip(".,;:")
        if seat and model_val:
            model_overrides[seat] = model_val

    excluded_seats: list[str] = []
    for m in _EXCLUDE_CMD_RE.finditer(text):
        for raw_tok in m.group(1).split(","):
            seat = resolve_seat_name(raw_tok, known_seats)
            if seat and seat not in excluded_seats:
                excluded_seats.append(seat)

    role_overrides: dict[str, str] = {}
    for m in _ROLE_CMD_RE.finditer(text):
        seat = resolve_seat_name(m.group(1), known_seats)
        if seat:
            role_overrides[seat] = m.group(2).lower()

    cleaned = _NOVOTE_RE.sub("", text)
    cleaned = _ROLE_CMD_RE.sub("", cleaned)
    cleaned = _MODEL_KV_CMD_RE.sub("", cleaned)
    cleaned = _SEAT_MODEL_SHORT_RE.sub("", cleaned)
    cleaned = _EXCLUDE_CMD_RE.sub("", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()

    target_peer: str | None = None
    peer_question: str | None = None
    at_match = _AT_MENTION_RE.match(text)
    if at_match:
        candidate = resolve_seat_name(at_match.group(1), known_seats)
        if candidate:
            target_peer = candidate
            peer_question = at_match.group(2).strip()

    return ParsedOwnerInput(
        raw_text=text,
        cleaned_text=cleaned,
        has_novote=has_novote,
        has_vote=has_vote,
        has_end=has_end,
        override_winner=override_winner,
        target_peer=target_peer,
        peer_question=peer_question,
        model_overrides=model_overrides,
        excluded_seats=excluded_seats,
        role_overrides=role_overrides,
    )


def extract_stance(text: str) -> Stance:
    """Extract peer convergence stance tag (`ENDORSE`, `CONCERN`, or `BLOCK`)."""
    for pattern in _EXPLICIT_STANCE_PATTERNS:
        matches = list(pattern.finditer(text))
        if matches:
            # Use the last explicit tag in the message (typically the closing stance line)
            tag = matches[-1].group(1).upper()
            return Stance(tag)
    return Stance.NONE


def enforce_one_sentence(text: str, max_words: int = 45) -> str:
    """Trim celebration or vote justification strictly to one concise sentence."""
    cleaned = " ".join(text.strip().splitlines()).strip()
    cleaned = cleaned.strip('"').strip("'").strip()
    if not cleaned:
        return ""

    # Split on sentence-ending punctuation followed by whitespace + capital/quote/end
    sentence_match = re.match(r"^(.+?[.!?])(?:\s+|$)", cleaned)
    first_sentence = sentence_match.group(1).strip() if sentence_match else cleaned

    words = first_sentence.split()
    if len(words) > max_words:
        first_sentence = " ".join(words[:max_words]).rstrip(",;:") + "..."
    elif first_sentence[-1] not in ".!?":
        first_sentence += "."
    return first_sentence
