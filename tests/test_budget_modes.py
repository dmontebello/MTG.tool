from dataclasses import replace

import pytest

from mtgtool.db import repo_prices
from mtgtool.services import decks, optimize
from mtgtool.services.errors import ServiceError
from mtgtool.services.session import Session


def _fast(session: Session) -> None:
    session.cfg = replace(session.cfg, opt=replace(session.cfg.opt, ls_max_iter=2))


def _ids(session: Session, version: int | None = None) -> set[str]:
    deck = decks.load_deck(session, "liesa", version)
    return {e.card.oracle_id for e in deck.entries if e.board == "main"}


def _price(session: Session, ids: set[str]) -> int:
    prices = repo_prices.reference_prices(session.conn, session.cfg, list(ids))
    return sum(p or 0 for p in prices.values())


def test_spend_mode_buys_at_most_the_budget(liesa: Session) -> None:
    _fast(liesa)
    base = _ids(liesa)
    result = optimize.optimize(liesa, "liesa", 5, max_changes=20, budget_mode="spend").result
    new_ids = {c.oracle_id for c in result.cards if c.board == "main"} - base
    assert _price(liesa, new_ids) <= 500
    assert sum(c.qty for c in result.cards if c.board != "maybe") == 100


def test_net_mode_with_replace_takes_the_card_out(liesa: Session) -> None:
    _fast(liesa)
    sol_ring = next(e for e in decks.load_deck(liesa, "liesa").entries if e.card.name == "Sol Ring")
    result = optimize.optimize(
        liesa, "liesa", 0, max_changes=20, budget_mode="net", replace=("Sol Ring",)
    ).result
    assert sol_ring.card.oracle_id not in {c.oracle_id for c in result.cards}
    assert result.spent_cents <= result.base_cost_cents
    assert sum(c.qty for c in result.cards if c.board != "maybe") == 100


def test_replace_must_be_in_the_deck(liesa: Session) -> None:
    with pytest.raises(ServiceError, match="not in the main deck"):
        optimize.optimize(liesa, "liesa", 0, budget_mode="net", replace=("Counterspell",))


def test_unknown_budget_mode(liesa: Session) -> None:
    with pytest.raises(ServiceError, match="budget mode"):
        optimize.optimize(liesa, "liesa", 0, budget_mode="free")
