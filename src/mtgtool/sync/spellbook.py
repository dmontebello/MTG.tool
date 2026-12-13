"""Commander Spellbook combos → ``combo``/``combo_card`` (docs/01 §4)."""

from __future__ import annotations

import gzip
import json
import sqlite3
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import ijson  # type: ignore[import-untyped]

from mtgtool.config import Config
from mtgtool.domain.models import Card, DeckCard
from mtgtool.sync.http import HttpClient

Progress = Callable[[str], None]
BULK_URL = "https://json.commanderspellbook.com/variants.json"
FIND_COMBOS_URL = "https://backend.commanderspellbook.com/find-my-combos"
ESTIMATE_BRACKET_URL = "https://backend.commanderspellbook.com/estimate-bracket"
SOURCE = "spellbook"
GZIP_MAGIC = b"\x1f\x8b"
OK_STATUS = "OK"
PROGRESS_EVERY_MB = 100


@dataclass(frozen=True, slots=True)
class SpellbookSummary:
    variants_seen: int
    combos: int
    skipped_unknown_cards: int
    skipped_not_legal: int
    skipped_status: int


def iter_variants(path: Path) -> Iterator[dict[str, Any]]:
    """Stream ``variants[]`` of the bulk dump (a single JSON object) one variant at a time."""
    with path.open("rb") as raw:
        gzipped = raw.read(2) == GZIP_MAGIC
    opener = gzip.open if gzipped else open
    with opener(path, "rb") as fh:
        yield from ijson.items(fh, "variants.item", use_float=True)


def variant_row(variant: dict[str, Any], known: set[str]) -> tuple[dict[str, Any], list[str]] | str:
    """Map a variant to ``(combo row, pieces)``, or the reason it is skipped."""
    if variant.get("status") != OK_STATUS:
        return "status"
    if not (variant.get("legalities") or {}).get("commander", False):
        return "legal"
    pieces: list[str] = []
    for use in variant.get("uses", []):
        oid = (use.get("card") or {}).get("oracleId")
        if not oid or oid not in known:
            return "unknown"
        if oid not in pieces:
            pieces.append(str(oid))
    if not pieces:
        return "unknown"
    features = [str(p["feature"]["name"]) for p in variant.get("produces", []) if p.get("feature")]
    row = {
        "variant_id": str(variant["id"]),
        "identity": str(variant.get("identity") or ""),
        "produces": json.dumps(features),
        "bracket_tag": variant.get("bracketTag") or None,
        "popularity": variant.get("popularity"),
        "n_cards": len(pieces),
    }
    return row, pieces


def load_variants(
    conn: sqlite3.Connection, path: Path, cfg: Config, progress: Progress | None = None
) -> SpellbookSummary:
    """Rebuild ``combo`` and ``combo_card`` from a bulk dump (all-or-nothing)."""
    known = {r[0] for r in conn.execute("SELECT oracle_id FROM card")}
    skipped = {"status": 0, "legal": 0, "unknown": 0}
    seen = combos = 0
    batch_rows: list[dict[str, Any]] = []
    batch_cards: list[tuple[str, str]] = []

    def flush() -> None:
        conn.executemany(
            "INSERT OR REPLACE INTO combo(variant_id, identity, produces, bracket_tag, popularity, "
            "n_cards) VALUES (:variant_id, :identity, :produces, :bracket_tag, :popularity, "
            ":n_cards)",
            batch_rows,
        )
        conn.executemany(
            "INSERT OR REPLACE INTO combo_card(variant_id, oracle_id) VALUES (?, ?)", batch_cards
        )
        batch_rows.clear()
        batch_cards.clear()

    with conn:
        conn.execute("DELETE FROM combo_card")
        conn.execute("DELETE FROM combo")
        for variant in iter_variants(path):
            seen += 1
            mapped = variant_row(variant, known)
            if isinstance(mapped, str):
                skipped[mapped] += 1
                continue
            row, pieces = mapped
            batch_rows.append(row)
            batch_cards.extend((row["variant_id"], oid) for oid in pieces)
            combos += 1
            if len(batch_rows) >= cfg.sync.db_batch_size:
                flush()
                if progress and combos % (cfg.sync.db_batch_size * 10) == 0:
                    progress(f"combos: {combos} (of {seen} variants)")
        flush()
    return SpellbookSummary(seen, combos, skipped["unknown"], skipped["legal"], skipped["status"])


def sync_spellbook(
    conn: sqlite3.Connection, http: HttpClient, cfg: Config, progress: Progress | None = None
) -> SpellbookSummary:
    """Download (or reuse the cached) bulk dump and refresh the combo tables."""
    say = progress or (lambda _msg: None)
    started = datetime.now(UTC).isoformat()
    run_id = conn.execute(
        "INSERT INTO sync_run(source, started_at, status) VALUES (?, ?, 'running')",
        (SOURCE, started),
    ).lastrowid
    conn.commit()
    marks = {"next": PROGRESS_EVERY_MB}

    def on_download(done: int, total: int | None) -> None:
        if done / 1e6 >= marks["next"]:
            marks["next"] += PROGRESS_EVERY_MB
            say(f"spellbook download: {done / 1e6:.0f}/{(total or 0) / 1e6:.0f} MB")

    try:
        path = http.download(
            BULK_URL, ttl_h=cfg.sync.ttl_hours["spellbook"], on_progress=on_download
        )
        say(f"spellbook dump: {path}")
        summary = load_variants(conn, path, cfg, say)
    except Exception as exc:
        conn.execute(
            "UPDATE sync_run SET finished_at=?, status='error', message=? WHERE run_id=?",
            (datetime.now(UTC).isoformat(), str(exc), run_id),
        )
        conn.commit()
        raise
    conn.execute(
        "UPDATE sync_run SET finished_at=?, rows=?, status='ok' WHERE run_id=?",
        (datetime.now(UTC).isoformat(), summary.combos, run_id),
    )
    conn.commit()
    return summary


def deck_request_body(
    commanders: Sequence[Card], main: Sequence[tuple[Card, DeckCard]]
) -> dict[str, Any]:
    """Body of ``find-my-combos`` / ``estimate-bracket`` (docs/01 §4b)."""
    return {
        "commanders": [{"card": c.name} for c in commanders],
        "main": [{"card": c.name, "quantity": d.qty} for c, d in main],
    }


def sync_deck_online(
    conn: sqlite3.Connection,
    http: HttpClient,
    cfg: Config,
    list_hash: str,
    body: dict[str, Any],
) -> dict[str, Any]:
    """Online fallback for one deck: find-my-combos + estimate-bracket, cached by list hash."""
    ttl = cfg.sync.ttl_hours["spellbook"]
    response = {
        "find_my_combos": http.post_json(FIND_COMBOS_URL, body, ttl_h=ttl),
        "estimate_bracket": http.post_json(ESTIMATE_BRACKET_URL, body, ttl_h=ttl),
    }
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO deck_combo_cache(list_hash, response, fetched_at) "
            "VALUES (?, ?, ?)",
            (list_hash, json.dumps(response), datetime.now(UTC).isoformat()),
        )
    return response


def cached_bracket_tag(conn: sqlite3.Connection, list_hash: str) -> str | None:
    """Spellbook's bracket tag (E/C/O/P/S/R) for a deck list, if fetched earlier."""
    row = conn.execute(
        "SELECT response FROM deck_combo_cache WHERE list_hash = ?", (list_hash,)
    ).fetchone()
    if row is None:
        return None
    tag = json.loads(row[0]).get("estimate_bracket", {}).get("bracketTag")
    return str(tag) if tag else None
