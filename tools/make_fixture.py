"""Extract reproducible offline Liesa fixtures from locally cached source responses."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from mtgtool.sync.scryfall import iter_objects

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
EXTRAS = (
    "Mana Crypt",
    "Diabolic Intent",
    "Esper Sentinel",
    "Counterspell",
    "Armageddon",
    "Time Warp",
    "Scrubland",
    "Silent Clearing",
    "Land Tax",
    "Gift of Estates",
    "Wayfarer's Bauble",
    "Mortify",
    "Generous Gift",
    "Fracture",
    "Feed the Swarm",
    "Disenchant",
    "Sign in Blood",
    "Night's Whisper",
    "Ambition's Cost",
    "Thraben Inspector",
    "Soul Warden",
    "Soul's Attendant",
    "Cleric Class",
    "Bolas's Citadel",
    "Aetherflux Reservoir",
    "Blind Obedience",
    "Daxos, Blessed by the Sun",
    "Grim Haruspex",
    "Midnight Reaper",
    "Village Rites",
    "Deadly Dispute",
    "Reassembling Skeleton",
    "Enduring Renewal",
    "Walking Ballista",
    "Heliod, Sun-Crowned",
    "Dusk Legion Zealot",
    "Ophiomancer",
    "Plumb the Forbidden",
    "Dark Ritual",
    "Castle Locthwain",
    "Temple of Silence",
    "Tainted Field",
    "Evolving Wilds",
    "Terramorphic Expanse",
    "Myriad Landscape",
    "Field of Ruin",
)
SLUG = "liesa-shroud-of-dusk"


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def extract(bulk: Path, edhrec_cache: Path) -> None:
    deck = (ROOT / "examples/liesa.txt").read_text(encoding="utf-8")
    names = {line.split(" ", 1)[1] for line in deck.splitlines() if line}
    names.update(EXTRAS)
    cards = {}
    for entry in iter_objects(bulk):
        if entry["name"] in names:
            cards[entry["name"]] = entry
    missing = names - cards.keys()
    if missing:
        raise ValueError(f"Missing cards: {sorted(missing)}")
    write_json(FIXTURES / "cards_mini.json", [cards[name] for name in sorted(cards)])
    path = FIXTURES / "decks" / "liesa_v1.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(deck, encoding="utf-8")
    for metadata in sorted(edhrec_cache.glob("*.meta.json")):
        url = json.loads(metadata.read_text(encoding="utf-8"))["url"]
        if f"/commanders/{SLUG}/" in url:
            dest = FIXTURES / "http" / ("edhrec_" + url.rsplit("/", 1)[1])
        elif url.endswith(f"/{SLUG}.json"):
            dest = FIXTURES / "edhrec_liesa.json"
        elif url.endswith("/top/salt.json"):
            dest = FIXTURES / "http" / "edhrec_salt.json"
        else:
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        source = metadata.with_name(metadata.name.replace(".meta.json", ".json"))
        dest.write_bytes(source.read_bytes())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bulk", type=Path)
    parser.add_argument("edhrec_cache", type=Path)
    args = parser.parse_args()
    extract(args.bulk, args.edhrec_cache)


if __name__ == "__main__":
    main()
