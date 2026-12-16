"""Names of the card roles (docs/03 §2), card tooltips and Italian validation messages for the
interface.

The roles keep the English names players use on EDHREC and Scryfall (Draw, Ramp, Removal…); the
tooltip gives the Italian meaning (T10).
"""

import re
from html import escape
from pathlib import Path

from mtgtool.domain.models import Card

ROLE_LABELS = {
    "LAND": "Land",
    "RAMP_ROCK": "Mana rock",
    "RAMP_DORK": "Mana dork",
    "RAMP_LAND": "Land ramp",
    "RAMP_RITUAL": "Ritual",
    "FAST_MANA": "Fast mana",
    "COST_REDUCER": "Cost reducer",
    "DRAW": "Draw",
    "TUTOR": "Tutor",
    "REMOVAL": "Removal",
    "BOARD_WIPE": "Board wipe",
    "COUNTER": "Counterspell",
    "PROTECTION": "Protection",
    "RECURSION": "Recursion",
    "GRAVEYARD_HATE": "Graveyard hate",
    "LIFEGAIN": "Lifegain",
    "DRAIN": "Drain",
    "SAC_OUTLET": "Sac outlet",
    "TOKEN_MAKER": "Tokens",
    "FINISHER": "Finisher",
    "STAX": "Stax",
    "MASS_LAND_DENIAL": "Land destruction",
    "EXTRA_TURN": "Extra turn",
}

# What each role means, in Italian: the tooltip of the role names
ROLE_MEANINGS = {
    "LAND": "terra",
    "RAMP_ROCK": "artefatto che produce mana",
    "RAMP_DORK": "creatura che produce mana",
    "RAMP_LAND": "cerca o mette in gioco terre in più",
    "RAMP_RITUAL": "mana in più per un turno solo",
    "FAST_MANA": "mana in più a costo 0-1",
    "COST_REDUCER": "riduce il costo delle altre magie",
    "DRAW": "pesca carte",
    "TUTOR": "cerca una carta nel grimorio",
    "REMOVAL": "rimuove un permanente avversario",
    "BOARD_WIPE": "spazza via molti permanenti",
    "COUNTER": "contromagia",
    "PROTECTION": "protegge le tue carte",
    "RECURSION": "riprende carte dal cimitero",
    "GRAVEYARD_HATE": "colpisce i cimiteri",
    "LIFEGAIN": "guadagno di punti vita",
    "DRAIN": "fa perdere vita agli avversari",
    "SAC_OUTLET": "sacrifica permanenti a piacere",
    "TOKEN_MAKER": "crea pedine",
    "FINISHER": "chiude la partita",
    "STAX": "rallenta gli avversari",
    "MASS_LAND_DENIAL": "distrugge molte terre",
    "EXTRA_TURN": "turni aggiuntivi",
}
_BY_LABEL = {label: role for role, label in ROLE_LABELS.items()}


def role_label(role: str) -> str:
    return ROLE_LABELS.get(role, role)


BANNED_LABEL = "Bannata"
BANNED_TIP = "Bandita in Commander: la versione non si può salvare finché la carta è nel mazzo."


def roles_tip(text: str) -> str:
    """Tooltip of a " · "-joined list of role names: each name with its Italian meaning."""
    lines = []
    for label in (x for x in text.split(" · ") if x):
        meaning = ROLE_MEANINGS.get(_BY_LABEL.get(label, ""), "")
        lines.append(f"{label}: {meaning}" if meaning else label)
    return "\n".join(lines)


def card_tip(card: Card, image: Path | None = None, width: int = 244) -> str:
    """Tooltip of a card name: name and cost, type, English Oracle text (rich text, so it wraps).

    With ``image`` (a file of the image cache) the tooltip starts with the picture.
    """
    head = f"<b>{escape(card.name)}</b>"
    if card.mana_cost:
        head += f" {escape(card.mana_cost)}"
    parts = [head, f"<i>{escape(card.type_line)}</i>"]
    if card.banned:
        parts.append("<b>Bandita in Commander</b>")
    if card.oracle_text:
        parts.append(escape(card.oracle_text).replace("\n", "<br>"))
    picture = f'<img src="{image.resolve().as_uri()}" width="{width}"><br>' if image else ""
    return "<qt>" + picture + "<br>".join(parts) + "</qt>"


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
        (r"(.+): banned in Commander", r"\1: bandita in Commander"),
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


# EDHREC sections (``edhrec_card.list_tag``) in Italian; an unknown tag is shown as it is.
SECTION_LABELS = {
    "topcards": "Più giocate",
    "highsynergycards": "Alta sinergia",
    "newcards": "Nuove",
    "highliftcards": "Lift alto",
    "creatures": "Creature",
    "instants": "Istantanei",
    "sorceries": "Stregonerie",
    "utilityartifacts": "Artefatti",
    "manaartifacts": "Artefatti di mana",
    "enchantments": "Incantesimi",
    "planeswalkers": "Planeswalker",
    "utilitylands": "Terre utili",
    "lands": "Terre",
    "battles": "Battaglie",
}


def section_label(tag: str) -> str:
    return SECTION_LABELS.get(tag, tag)


def thousands(n: int) -> str:
    """``13681`` → ``"13.681"``: the Italian thousands separator."""
    return f"{n:,}".replace(",", ".")


def megabytes(size: int) -> str:
    """Format a byte count in MB with Italian separators."""
    number = f"{size / 1024**2:,.1f}".translate(str.maketrans(",.", ".,"))
    return f"{number} MB"


_ROLE_CODES = re.compile(
    r"(?<![\w])("
    + "|".join(sorted((r.lower() for r in ROLE_LABELS), key=len, reverse=True))
    + r")(?![\w])"
)


def reason_text(reason: str) -> str:
    """A reason of the optimizer with the role codes shown as role names (S08):
    ``"token_maker: stesso ruolo"`` → ``"Tokens: stesso ruolo"``."""
    return _ROLE_CODES.sub(lambda m: ROLE_LABELS[m.group(1).upper()], reason)
