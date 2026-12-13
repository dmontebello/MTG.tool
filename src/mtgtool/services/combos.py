from __future__ import annotations

from dataclasses import replace

from mtgtool.decks.pipeline import simulation_deck
from mtgtool.services import live, settings, stats
from mtgtool.services.progress import CancelToken, ProgressFn
from mtgtool.services.session import Session
from mtgtool.sim.goldfish import combo_samples


def combo_report(
    s: Session, name: str, version: int, progress: ProgressFn, cancel: CancelToken
) -> tuple[stats.DeckReport, dict[str, float]]:
    report = live.view_report(s, name, version)
    a = report.analysis
    variants = a.context.complete
    if not variants:
        return report, {}
    deck = simulation_deck(a.entries, a.slots, variants, s.cfg)
    prefs = settings.user_settings(s.cfg).sim
    sample = a.report.sim
    cfg = replace(
        s.cfg.sim,
        seed=sample.seed if sample else prefs.seed,
        n_games=sample.n_games if sample else prefs.n_games_default,
    )
    values = []
    for count, batch_values in combo_samples(deck, cfg, prefs.live_batch):
        values = batch_values
        cancel.check()
        progress("combo", count, cfg.n_games, "Probabilità delle singole combo")
    by_pieces = {
        frozenset(deck.oracle_ids[i] for i in pieces): value
        for pieces, value in zip(deck.combos, values, strict=True)
    }
    return report, {v.variant_id: by_pieces[frozenset(v.piece_ids)] for v in variants}
