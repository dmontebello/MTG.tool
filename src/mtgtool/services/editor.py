from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace

from mtgtool.db import repo_cards, repo_combos, repo_edhrec, repo_prices
from mtgtool.decks import versioning
from mtgtool.decks.data import load_entries
from mtgtool.decks.pipeline import simulation_deck
from mtgtool.domain.models import Role
from mtgtool.metrics.common import commander_identity
from mtgtool.metrics.report import MetricDelta as MetricDelta
from mtgtool.metrics.report import sim_deltas
from mtgtool.services import decks, live, settings
from mtgtool.services.progress import CancelToken, ProgressFn
from mtgtool.services.session import Session
from mtgtool.sim.goldfish import simulate_iter


@dataclass(frozen=True, slots=True)
class Hit:
    name: str
    cents: int | None
    inclusion: float | None
    synergy: float | None


def search(
    s: Session,
    deck_name: str,
    version: int,
    text: str,
    role: str,
    max_cents: int | None,
    legal: bool,
) -> list[Hit]:
    query = repo_cards.fts_query(text)
    if not query:
        return []
    deck = decks.require_deck(s, deck_name)
    colors = "".join(
        r[0]
        for r in s.conn.execute(
            "SELECT DISTINCT j.value FROM deck_version_card v JOIN card c USING(oracle_id), "
            "json_each(c.color_identity) j WHERE deck_id=? AND version=? AND board='commander'",
            (deck["deck_id"], version),
        )
    )
    profile = repo_prices.active_profile_name(s.conn, s.cfg)
    repo_prices.ensure_profile_prices(s.conn, s.cfg, profile)
    sql = """SELECT c.name, c.oracle_id, p.price_cents FROM card_fts
        CROSS JOIN card c ON c.oracle_id=card_fts.oracle_id
        LEFT JOIN card_price_profile p ON p.oracle_id=c.oracle_id AND p.profile=?
        WHERE card_fts MATCH ? AND NOT EXISTS
        (SELECT 1 FROM json_each(c.color_identity) WHERE instr(?,value)=0)"""
    args: list[object] = [profile, query, colors]
    if legal:
        sql += " AND c.legal_commander=1"
    if role:
        sql += " AND EXISTS (SELECT 1 FROM card_role r WHERE r.oracle_id=c.oracle_id AND r.role=?)"
        args.append(role)
    if max_cents is not None:
        sql += " AND p.price_cents<=?"
        args.append(max_cents)
    edh = repo_edhrec.card_stats(s.conn, deck["commander_slug"])
    found: dict[str, Hit] = {}
    limit = s.cfg.gui.search_limit
    for expression in ("name : (" + query + ")", query):
        args[1] = expression
        for name, oid, price in s.conn.execute(
            sql + " ORDER BY card_fts.rowid LIMIT ?", [*args, limit]
        ):
            found.setdefault(oid, Hit(name, price, *edh.get(oid, (None, None))))
        if len(found) >= limit:
            break
    return list(found.values())[:limit]


def edhrec_ideas(s: Session, deck_name: str, version: int, legal: bool = True) -> list[Hit]:
    """EDHREC cards of the commander that are not in the version, in its colours, best first."""
    deck = decks.require_deck(s, deck_name)
    edh = repo_edhrec.card_stats(s.conn, deck["commander_slug"])
    if not edh:
        return []
    loaded = decks.load_deck(s, deck_name, version)
    colors = commander_identity(loaded.entries)
    present = {e.card.oracle_id for e in loaded.entries}
    profile = repo_prices.active_profile_name(s.conn, s.cfg)
    repo_prices.ensure_profile_prices(s.conn, s.cfg, profile)
    found: list[Hit] = []
    for oid, (inclusion, synergy) in edh.items():
        if oid in present:
            continue
        row = s.conn.execute(
            "SELECT c.name, c.color_identity, c.legal_commander, p.price_cents FROM card c "
            "LEFT JOIN card_price_profile p ON p.oracle_id=c.oracle_id AND p.profile=? "
            "WHERE c.oracle_id=?",
            (profile, oid),
        ).fetchone()
        if row is None or (legal and not row["legal_commander"]):
            continue
        if any(color not in colors for color in json.loads(row["color_identity"])):
            continue
        found.append(Hit(row["name"], row["price_cents"], inclusion, synergy))
    found.sort(key=lambda h: (-(h.synergy or 0.0), -(h.inclusion or 0.0), h.name))
    return found[: s.cfg.gui.search_limit]


def role_names() -> list[str]:
    return [str(role) for role in Role]


def simulate_edit(
    s: Session,
    plan: decks.EditPlan,
    progress: ProgressFn,
    cancel: CancelToken,
    update: Callable[[list[MetricDelta]], None],
) -> list[MetricDelta]:
    base = plan.base
    sample = live.saved_sample(s, base)
    prefs = settings.user_settings(s.cfg).sim
    cfg = replace(
        s.cfg,
        sim=replace(
            s.cfg.sim,
            seed=sample.seed if sample else prefs.seed,
            n_games=sample.n_games if sample else prefs.n_games_default,
        ),
    )
    edited = load_entries(s.conn, plan.new_cards)
    slots = versioning.inherit_slots(
        versioning.load_slots(s.conn, base.deck["deck_id"], base.version), plan.new_cards
    )
    streams = []
    for entries, positions in ((base.entries, base.loaded.slots), (edited, slots)):
        combos, _ = repo_combos.find_combos(
            s.conn,
            [e.card.oracle_id for e in entries if e.board != "maybe"],
            commander_identity(entries),
        )
        deck = simulation_deck(entries, positions, combos, cfg)
        streams.append(simulate_iter(deck, cfg.sim, prefs.live_batch))
    for before, after in zip(*streams, strict=True):
        cancel.check()
        delta = sim_deltas(asdict(before), asdict(after), cfg)
        progress("sim", after.n_games, cfg.sim.n_games, f"Confronto · {after.n_games} partite")
        update(delta)
    return delta
