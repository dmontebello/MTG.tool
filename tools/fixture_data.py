from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from mtgtool.classify.pipeline import classify_all
from mtgtool.config import Config
from mtgtool.db.repo_cards import rebuild_card_fts
from mtgtool.services import decks
from mtgtool.services.session import Session
from mtgtool.sync.edhrec import _store, parse_tag_counts
from mtgtool.sync.scryfall import load_cards, load_game_changers

FIXTURES = Path(__file__).resolve().parents[1] / "tests/fixtures"
SLUG = "liesa-shroud-of-dusk"


def populate(conn: sqlite3.Connection, cfg: Config) -> None:
    load_cards(
        conn, FIXTURES / "cards_mini.json", cfg, load_game_changers(Path(cfg.paths.game_changers))
    )
    rebuild_card_fts(conn)
    classify_all(conn, cfg)
    page = json.loads((FIXTURES / "edhrec_liesa.json").read_bytes())
    tags = parse_tag_counts(page)
    themes = {
        tag.value: json.loads((FIXTURES / "http" / f"edhrec_{tag.slug}.json").read_bytes())
        for tag in tags[: cfg.edhrec.max_themes]
    }
    _store(
        conn,
        cfg,
        SLUG,
        page,
        tags,
        themes,
        json.loads((FIXTURES / "http/edhrec_salt.json").read_bytes()),
    )
    ids = {r["name"]: r["oracle_id"] for r in conn.execute("SELECT name, oracle_id FROM card")}
    combos = [
        ("life-loop", "B", ("Exquisite Blood", "Sanguine Bond")),
        ("off-color", "BU", ("Exquisite Blood", "Counterspell")),
        ("near-life", "W", ("Heliod, Sun-Crowned", "Walking Ballista", "Soul Warden")),
    ]
    with conn:
        for key, colors, pieces in combos:
            conn.execute(
                "INSERT INTO combo VALUES (?,?,?,?,?,?)",
                (key, colors, '["Infinite lifegain"]', "S", 100, len(pieces)),
            )
            conn.executemany("INSERT INTO combo_card VALUES (?,?)", [(key, ids[n]) for n in pieces])
        costs = json.loads((FIXTURES / "prices.json").read_bytes())
        conn.executemany(
            "INSERT INTO card_price_profile VALUES ('Gioco',?,?,'cardmarket',0,NULL,'2026-01-01')",
            [
                (
                    ids[name],
                    costs["overrides"].get(name, costs["basic"] if is_basic else costs["default"]),
                )
                for name, is_basic in conn.execute("SELECT name,is_basic FROM card")
            ],
        )


def import_liesa(session: Session) -> None:
    text = (FIXTURES / "decks/liesa_v1.txt").read_text(encoding="utf-8")
    outcome = decks.import_deck(
        session, "liesa", text, "Fixture", allow_invalid=False, on_note=lambda _: None
    )
    assert outcome.ok and outcome.version == 1, outcome
