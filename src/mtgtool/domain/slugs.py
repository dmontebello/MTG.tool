"""EDHREC-style commander slugs (docs/01 §3)."""

from __future__ import annotations

import re
from collections.abc import Iterable

_INVALID_RE = re.compile(r"[^a-z0-9 -]")
_HYPHENS_RE = re.compile(r"-{2,}")


def slug(name: str) -> str:
    """``"Liesa, Shroud of Dusk"`` → ``liesa-shroud-of-dusk``."""
    cleaned = _INVALID_RE.sub("", name.lower()).replace(" ", "-")
    return _HYPHENS_RE.sub("-", cleaned).strip("-")


def commander_slug(names: Iterable[str]) -> str:
    """Slug for one commander, or the alphabetical join for a partner pair."""
    return "-".join(sorted(slug(n) for n in names))
