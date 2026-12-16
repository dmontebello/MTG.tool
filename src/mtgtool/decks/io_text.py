"""Text import/export in the Moxfield format (docs/07 §1-2)."""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from typing import Literal

from mtgtool.config import Config
from mtgtool.db import repo_cards, repo_prices
from mtgtool.domain.models import Card, DeckCard

Board = Literal["commander", "main", "maybe"]

CARD_LINE_RE = re.compile(
    r"^\s*(?P<qty>\d+)\s*x?\s+(?P<name>.+?)"
    r"(\s+\((?P<set>[A-Za-z0-9]{2,6})\)(\s+(?P<num>[^\s*]+))?)?"
    r"(\s+\*F\*|\s+\*E\*)?(?P<cmdr>\s+\*CMDR\*)?\s*$"
)
SECTIONS: dict[str, Board] = {
    "commander": "commander",
    "commanders": "commander",
    "deck": "main",
    "main": "main",
    "mainboard": "main",
    "sideboard": "maybe",
    "maybeboard": "maybe",
    "considering": "maybe",
    "companion": "maybe",
}
ANY_NUMBER_TEXT = "a deck can have any number of cards named"
PARTNER_KEYWORDS = ("Partner", "Friends forever")


@dataclass(frozen=True, slots=True)
class ParsedLine:
    line_no: int
    qty: int
    name: str
    board: Board
    set_code: str | None
    number: str | None


@dataclass(frozen=True, slots=True)
class ParseOutput:
    lines: tuple[ParsedLine, ...]
    errors: tuple[str, ...]
    commander_guessed: bool  # no explicit commander: first block was assumed (docs/OPEN_QUESTIONS)


@dataclass(frozen=True, slots=True)
class ImportResult:
    cards: tuple[DeckCard, ...] = ()
    commander_names: tuple[str, ...] = ()
    errors: tuple[str, ...] = ()  # blocking
    warnings: tuple[str, ...] = ()
    unresolved: tuple[str, ...] = ()
    parsed_cards: dict[str, Card] = field(default_factory=dict)  # oracle_id -> Card

    @property
    def ok(self) -> bool:
        return not self.errors and not self.unresolved


def parse_text(text: str) -> ParseOutput:
    """Parse a deck list line by line (docs/07 §1.1-3). Pure."""
    board: Board = "main"
    explicit_commander = False
    raw: list[tuple[int, int, str, Board, str | None, str | None, bool, int]] = []
    errors: list[str] = []
    block = 0
    for line_no, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            block += 1
            continue
        if stripped.startswith(("//", "#")):
            continue
        header = SECTIONS.get(stripped.rstrip(":").strip().lower())
        if header is not None and not stripped[0].isdigit():
            board = header
            explicit_commander = explicit_commander or header == "commander"
            continue
        match = CARD_LINE_RE.match(line)
        if match is None:
            errors.append(f"line {line_no}: cannot parse {stripped!r}")
            continue
        is_cmdr = bool(match["cmdr"])
        explicit_commander = explicit_commander or is_cmdr
        raw.append(
            (
                line_no,
                int(match["qty"]),
                match["name"].strip(),
                "commander" if is_cmdr else board,
                match["set"],
                match["num"],
                is_cmdr,
                block,
            )
        )
    guessed = False
    guessed_block = -1
    if not explicit_commander and raw and all(r[3] == "main" for r in raw):
        blocks = sorted({r[7] for r in raw})
        if len(blocks) >= 2:
            first = [r for r in raw if r[7] == blocks[0]]
            last = [r for r in raw if r[7] == blocks[-1]]
            if len(first) <= 2:
                guessed, guessed_block = True, blocks[0]
            elif len(last) <= 2:
                guessed, guessed_block = True, blocks[-1]
    lines = tuple(
        ParsedLine(ln, qty, name, "commander" if guessed and blk == guessed_block else brd, st, num)
        for ln, qty, name, brd, st, num, _c, blk in raw
    )
    return ParseOutput(lines, tuple(errors), guessed)


def can_be_commander(card: Card) -> bool:
    """Legendary creature, Background, or a card that says it can be your commander."""
    type_line = card.type_line
    return (
        ("Legendary" in type_line and "Creature" in type_line)
        or ("Legendary" in type_line and "Background" in type_line)
        or "can be your commander" in card.oracle_text.lower()
    )


def validate_deck(
    entries: Sequence[tuple[Card, DeckCard]], cfg: Config
) -> tuple[list[str], list[str]]:
    """Blocking validation errors for a Commander list (docs/07 §1.5). Pure.

    Returns ``(errors, warnings)``; maybeboard cards are ignored.
    """
    errors: list[str] = []
    warnings: list[str] = []
    played = [(c, d) for c, d in entries if d.board != "maybe"]
    commanders = [c for c, d in played if d.board == "commander"]
    if len(commanders) == 0:
        errors.append(
            "no commander found: choose it in the 'Comandante' field (GUI)"
            " or with --commander (CLI)"
        )
    elif len(commanders) > 2:
        errors.append(f"too many commanders: {len(commanders)}")
    elif len(commanders) == 2 and not _partners_ok(commanders[0], commanders[1]):
        errors.append(
            f"{commanders[0].name} and {commanders[1].name} cannot be commanders together"
        )
    total = sum(d.qty for _, d in played)
    expected = cfg.metrics.n_cards + 1
    if total != expected:
        errors.append(f"deck has {total} cards, expected {expected} (commander included)")
    for card, deck_card in played:
        if deck_card.qty > 1 and not _any_number_allowed(card):
            errors.append(f"{card.name}: {deck_card.qty} copies (singleton format)")
    identity = {col for c in commanders for col in c.color_identity}
    for card, _ in played:
        outside = sorted(set(card.color_identity) - identity)
        if outside and commanders:
            errors.append(f"{card.name}: color identity {''.join(outside)} outside commander's")
    for card, _ in played:
        if card.banned:
            errors.append(f"{card.name}: banned in Commander")
        elif not card.legal_commander:
            errors.append(f"{card.name}: not legal in Commander")
    return errors, warnings


