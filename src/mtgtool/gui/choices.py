"""Italian labels and explanations of the purchase-profile choices (S06). Pure data: no Qt here.

One source for the labels and the tooltips of the profile form: the internal codes (``it``,
``exclude``, ``avg_cheapest``…) never reach the user.
"""

from __future__ import annotations

# CardTrader language code -> Italian name, in the order of the form
LANGUAGE_NAMES: dict[str, str] = {
    "en": "Inglese",
    "it": "Italiano",
    "fr": "Francese",
    "de": "Tedesco",
    "es": "Spagnolo",
    "pt": "Portoghese",
    "jp": "Giapponese",
    "kr": "Coreano",
    "ru": "Russo",
    "zh-CN": "Cinese semplificato",
    "zh-TW": "Cinese tradizionale",
    "nl": "Olandese",
    "cz": "Ceco",
    "hu": "Ungherese",
    "pl": "Polacco",
}

# CardTrader condition -> label, best first
CONDITION_LABELS: dict[str, str] = {
    "Mint": "Mint (MT)",
    "Near Mint": "Near Mint (NM)",
    "Slightly Played": "Slightly Played (SP)",
    "Moderately Played": "Moderately Played (MP)",
    "Played": "Played (PL)",
    "Heavily Played": "Heavily Played (HP)",
    "Poor": "Poor (PO)",
}

FOIL_LABELS: dict[str, str] = {
    "exclude": "No",
    "only": "Sì, solo foil",
    "allow": "Indifferente",
}

SOURCE_LABELS: dict[str, str] = {
    "cardtrader": "CardTrader (offerte reali, serve il token)",
    "cardmarket": "Cardmarket (prezzo di tendenza)",
}

STRATEGY_MIN = "Il più basso"
STRATEGY_AVG = "Media delle"  # "Media delle [N] offerte più economiche"
STRATEGY_AVG_TAIL = "offerte più economiche"

# Scryfall set_type -> Italian name; an unknown type is shown as it is
SET_TYPE_NAMES: dict[str, str] = {
    "core": "Set base",
    "expansion": "Espansioni",
    "masters": "Masters",
    "alchemy": "Alchemy (solo digitale)",
    "masterpiece": "Masterpiece",
    "arsenal": "Arsenal",
    "from_the_vault": "From the Vault",
    "spellbook": "Spellbook",
    "premium_deck": "Premium Deck",
    "duel_deck": "Duel Deck",
    "draft_innovation": "Draft innovation",
    "treasure_chest": "Treasure Chest",
    "commander": "Mazzi Commander",
    "planechase": "Planechase",
    "archenemy": "Archenemy",
    "vanguard": "Vanguard",
    "funny": "Set umoristici (Un-set)",
    "starter": "Mazzi introduttivi",
    "box": "Box e cofanetti",
    "promo": "Promo",
    "token": "Pedine",
    "memorabilia": "Oggetti da collezione",
    "minigame": "Minigiochi",
}

# ISO 3166 alpha-2 -> Italian name: EU members plus the usual non-EU sellers
COUNTRY_NAMES: dict[str, str] = {
    "AT": "Austria",
    "BE": "Belgio",
    "BG": "Bulgaria",
    "HR": "Croazia",
    "CY": "Cipro",
    "CZ": "Repubblica Ceca",
    "DK": "Danimarca",
    "EE": "Estonia",
    "FI": "Finlandia",
    "FR": "Francia",
    "DE": "Germania",
    "GR": "Grecia",
    "HU": "Ungheria",
    "IE": "Irlanda",
    "IT": "Italia",
    "LV": "Lettonia",
    "LT": "Lituania",
    "LU": "Lussemburgo",
    "MT": "Malta",
    "NL": "Paesi Bassi",
    "PL": "Polonia",
    "PT": "Portogallo",
    "RO": "Romania",
    "SK": "Slovacchia",
    "SI": "Slovenia",
    "ES": "Spagna",
    "SE": "Svezia",
    "GB": "Regno Unito",
    "CH": "Svizzera",
    "NO": "Norvegia",
    "US": "Stati Uniti",
    "CA": "Canada",
    "JP": "Giappone",
}
EU_CODES = tuple(COUNTRY_NAMES)[:27]


