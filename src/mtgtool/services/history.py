from __future__ import annotations

from dataclasses import dataclass

from mtgtool.decks.pipeline import ensure_stats
from mtgtool.metrics.report import sim_deltas
from mtgtool.services import decks
from mtgtool.services.progress import CancelToken, ProgressFn
from mtgtool.services.session import Session


@dataclass(frozen=True, slots=True)
class Revision:
    meta: decks.VersionSummary
    pillars: dict[str, float]


def revisions(s: Session, name: str, progress: ProgressFn, cancel: CancelToken) -> list[Revision]:
    deck = decks.require_deck(s, name)
    versions = decks.history(s, name)
    rows = []
    for i, v in enumerate(versions, 1):
        cancel.check()
        payload = ensure_stats(s.conn, s.cfg, deck, v.version)
        pillars = payload["pillars"]
        assert isinstance(pillars, dict)
        rows.append(Revision(v, pillars))
        progress("history", i, len(versions), f"Versione {v.version}")
    return sorted(rows, key=lambda x: x.meta.version)


def compare(s: Session, name: str, before: int, after: int) -> decks.Comparison:
    comp = decks.compare_versions(s, name, before, after)
    comp.deltas.extend(sim_deltas(comp.old_stats.get("sim"), comp.new_stats.get("sim"), s.cfg))
    return comp


def version_stats(s: Session, name: str, version: int) -> dict[str, object]:
    """Stored stats of one version (computed and cached when absent), for "compare with"."""
    return ensure_stats(s.conn, s.cfg, decks.require_deck(s, name), version)
