"""Run the full analysis of a deck version from the database."""

from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime

from mtgtool.classify.theme import ThemeResult
from mtgtool.config import Config, resolve_path
from mtgtool.db import repo_combos, repo_edhrec, repo_prices
from mtgtool.db.repo_combos import ComboInfo
from mtgtool.db.repo_prices import PriceInfo
from mtgtool.decks import versioning
from mtgtool.decks.analysis import theme_for_deck
from mtgtool.decks.data import load_entries
from mtgtool.domain.models import DeckCard, DeckEntry, SimStats, Stats
from mtgtool.metrics.assemble import ALGO_VERSION, NOSIM_SUFFIX, FullReport, compute_full_report
from mtgtool.metrics.combos import apply_combo_finishers
from mtgtool.metrics.common import commander_identity
from mtgtool.metrics.curve import compute_curve
from mtgtool.metrics.drivers import DriverRule, load_drivers
from mtgtool.metrics.lands import compute_lands
from mtgtool.sim.deck import SimDeck, build_sim_deck
from mtgtool.sim.goldfish import simulate
from mtgtool.sync.spellbook import cached_bracket_tag


@dataclass(frozen=True, slots=True)
class Context:
    """Inputs of a full report that do not depend on the card list (reused by marginal values)."""

    complete: tuple[ComboInfo, ...]
    near: tuple[ComboInfo, ...]
    edhrec: Mapping[str, tuple[float, float]]
    theme: ThemeResult
    rules: tuple[DriverRule, ...]
    piece_prices: Mapping[str, int | None]
    spellbook_tag: str | None


@dataclass(frozen=True, slots=True)
class Analysis:
    entries: list[DeckEntry]
    report: FullReport
    prices: dict[str, int | None]
    context: Context
    slots: Mapping[tuple[str, str], int]
    sim_seconds: float | None  # wall time of the simulation, None if skipped
    price_info: Mapping[str, PriceInfo]  # price + source of every card (active profile)


def simulation_deck(
    entries: Sequence[DeckEntry],
    slots: Mapping[tuple[str, str], int],
    complete: Sequence[ComboInfo],
    cfg: Config,
) -> SimDeck:
    """The deck as the simulator plays it. Key pieces: small complete combos and finishers."""
    flagged = apply_combo_finishers(entries, complete)
    curve = compute_curve(flagged, cfg.metrics)
    lands = compute_lands(flagged, curve.avg_mv, cfg.metrics)
    return build_sim_deck(
        flagged,
        slots,
        lands.sources,
        commander_identity(flagged),
        [combo.piece_ids for combo in complete],
        cfg,
    )


def run_simulation(
    entries: Sequence[DeckEntry],
    slots: Mapping[tuple[str, str], int],
    complete: Sequence[ComboInfo],
    cfg: Config,
) -> SimStats:
    """Simulate a deck (docs/05)."""
    return simulate(simulation_deck(entries, slots, complete, cfg), cfg.sim)


def analyze_cards(
    conn: sqlite3.Connection,
    cfg: Config,
    deck: sqlite3.Row,
    cards: Sequence[DeckCard],
    slots: Mapping[tuple[str, str], int],
    *,
    simulate_games: bool = True,
    entries: Sequence[DeckEntry] | None = None,
    sim: SimStats | None = None,
) -> Analysis:
    """Full analysis of any card list of a deck (a saved version or a hypothetical edit)."""
    rows = list(entries) if entries is not None else load_entries(conn, cards)
    price_info = repo_prices.price_details(conn, cfg, [e.card.oracle_id for e in rows])
    prices: dict[str, int | None] = {oid: i.cents for oid, i in price_info.items()}
    complete, near = repo_combos.find_combos(
        conn,
        [e.card.oracle_id for e in rows if e.board != "maybe"],
        commander_identity(rows),
    )
    piece_info = repo_prices.price_details(
        conn, cfg, [oid for combo in near for oid in combo.missing_ids]
    )
    piece_prices: dict[str, int | None] = {oid: i.cents for oid, i in piece_info.items()}
    edhrec = repo_edhrec.card_stats(conn, deck["commander_slug"])
    sim_seconds: float | None = None
    if simulate_games and sim is None:
        started = time.perf_counter()
        sim = run_simulation(rows, slots, complete, cfg)
        sim_seconds = time.perf_counter() - started
    context = Context(
        complete=tuple(complete),
        near=tuple(near),
        edhrec=edhrec,
        theme=theme_for_deck(conn, cfg, deck, rows),
        rules=load_drivers(resolve_path(cfg.paths.drivers)),
        piece_prices=piece_prices,
        spellbook_tag=cached_bracket_tag(conn, versioning.list_hash(cards)),
    )
    report = compute_full_report(
        rows,
        prices,
        cfg,
        complete=context.complete,
        near=context.near,
        edhrec=edhrec,
        theme=context.theme,
        rules=context.rules,
        spellbook_tag=context.spellbook_tag,
        sim=sim,
        piece_prices=piece_prices,
    )
    prices.update(piece_prices)
    price_info = {**piece_info, **price_info}
    return Analysis(rows, report, prices, context, slots, sim_seconds, price_info)