def language_label(code: str) -> str:
    return LANGUAGE_NAMES.get(code, code)


def condition_label(condition: str) -> str:
    return CONDITION_LABELS.get(condition, condition)


def set_type_label(set_type: str) -> str:
    return SET_TYPE_NAMES.get(set_type, set_type)


def country_label(code: str) -> str:
    return COUNTRY_NAMES.get(code, code)


def country_codes(present: tuple[str, ...]) -> list[str]:
    """The EU countries plus the ones found in the listings, sorted by Italian name."""
    codes = {*EU_CODES, *(c for c in present if c)}
    return sorted(codes, key=lambda c: (country_label(c).casefold(), c))


def set_type_codes(present: tuple[str, ...], chosen: tuple[str, ...] = ()) -> list[str]:
    """The set types of the database (and the ones already in the profile), by Italian name."""
    codes = {*present, *chosen}
    return sorted(codes, key=lambda c: (set_type_label(c).casefold(), c))


def keep_order(original: tuple[str, ...], selected: set[str]) -> tuple[str, ...]:
    """``selected`` in the order of ``original`` first, then the new ones: a form that changes
    nothing gives back the same tuple."""
    kept = [x for x in original if x in selected]
    return tuple(kept + sorted(x for x in selected if x not in original))


# Explanations at the mouse hover: one sentence per field of the profile form
TIPS: dict[str, str] = {
    "name": "Nome del profilo: lo trovi nel menu dei profili e nel pannello Stato.",
    "profiles": "Profilo da modificare: scegli quale dei tuoi profili d'acquisto vedere.",
    "source": "Fonte del prezzo: da dove viene il prezzo di ogni carta.",
    "source_cardtrader": "Il prezzo viene dalle offerte reali CardTrader (serve il token).",
    "source_cardmarket": "Il prezzo è quello di tendenza di Cardmarket, senza guardare le offerte.",
    "languages": "Lingue accettate: spunta le lingue delle carte che compreresti.",
    "min_condition": "Condizione minima accettata: le carte in condizioni peggiori sono ignorate.",
    "foil": "Foil: se le carte foil contano nel calcolo del prezzo.",
    "foil_exclude": "Ignora le offerte foil.",
    "foil_only": "Conta solo le offerte foil.",
    "foil_allow": "Le offerte foil e non foil contano allo stesso modo.",
    "allow_signed": "Accetta carte firmate: le offerte di carte firmate contano nel prezzo.",
    "allow_altered": "Accetta carte alterate: le offerte di carte alterate contano nel prezzo.",
    "allow_graded": "Accetta carte gradate: le offerte di carte gradate contano nel prezzo.",
    "cardtrader_zero_only": "Solo venditori CardTrader Zero: contano solo le loro offerte.",
    "seller_countries": "Paesi dei venditori: spunta i paesi da cui accetti di comprare.",
    "country_search": "Cerca un paese nell'elenco.",
    "exclude_set_types": "Escludi questi tipi di set: le loro stampe non contano nel prezzo.",
    "strategy": "Prezzo da usare: come si calcola il prezzo di una carta dalle offerte valide.",
    "strategy_min": "Il prezzo è quello dell'offerta più economica.",
    "strategy_avg": "Il prezzo è la media delle offerte più economiche.",
    "avg_n": "Quante offerte, tra le più economiche, entrano nella media.",
    "min_quantity": "Copie minime disponibili nell'offerta: ignora le offerte con meno copie.",
    "fallback": "Se CardTrader non ha offerte valide, usa il prezzo Cardmarket al loro posto.",
}
