"""Optimizer proposals: change table with reasons and persistence (docs/06 §6)."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any

from mtgtool.domain.models import DeckCard, DeckEntry
from mtgtool.services.decklist import type_group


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


PAIR_MIN_INTENSITY = (
    0.5  # docs/06 §6: a pair needs a shared role at least this strong in BOTH cards
)
LOOSE_PAIR_INTENSITY = 0.2  # docs/06 §6bis (Rev. S05): second pass, a weaker shared role
LOOSE_PREFIX = "abbinamento indicativo: "


@dataclass(frozen=True, slots=True)
class ReasonContext:
    """What the reasons of docs/06 §6 are computed from (all optional: missing → generic reason)."""

    values: Mapping[str, float] = field(default_factory=dict)  # v_c per oracle_id
    avg_cents: int = 0  # budget available per card (budget / deck size)
    over_quota_roles: frozenset[str] = frozenset()  # roles of quotas that V0 already exceeds


def _roles(entry: DeckEntry) -> dict[str, float]:
    return {r: i for r, i in entry.roles.items() if r != "LAND"}


def _shared_role(out: DeckEntry, entering: DeckEntry) -> tuple[str, float] | None:
    """Shared role with the best weakest-side intensity, if ≥ ``PAIR_MIN_INTENSITY`` on both."""
    a, b = _roles(out), _roles(entering)
    common = [(min(a[r], b[r]), r) for r in a if r in b and min(a[r], b[r]) >= PAIR_MIN_INTENSITY]
    if not common:
        return None
    score, role = max(common)
    return role, score


def _loose_role(out: DeckEntry, entering: DeckEntry) -> tuple[str, float] | None:
    """Like ``_shared_role`` with the lower threshold of the second pass."""
    a, b = _roles(out), _roles(entering)
    common = [(min(a[r], b[r]), r) for r in a if r in b and min(a[r], b[r]) >= LOOSE_PAIR_INTENSITY]
    if not common:
        return None
    score, role = max(common)
    return role, score


def _main_role(entry: DeckEntry) -> str | None:
    roles = [(i, r) for r, i in _roles(entry).items() if i >= PAIR_MIN_INTENSITY]
    return max(roles)[1] if roles else None


def _eur(cents: float) -> str:
    return f"{cents / 100:+.2f} €".replace(".", ",")


def out_reason(entry: DeckEntry, cents: int, ctx: ReasonContext) -> str:  # docs/06 §6: uscita
    """Why a card leaves when it has no partner: budget, quota, lands or low value."""
    if ctx.avg_cents and cents > ctx.avg_cents:
        return "budget"
    over = sorted(r for r in _roles(entry) if r in ctx.over_quota_roles)
    if over:
        return f"quota {over[0].lower()}"
    if entry.card.is_land:
        return "terre"
    value = ctx.values.get(entry.card.oracle_id)
    return "valore basso" if value is None else f"valore basso (v={value:.1f})".replace(".", ",")


def in_reason(entry: DeckEntry, theme: str | None, on_theme: set[str]) -> str:
    """Why a card enters when it has no partner: main role, theme, lands or colour sources."""
    if entry.card.is_basic:
        colors = "".join(entry.card.produced_mana) or "C"
        return f"fonti {colors}"
    role = _main_role(entry)
    if role:
        return role.lower()
    if theme and entry.card.oracle_id in on_theme:
        return f"tema {theme}"
    return "terre" if entry.card.is_land else "valore"


def pair_changes(
    removed: Sequence[tuple[DeckEntry, int]],
    added: Sequence[tuple[DeckEntry, int]],
    prices: Mapping[str, int | None],
    theme: str | None,
    on_theme: set[str],
    ctx: ReasonContext | None = None,
) -> list[Change]:
    """Indicative pairing of leaving and entering cards, then the unpaired ones alone.

    The solver picks a SET of cards, not 1:1 swaps: a pair is shown only when both cards share a
    role with intensity ≥ ``PAIR_MIN_INTENSITY`` (greedy by intensity, then price gap). Every other
    card keeps its own reason (``out_reason`` / ``in_reason``), unless the second pass of Rev. S05
    pairs it (weaker shared role, same type group, then by value: "abbinamento indicativo").
    """
    ctx = ctx or ReasonContext()

    def cents(entry: DeckEntry) -> int:
        return prices.get(entry.card.oracle_id) or 0

    candidates: list[tuple[float, int, str, str, int, int, str]] = []
    for oi, (out, out_qty) in enumerate(removed):
        for ii, (entering, in_qty) in enumerate(added):
            shared = _shared_role(out, entering)
            if shared:
                gap = abs(cents(entering) * in_qty - cents(out) * out_qty)
                candidates.append(
                    (-shared[1], gap, out.card.name, entering.card.name, oi, ii, shared[0])
                )
    paired: list[tuple[int, int, str]] = []
    used_out: set[int] = set()
    used_in: set[int] = set()

    def take(oi: int, ii: int, label: str) -> None:
        used_out.add(oi)
        used_in.add(ii)
        paired.append((oi, ii, label))

    for _score, _gap, _a, _b, oi, ii, role in sorted(candidates):
        if oi not in used_out and ii not in used_in:
            take(oi, ii, f"{role.lower()}: stesso ruolo")
    # Rev. S05 (docs/06 §6bis): the cards left over are paired anyway, in three more passes, so the
    # user does not have to match leaving and entering cards by hand. A swap of these passes is
    # marked "abbinamento indicativo". Only a difference in the NUMBER of cards leaves singles.
    loose: list[tuple[float, int, str, str, int, int, str]] = []
    for oi, (out, out_qty) in enumerate(removed):
        for ii, (entering, in_qty) in enumerate(added):
            if oi in used_out or ii in used_in:
                continue
            shared = _loose_role(out, entering)
            if shared:
                gap = abs(cents(entering) * in_qty - cents(out) * out_qty)
                loose.append(
                    (-shared[1], gap, out.card.name, entering.card.name, oi, ii, shared[0])
                )
    for _score, _gap, _a, _b, oi, ii, role in sorted(loose):
        if oi not in used_out and ii not in used_in:
            take(oi, ii, f"{LOOSE_PREFIX}{role.lower()}")

    def value(entry: DeckEntry) -> float:
        return ctx.values.get(entry.card.oracle_id, 0.0)

    def free(used: set[int], count: int) -> list[int]:
        return [i for i in range(count) if i not in used]

    outs = sorted(
        free(used_out, len(removed)), key=lambda i: (value(removed[i][0]), removed[i][0].card.name)
    )
    for oi in outs:  # same type group: lowest-value exit with the highest-value entry
        group = type_group(removed[oi][0].card)[0]
        match = sorted(
            (ii for ii in free(used_in, len(added)) if type_group(added[ii][0].card)[0] == group),
            key=lambda ii: (-value(added[ii][0]), added[ii][0].card.name),
        )
        if match:
            take(oi, match[0], f"{LOOSE_PREFIX}stesso tipo ({type_group(removed[oi][0].card)[1]})")
    rest_out = sorted(
        free(used_out, len(removed)), key=lambda i: (value(removed[i][0]), removed[i][0].card.name)
    )
    rest_in = sorted(
        free(used_in, len(added)), key=lambda i: (-value(added[i][0]), added[i][0].card.name)
    )
    for oi, ii in zip(rest_out, rest_in, strict=False):
        take(oi, ii, f"{LOOSE_PREFIX}valore")
    rows: list[Change] = []
    for oi, ii, label in sorted(paired, key=lambda p: (-cents(removed[p[0]][0]), p[0])):
        (out, out_qty), (entering, in_qty) = removed[oi], added[ii]
        diff = cents(entering) * in_qty - cents(out) * out_qty
        rows.append(
            Change(
                out.card.name,
                out_qty,
                cents(out),
                entering.card.name,
                in_qty,
                cents(entering),
                f"{label}, {_eur(diff)}",
            )
        )
    lone_out = sorted(
        (i for i in range(len(removed)) if i not in used_out),
        key=lambda i: (-cents(removed[i][0]), removed[i][0].card.name),
    )
    for oi in lone_out:
        out, out_qty = removed[oi]
        rows.append(
            Change(
                out.card.name,
                out_qty,
                cents(out),
                None,
                0,
                0,
                out_reason(out, cents(out), ctx),
            )
        )
    lone_in = sorted(
        (i for i in range(len(added)) if i not in used_in),
        key=lambda i: (-cents(added[i][0]), added[i][0].card.name),
    )
    for ii in lone_in:
        entering, in_qty = added[ii]
        rows.append(
            Change(
                None,
                0,
                0,
                entering.card.name,
                in_qty,
                cents(entering),
                in_reason(entering, theme, on_theme),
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
    keep: int,
) -> int:
    """Store a set of suggestions (the ``cards`` are the optimizer's end state S*, never a version).

    Only the newest ``keep`` sets of the deck are kept (``opt.keep_suggestion_sets``).
    """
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
        conn.execute(
            "DELETE FROM proposal WHERE deck_id = ? AND proposal_id NOT IN "
            "(SELECT proposal_id FROM proposal WHERE deck_id = ? "
            "ORDER BY proposal_id DESC LIMIT ?)",
            (deck_id, deck_id, keep),
        )
    return int(cur.lastrowid or 0)


def load_proposal(conn: sqlite3.Connection, proposal_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM proposal WHERE proposal_id = ?", (proposal_id,)).fetchone()  # type: ignore[no-any-return]


def proposal_cards(row: sqlite3.Row) -> tuple[DeckCard, ...]:
    return tuple(
        DeckCard(c["oracle_id"], c["qty"], c["board"], bool(c["locked"]))
        for c in json.loads(row["cards"])
    )


def list_proposals(conn: sqlite3.Connection, deck_id: int) -> list[sqlite3.Row]:
    """The saved suggestion sets of a deck, newest first."""
    return conn.execute(
        "SELECT * FROM proposal WHERE deck_id = ? ORDER BY proposal_id DESC", (deck_id,)
    ).fetchall()


def delete_proposal(conn: sqlite3.Connection, proposal_id: int) -> None:
    with conn:
        conn.execute("DELETE FROM proposal WHERE proposal_id = ?", (proposal_id,))
