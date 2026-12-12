"""Immutable deck versions with stable simulation slots (docs/07 §3-4, docs/05 §6).

Slots: each main-board row owns ``qty`` consecutive slots starting at its stored ``slot``
(see docs/OPEN_QUESTIONS.md). Other boards are numbered independently from 0.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from mtgtool.db import repo_decks
from mtgtool.domain.models import DeckCard, DeckVersion

Key = tuple[str, str]  # (oracle_id, board)


class VersioningError(Exception):
    """Invalid deck/version operation (unknown deck, duplicate name, identical list...)."""


def canonical(cards: Iterable[DeckCard]) -> str:
    """Sorted ``board|oracle_id|qty`` lines (docs/07 §3)."""
    return "\n".join(sorted(f"{c.board}|{c.oracle_id}|{c.qty}" for c in cards))


def list_hash(cards: Iterable[DeckCard]) -> str:
    return hashlib.sha256(canonical(cards).encode("utf-8")).hexdigest()


def _free_run(occupied: set[int], length: int) -> int:
    """Lowest start such that ``length`` consecutive slots are free."""
    start = 0
    while any(s in occupied for s in range(start, start + length)):
        start += 1
    return start


def initial_slots(cards: Sequence[DeckCard]) -> dict[Key, int]:
    """Slots for a first version: oracle_id order, ``qty`` slots per main row."""
    slots: dict[Key, int] = {}
    cursor: dict[str, int] = {}
    for c in sorted(cards, key=lambda x: (x.board, x.oracle_id)):
        start = cursor.get(c.board, 0)
        slots[(c.oracle_id, c.board)] = start
        cursor[c.board] = start + (c.qty if c.board == "main" else 1)
    return slots


def inherit_slots(old: dict[Key, tuple[int, int]], new: Sequence[DeckCard]) -> dict[Key, int]:
    """Slots of a new version: replaced cards inherit the removed card's slot.

    ``old`` maps ``(oracle_id, board) -> (qty, slot)``. Non-main boards are renumbered.
    """
    slots: dict[Key, int] = {}
    main_new = {c.oracle_id: c.qty for c in new if c.board == "main"}
    main_old = {oid: v for (oid, board), v in old.items() if board == "main"}
    occupied: set[int] = set()
    pending: list[str] = []  # rows that need a slot run (added, or grown without room)

    fixed = {oid for oid, q in main_new.items() if oid in main_old and q <= main_old[oid][0]}
    for oid in sorted(fixed):
        slot = main_old[oid][1]
        slots[(oid, "main")] = slot
        occupied.update(range(slot, slot + main_new[oid]))
    grown = sorted(oid for oid, q in main_new.items() if oid in main_old and q > main_old[oid][0])
    for oid in grown:
        slot = main_old[oid][1]
        wanted = set(range(slot, slot + main_new[oid]))
        others = {
            s
            for o2 in grown
            if o2 != oid
            for s in range(main_old[o2][1], main_old[o2][1] + main_old[o2][0])
        }
        if wanted & (occupied | others):
            pending.append(oid)
        else:
            slots[(oid, "main")] = slot
            occupied |= wanted
    removed = [oid for oid in sorted(main_old) if oid not in main_new]
    added = sorted(oid for oid in main_new if oid not in main_old)
    free_removed = list(removed)
    for oid in added:  # replaced card inherits the slot of a removed card with equal qty
        match = next((r for r in free_removed if main_old[r][0] == main_new[oid]), None)
        if match is not None:
            free_removed.remove(match)
            slot = main_old[match][1]
            if not set(range(slot, slot + main_new[oid])) & occupied:
                slots[(oid, "main")] = slot
                occupied.update(range(slot, slot + main_new[oid]))
                continue
        pending.append(oid)
    for oid in sorted(pending):
        start = _free_run(occupied, main_new[oid])
        slots[(oid, "main")] = start
        occupied.update(range(start, start + main_new[oid]))
    cursor: dict[str, int] = {}
    for c in sorted(new, key=lambda x: (x.board, x.oracle_id)):
        if c.board != "main":
            slots[(c.oracle_id, c.board)] = cursor.get(c.board, 0)
            cursor[c.board] = cursor.get(c.board, 0) + 1
    return slots


def _insert_version(
    conn: sqlite3.Connection,
    deck_id: int,
    version: int,
    parent: int | None,
    cards: Sequence[DeckCard],
    slots: dict[Key, int],
    note: str,
    budget_cents: int | None,
) -> None:
    conn.execute(
        "INSERT INTO deck_version(deck_id, version, parent_version, note, budget_cents, list_hash, "
        "created_at, data_snapshot) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            deck_id,
            version,
            parent,
            note,
            budget_cents,
            list_hash(cards),
            datetime.now(UTC).isoformat(),
            json.dumps(repo_decks.sync_snapshot(conn), sort_keys=True),
        ),
    )
    conn.executemany(
        "INSERT INTO deck_version_card(deck_id, version, oracle_id, qty, board, locked, slot) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            (
                deck_id,
                version,
                c.oracle_id,
                c.qty,
                c.board,
                int(c.locked),
                slots[(c.oracle_id, c.board)],
            )
            for c in cards
        ],
    )


def create_deck(
    conn: sqlite3.Connection,
    name: str,
    cards: Sequence[DeckCard],
    note: str = "",
    commander_slug: str | None = None,
) -> tuple[int, int]:
    """Create a deck with version 1. Returns ``(deck_id, version)``."""
    if repo_decks.get_deck(conn, name) is not None:
        raise VersioningError(f"deck {name!r} already exists")
    with conn:
        cur = conn.execute(
            "INSERT INTO deck(name, commander_slug, created_at) VALUES (?, ?, ?)",
            (name, commander_slug, datetime.now(UTC).isoformat()),
        )
        deck_id = int(cur.lastrowid or 0)
        _insert_version(conn, deck_id, 1, None, cards, initial_slots(cards), note, None)
    return deck_id, 1


def load_slots(conn: sqlite3.Connection, deck_id: int, version: int) -> dict[Key, tuple[int, int]]:
    return {
        (r["oracle_id"], r["board"]): (r["qty"], r["slot"])
        for r in repo_decks.version_cards(conn, deck_id, version)
    }


def new_version(
    conn: sqlite3.Connection,
    deck_id: int,
    cards: Sequence[DeckCard],
    note: str,
    parent: int | None = None,
    budget_cents: int | None = None,
) -> int:
    """Append a version (``max+1``). Rejects a list identical to the latest version."""
    latest = repo_decks.latest_version(conn, deck_id)
    if latest is None:
        raise VersioningError("deck has no versions")
    parent = latest if parent is None else parent
    last = repo_decks.get_version(conn, deck_id, latest)
    if last is not None and last["list_hash"] == list_hash(cards):
        raise VersioningError("the list is identical to the latest version: nothing to save")
    base = repo_decks.get_version(conn, deck_id, parent)
    if base is None:
        raise VersioningError(f"parent version {parent} does not exist")
    slots = inherit_slots(load_slots(conn, deck_id, parent), cards)
    version = latest + 1
    with conn:
        _insert_version(conn, deck_id, version, parent, cards, slots, note, budget_cents)
    return version


@dataclass(frozen=True, slots=True)
class LoadedVersion:
    meta: DeckVersion
    slots: dict[Key, int]


def load_version(
    conn: sqlite3.Connection, deck_id: int, version: int | None = None
) -> LoadedVersion:
    """Load a version (default: latest) with its slot map."""
    number = version if version is not None else repo_decks.latest_version(conn, deck_id)
    row = repo_decks.get_version(conn, deck_id, number) if number is not None else None
    if row is None:
        raise VersioningError(f"version {version if version is not None else '(latest)'} not found")
    rows = repo_decks.version_cards(conn, deck_id, row["version"])
    meta = DeckVersion(
        deck_id=deck_id,
        version=row["version"],
        cards=repo_decks.to_deck_cards(rows),
        note=row["note"],
        created_at=row["created_at"],
        parent_version=row["parent_version"],
        budget_eur=None if row["budget_cents"] is None else row["budget_cents"] / 100,
    )
    return LoadedVersion(meta, {(r["oracle_id"], r["board"]): r["slot"] for r in rows})
