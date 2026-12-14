from pathlib import Path

import pytest

from mtgtool.config import Config
from mtgtool.domain.models import DeckCard
from mtgtool.services import decks
from mtgtool.services.errors import ServiceError
from mtgtool.services.session import Session


def test_saving_a_list_that_is_not_100_cards_is_refused(liesa: Session) -> None:
    plan = decks.prepare_edit(
        liesa, "liesa", ["Mortify"], [], 1, preview=True, allow_invalid=False, simulate=False
    )
    with pytest.raises(ServiceError, match="exactly 100 cards"):
        decks.save_edit(liesa, plan, "101 cards")


def test_deck_size_error(cfg: Config) -> None:
    cards = [DeckCard("a", 99, "main"), DeckCard("c", 1, "commander"), DeckCard("m", 3, "maybe")]
    assert decks.deck_size_error(cfg, cards) is None
    assert decks.deck_size_error(cfg, cards[:1]) is not None


def test_cli_has_no_allow_invalid() -> None:
    source = (Path(__file__).parents[1] / "src/mtgtool/cli_deck.py").read_text(encoding="utf-8")
    assert "--allow-invalid" not in source
