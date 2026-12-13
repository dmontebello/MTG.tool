"""Reuse cumulative goldfish samples to build and persist the same report as the CLI."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace

from mtgtool.decks.pipeline import analyze_cards, load_saved, save_stats, stats_payload, to_stats
from mtgtool.domain.models import SimStats as SimStats
from mtgtool.metrics.assemble import ALGO_VERSION
from mtgtool.services import decks, sim, stats
from mtgtool.services.progress import CancelToken, ProgressFn
from mtgtool.services.session import Session
from mtgtool.services.settings import purchase_profile_label


def saved_sample(session: Session, deck: decks.DeckVersion) -> SimStats | None:
    row = session.conn.execute(
        "SELECT stats FROM deck_version_stats WHERE deck_id=? AND version=? AND "
        "algo_version IN (?,?) ORDER BY computed_at DESC LIMIT 1",
        (deck.deck["deck_id"], deck.version, ALGO_VERSION, ALGO_VERSION + "-live"),
    ).fetchone()
    sample = json.loads(row[0]).get("sim") if row else None
    if not sample:
        return None

    def turns(values: dict[str, float]) -> dict[int, float]:
        return {int(k): v for k, v in values.items()}

    for key in ("p_land_drops", "mana_available", "p_key_by_turn", "p_combo_by_turn"):
        sample[key] = turns(sample[key])
    commander = sample["commander_cast_turn"]
    commander["p_by_turn"] = turns(commander["p_by_turn"])
    sample["onboard"] = {oid: turns(values) for oid, values in sample["onboard"].items()}
    return SimStats(**sample)


def view_report(
    session: Session,
    name: str,
    version: int,
    *,
    sample: SimStats | None = None,
    full_drain: bool = False,
) -> stats.DeckReport:
    deck = decks.load_deck(session, name, version)
    cfg = session.cfg
    if full_drain:
        cfg = replace(
            cfg,
            metrics=replace(
                cfg.metrics, drain_cum_turns=tuple(range(1, cfg.metrics.drain_max_turn + 1))
            ),
        )
    sample = sample or saved_sample(session, deck)
    a = analyze_cards(
        session.conn,
        cfg,
        deck.deck,
        deck.loaded.meta.cards,
        deck.loaded.slots,
        entries=deck.entries,
        simulate_games=False,
        sim=sample,
    )
    payload = stats_payload(to_stats(a.report, a.entries), sample)
    prev = (
        load_saved(session.conn, deck.deck["deck_id"], deck.parent_version)
        if deck.parent_version
        else None
    )
    return stats.DeckReport(
        deck, a, payload, prev, deck.parent_version, purchase_profile_label(cfg)
    )


def run(
    session: Session,
    name: str,
    version: int,
    games: int,
    seed: int,
    progress: ProgressFn,
    cancel: CancelToken,
    update: Callable[[SimStats], None],
) -> SimStats:
    for sample in sim.simulate_live(
        session, name, version, n_games=games, seed=seed, progress=progress, cancel=cancel
    ):
        cancel.check()
        update(sample)
    cancel.check()
    report = view_report(session, name, version, sample=sample)
    result = to_stats(report.analysis.report, report.analysis.entries)
    if games != session.cfg.sim.n_games or seed != session.cfg.sim.seed:
        result = replace(result, algo_version=result.algo_version + "-live")
    cancel.check()
    save_stats(session.conn, report.deck.deck["deck_id"], version, result, sample)
    return sample