def analyze(
    conn: sqlite3.Connection,
    cfg: Config,
    deck: sqlite3.Row,
    loaded: versioning.LoadedVersion,
    entries: Sequence[DeckEntry] | None = None,
    *,
    simulate_games: bool = True,
) -> Analysis:
    """Full analysis of a saved deck version."""
    return analyze_cards(
        conn,
        cfg,
        deck,
        loaded.meta.cards,
        loaded.slots,
        simulate_games=simulate_games,
        entries=entries,
    )


def to_stats(report: FullReport, entries: Sequence[DeckEntry]) -> Stats:
    """Serializable ``Stats`` (docs/04 §12) of a full report."""
    base = report.base
    played = [e for e in entries if e.board != "maybe"]
    salts = [e.card.salt * e.qty for e in played if e.card.salt is not None]
    return Stats(
        algo_version=report.algo_version,
        curve=asdict(base.curve),
        lands=asdict(base.lands),
        colors={
            "identity": list(base.identity),
            "sources": base.lands.sources,
            "recommended": base.castability.recommended_sources,
        },
        castability={k: v for k, v in asdict(base.castability).items() if k != "by_card"},
        tutors=asdict(base.tutors),
        interaction=asdict(base.interaction),
        synergy={k: v for k, v in asdict(report.synergy).items() if k != "syn_raw"},
        drain=asdict(report.drain),
        combos={**asdict(report.combos), "spellbook_tag": report.spellbook_tag},
        pillars=dict(report.pillars),
        power_base=report.power_base,
        power=report.power,
        drivers=report.drivers,
        bracket=report.bracket,
        bracket_spellbook=None,  # Spellbook returns a tag (E/C/O/P/S/R), see OPEN_QUESTIONS
        theme={k: v for k, v in asdict(report.theme).items() if k != "mechanics"},  # stored payload
        price_total_cents=base.price_total_cents,
        price_missing=base.price_missing,
        salt_total=sum(salts) if salts else None,
    )


def stats_payload(stats: Stats, sim: SimStats | None) -> dict[str, object]:
    """JSON-ready ``Stats`` plus ``SimStats`` under the ``sim`` key (docs/02 deck_version_stats)."""
    return {**asdict(stats), "sim": asdict(sim) if sim else None}


def save_stats(
    conn: sqlite3.Connection, deck_id: int, version: int, stats: Stats, sim: SimStats | None = None
) -> None:
    """Cache the stats of a version in ``deck_version_stats`` (one row per algo_version)."""
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO deck_version_stats(deck_id, version, stats, algo_version, "
            "computed_at) VALUES (?, ?, ?, ?, ?)",
            (
                deck_id,
                version,
                json.dumps(stats_payload(stats, sim), default=str),
                stats.algo_version,
                datetime.now(UTC).isoformat(),
            ),
        )


def load_saved(
    conn: sqlite3.Connection, deck_id: int, version: int, *, simulated: bool = True
) -> dict[str, object] | None:
    """Stored stats of a version for the current algorithm (``None`` if missing)."""
    algo = ALGO_VERSION if simulated else ALGO_VERSION + NOSIM_SUFFIX
    row = conn.execute(
        "SELECT stats FROM deck_version_stats "
        "WHERE deck_id = ? AND version = ? AND algo_version = ?",
        (deck_id, version, algo),
    ).fetchone()
    return dict(json.loads(row[0])) if row else None


def ensure_stats(
    conn: sqlite3.Connection,
    cfg: Config,
    deck: sqlite3.Row,
    version: int | None,
    *,
    simulated: bool = True,
) -> dict[str, object]:
    """Stored stats of a version, computing and saving them when absent."""
    loaded = versioning.load_version(conn, deck["deck_id"], version)
    saved = load_saved(conn, deck["deck_id"], loaded.meta.version, simulated=simulated)
    if saved is not None:
        return saved
    result = analyze(conn, cfg, deck, loaded, simulate_games=simulated)
    stats = to_stats(result.report, result.entries)
    save_stats(conn, deck["deck_id"], loaded.meta.version, stats, result.report.sim)
    return dict(json.loads(json.dumps(stats_payload(stats, result.report.sim), default=str)))
