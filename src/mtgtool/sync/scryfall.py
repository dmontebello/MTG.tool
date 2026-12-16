"""Scryfall bulk data → ``card`` and ``printing`` tables (docs/01-data-sources.md §1)."""

from __future__ import annotations

import gzip
import json
import sqlite3
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import ijson  # type: ignore[import-untyped]

from mtgtool.config import Config
from mtgtool.db import repo_cards
from mtgtool.domain.parsing import COLORS, front_face_name, normalize_name
from mtgtool.sync.http import HttpClient

Progress = Callable[[str], None]
GZIP_MAGIC = b"\x1f\x8b"
MANA_ORDER = (*COLORS, "C")

CARD_COLUMNS = (
    "oracle_id", "name", "name_norm", "front_name_norm", "mana_cost", "cmc", "type_line",
    "oracle_text", "colors", "color_identity", "produced_mana", "keywords", "power", "toughness",
    "layout", "is_land", "is_basic", "is_game_changer", "legal_commander", "commander_status",
    "edhrec_rank",
    "updated_at",
)  # fmt: skip
PRINTING_COLUMNS = (
    "scryfall_id", "oracle_id", "set_code", "collector_number", "lang", "printed_name",
    "cardmarket_id", "tcgplayer_id", "price_eur_cents", "price_eur_foil_cents", "price_usd_cents",
    "set_type", "image_small", "image_normal",
)  # fmt: skip


@dataclass(frozen=True, slots=True)
class SyncSummary:
    cards: int
    printings: int
    skipped_printings: int


def load_game_changers(path: Path) -> frozenset[str]:
    """Names from ``config/game_changers.txt`` (one per line, ``#`` comments allowed)."""
    if not path.exists():
        return frozenset()
    names = (line.strip() for line in path.read_text(encoding="utf-8").splitlines())
    return frozenset(n for n in names if n and not n.startswith("#"))


def is_excluded(
    obj: dict[str, Any], excluded_layouts: Iterable[str], excluded_set_types: Iterable[str]
) -> bool:
    """Tokens, emblems, memorabilia, ... are not real cards for this tool."""
    return obj.get("layout") in set(excluded_layouts) or obj.get("set_type") in set(
        excluded_set_types
    )


def _faces(obj: dict[str, Any]) -> list[dict[str, Any]]:
    faces = obj.get("card_faces")
    return faces if isinstance(faces, list) else []


def _oracle_id(obj: dict[str, Any]) -> str | None:
    oid = obj.get("oracle_id")
    if oid:
        return str(oid)
    faces = _faces(obj)
    if faces and faces[0].get("oracle_id"):
        return str(faces[0]["oracle_id"])
    return None


def _ordered(colors: Iterable[str], order: tuple[str, ...] = MANA_ORDER) -> list[str]:
    present = set(colors)
    return [c for c in order if c in present]


def card_row(
    obj: dict[str, Any],
    *,
    game_changers: frozenset[str],
    face_separator: str,
    now: str,
) -> dict[str, Any] | None:
    """Map one Scryfall oracle card to a ``card`` row (docs/01 §1 table). ``None`` if unusable."""
    oracle_id = _oracle_id(obj)
    if oracle_id is None:
        return None
    faces = _faces(obj)
    first = faces[0] if faces else {}
    name = str(obj["name"])
    type_line = str(obj.get("type_line") or first.get("type_line") or "")
    front_type = type_line.split(" // ", 1)[0]

    mana_cost = obj.get("mana_cost")
    if mana_cost is None:
        mana_cost = first.get("mana_cost", "")
    mana_cost = str(mana_cost).split(" // ", 1)[0]

    oracle_text = obj.get("oracle_text")
    if not oracle_text and faces:
        oracle_text = face_separator.join(str(f.get("oracle_text", "")) for f in faces)

    colors = obj.get("colors")
    if colors is None:
        colors = _ordered(c for f in faces for c in f.get("colors", []) or [])

    raw_status = (obj.get("legalities") or {}).get("commander")
    status = raw_status if raw_status in ("legal", "banned") else "not_legal"  # restricted: no
    is_gc = bool(obj["game_changer"]) if "game_changer" in obj else name in game_changers
    multi_face = " // " in name
    return {
        "oracle_id": oracle_id,
        "name": name,
        "name_norm": normalize_name(name),
        "front_name_norm": normalize_name(front_face_name(name)) if multi_face else None,
        "mana_cost": mana_cost,
        "cmc": float(obj.get("cmc") or 0),
        "type_line": type_line,
        "oracle_text": str(oracle_text),
        "colors": json.dumps(list(colors)),
        "color_identity": json.dumps(list(obj.get("color_identity") or [])),
        "produced_mana": json.dumps(_ordered(obj.get("produced_mana") or [])),
        "keywords": json.dumps(list(obj.get("keywords") or [])),
        "power": obj.get("power", first.get("power")),
        "toughness": obj.get("toughness", first.get("toughness")),
        "layout": str(obj.get("layout") or "normal"),
        "is_land": int("Land" in front_type),
        "is_basic": int("Basic" in front_type and "Land" in front_type),
        "is_game_changer": int(is_gc),
        "legal_commander": int(status == "legal"),
        "commander_status": status,
        "edhrec_rank": obj.get("edhrec_rank"),
        "updated_at": now,
    }