def _any_number_allowed(card: Card) -> bool:
    return card.is_basic or ANY_NUMBER_TEXT in card.oracle_text.lower()


def _partners_ok(a: Card, b: Card) -> bool:
    for kind in PARTNER_KEYWORDS:
        if kind in a.keywords and kind in b.keywords:
            return True
    if "Partner with" in a.keywords and "Partner with" in b.keywords:
        return b.name.split(" // ")[0] in a.oracle_text and a.name.split(" // ")[0] in b.oracle_text
    text_a, text_b = a.oracle_text.lower(), b.oracle_text.lower()
    if "choose a background" in text_a and "Background" in b.type_line:
        return True
    return "choose a background" in text_b and "Background" in a.type_line


def import_text(
    conn: sqlite3.Connection,
    text: str,
    cfg: Config,
    *,
    allow_invalid: bool = False,
    commanders: Sequence[str] = (),
) -> ImportResult:
    """Parse, resolve names and validate. No partial import: any unresolved name blocks."""
    parsed = parse_text(text)
    warnings: list[str] = []
    if parsed.commander_guessed and not commanders:
        warnings.append(
            "no commander marked: a block of 1-2 cards at the start or end was used as commander"
        )
    resolved: list[tuple[Card, ParsedLine]] = []
    unresolved: list[str] = []
    for line in parsed.lines:
        card = repo_cards.find_card(conn, line.name)
        if card is None:
            hints = repo_cards.suggest_names(conn, line.name)
            suffix = f" — did you mean: {', '.join(hints)}" if hints else ""
            unresolved.append(f"line {line.line_no}: unknown card {line.name!r}{suffix}")
        else:
            resolved.append((card, line))
    if commanders:
        wanted: dict[str, Card] = {}
        for cmd_name in commanders:
            cmd_card = repo_cards.find_card(conn, cmd_name)
            if cmd_card is None:
                unresolved.append(f"commander: unknown card {cmd_name!r}")
            else:
                wanted[cmd_card.oracle_id] = cmd_card
        present: set[str] = set()
        overridden: list[tuple[Card, ParsedLine]] = []
        for card, line in resolved:
            if card.oracle_id in wanted:
                overridden.append((card, replace(line, board="commander")))
                present.add(card.oracle_id)
            elif line.board == "commander":
                overridden.append((card, replace(line, board="main")))
            else:
                overridden.append((card, line))
        for oracle_id, cmd_card in wanted.items():
            if oracle_id not in present:
                overridden.append(
                    (cmd_card, ParsedLine(0, 1, cmd_card.name, "commander", None, None))
                )
        resolved = overridden
    if unresolved or parsed.errors:
        return ImportResult(
            errors=parsed.errors, unresolved=tuple(unresolved), warnings=tuple(warnings)
        )
    merged: dict[tuple[str, Board], int] = {}
    cards: dict[str, Card] = {}
    for card, line in resolved:
        key = (card.oracle_id, line.board)
        merged[key] = merged.get(key, 0) + line.qty
        cards[card.oracle_id] = card
    deck_cards = tuple(DeckCard(oid, qty, board) for (oid, board), qty in sorted(merged.items()))
    pairs = [(cards[d.oracle_id], d) for d in deck_cards]
    errors, extra_warnings = validate_deck(pairs, cfg)
    warnings.extend(extra_warnings)
    priced = repo_prices.reference_prices(conn, cfg, [d.oracle_id for d in deck_cards])
    missing = sorted(cards[o].name for o, p in priced.items() if p is None)
    if missing:
        warnings.append(f"{len(missing)} card(s) without price: {', '.join(missing[:10])}")
    commander_names = tuple(cards[d.oracle_id].name for d in deck_cards if d.board == "commander")
    if allow_invalid and errors:
        warnings.extend(f"[ignored] {e}" for e in errors)
        errors = []
    return ImportResult(
        cards=deck_cards,
        commander_names=commander_names,
        errors=tuple(errors),
        warnings=tuple(warnings),
        parsed_cards=cards,
    )


def export_text(
    entries: Iterable[tuple[Card, DeckCard]],
    *,
    sections: bool = False,
    include_maybe: bool = False,
) -> str:
    """Moxfield text: commander, blank line, main by name (basics last) (docs/07 §2)."""
    items = list(entries)

    def lines(board: Board) -> list[str]:
        rows = [(c, d) for c, d in items if d.board == board]
        rows.sort(key=lambda cd: (cd[0].is_basic, cd[0].name.casefold()))
        return [f"{d.qty} {c.name}" for c, d in rows]

    commander, main, maybe = lines("commander"), lines("main"), lines("maybe")
    out: list[str] = []
    if sections:
        out += ["Commander", *commander, "", "Deck", *main]
    else:
        out += [*commander, "", *main]
    if include_maybe and maybe:
        out += ["", "Maybeboard", *maybe]
    return "\n".join(out) + "\n"
