"""Optimizer proposals: change table with reasons and persistence (docs/06 §6)."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any

from mtgtool.domain.models import DeckCard, DeckEntry

STATUSES = ("open", "accepted", "discarded")


@dataclass(frozen=True, slots=True)
class Change:
    """One row of the proposal table: a card leaving and/or entering."""

    out_name: str | None
    out_qty: int
    out_cents: int
    in_name: str | None
    in_qty: int
    in_cents: int
    reason: str


def _roles(entry: DeckEntry) -> dict[str, float]:
    return {r: i for r, i in entry.roles.items() if r != "LAND"}


def _shared_role(out: DeckEntry, entering: DeckEntry) -> tuple[str, float] | None:
    """Role both cards have, with the larger of the two intensities (docs/06 §6 "Motivo")."""
    a, b = _roles(out), _roles(entering)
    common = [(max(a[r], b[r]), r) for r in a if r in b]
    if not common:
        return None
    score, role = max(common)
    return role, score


def pair_changes(
    removed: Sequence[tuple[DeckEntry, int]],
    added: Sequence[tuple[DeckEntry, int]],
    prices: Mapping[str, int | None],
    theme: str | None,
    on_theme: set[str],
) -> list[Change]:
    """Pair leaving and entering cards by shared role; the rest appear alone."""
    free = list(added)
    rows: list[Change] = []
    for out, out_qty in sorted(
        removed, key=lambda r: (-(prices.get(r[0].card.oracle_id) or 0), r[0].card.name)
    ):
        out_cents = prices.get(out.card.oracle_id) or 0
        best: tuple[float, int] | None = None
        for index, (entering, _qty) in enumerate(free):
            shared = _shared_role(out, entering)
            if shared and (best is None or shared[1] > best[0]):
                best = (shared[1], index)
        if best is None and free:
            best = (0.0, 0)
        if best is None:
            rows.append(Change(out.card.name, out_qty, out_cents, None, 0, 0, "taglio"))
            continue
        entering, in_qty = free.pop(best[1])
        in_cents = prices.get(entering.card.oracle_id) or 0
        shared = _shared_role(out, entering)
        diff = (in_cents * in_qty - out_cents * out_qty) / 100
        if shared:
            reason = f"{shared[0].lower()}: stesso ruolo, {diff:+.2f} €".replace(".", ",")
        elif theme and entering.card.oracle_id in on_theme:
            reason = f"tema {theme}"
        else:
            reason = f"valore, {diff:+.2f} €".replace(".", ",")
        rows.append(
            Change(out.card.name, out_qty, out_cents, entering.card.name, in_qty, in_cents, reason)
        )
    for entering, in_qty in free:
        reason = f"tema {theme}" if theme and entering.card.oracle_id in on_theme else "valore"
        rows.append(
            Change(
                None,
                0,
                0,
                entering.card.name,
                in_qty,
                prices.get(entering.card.oracle_id) or 0,
                reason,
            )
        )
    return rows


def save_proposal(
    conn: sqlite3.Connection,
    deck_id: int,
    base_version: int,
    budget_cents: int,
    cards: Sequence[DeckCard],
    slots: Mapping[tuple[str, str], int],
    report: Mapping[str, Any],
) -> int:
    """Insert an ``open`` proposal; returns its id."""
    payload = [{**asdict(c), "slot": slots[(c.oracle_id, c.board)]} for c in cards]
    with conn:
        cur = conn.execute(
            "INSERT INTO proposal(deck_id, base_version, budget_cents, cards, report, created_at, "
            "status) VALUES (?, ?, ?, ?, ?, ?, 'open')",
            (
                deck_id,
                base_version,
                budget_cents,
                json.dumps(payload),
                json.dumps(report, default=str),
                datetime.now(UTC).isoformat(),
            ),
        )
    return int(cur.lastrowid or 0)


def load_proposal(conn: sqlite3.Connection, proposal_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM proposal WHERE proposal_id = ?", (proposal_id,)).fetchone()  # type: ignore[no-any-return]


def proposal_cards(row: sqlite3.Row) -> tuple[DeckCard, ...]:
    return tuple(
        DeckCard(c["oracle_id"], c["qty"], c["board"], bool(c["locked"]))
        for c in json.loads(row["cards"])
    )


def set_status(conn: sqlite3.Connection, proposal_id: int, status: str) -> None:
    if status not in STATUSES:
        raise ValueError(f"bad proposal status {status!r}")
    with conn:
        conn.execute("UPDATE proposal SET status = ? WHERE proposal_id = ?", (status, proposal_id))
