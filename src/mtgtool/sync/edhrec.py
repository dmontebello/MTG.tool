"""EDHREC commander and theme data → ``edhrec_*`` tables, salt (docs/01 §3)."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from mtgtool.config import Config
from mtgtool.domain.parsing import normalize_name
from mtgtool.sync.http import HttpClient

Progress = Callable[[str], None]
BASE_URL = "https://json.edhrec.com/pages"
SALT_URL = f"{BASE_URL}/top/salt.json"
SOURCE = "edhrec"


@dataclass(frozen=True, slots=True)
class CardView:
    """One EDHREC card entry (``cardviews[]``) tagged with the list it came from."""

    list_tag: str
    name: str
    num_decks: int
    potential_decks: int
    synergy: float
    lift: float | None
    trend_zscore: float | None

    @property
    def inclusion(self) -> float:
        return self.num_decks / self.potential_decks if self.potential_decks else 0.0


@dataclass(frozen=True, slots=True)
class ThemeTag:
    value: str  # display name, e.g. "Lifegain" (key of [theme.to_mechanic])
    slug: str  # URL slug, e.g. "lifegain"
    count: int


@dataclass(frozen=True, slots=True)
class EdhrecSummary:
    slug: str
    potential_decks: int
    cards: int
    themes: tuple[str, ...]
    theme_cards: int
    unresolved: int
    salt_cards: int


def commander_url(slug: str, theme_slug: str | None = None) -> str:
    suffix = f"/{theme_slug}" if theme_slug else ""
    return f"{BASE_URL}/commanders/{slug}{suffix}.json"


def parse_cardviews(page: dict[str, Any]) -> list[CardView]:
    """All card entries of a commander/theme page (``container.json_dict.cardlists[]``)."""
    views: list[CardView] = []
    for cardlist in page.get("container", {}).get("json_dict", {}).get("cardlists", []):
        tag = str(cardlist.get("tag") or cardlist.get("header") or "")
        for cv in cardlist.get("cardviews", []):
            views.append(
                CardView(
                    list_tag=tag,
                    name=str(cv["name"]),
                    num_decks=int(cv.get("num_decks") or 0),
                    potential_decks=int(cv.get("potential_decks") or 0),
                    synergy=float(cv.get("synergy") or 0.0),
                    lift=None if cv.get("lift") is None else float(cv["lift"]),
                    trend_zscore=None
                    if cv.get("trend_zscore") is None
                    else float(cv["trend_zscore"]),
                )
            )
    return views


def _slugify_theme(value: str) -> str:
    return "-".join(value.lower().replace("+", "plus").replace("/", " ").split())


def parse_tag_counts(page: dict[str, Any]) -> list[ThemeTag]:
    """``tag_counts`` as ``[{count, slug, value}]`` or ``{theme: n}``, most popular first."""
    raw = page.get("tag_counts")
    if raw is None:
        raw = page.get("panels", {}).get("taglinks", [])
    tags: list[ThemeTag] = []
    if isinstance(raw, dict):
        tags = [ThemeTag(str(k), _slugify_theme(str(k)), int(v)) for k, v in raw.items()]
    else:
        for item in raw:
            value = str(item.get("value") or item.get("slug"))
            tags.append(
                ThemeTag(
                    value,
                    str(item.get("slug") or _slugify_theme(value)),
                    int(item.get("count") or 0),
                )
            )
    return sorted(tags, key=lambda t: (-t.count, t.value))


def potential_decks(page: dict[str, Any]) -> int:
    card = page.get("container", {}).get("json_dict", {}).get("card") or {}
    return int(card.get("num_decks") or 0)


def _name_index(conn: sqlite3.Connection) -> dict[str, str]:
    """``name_norm`` and ``front_name_norm`` → oracle_id (full names win over front faces)."""
    index: dict[str, str] = {}
    for oid, front in conn.execute(
        "SELECT oracle_id, front_name_norm FROM card WHERE front_name_norm IS NOT NULL"
    ):
        index[front] = oid
    for oid, norm in conn.execute("SELECT oracle_id, name_norm FROM card"):
        index[norm] = oid
    return index


def resolve_name(index: dict[str, str], name: str) -> str | None:
    norm = normalize_name(name)
    return index.get(norm) or index.get(normalize_name(name.split(" // ")[0]))


def sync_edhrec(
    conn: sqlite3.Connection,
    http: HttpClient,
    cfg: Config,
    slug: str,
    progress: Progress | None = None,
) -> EdhrecSummary:
    """Fetch the commander page, its top themes and the salt list; rebuild the rows for ``slug``."""
    say = progress or (lambda _msg: None)
    ttl = cfg.sync.ttl_hours["edhrec"]
    started = datetime.now(UTC).isoformat()
    run_id = conn.execute(
        "INSERT INTO sync_run(source, started_at, status, message) VALUES (?, ?, 'running', ?)",
        (SOURCE, started, slug),
    ).lastrowid
    conn.commit()
    try:
        page = http.get_json(commander_url(slug), ttl_h=ttl)
        say(f"edhrec {slug}: commander page")
        tags = parse_tag_counts(page)
        themes = tags[: cfg.edhrec.max_themes]
        theme_pages = {}
        for tag in themes:
            theme_pages[tag.value] = http.get_json(commander_url(slug, tag.slug), ttl_h=ttl)
            say(f"edhrec {slug}: theme {tag.value}")
        salt_page = http.get_json(SALT_URL, ttl_h=ttl)
        summary = _store(conn, cfg, slug, page, tags, theme_pages, salt_page)
    except Exception as exc:
        conn.execute(
            "UPDATE sync_run SET finished_at=?, status='error', message=? WHERE run_id=?",
            (datetime.now(UTC).isoformat(), f"{slug}: {exc}", run_id),
        )
        conn.commit()
        raise
    conn.execute(
        "UPDATE sync_run SET finished_at=?, rows=?, status='ok' WHERE run_id=?",
        (datetime.now(UTC).isoformat(), summary.cards + summary.theme_cards, run_id),
    )
    conn.commit()
    return summary


def sync_themes(
    conn: sqlite3.Connection,
    http: HttpClient,
    cfg: Config,
    slug: str,
    themes: Sequence[str],
    progress: Progress | None = None,
) -> int:
    """Download only the "commander + theme" pages of ``themes`` and replace only their rows.

    The commander must have been synced already (its ``tag_counts`` give the theme slugs).
    Returns the number of ``edhrec_theme_card`` rows written.
    """
    say = progress or (lambda _msg: None)
    row = conn.execute(
        "SELECT tag_counts FROM edhrec_commander WHERE commander_slug = ?", (slug,)
    ).fetchone()
    if row is None:
        raise ValueError(f"EDHREC data of {slug!r} not downloaded yet")
    raw = json.loads(row["tag_counts"])
    ttl = cfg.sync.ttl_hours["edhrec"]
    index = _name_index(conn)
    written = 0
    for theme in dict.fromkeys(themes):
        entry = raw.get(theme)
        if entry is None:
            raise ValueError(f"{theme!r} is not a theme of {slug!r}")
        theme_slug = entry["slug"] if isinstance(entry, dict) else _slugify_theme(theme)
        page = http.get_json(commander_url(slug, theme_slug), ttl_h=ttl)
        say(f"edhrec {slug}: theme {theme}")
        best: dict[str, tuple[float, float]] = {}
        for cv in parse_cardviews(page):
            oid = resolve_name(index, cv.name)
            if oid is not None:
                prev = best.get(oid)
                if prev is None or cv.inclusion > prev[0]:
                    best[oid] = (cv.inclusion, cv.synergy)
        with conn:
            conn.execute(
                "DELETE FROM edhrec_theme_card WHERE commander_slug = ? AND theme = ?",
                (slug, theme),
            )
            conn.executemany(
                "INSERT INTO edhrec_theme_card(commander_slug, theme, oracle_id, inclusion, "
                "synergy) VALUES (?, ?, ?, ?, ?)",
                [(slug, theme, oid, inc, syn) for oid, (inc, syn) in best.items()],
            )
        written += len(best)
    return written


def _store(
    conn: sqlite3.Connection,
    cfg: Config,
    slug: str,
    page: dict[str, Any],
    tags: list[ThemeTag],
    theme_pages: dict[str, dict[str, Any]],
    salt_page: dict[str, Any],
) -> EdhrecSummary:
    index = _name_index(conn)
    now = datetime.now(UTC).isoformat()
    card_info = page.get("container", {}).get("json_dict", {}).get("card") or {}
    commander_oid = (
        resolve_name(index, str(card_info.get("name", ""))) if card_info.get("name") else None
    )
    potential = potential_decks(page)
    unresolved: set[str] = set()

    def resolve(name: str) -> str | None:
        oid = resolve_name(index, name)
        if oid is None:
            unresolved.add(name)
        return oid

    card_rows = []
    for cv in parse_cardviews(page):
        oid = resolve(cv.name)
        if oid is not None:
            card_rows.append(
                (
                    slug,
                    oid,
                    cv.list_tag,
                    cv.num_decks,
                    cv.potential_decks,
                    cv.inclusion,
                    cv.synergy,
                    cv.lift,
                    cv.trend_zscore,
                )
            )
    theme_rows: list[tuple[str, str, str, float, float]] = []
    for theme, theme_page in theme_pages.items():
        best: dict[str, tuple[float, float]] = {}
        for cv in parse_cardviews(theme_page):
            oid = resolve(cv.name)
            if oid is not None:
                prev = best.get(oid)
                if prev is None or cv.inclusion > prev[0]:
                    best[oid] = (cv.inclusion, cv.synergy)
        theme_rows.extend((slug, theme, oid, inc, syn) for oid, (inc, syn) in best.items())

    salt_updates: list[tuple[float, str]] = []
    for cv in salt_page.get("container", {}).get("json_dict", {}).get("cardlists", []):
        for view in cv.get("cardviews", []):
            if view.get("salt") is not None:
                oid = resolve_name(index, str(view["name"]))
                if oid:
                    salt_updates.append((float(view["salt"]), oid))
    if commander_oid and card_info.get("salt") is not None:
        salt_updates.append((float(card_info["salt"]), commander_oid))

    tag_counts = {t.value: {"count": t.count, "slug": t.slug} for t in tags}
    with conn:
        conn.execute("DELETE FROM edhrec_theme_card WHERE commander_slug = ?", (slug,))
        conn.execute("DELETE FROM edhrec_card WHERE commander_slug = ?", (slug,))
        conn.execute(
            "INSERT INTO edhrec_commander(commander_slug, commander_oracle_id, potential_decks, "
            "tag_counts, fetched_at) VALUES (?, ?, ?, ?, ?) ON CONFLICT(commander_slug) DO UPDATE "
            "SET commander_oracle_id=excluded.commander_oracle_id, "
            "potential_decks=excluded.potential_decks, tag_counts=excluded.tag_counts, "
            "fetched_at=excluded.fetched_at",
            (slug, commander_oid, potential, json.dumps(tag_counts), now),
        )
        conn.executemany(
            "INSERT OR REPLACE INTO edhrec_card(commander_slug, oracle_id, list_tag, num_decks, "
            "potential_decks, inclusion, synergy, lift, trend_zscore) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            card_rows,
        )
        conn.executemany(
            "INSERT OR REPLACE INTO edhrec_theme_card(commander_slug, theme, oracle_id, inclusion, "
            "synergy) VALUES (?, ?, ?, ?, ?)",
            theme_rows,
        )
        conn.executemany("UPDATE card SET salt = ? WHERE oracle_id = ?", salt_updates)
        conn.executemany(
            "INSERT OR IGNORE INTO sync_unresolved(source, raw_name, context) VALUES (?, ?, ?)",
            [(SOURCE, name, slug) for name in sorted(unresolved)],
        )
    return EdhrecSummary(
        slug=slug,
        potential_decks=potential,
        cards=len(card_rows),
        themes=tuple(theme_pages),
        theme_cards=len(theme_rows),
        unresolved=len(unresolved),
        salt_cards=len(salt_updates),
    )
