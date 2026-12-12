"""Card-level diff between two deck versions (docs/07 §5). Pure."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from mtgtool.domain.models import DeckCard


@dataclass(frozen=True, slots=True)
class DeckDiff:
    added: tuple[tuple[str, int], ...]  # (oracle_id, qty)
    removed: tuple[tuple[str, int], ...]
    qty_changed: tuple[tuple[str, int, int], ...]  # (oracle_id, old_qty, new_qty)
    board_moved: tuple[tuple[str, str, str], ...]  # (oracle_id, old_board, new_board)

    @property
    def empty(self) -> bool:
        return not (self.added or self.removed or self.qty_changed or self.board_moved)


def _by_oracle(cards: Iterable[DeckCard]) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for c in cards:
        out.setdefault(c.oracle_id, {})[c.board] = out.get(c.oracle_id, {}).get(c.board, 0) + c.qty
    return out


def diff_versions(old: Iterable[DeckCard], new: Iterable[DeckCard]) -> DeckDiff:
    """Compare two card lists by ``oracle_id`` (ordered by oracle_id for determinism)."""
    a, b = _by_oracle(old), _by_oracle(new)
    added: list[tuple[str, int]] = []
    removed: list[tuple[str, int]] = []
    changed: list[tuple[str, int, int]] = []
    moved: list[tuple[str, str, str]] = []
    for oid in sorted(a.keys() | b.keys()):
        before, after = a.get(oid), b.get(oid)
        if before is None and after is not None:
            added.append((oid, sum(after.values())))
        elif after is None and before is not None:
            removed.append((oid, sum(before.values())))
        elif before is not None and after is not None:
            if before.keys() != after.keys():
                moved.append((oid, "+".join(sorted(before)), "+".join(sorted(after))))
            elif before != after:
                changed.append((oid, sum(before.values()), sum(after.values())))
    return DeckDiff(tuple(added), tuple(removed), tuple(changed), tuple(moved))