def _cents(value: Any) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int((Decimal(str(value)) * 100).to_integral_value())
    except InvalidOperation:
        return None


def printing_row(obj: dict[str, Any]) -> dict[str, Any] | None:
    """Map one Scryfall printing (default_cards) to a ``printing`` row."""
    oracle_id = _oracle_id(obj)
    if oracle_id is None:
        return None
    prices = obj.get("prices") or {}
    faces = _faces(obj)
    images = obj.get("image_uris") or (faces[0].get("image_uris") if faces else None) or {}
    lang = str(obj.get("lang") or "en")
    return {
        "scryfall_id": str(obj["id"]),
        "oracle_id": oracle_id,
        "set_code": str(obj.get("set") or ""),
        "collector_number": str(obj.get("collector_number") or ""),
        "lang": lang,
        "printed_name": obj.get("printed_name") if lang == "it" else None,
        "cardmarket_id": obj.get("cardmarket_id"),
        "tcgplayer_id": obj.get("tcgplayer_id"),
        "price_eur_cents": _cents(prices.get("eur")),
        "price_eur_foil_cents": _cents(prices.get("eur_foil")),
        "price_usd_cents": _cents(prices.get("usd")),
        "set_type": obj.get("set_type"),
        "image_small": images.get("small"),
        "image_normal": images.get("normal"),
    }


def iter_objects(path: Path) -> Iterator[dict[str, Any]]:
    """Stream the top-level array of a Scryfall bulk file one object at a time."""
    with path.open("rb") as raw:
        gzipped = raw.read(2) == GZIP_MAGIC
    opener = gzip.open if gzipped else open
    with opener(path, "rb") as fh:
        first = fh.read(1)
        while first.isspace():
            first = fh.read(1)
    with opener(path, "rb") as fh:
        if first == b"[":  # classic JSON array
            yield from ijson.items(fh, "item", use_float=True)
        else:  # JSON Lines (current Scryfall bulk format)
            for line in fh:
                if line.strip():
                    yield json.loads(line)


def _batched(rows: Iterable[dict[str, Any]], size: int) -> Iterator[list[dict[str, Any]]]:
    batch: list[dict[str, Any]] = []
    for row in rows:
        batch.append(row)
        if len(batch) >= size:
            yield batch
            batch = []
    if batch:
        yield batch


def _upsert_sql(table: str, columns: tuple[str, ...], key: str, keep: tuple[str, ...] = ()) -> str:
    placeholders = ", ".join(f":{c}" for c in columns)
    updates = ", ".join(f"{c}=excluded.{c}" for c in columns if c != key and c not in keep)
    return (
        f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders}) "
        f"ON CONFLICT({key}) DO UPDATE SET {updates}"
    )


