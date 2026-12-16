"""Start-up check: are there new cards or Commander ban changes on Scryfall? (docs/11 §5.17).

Two small searches, nothing is downloaded or stored (only the "later" fingerprint in ``meta``).
Any network problem gives ``None``: the start-up never shows a network error.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any

from mtgtool.config import cache_path
from mtgtool.services.session import Session
from mtgtool.sync.http import HttpClient, HttpError

log = logging.getLogger(__name__)
DISMISSED_KEY = "update_check_dismissed"
NOT_FOUND = 404  # a Scryfall search without results answers 404


@dataclass(frozen=True, slots=True)
class UpdateCheck:
    new_cards: int  # new Commander-legal cards after the last cards sync
    newly_banned: tuple[str, ...]  # cards of the database that are banned now
    unbanned: tuple[str, ...]  # banned cards of the database that are not banned any more
    since: str  # date of the last successful cards sync (YYYY-MM-DD)
    local_banned: int = 0  # cards the database already marks as banned (0: never re-synced)

    @property
    def anything(self) -> bool:
        return bool(self.new_cards or self.newly_banned or self.unbanned)

    @property
    def fingerprint(self) -> str:
        return json.dumps(
            [self.new_cards, list(self.newly_banned), list(self.unbanned), self.since]
        )


def last_cards_sync(session: Session) -> str | None:
    """Date (YYYY-MM-DD) of the last successful cards sync, None if there has been none."""
    row = session.conn.execute(
        "SELECT MAX(finished_at) FROM sync_run WHERE source = 'scryfall' AND status = 'ok'"
    ).fetchone()
    return str(row[0])[:10] if row and row[0] else None


def _search(http: HttpClient, url: str, query: str, timeout: float) -> list[dict[str, Any]]:
    """Every page of a search; no results (404) is an empty list."""
    cards: list[dict[str, Any]] = []
    params: dict[str, Any] | None = {"q": query, "unique": "cards"}
    while url:
        try:
            page = http.get_json(url, params=params, ttl_h=0, timeout_s=timeout)
        except HttpError as exc:
            if exc.status == NOT_FOUND:
                return cards
            raise
        cards.extend(page.get("data", []))
        url = str(page["next_page"]) if page.get("has_more") and page.get("next_page") else ""
        params = None  # next_page already carries the query
    return cards


def check_updates(session: Session) -> UpdateCheck | None:
    """Run the two searches; ``None`` when there is no cards sync yet or the network fails."""
    since = last_cards_sync(session)
    if since is None:
        return None
    cfg = session.cfg.sync
    check = cfg.startup_check
    today = datetime.now(UTC).date().isoformat()
    http = HttpClient(replace(cfg, retries=0), cache_path(session.cfg))
    try:
        query = check.new_cards_query.format(since=since, today=today)
        # only ``total_cards`` of the first page is needed
        try:
            first = http.get_json(
                check.search_url,
                params={"q": query, "unique": "cards"},
                ttl_h=0,
                timeout_s=check.timeout_s,
            )
            new_cards = int(first.get("total_cards", 0))
        except HttpError as exc:
            if exc.status != NOT_FOUND:
                raise
            new_cards = 0
        remote = _search(http, check.search_url, check.banned_query, check.timeout_s)
    except (HttpError, ValueError, KeyError, TypeError) as exc:
        log.info("start-up check skipped: %s", exc)
        return None
    finally:
        http.close()
    remote_ids = {str(c["oracle_id"]): str(c["name"]) for c in remote if "oracle_id" in c}
    local = {
        r["oracle_id"]: r["name"]
        for r in session.conn.execute(
            "SELECT oracle_id, name FROM card WHERE commander_status = 'banned'"
        )
    }
    marks = ",".join("?" * len(remote_ids))
    known = {
        r[0]
        for r in session.conn.execute(
            f"SELECT oracle_id FROM card WHERE oracle_id IN ({marks})",
            list(remote_ids),
        )
    }
    newly = tuple(
        sorted(name for oid, name in remote_ids.items() if oid in known and oid not in local)
    )
    gone = tuple(sorted(name for oid, name in local.items() if oid not in remote_ids))
    return UpdateCheck(new_cards, newly, gone, since, len(local))


def dismiss(session: Session, check: UpdateCheck) -> None:
    """ "Più tardi": do not show the same news again at the next start."""
    with session.conn:
        session.conn.execute(
            "INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)",
            (DISMISSED_KEY, check.fingerprint),
        )


def is_dismissed(session: Session, check: UpdateCheck) -> bool:
    row = session.conn.execute("SELECT value FROM meta WHERE key = ?", (DISMISSED_KEY,)).fetchone()
    return bool(row) and row[0] == check.fingerprint
