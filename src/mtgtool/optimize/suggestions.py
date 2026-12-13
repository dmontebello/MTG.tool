"""Numbered suggestions with their stand-alone deltas (docs/06 §6bis, phase S).

The optimizer's result (the set S*) is split into suggestions the user may pick one by one:
a swap per indicative pair of §6, a single exit, a single entry, and the net basic-land changes.
Each one is valued ALONE on V0 (deterministic metrics, V0's simulation reused, like ``deck
marginal``); a single exit/entry keeps the deck at 99 cards with a basic land ("with base").
Applying every suggestion gives exactly S*; nothing here ever saves a deck version.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from mtgtool.metrics.power import power_base
from mtgtool.optimize.candidates import BASIC_NAMES
from mtgtool.optimize.local_search import BASIC_PREFIX, Evaluator, Selection
from mtgtool.optimize.proposal import Change

KINDS = ("swap", "out", "in", "basic")


@dataclass(frozen=True, slots=True)
class Suggestion:
    """One numbered suggestion; its edit is "remove ``out_qty`` × ``out_name``, add ``in_qty`` ×
    ``in_name``" and its deltas are those of applying it ALONE to V0."""

    number: int
    kind: str  # one of KINDS
    out_name: str | None
    out_qty: int
    in_name: str | None
    in_qty: int
    reason: str
    delta_cents: int  # price of what enters minus price of what leaves (negative = saving)
    delta_power: float
    delta_base: float  # power before floors/caps: tells apart suggestions when a floor pins power
    delta_pillars: dict[str, float]
    delta_lands: float
    delta_castability: float
    delta_combos: int  # complete combos gained (+) or lost (−)
    with_base: bool  # valued as "card → basic" / "basic → card" to keep 99 cards

    def edit(self) -> tuple[list[str], list[str]]:
        """``(adds, removes)`` as repeated card names, the form ``deck edit`` takes."""
        adds = [self.in_name] * self.in_qty if self.in_name else []
        removes = [self.out_name] * self.out_qty if self.out_name else []
        return adds, removes

    def label(self) -> str:
        out = f"{self.out_qty}× {self.out_name}" if self.out_name else "—"
        entering = f"{self.in_qty}× {self.in_name}" if self.in_name else "—"
        return f"{out} → {entering}"


def suggestions_from_json(items: Sequence[Mapping[str, Any]]) -> list[Suggestion]:
    """Suggestions stored in a saved set; an item that does not match the format is dropped."""
    result: list[Suggestion] = []
    for item in items:
        try:
            result.append(Suggestion(**{**item, "delta_pillars": dict(item["delta_pillars"])}))
        except (TypeError, KeyError):
            continue
    return result


def _need_order(evaluator: Evaluator, colors: Sequence[str]) -> list[str]:
    """Colours of ``colors`` from the least to the most demanded (recommended source minimum)."""
    order = {c: i for i, c in enumerate("WUBRG")}
    return sorted(colors, key=lambda c: (evaluator.minimums.get(c, 0), -order.get(c, 0)))


@dataclass(frozen=True, slots=True)
class _Snapshot:
    power: float
    power_base: float
    pillars: dict[str, float]
    lands: float
    castability: float
    combos: int


def _snapshot(evaluator: Evaluator, selection: Selection) -> _Snapshot:
    report = evaluator.report(selection)
    return _Snapshot(
        report.power_exact,
        power_base(report.pillars, evaluator.cfg),
        dict(report.pillars),
        float(report.base.lands.land_count),
        report.base.castability.castability_mean,
        report.combos.combos_complete,
    )


def _with_base(
    evaluator: Evaluator, start: Selection, out_id: str | None, in_id: str | None
) -> Selection | None:
    """V0 with ``out_id`` swapped for the most needed basic, or a basic swapped for ``in_id``."""
    colors = [b.color for b in evaluator.pool.basics]
    if not colors:
        return None
    order = _need_order(evaluator, colors)
    if out_id:
        return evaluator.swap(start, out_id, f"{BASIC_PREFIX}{order[-1]}")
    owned = [c for c in order if start.basics.get(c, 0) > 0]
    if in_id and owned:
        basic_id = next(
            b.entry.card.oracle_id for b in evaluator.pool.basics if b.color == owned[0]
        )
        return evaluator.swap(start, basic_id, in_id)
    return None


def _basic_selection(
    evaluator: Evaluator, start: Selection, color: str, delta: int
) -> Selection | None:
    """V0 with ``delta`` basics of ``color`` (± k) paired with the opposite basic move."""
    colors = [b.color for b in evaluator.pool.basics]
    order = _need_order(evaluator, colors)
    basics = dict(start.basics)
    if delta < 0:  # k basics taken out: the same number comes back in the most needed colour
        target = order[-1]
        if target == color:
            return None
        basics[color] = basics.get(color, 0) + delta
        basics[target] = basics.get(target, 0) - delta
    else:  # k basics put in: they replace the least needed colour that has enough copies
        donors = [c for c in order if c != color and basics.get(c, 0) >= delta]
        if not donors:
            return None
        basics[color] = basics.get(color, 0) + delta
        basics[donors[0]] -= delta
    return Selection(start.cards, basics)