def load_cards(
    conn: sqlite3.Connection,
    path: Path,
    cfg: Config,
    game_changers: frozenset[str],
    progress: Progress | None = None,
) -> int:
    """Upsert every usable card of an ``oracle_cards`` file. Returns rows written."""
    now = datetime.now(UTC).isoformat()
    sql = _upsert_sql(
        "card", CARD_COLUMNS, "oracle_id"
    )  # `salt` is not in CARD_COLUMNS → preserved
    rows = (
        row
        for obj in iter_objects(path)
        if not is_excluded(obj, cfg.scryfall.excluded_layouts, cfg.scryfall.excluded_set_types)
        and (
            row := card_row(
                obj,
                game_changers=game_changers,
                face_separator=cfg.scryfall.face_separator,
                now=now,
            )
        )
    )
    total = 0
    with conn:
        for batch in _batched(rows, cfg.sync.db_batch_size):
            conn.executemany(sql, batch)
            total += len(batch)
            if progress:
                progress(f"cards: {total}")
    return total


def load_printings(
    conn: sqlite3.Connection, path: Path, cfg: Config, progress: Progress | None = None
) -> tuple[int, int]:
    """Upsert printings of a ``default_cards`` file for cards already in DB.

    Returns ``(written, skipped)``; skipped = printings of excluded/unknown cards.
    """
    known = {r[0] for r in conn.execute("SELECT oracle_id FROM card")}
    sql = _upsert_sql("printing", PRINTING_COLUMNS, "scryfall_id")
    skipped = 0

    def rows() -> Iterator[dict[str, Any]]:
        nonlocal skipped
        for obj in iter_objects(path):
            row = None
            if not is_excluded(obj, cfg.scryfall.excluded_layouts, cfg.scryfall.excluded_set_types):
                row = printing_row(obj)
            if row is None or row["oracle_id"] not in known:
                skipped += 1
                continue
            yield row

    total = 0
    with conn:
        for batch in _batched(rows(), cfg.sync.db_batch_size):
            conn.executemany(sql, batch)
            total += len(batch)
            if progress:
                progress(f"printings: {total}")
    return total, skipped


def bulk_download_uri(listing: dict[str, Any], bulk_type: str) -> str:
    """``download_uri`` of the bulk-data entry with the given ``type``."""
    for entry in listing.get("data", []):
        if entry.get("type") == bulk_type:
            # Current API serves gzipped JSON Lines under `jsonl_download_uri`.
            uri = entry.get("jsonl_download_uri") or entry.get("download_uri")
            if uri:
                return str(uri)
    raise KeyError(f"bulk type {bulk_type!r} not found in Scryfall bulk-data listing")


def sync_cards(
    conn: sqlite3.Connection,
    http: HttpClient,
    cfg: Config,
    game_changers: frozenset[str],
    progress: Progress | None = None,
) -> SyncSummary:
    """Download (or reuse cached) bulk files and refresh ``card`` + ``printing``."""
    say = progress or (lambda _msg: None)
    ttl = cfg.sync.ttl_hours["scryfall_bulk"]
    started = datetime.now(UTC).isoformat()
    run_id = conn.execute(
        "INSERT INTO sync_run(source, started_at, status) VALUES ('scryfall', ?, 'running')",
        (started,),
    ).lastrowid
    conn.commit()
    try:
        listing = http.get_json(cfg.scryfall.bulk_url, ttl_h=ttl)
        say("bulk-data listing ok")
        oracle_path = http.download(bulk_download_uri(listing, cfg.scryfall.oracle_type), ttl_h=ttl)
        say(f"oracle_cards: {oracle_path}")
        cards = load_cards(conn, oracle_path, cfg, game_changers, progress)
        default_path = http.download(
            bulk_download_uri(listing, cfg.scryfall.default_type), ttl_h=ttl
        )
        say(f"default_cards: {default_path}")
        printings, skipped = load_printings(conn, default_path, cfg, progress)
    except Exception as exc:
        conn.execute(
            "UPDATE sync_run SET finished_at=?, status='error', message=? WHERE run_id=?",
            (datetime.now(UTC).isoformat(), str(exc), run_id),
        )
        conn.commit()
        raise
    repo_cards.rebuild_card_fts(conn)
    conn.execute(
        "UPDATE sync_run SET finished_at=?, rows=?, status='ok' WHERE run_id=?",
        (datetime.now(UTC).isoformat(), cards + printings, run_id),
    )
    conn.commit()
    return SyncSummary(cards, printings, skipped)
