"""S05: the GUI shows the validation messages in Italian (the CLI keeps them in English)."""

import pytest

from mtgtool.gui.labels import it_error


@pytest.mark.parametrize(
    ("english", "italian"),
    [
        (
            "deck has 99 cards, expected 100 (commander included)",
            "Il mazzo ha 99 carte, ne servono 100 (comandante incluso)",
        ),
        (
            "a deck version must have exactly 100 cards (commander included): this list has 99",
            "Una versione deve avere esattamente 100 carte (comandante incluso): "
            "questa lista ne ha 99",
        ),
        ("Sol Ring: 2 copies (singleton format)", "Sol Ring: 2 copie (formato singleton)"),
        (
            "Counterspell: color identity U outside commander's",
            "Counterspell: identità di colore U fuori da quella del comandante",
        ),
        (
            "no commander found: choose it in the 'Comandante' field (GUI) or with --commander",
            "Comandante mancante: sceglilo nel campo «Comandante»",
        ),
        (
            "line 3: unknown card 'Sol Rng' — did you mean: Sol Ring",
            "riga 3: carta sconosciuta «Sol Rng» — forse intendevi: Sol Ring",
        ),
        ("Mox Opal: not legal in Commander", "Mox Opal: non legale in Commander"),
        ("[ignored] too many commanders: 3", "[ignorato] Troppi comandanti: 3"),
        ("something new", "something new"),  # unknown messages pass unchanged
    ],
)
def test_it_error(english: str, italian: str) -> None:
    assert it_error(english) == italian


def test_prices_use_the_decimal_comma_everywhere() -> None:
    from mtgtool.gui.status_panel import euro as panel_euro
    from mtgtool.gui.widgets import eur, euro

    assert panel_euro is euro  # one formatter for the whole interface
    assert euro(100) == "1,00 €" and euro(123450) == "1.234,50 €"
    assert eur(100) == "1,00 €" and eur(None) == "—"