def build_suggestions(
    evaluator: Evaluator,
    start: Selection,
    final: Selection,
    changes: Sequence[Change],
    ids: Mapping[str, str],
) -> list[Suggestion]:
    """Numbered suggestions (best stand-alone Δpower first, then bigger saving).

    ``changes`` are the non-basic rows of ``pair_changes``; ``ids`` maps card names to oracle ids.
    Basic-land changes come from the net per colour between ``start`` and ``final``.
    """
    base = _snapshot(evaluator, start)
    raw: list[tuple[Suggestion, Selection | None]] = []

    def make(
        kind: str, change: Change, selection: Selection | None, with_base: bool
    ) -> tuple[Suggestion, Selection | None]:
        after = _snapshot(evaluator, selection) if selection is not None else base
        delta_cents = change.in_cents * change.in_qty - change.out_cents * change.out_qty
        return (
            Suggestion(
                number=0,
                kind=kind,
                out_name=change.out_name,
                out_qty=change.out_qty,
                in_name=change.in_name,
                in_qty=change.in_qty,
                reason=change.reason,
                delta_cents=delta_cents,
                delta_power=after.power - base.power,
                delta_base=after.power_base - base.power_base,
                delta_pillars={p: after.pillars[p] - base.pillars[p] for p in base.pillars},
                delta_lands=after.lands - base.lands,
                delta_castability=after.castability - base.castability,
                delta_combos=after.combos - base.combos,
                with_base=with_base,
            ),
            selection,
        )

    for change in changes:
        out_id = ids.get(change.out_name or "")
        in_id = ids.get(change.in_name or "")
        if out_id and in_id:
            raw.append(make("swap", change, evaluator.swap(start, out_id, in_id), False))
        elif out_id:
            raw.append(make("out", change, _with_base(evaluator, start, out_id, None), True))
        elif in_id:
            raw.append(make("in", change, _with_base(evaluator, start, None, in_id), True))
    prices = {b.color: b.price_cents for b in evaluator.pool.basics}
    for basic in evaluator.pool.basics:
        net = final.basics.get(basic.color, 0) - start.basics.get(basic.color, 0)
        if net == 0:
            continue
        name = BASIC_NAMES[basic.color]
        price = prices[basic.color]
        change = (
            Change(name, -net, price, None, 0, 0, "terre")
            if net < 0
            else Change(None, 0, 0, name, net, price, f"fonti {basic.color}")
        )
        raw.append(
            make("basic", change, _basic_selection(evaluator, start, basic.color, net), True)
        )
    raw.sort(key=lambda r: (-r[0].delta_power, -r[0].delta_base, r[0].delta_cents, r[0].label()))
    return [_numbered(s, n) for n, (s, _sel) in enumerate(raw, start=1)]


def _numbered(suggestion: Suggestion, number: int) -> Suggestion:
    return Suggestion(
        number, suggestion.kind, suggestion.out_name, suggestion.out_qty, suggestion.in_name,
        suggestion.in_qty, suggestion.reason, suggestion.delta_cents, suggestion.delta_power,
        suggestion.delta_base,
        suggestion.delta_pillars, suggestion.delta_lands, suggestion.delta_castability,
        suggestion.delta_combos, suggestion.with_base,
    )  # fmt: skip


def picked_edit(
    suggestions: Sequence[Suggestion], numbers: Sequence[int]
) -> tuple[list[str], list[str]]:
    """``(adds, removes)`` of the chosen numbers; unknown or conflicting ones raise ``ValueError``.

    A conflict is the same non-basic card taken out (or put in) by two of the chosen suggestions.
    """
    by_number = {s.number: s for s in suggestions}
    unknown = sorted(set(numbers) - by_number.keys())
    if unknown:
        raise ValueError(
            f"suggestions not found: {', '.join(map(str, unknown))} "
            f"(available: 1..{len(suggestions)})"
        )
    if len(set(numbers)) != len(list(numbers)):
        raise ValueError("a suggestion number is repeated")
    adds: list[str] = []
    removes: list[str] = []
    owner: dict[tuple[str, str], int] = {}
    basics = set(BASIC_NAMES.values())
    for number in numbers:
        extra_adds, extra_removes = by_number[number].edit()
        for verb, names in (("put in", extra_adds), ("taken out", extra_removes)):
            for name in names:
                if name not in basics and (verb, name) in owner:
                    raise ValueError(
                        f"{name} is {verb} by suggestions {owner[(verb, name)]} and {number}"
                    )
                owner[(verb, name)] = number
        adds += extra_adds
        removes += extra_removes
    return adds, removes
