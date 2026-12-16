"""Card images in the local cache (docs/11 §6, S09).

The only code that downloads card art. The network is used only by :func:`fetch_image`, only when
``images.enabled`` is on and the file is missing; everything else reads the cache.
"""

from __future__ import annotations

import contextlib
import os
import time
from collections.abc import Iterable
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


def _printing(session: Session, oracle_id: str) -> tuple[str, str] | None:
    """``(scryfall_id, image url)`` of the chosen printing: English, then a preferred set type."""
    types = list(session.cfg.gui.image_set_types)
    rank = " ".join(f"WHEN set_type = ? THEN {i}" for i in range(len(types)))
    order = f"CASE {rank} ELSE {len(types)} END" if types else "0"
    row = session.conn.execute(
        "SELECT scryfall_id, image_normal FROM printing WHERE oracle_id = ? "
        f"AND image_normal IS NOT NULL ORDER BY (lang = 'en') DESC, {order}, scryfall_id LIMIT 1",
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
    return ImageResult(path)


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
