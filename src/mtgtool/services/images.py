"""Card images in the local cache (docs/11 §6, S09, S10).

The only code that downloads card art. The network is used only by :func:`fetch_image`, only when
``images.enabled`` is on and the file is missing, one card at a time; everything else reads the
cache. The images of the cards of the user's decks are never deleted; the other ones rotate in a
cache with a size limit (:func:`trim_cache`).
"""

from __future__ import annotations

import contextlib
import os
import time
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

import httpx

from mtgtool.config import data_dir
from mtgtool.domain.models import Card
from mtgtool.services import cards, settings
from mtgtool.services.progress import CancelToken
from mtgtool.services.session import Session

IMAGE_HOST = "cards.scryfall.io"


@dataclass(frozen=True, slots=True)
class ImageResult:
    path: Path | None
    error: str = ""


def images_dir(session: Session) -> Path:
    return data_dir(session.cfg) / "images"


def _printing_order(session: Session) -> tuple[str, tuple[str, ...]]:
    types = session.cfg.gui.image_set_types
    rank = " ".join(f"WHEN set_type = ? THEN {i}" for i in range(len(types)))
    order = f"CASE {rank} ELSE {len(types)} END" if types else "0"
    return f"(lang = 'en') DESC, {order}, scryfall_id", types


def _printing(session: Session, oracle_id: str) -> tuple[str, str] | None:
    """``(scryfall_id, image url)`` of the chosen printing: English, then a preferred set type."""
    order, types = _printing_order(session)
    row = session.conn.execute(
        "SELECT scryfall_id, image_normal FROM printing WHERE oracle_id = ? "
        f"AND image_normal IS NOT NULL ORDER BY {order} LIMIT 1",
        (oracle_id, *types),
    ).fetchone()
    return (row[0], row[1]) if row else None


def _path(session: Session, scryfall_id: str) -> Path:
    try:
        name = str(UUID(scryfall_id))
    except ValueError:  # not a UUID (test data): keep only safe file name characters
        name = "".join(ch for ch in scryfall_id if ch.isalnum() or ch == "-")
    return images_dir(session) / f"{name}_normal.jpg"


def image_file(session: Session, oracle_id: str) -> Path | None:
    """Cache path of the chosen printing (the file may not exist yet)."""
    chosen = _printing(session, oracle_id)
    return _path(session, chosen[0]) if chosen else None


def cached_images(session: Session, oracle_ids: Iterable[str]) -> dict[str, Path]:
    """Only the cards whose file is already there: no network (for the tooltips)."""
    found = {}
    for oid in dict.fromkeys(oracle_ids):
        path = image_file(session, oid)
        if path is not None and path.is_file():
            found[oid] = path
    return found


def fetch_image(session: Session, oracle_id: str, cancel: CancelToken) -> ImageResult:
    """The image of a card; downloaded only if images are enabled and it is not cached."""
    cfg = session.cfg
    if not settings.user_settings(cfg).images.enabled:
        return ImageResult(None, "immagini disattivate")
    chosen = _printing(session, oracle_id)
    if chosen is None:
        return ImageResult(None, "nessuna immagine per questa carta")
    path = _path(session, chosen[0])
    if path.is_file():
        touch(path)
        return ImageResult(path)
    tmp = path.with_suffix(".part")
    try:
        url = httpx.URL(chosen[1])
        if url.scheme != "https" or url.host != IMAGE_HOST:
            raise ValueError("URL immagine non Scryfall")
        response = httpx.get(
            url,
            timeout=cfg.sync.timeout_s,
            headers={"User-Agent": cfg.sync.user_agent, "Accept": "image/jpeg"},
        )
        response.raise_for_status()
        cancel.check()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_bytes(response.content)
        os.replace(tmp, path)
    except (httpx.HTTPError, OSError, ValueError) as exc:
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)
        return ImageResult(None, str(exc))
    finally:
        time.sleep(1 / cfg.sync.rate_limit["api.scryfall.com"])
    limit = settings.user_settings(cfg).images.max_cache_mb * 1_000_000
    trim_cache(session, limit, keep=[path])
    return ImageResult(path)


def touch(path: Path) -> None:
    """Mark a cached image as just used (the rotation deletes the least recently used first)."""
    with contextlib.suppress(OSError):
        os.utime(path)


