import gzip
import json
from pathlib import Path

import httpx
import pytest
import respx

from mtgtool.db.repo_cards import search_cards
from mtgtool.services.session import Session
from mtgtool.sync.cardmarket import sync_cardmarket
from mtgtool.sync.edhrec import SALT_URL, commander_url, parse_tag_counts, sync_edhrec
from mtgtool.sync.http import HttpClient, HttpError
from mtgtool.sync.scryfall import sync_cards

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def client(session: Session, tmp_path: Path):
    http = HttpClient(session.cfg.sync, tmp_path / "cache", sleep=lambda _: None)
    try:
        yield http
    finally:
        http.close()


@respx.mock
def test_bulk_refresh_and_cardmarket(session: Session, client: HttpClient) -> None:
    cfg = session.cfg
    cards = json.loads((FIXTURES / "cards_mini.json").read_bytes())
    ring = next(c for c in cards if c["name"] == "Sol Ring")
    raw = (json.dumps(ring) + "\n").encode()
    respx.get(cfg.scryfall.bulk_url).respond(
        content=(FIXTURES / "http/scryfall_bulk.json").read_bytes()
    )
    respx.get("https://data.scryfall.io/test/oracle.jsonl.gz").respond(content=gzip.compress(raw))
    printing = {**ring, "cardmarket_id": 98765, "prices": {"eur": "2.00"}}
    respx.get("https://data.scryfall.io/test/default.json").respond(json=[printing])
    result = sync_cards(session.conn, client, cfg, frozenset())
    assert result.cards == result.printings == 1
    assert any(r["name"] == "Sol Ring" for r in search_cards(session.conn, "sol rin"))
    respx.get(cfg.prices.cardmarket_url).respond(
        content=(FIXTURES / "http/cardmarket_guide.json").read_bytes()
    )
    prices = sync_cardmarket(session.conn, client, cfg)
    assert prices.products == 2 and prices.quotes == 1
    assert (
        session.conn.execute(
            "SELECT price_cents FROM price_quote WHERE source='cardmarket'"
        ).fetchone()[0]
        == 125
    )


@respx.mock
def test_edhrec_refresh_and_cache(session: Session, client: HttpClient) -> None:
    cfg = session.cfg
    slug = "liesa-shroud-of-dusk"
    commander = (FIXTURES / "edhrec_liesa.json").read_bytes()
    route = respx.get(commander_url(slug)).respond(content=commander)
    for tag in parse_tag_counts(json.loads(commander))[: cfg.edhrec.max_themes]:
        respx.get(commander_url(slug, tag.slug)).respond(
            content=(FIXTURES / "http" / f"edhrec_{tag.slug}.json").read_bytes()
        )
    respx.get(SALT_URL).respond(content=(FIXTURES / "http/edhrec_salt.json").read_bytes())
    summary = sync_edhrec(session.conn, client, cfg, slug)
    assert summary.cards > 0 and summary.theme_cards > 0 and "Lifegain" in summary.themes
    assert sync_edhrec(session.conn, client, cfg, slug) == summary
    assert route.call_count == 1


@respx.mock
def test_retry_and_nonretryable_status(client: HttpClient) -> None:
    url = "https://example.test/data"
    route = respx.get(url).mock(
        side_effect=[
            httpx.Response(503, headers={"Retry-After": "1"}),
            httpx.Response(200, json={"ok": True}),
        ]
    )
    assert client.get_json(url, ttl_h=0) == {"ok": True}
    assert route.call_count == 2
    route.mock(return_value=httpx.Response(404))
    with pytest.raises(HttpError, match="404"):
        client.get_json(url, ttl_h=0)
