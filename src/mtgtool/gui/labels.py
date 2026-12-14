"""Italian names of the card roles (docs/03 §2) and of the validation messages for the interface."""

import re

ROLE_LABELS = {
    "LAND": "Terra",
    "RAMP_ROCK": "Rocce di mana",
    "RAMP_DORK": "Creature di mana",
    "RAMP_LAND": "Ramp di terre",
    "RAMP_RITUAL": "Rituali",
    "FAST_MANA": "Mana veloce",
    "COST_REDUCER": "Riduzioni di costo",
    "DRAW": "Pescate",
    "TUTOR": "Tutor",
    "REMOVAL": "Rimozioni",
    "BOARD_WIPE": "Spazzatutto",
    "COUNTER": "Contromagie",
    "PROTECTION": "Protezione",
    "RECURSION": "Ricorsione",
    "GRAVEYARD_HATE": "Odio per il cimitero",
    "LIFEGAIN": "Guadagno di vita",
    "DRAIN": "Drain",
    "SAC_OUTLET": "Sacrificio",
    "TOKEN_MAKER": "Pedine",
    "FINISHER": "Finalizzatori",
    "STAX": "Stax",
    "MASS_LAND_DENIAL": "Distruzione di terre",
    "EXTRA_TURN": "Turni extra",
}


def role_label(role: str) -> str:
    return ROLE_LABELS.get(role, role)


# The CLI keeps the English messages of ``io_text.validate_deck``, ``deck_size_error`` and the
# import/edit checks; the GUI shows them in Italian. First match wins; unknown messages pass as is.
_ERRORS: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(pattern, re.DOTALL), template)
    for pattern, template in (
        (
            r"deck has (\d+) cards, expected (\d+) \(commander included\)",
            r"Il mazzo ha \1 carte, ne servono \2 (comandante incluso)",
        ),
        (
            r"a deck version must have exactly (\d+) cards \(commander included\): "
            r"this list has (\d+)",
            r"Una versione deve avere esattamente \1 carte (comandante incluso): "
            r"questa lista ne ha \2",
        ),
        (r"no commander found.*", "Comandante mancante: sceglilo nel campo «Comandante»"),
        (
            r"no commander marked: .*",
            "Nessun comandante indicato: usato il blocco di 1-2 carte a inizio o fine lista",
        ),
        (r"too many commanders: (\d+)", r"Troppi comandanti: \1"),
        (
            r"(.+) and (.+) cannot be commanders together",
            r"\1 e \2 non possono essere comandanti insieme",
        ),
        (r"(.+): (\d+) copies \(singleton format\)", r"\1: \2 copie (formato singleton)"),
        (
            r"(.+): color identity (\w+) outside commander's",
            r"\1: identità di colore \2 fuori da quella del comandante",
        ),
        (r"(.+): not legal in Commander", r"\1: non legale in Commander"),
        (r"(.+): not in the main deck", r"\1: non è nel mazzo principale"),
        (
            r"(.+): already in the deck \(singleton format\)",
            r"\1: è già nel mazzo (formato singleton)",
        ),
        (
            r"line (\d+): unknown card '(.+?)'(?: — did you mean: (.+))?",
            r"riga \1: carta sconosciuta «\2»",
        ),
        (r"commander: unknown card '(.+)'", r"comandante: carta sconosciuta «\1»"),
        (r"(\d+) card\(s\) without price: (.+)", r"\1 carte senza prezzo: \2"),
    )
)
_HINT = re.compile(r"— did you mean: (.+)$")


def it_error(msg: str) -> str:
    """The Italian text of a validation message (lists, import, edit); other texts are unchanged."""
    ignored = msg.startswith("[ignored] ")
    text = msg.removeprefix("[ignored] ")
    for pattern, template in _ERRORS:
        if pattern.fullmatch(text):
            result = pattern.sub(template, text)
            hint = _HINT.search(text)
            if hint:
                result += f" — forse intendevi: {hint.group(1)}"
            return f"[ignorato] {result}" if ignored else result
    return msg
