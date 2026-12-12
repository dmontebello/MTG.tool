"""Goldfish simulation with live progress (docs/05, docs/11 §5.5)."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace

from mtgtool.db import repo_combos
from mtgtool.decks.pipeline import simulation_deck
from mtgtool.domain.models import SimStats
from mtgtool.metrics.common import commander_identity
from mtgtool.services.decks import load_deck
from mtgtool.services.progress import CancelToken, ProgressFn, no_progress
from mtgtool.services.session import Session
from mtgtool.services.settings import user_settings
from mtgtool.sim.goldfish import simulate_iter


def simulate_live(
    session: Session,
    name: str,
    version: int | None = None,
    *,
    n_games: int | None = None,
    seed: int | None = None,
    batch: int | None = None,
    progress: ProgressFn = no_progress,
    cancel: CancelToken | None = None,
) -> Iterator[SimStats]:
    """Simulate a deck version, yielding the cumulative statistics after every ``batch`` games.

    The last item equals the one-shot ``simulate``. ``batch`` defaults to the user setting
    ``sim.live_batch``; ``n_games`` to ``[sim] n_games``. Stops with ``Cancelled`` when the
    token is set (checked at every batch).
    """
    cfg = session.cfg
    deck = load_deck(session, name, version)
    complete, _near = repo_combos.find_combos(
        session.conn,
        [e.card.oracle_id for e in deck.entries if e.board != "maybe"],
        commander_identity(deck.entries),
    )
    sim_deck = simulation_deck(deck.entries, deck.loaded.slots, complete, cfg)
    sim_cfg = replace(cfg.sim, n_games=n_games) if n_games else cfg.sim
    if seed is not None:
        sim_cfg = replace(sim_cfg, seed=seed)
    size = batch or user_settings(cfg).sim.live_batch
    for stats in simulate_iter(sim_deck, sim_cfg, size):
        progress("sim", stats.n_games, sim_cfg.n_games, f"{stats.n_games}/{sim_cfg.n_games} games")
        yield stats
        if cancel is not None:
            cancel.check()
