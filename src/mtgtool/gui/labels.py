"""Italian names of the card roles (docs/03 §2) for the interface."""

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
