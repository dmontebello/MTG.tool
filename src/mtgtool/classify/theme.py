"""Deck theme detection (docs/03 §7). Pure: EDHREC rows and deck entries in, result out."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from mtgtool.config import Config
from mtgtool.domain.models import DeckEntry

Profile = Mapping[str, tuple[float, float]]  # oracle_id -> (inclusion, synergy)


@dataclass(frozen=True, slots=True)
class ThemeResult:
    source: str  # "edhrec" | "mechanics" | "chosen" | "none"
    primary: str | None
    secondary: tuple[str, ...]
    scores: tuple[tuple[str, float], ...]  # S* (popularity-corrected), best first
    mechanic: str | None  # main mechanic linked to the primary theme
    n_on_theme: int
    on_theme: tuple[str, ...]  # oracle_ids on theme
    raw_scores: tuple[tuple[str, float], ...] = ()  # S before the popularity correction
    mechanics: tuple[
        str, ...
    ] = ()  # the mechanics of every chosen theme (the main one if automatic)


def profile_weight(inclusion: float, synergy: float) -> float:
    """``w(c,T) = inclusion × (1 + max(0, synergy))`` (docs/03 §7.2)."""
    return inclusion * (1.0 + max(0.0, synergy))


def edhrec_scores(
    deck_ids: Sequence[str], profiles: Mapping[str, Profile], top_k: int
) -> dict[str, float]:
    """``S(T) = Σ_deck w / Σ_topK w`` per theme (1.0 = the deck holds the K top cards)."""
    ids = set(deck_ids)
    scores: dict[str, float] = {}
    for theme, profile in profiles.items():
        weights = {oid: profile_weight(inc, syn) for oid, (inc, syn) in profile.items()}
        best = sum(sorted(weights.values(), reverse=True)[:top_k])
        scores[theme] = sum(w for oid, w in weights.items() if oid in ids) / best if best else 0.0
    return scores


def popularity_corrected(
    raw: Mapping[str, float], tag_counts: Mapping[str, int], exponent: float
) -> dict[str, float]:
    """``S*(T) = S(T) × (decks(T) / max decks)^exp``: niche themes must not beat main ones."""
    top = max((tag_counts.get(t, 0) for t in raw), default=0)
    if top <= 0:
        return dict(raw)
    return {t: s * (tag_counts.get(t, 0) / top) ** exponent for t, s in raw.items()}


def mechanic_scores(entries: Sequence[DeckEntry], min_score: float) -> dict[str, float]:
    """Offline fallback: ``S(m) = Σ (produce + consume weight) / n_nonland`` if ≥ min_score."""
    main = [e for e in entries if e.board == "main"]
    n_nonland = sum(1 for e in main if not e.card.is_land)
    totals: dict[str, float] = {}
    for e in main:
        for (mechanic, _direction), weight in e.mechanics.items():
            totals[mechanic] = totals.get(mechanic, 0.0) + weight
    if not n_nonland:
        return {}
    scores = {m: v / n_nonland for m, v in totals.items()}
    return {m: s for m, s in scores.items() if s >= min_score}


def candidate_themes(
    tag_counts: Mapping[str, int], profiles: Mapping[str, Profile], cfg: Config
) -> dict[str, Profile]:
    """Themes with ≥ ``theme.min_decks`` decks (most popular first, ``edhrec.max_themes``)."""
    ranked = sorted(tag_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    chosen = [t for t, n in ranked if n >= cfg.theme.min_decks][: cfg.edhrec.max_themes]
    return {t: profiles[t] for t in chosen if t in profiles}


def is_on_theme(
    entry: DeckEntry,
    primary: str | None,
    profile: Profile | None,
    mechanic: str | None,
    min_inclusion: float,
    others: Sequence[Profile | None] = (),
    mechanics: Sequence[str] = (),
) -> bool:
    """On theme: in the primary profile with inclusion ≥ min, or uses the theme's mechanic.

    With several chosen themes (S07) ``others`` and ``mechanics`` add their profiles and mechanics:
    a card is on theme if it is for at least one of them.
    """
    if primary is None or entry.board != "main" or entry.card.is_basic:
        return False
    for each in (profile, *others):
        hit = each.get(entry.card.oracle_id) if each is not None else None
        if hit is not None and hit[0] >= min_inclusion:
            return True
    return any(
        (m, d) in entry.mechanics
        for m in (mechanic, *mechanics)
        if m
        for d in ("produce", "consume")
    )


def compute_theme(
    entries: Sequence[DeckEntry],
    tag_counts: Mapping[str, int] | None,
    profiles: Mapping[str, Profile] | None,
    cfg: Config,
    chosen: Sequence[str] = (),
) -> ThemeResult:
    """Primary/secondary themes and the on-theme card set (docs/03 §7)."""
    main_ids = [e.card.oracle_id for e in entries if e.board == "main"]
    candidates = candidate_themes(tag_counts or {}, profiles or {}, cfg)
    if candidates:
        raw = edhrec_scores(main_ids, candidates, cfg.theme.top_k)
        ranked = popularity_corrected(raw, tag_counts or {}, cfg.theme.popularity_exp)
        source = "edhrec"
    else:
        raw = mechanic_scores(entries, cfg.theme.min_mechanic_score)
        ranked = raw
        source = "mechanics"
    scores = tuple(sorted(ranked.items(), key=lambda kv: (-kv[1], kv[0])))
    raw_scores = tuple(sorted(raw.items(), key=lambda kv: (-ranked[kv[0]], kv[0])))
    primary: str | None = scores[0][0] if scores else None
    if chosen:
        primary, source = chosen[0], "chosen"
    if primary is None:
        return ThemeResult("none", None, (), scores, None, 0, (), raw_scores)
    top = dict(scores).get(primary, 0.0)
    if chosen:  # the user's order, not the scores
        secondary = tuple(t for t in dict.fromkeys(chosen) if t != primary)
    else:
        secondary = tuple(
            t
            for t, s in scores
            if t != primary and top > 0 and s >= cfg.theme.secondary_ratio * top
        )
    profile = candidates.get(primary) or (profiles or {}).get(primary)
    mechanic = cfg.theme.to_mechanic.get(primary) or (primary if source == "mechanics" else None)
    others: list[Profile | None] = []
    mechanics = [mechanic] if mechanic else []
    if chosen:  # an on-theme card is on theme for at least one of the chosen themes
        others = [(profiles or {}).get(t) for t in secondary]
        mechanics += [m for t in secondary if (m := cfg.theme.to_mechanic.get(t))]
    on = tuple(
        e.card.oracle_id
        for e in entries
        if is_on_theme(
            e, primary, profile, mechanic, cfg.theme.on_theme_min_inclusion, others, mechanics
        )
    )
    n_on = sum(e.qty for e in entries if e.card.oracle_id in set(on))
    return ThemeResult(
        source, primary, secondary, scores, mechanic, n_on, on, raw_scores, tuple(mechanics)
    )