def deck_image_files(session: Session) -> set[Path]:
    """Cache files (existing or not) of the cards of every non-archived deck, current version."""
    order, types = _printing_order(session)
    rows = session.conn.execute(
        "WITH deck_cards AS ("
        "SELECT DISTINCT c.oracle_id FROM deck d "
        "JOIN deck_version_card c ON c.deck_id = d.deck_id AND c.version = "
        "(SELECT MAX(version) FROM deck_version v WHERE v.deck_id = d.deck_id) "
        "WHERE d.archived = 0"
        "), ranked AS ("
        "SELECT p.scryfall_id, "
        f"ROW_NUMBER() OVER (PARTITION BY p.oracle_id ORDER BY {order}) AS n "
        "FROM printing p JOIN deck_cards d ON d.oracle_id = p.oracle_id "
        "WHERE p.image_normal IS NOT NULL"
        ") SELECT scryfall_id FROM ranked WHERE n = 1",
        types,
    )
    return {_path(session, row[0]) for row in rows}


def trim_cache(session: Session, max_bytes: int, keep: Collection[Path] = ()) -> int:
    """Delete the least recently used images of the *other* cards over ``max_bytes``.

    The images of the user's decks and the ``keep`` files are never touched nor counted. Deletes
    down to 90 % of the limit so the cache is not trimmed at every download. Returns how many.
    """
    protected = deck_image_files(session) | set(keep)
    others = []
    for file in images_dir(session).glob("*.jpg"):
        if file not in protected:
            try:
                stat = file.stat()
            except OSError:
                continue
            others.append((stat.st_mtime, file, stat.st_size))
    total = sum(size for _, _, size in others)
    if total <= max_bytes:
        return 0
    removed = 0
    for _, file, size in sorted(others, key=lambda o: (o[0], str(o[1]))):
        if total <= max_bytes * 0.9:
            break
        try:
            file.unlink()
        except OSError:
            continue
        total -= size
        removed += 1
    return removed


def cache_split(session: Session) -> tuple[tuple[int, int], tuple[int, int]]:
    """``(files, bytes)`` of the images of the user's decks, then of all the other ones."""
    protected = deck_image_files(session)
    parts = [[0, 0], [0, 0]]
    for file in images_dir(session).glob("*.jpg"):
        part = parts[0 if file in protected else 1]
        part[0] += 1
        part[1] += file.stat().st_size
    return (parts[0][0], parts[0][1]), (parts[1][0], parts[1][1])


def missing_images(session: Session, oracle_ids: Iterable[str]) -> list[str]:
    """The ``oracle_id`` that have a printing with an image but no file yet (no network)."""
    missing = []
    for oid in dict.fromkeys(oracle_ids):
        path = image_file(session, oid)
        if path is not None and not path.is_file():
            missing.append(oid)
    return missing


def cache_size(session: Session) -> tuple[int, int]:
    """``(files, bytes)`` of the image cache."""
    files = list(images_dir(session).glob("*.jpg"))
    return len(files), sum(f.stat().st_size for f in files)


def clear_images(session: Session, cancel: CancelToken) -> int:
    """Delete the downloaded ``.jpg`` files (nothing else); returns how many."""
    count = 0
    for file in images_dir(session).glob("*.jpg"):
        cancel.check()
        file.unlink(missing_ok=True)
        count += 1
    return count


def cards_with_images(
    session: Session, names: Iterable[str]
) -> tuple[dict[str, Card], dict[str, Path]]:
    """For tooltips: the cards by name, and the cached image of each (no network)."""
    found = cards.cards_by_name(session, names)
    cached = cached_images(session, [c.oracle_id for c in found.values()])
    return found, {n: cached[c.oracle_id] for n, c in found.items() if c.oracle_id in cached}


def prefetch_list(session: Session, first_deck: str = "") -> list[str]:
    """Cards of the non-archived decks with no image yet (``first_deck`` first)."""
    rows = session.conn.execute(
        "SELECT d.name, c.oracle_id FROM deck d "
        "JOIN deck_version_card c ON c.deck_id = d.deck_id AND c.version = "
        "(SELECT MAX(version) FROM deck_version v WHERE v.deck_id = d.deck_id) "
        "WHERE d.archived = 0 ORDER BY (d.name = ?) DESC, d.name, c.slot",
        (first_deck,),
    ).fetchall()
    return missing_images(session, (r[1] for r in rows))
