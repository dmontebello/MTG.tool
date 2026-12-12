"""Combo lookup against the local Spellbook tables (docs/04 §8)."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Collection
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ComboInfo:
    variant_id: str
    piece_ids: tuple[str, ...]
    pieces: tuple[str, ...]  # card names
    total_cmc: float
    produces: tuple[str, ...]
    bracket_tag: str | None
    popularity: int
    n_cards: int
    identity: str = ""
    missing_ids: tuple[str, ...] = ()  # pieces not in the deck (near combos)
    missing_names: tuple[str, ...] = ()


def _colors(identity: str) -> set[str]:
    return set(identity) - {"C"}  # "C" marks a colourless identity


def find_combos(
    conn: sqlite3.Connection,
    oracle_ids: Collection[str],
    identity: Collection[str] | None = None,
) -> tuple[list[ComboInfo], list[ComboInfo]]:
    """``(complete, near)``: variants fully in the deck, or missing exactly one piece.

    With ``identity`` (the commander's colours) variants and missing pieces outside it, and
    missing pieces not legal in Commander, are dropped. Near combos are deduplicated by the
    missing piece, keeping the most popular variant (docs/04 §8).
    """
    ids = sorted(set(oracle_ids))
    allowed = set(identity) if identity is not None else None
    if not ids:
        return [], []
    marks = ",".join("?" * len(ids))
    candidates = {
        r["variant_id"]: r["n_cards"] - r["have"]
        for r in conn.execute(
            "SELECT cc.variant_id AS variant_id, c.n_cards AS n_cards, COUNT(*) AS have "
            "FROM combo_card cc JOIN combo c ON c.variant_id = cc.variant_id "
            f"WHERE cc.oracle_id IN ({marks}) GROUP BY cc.variant_id HAVING have >= c.n_cards - 1",
            ids,
        )
    }
    if not candidates:
        return [], []
    have = set(ids)
    complete: list[ComboInfo] = []
    near: list[ComboInfo] = []
    variant_ids = sorted(candidates)
    for start in range(0, len(variant_ids), 500):
        chunk = variant_ids[start : start + 500]
        vmarks = ",".join("?" * len(chunk))
        pieces: dict[str, list[tuple[str, str, float]]] = {}
        outside: set[str] = set()  # pieces that are off-colour or illegal in Commander
        for r in conn.execute(
            "SELECT cc.variant_id AS v, card.oracle_id AS oid, card.name AS name, card.cmc AS cmc, "
            "card.color_identity AS ci, card.legal_commander AS legal "
            "FROM combo_card cc JOIN card ON card.oracle_id = cc.oracle_id "
            f"WHERE cc.variant_id IN ({vmarks})",
            chunk,
        ):
            pieces.setdefault(r["v"], []).append((r["oid"], r["name"], r["cmc"]))
            if allowed is not None and (not r["legal"] or not set(json.loads(r["ci"])) <= allowed):
                outside.add(r["oid"])
        for r in conn.execute(f"SELECT * FROM combo WHERE variant_id IN ({vmarks})", chunk):
            parts = sorted(pieces[r["variant_id"]], key=lambda p: p[1])
            miss = [p for p in parts if p[0] not in have]
            if allowed is not None and (
                not _colors(r["identity"]) <= allowed or any(p[0] in outside for p in miss)
            ):
                continue
            info = ComboInfo(
                variant_id=r["variant_id"],
                piece_ids=tuple(p[0] for p in parts),
                pieces=tuple(p[1] for p in parts),
                total_cmc=sum(p[2] for p in parts),
                produces=tuple(json.loads(r["produces"])),
                bracket_tag=r["bracket_tag"],
                popularity=r["popularity"] or 0,
                n_cards=r["n_cards"],
                identity=r["identity"],
                missing_ids=tuple(p[0] for p in miss),
                missing_names=tuple(p[1] for p in miss),
            )
            (near if miss else complete).append(info)
    complete.sort(key=lambda c: (-c.popularity, c.variant_id))
    near.sort(key=lambda c: (-c.popularity, c.variant_id))
    unique: dict[tuple[str, ...], ComboInfo] = {}
    for combo in near:  # popularity order: the first variant per missing piece wins
        unique.setdefault(combo.missing_ids, combo)
    return complete, list(unique.values())
