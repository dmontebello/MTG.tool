"""Run the full analysis of a deck version from the database."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import asdict
from datetime import UTC, datetime

from mtgtool.config import Config, resolve_path
from mtgtool.db import repo_combos, repo_edhrec, repo_prices
from mtgtool.decks import versioning
from mtgtool.decks.analysis import theme_for_deck
from mtgtool.decks.data import load_entries
from mtgtool.domain.models import DeckEntry, Stats
from mtgtool.metrics.assemble import ALGO_VERSION, FullReport, compute_full_report
from mtgtool.metrics.common import commander_identity
from mtgtool.metrics.drivers import load_drivers
from mtgtool.sync.spellbook import cached_bracket_tag


def analyze(
    conn: sqlite3.Connection,
    cfg: Config,
    deck: sqlite3.Row,
    loaded: versioning.LoadedVersion,
    entries: Sequence[DeckEntry] | None = None,
) -> tuple[list[DeckEntry], FullReport, dict[str, int | None]]:
    """Entries, full report and reference prices of one deck version."""
    rows = list(entries) if entries is not None else load_entries(conn, loaded.meta.cards)
    prices = repo_prices.reference_prices(conn, cfg, [e.card.oracle_id for e in rows])
    complete, near = repo_combos.find_combos(
        conn,
        [e.card.oracle_id for e in rows if e.board != "maybe"],
        commander_identity(rows),
    )
    piece_prices = repo_prices.reference_prices(
        conn, cfg, [oid for combo in near for oid in combo.missing_ids]
    )
    report = compute_full_report(
        rows,
        prices,
        cfg,
        complete=complete,
        near=near,
        edhrec=repo_edhrec.card_stats(conn, deck["commander_slug"]),
        theme=theme_for_deck(conn, cfg, deck, rows),
        rules=load_drivers(resolve_path(cfg.paths.drivers)),
        spellbook_tag=cached_bracket_tag(conn, versioning.list_hash(loaded.meta.cards)),
        piece_prices=piece_prices,
    )
    prices.update(piece_prices)
    return rows, report, prices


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
        theme=asdict(report.theme),
        price_total_cents=base.price_total_cents,
        price_missing=base.price_missing,
        salt_total=sum(salts) if salts else None,
    )


def save_stats(conn: sqlite3.Connection, deck_id: int, version: int, stats: Stats) -> None:
    """Cache the stats of a version in ``deck_version_stats`` (recomputed per algo_version)."""
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO deck_version_stats(deck_id, version, stats, algo_version, "
            "computed_at) VALUES (?, ?, ?, ?, ?)",
            (
                deck_id,
                version,
                json.dumps(asdict(stats), default=str),
                stats.algo_version,
                datetime.now(UTC).isoformat(),
            ),
        )


def load_saved(conn: sqlite3.Connection, deck_id: int, version: int) -> dict[str, object] | None:
    """Stored stats of a version for the current ``ALGO_VERSION`` (``None`` if missing)."""
    row = conn.execute(
        "SELECT stats FROM deck_version_stats "
        "WHERE deck_id = ? AND version = ? AND algo_version = ?",
        (deck_id, version, ALGO_VERSION),
    ).fetchone()
    return json.loads(row[0]) if row else None


def ensure_stats(
    conn: sqlite3.Connection, cfg: Config, deck: sqlite3.Row, version: int | None
) -> dict[str, object]:
    """Stored stats of a version, computing and saving them when absent."""
    loaded = versioning.load_version(conn, deck["deck_id"], version)
    saved = load_saved(conn, deck["deck_id"], loaded.meta.version)
    if saved is not None:
        return saved
    entries, report, _prices = analyze(conn, cfg, deck, loaded)
    stats = to_stats(report, entries)
    save_stats(conn, deck["deck_id"], loaded.meta.version, stats)
    return json.loads(json.dumps(asdict(stats), default=str))
