from dataclasses import replace

from mtgtool.services import decks, optimize
from mtgtool.services.session import Session
from mtgtool.services.stats import deck_report


def test_zero_swaps(liesa: Session) -> None:
    result = optimize.optimize(liesa, "liesa", 500, max_changes=0).result
    assert result.diff.empty
    assert result.max_changes_used == 0


def test_budget_combo_and_legal_pool(liesa: Session) -> None:
    # Bound the search by completed iterations so CPU speed cannot decide the result.
    liesa.cfg = replace(liesa.cfg, opt=replace(liesa.cfg.opt, ls_max_iter=2))
    base = deck_report(liesa, "liesa", 1, simulate=False)
    lock = next(e.card.oracle_id for e in base.deck.entries if e.card.name == "Sol Ring")
    with liesa.conn:
        liesa.conn.execute("UPDATE deck_version_card SET locked=1 WHERE oracle_id=?", (lock,))
    budget = (base.payload["price_total_cents"] - 700) / 100
    first = optimize.optimize(liesa, "liesa", budget, max_changes=20).result
    second = optimize.optimize(liesa, "liesa", budget, max_changes=20).result
    assert not first.ls_timed_out and not second.ls_timed_out
    assert first.cards == second.cards
    assert first.spent_cents <= first.budget_cents < first.base_cost_cents
    assert first.cards_out <= first.max_changes_used == 20
    cards = {c.oracle_id: c for c in first.cards if c.board == "main"}
    assert sum(c.qty for c in cards.values()) == 99
    assert cards[lock].locked
    actual = [decks.find_card(liesa, first.names[oid]) for oid in cards]
    assert all(set(c.color_identity) <= set("WB") and c.legal_commander for c in actual)
    assert all(c.is_basic or cards[c.oracle_id].qty == 1 for c in actual)
    assert "Exquisite Blood + Sanguine Bond" in first.combos_kept
    assert first.new_stats["theme"]["n_on_theme"] >= 0.9 * base.payload["theme"]["n_on_theme"]
