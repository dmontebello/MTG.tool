"""Scryfall Tagger functional tags (otags) from the ``oracle_tags`` bulk file (docs/01 §2).

The bulk file replaces one paginated search per tag: it lists every tag with its cards and its
parent/child hierarchy. As on Tagger, a tag contains the cards of all its descendants.
"""

from __future__ import annotations

import gzip
import json
import sqlite3
from collections.abc import Callable, Collection, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from mtgtool.config import Config
from mtgtool.sync.http import HttpClient
from mtgtool.sync.scryfall import bulk_download_uri

SOURCE = "scryfall_tags"
GZIP_MAGIC = b"\x1f\x8b"
Progress = Callable[[str], None]


@dataclass(frozen=True, slots=True)
class TagsSummary:
    tags_in_bulk: int
    rows: int
    per_tag: dict[str, int]
    missing: tuple[str, ...]  # configured labels not found in the bulk file


def iter_tags(path: Path) -> Iterator[dict[str, Any]]:
    """One tag per JSON line (gzip or plain)."""
    with path.open("rb") as raw:
        gzipped = raw.read(2) == GZIP_MAGIC
    opener = gzip.open if gzipped else open
    with opener(path, "rb") as fh:  # type: ignore[operator]
        for line in fh:
            if line.strip():
                yield json.loads(line)


def descendant_cards(
    tag: dict[str, Any],
    by_id: dict[str, dict[str, Any]],
    exclude: Collection[str] = (),
) -> set[str]:
    """Oracle ids tagged with ``tag`` or with any of its descendants.

    Descendants whose label is in ``exclude`` are skipped together with their subtree.
    """
    cards: set[str] = set()
    seen: set[str] = set()
    stack = [tag]
    while stack:
        node = stack.pop()
        if node["id"] in seen:
            continue
        seen.add(node["id"])
        cards.update(t["oracle_id"] for t in node.get("taggings", []))
        stack.extend(
            by_id[c]
            for c in node.get("child_ids", [])
            if c in by_id and by_id[c]["label"] not in exclude
        )
    return cards


def load_tags(
    conn: sqlite3.Connection,
    path: Path,
    labels: list[str],
    exclude: Mapping[str, Collection[str]] | None = None,
) -> TagsSummary:
    """Rebuild ``card_otag`` for the configured labels (cards unknown to the DB are ignored)."""
    tags = list(iter_tags(path))
    by_id = {t["id"]: t for t in tags}
    by_label = {t["label"]: t for t in tags}
    known = {r[0] for r in conn.execute("SELECT oracle_id FROM card")}
    rows: list[tuple[str, str]] = []
    per_tag: dict[str, int] = {}
    missing: list[str] = []
    for label in labels:
        tag = by_label.get(label)
        if tag is None:
            missing.append(label)
            continue
        cards = sorted(descendant_cards(tag, by_id, (exclude or {}).get(label, ())) & known)
        per_tag[label] = len(cards)
        rows.extend((oid, label) for oid in cards)
    with conn:
        conn.execute("DELETE FROM card_otag")
        conn.executemany("INSERT OR IGNORE INTO card_otag(oracle_id, tag) VALUES (?, ?)", rows)
    return TagsSummary(len(tags), len(rows), per_tag, tuple(missing))


def sync_tags(
    conn: sqlite3.Connection, http: HttpClient, cfg: Config, progress: Progress | None = None
) -> TagsSummary:
    """Download (or reuse the cached) ``oracle_tags`` bulk file and refresh ``card_otag``."""
    say = progress or (lambda _msg: None)
    ttl = cfg.sync.ttl_hours["tags"]
    started = datetime.now(UTC).isoformat()
    run_id = conn.execute(
        "INSERT INTO sync_run(source, started_at, status) VALUES (?, ?, 'running')",
        (SOURCE, started),
    ).lastrowid
    conn.commit()
    try:
        listing = http.get_json(cfg.scryfall.bulk_url, ttl_h=ttl)
        path = http.download(bulk_download_uri(listing, cfg.scryfall.tags_type), ttl_h=ttl)
        say(f"oracle_tags: {path}")
        summary = load_tags(conn, path, list(cfg.tags.otags), cfg.tags.exclude)
    except Exception as exc:
        conn.execute(
            "UPDATE sync_run SET finished_at=?, status='error', message=? WHERE run_id=?",
            (datetime.now(UTC).isoformat(), str(exc), run_id),
        )
        conn.commit()
        raise
    conn.execute(
        "UPDATE sync_run SET finished_at=?, rows=?, status='ok' WHERE run_id=?",
        (datetime.now(UTC).isoformat(), summary.rows, run_id),
    )
    conn.commit()
    return summary
