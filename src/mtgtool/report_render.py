"""Terminal rendering of the deck report (docs/07 §7)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import asdict
from typing import Any

from rich.console import Console
from rich.markup import escape
from rich.table import Table

from mtgtool.config import Config
from mtgtool.db.repo_prices import PriceInfo
from mtgtool.domain.models import DeckEntry, Driver, SimStats
from mtgtool.metrics.assemble import FullReport
from mtgtool.metrics.pillars import PILLAR_NAMES
from mtgtool.metrics.report import recommended_quota, sim_deltas

NA = "n/d"
BAR_WIDTH = 20
BAR_FULL = "█"
BAR_EMPTY = "░"
RAISE_KINDS = ("boost", "floor")


def _eur(cents: int) -> str:
    return f"{cents / 100:.2f} €"


def arrow(delta: float, threshold: float) -> str:
    if delta > threshold:
        return "[green]↑[/green]"
    return "[red]↓[/red]" if delta < -threshold else "="


def _bar(value: float, scale: float = 100.0) -> str:
    filled = round(max(0.0, min(1.0, value / scale)) * BAR_WIDTH)
    return BAR_FULL * filled + BAR_EMPTY * (BAR_WIDTH - filled)


def _names(items: Sequence[str], limit: int) -> str:
    return ", ".join(items[:limit]) or "-"


def render_header(
    console: Console,
    name: str,
    version: int,
    note: str,
    report: FullReport,
    prices_total: int,
    estimated_cents: int = 0,
    profile_label: str = "",
) -> None:
    base = report.base
    theme = report.theme
    themes = theme.primary or NA
    if theme.secondary:
        themes += f" (+ {', '.join(theme.secondary[:3])})"
    spell = f" · Spellbook: {report.spellbook_tag}" if report.spellbook_tag else ""
    console.print(f"[bold]{escape(name)}[/bold] v{version} — {escape(note) or '(no note)'}")
    console.print(
        f"Commander: {escape(', '.join(base.commanders))} · "
        f"identità {''.join(base.identity) or 'C'}"
    )
    console.print(f"Tema: {escape(themes)} [dim]({theme.source})[/dim]")
    console.print(f"Bracket stimato: {report.bracket}{spell}")
    console.print(
        f"[bold]Power {report.power:.1f}/10[/bold] [dim](base {report.power_base:.1f})[/dim]"
    )
    if profile_label:
        console.print(f"Prezzi: {escape(profile_label)}")
    estimated = f" (di cui stimati Cardmarket: {_eur(estimated_cents)})" if estimated_cents else ""
    missing = f" ({len(base.price_missing)} senza prezzo)" if base.price_missing else ""
    console.print(f"Prezzo totale: {_eur(prices_total)}{estimated}{missing}")
    if base.price_missing:
        console.print(f"Senza prezzo: {escape(_names(base.price_missing, 10))}")


def render_pillars(
    console: Console, report: FullReport, previous: Mapping[str, Any] | None, cfg: Config
) -> None:
    console.print("\n[bold]Pilastri[/bold]")
    old = (previous or {}).get("pillars", {})
    for pillar in PILLAR_NAMES:
        value = report.pillars[pillar]
        delta = ""
        if pillar in old:
            diff = value - float(old[pillar])
            delta = f"  {arrow(diff, cfg.report.thresholds.pillar)} {diff:+.1f}"
        console.print(f"  {pillar:<12} {_bar(value)} {value:5.1f}{delta}")
    if previous and "power" in previous:
        diff = report.power - float(previous["power"])
        console.print(
            f"  {'Power':<12} {report.power:.1f}  "
            f"{arrow(diff, cfg.report.thresholds.power)} {diff:+.1f}"
        )


def render_drivers(console: Console, drivers: Sequence[Driver]) -> None:
    console.print("\n[bold]Motivazioni[/bold]")
    groups = {
        "Alzano": [d for d in drivers if d.kind in RAISE_KINDS],
        "Abbassano": [d for d in drivers if d.kind == "penalty"],
        "Tetti": [d for d in drivers if d.kind == "cap"],
    }
    for title, items in groups.items():
        if not items:
            continue
        console.print(f"  {title}")
        for d in sorted(items, key=lambda x: -abs(x.applied_delta)):
            limit = f" (limite {d.value:g})" if d.kind in ("cap", "floor") else ""
            cards = f" — {escape(_names(d.cards, 4))}" if d.cards else ""
            console.print(
                f"    {d.applied_delta:+.2f} [{d.severity}] {escape(d.label_it)}{limit}{cards}",
                highlight=False,
            )


def render_sim_deltas(
    console: Console,
    previous: Mapping[str, Any] | None,
    current: Mapping[str, Any] | None,
    cfg: Config,
    label: str,
) -> None:
    """Simulation metric changes against another version (same seed, same shuffles)."""
    deltas = [d for d in sim_deltas(previous, current, cfg) if d.arrow != "="]
    if not deltas:
        return
    console.print(f"  vs {label}:")
    for d in deltas:
        color = "green" if d.good else "red"
        console.print(
            f"    {d.name:<20} {d.old:.3f} → {d.new:.3f} "
            f"[{color}]{d.arrow} {d.delta:+.3f}[/{color}]"
        )


def render_sim(
    console: Console,
    sim: SimStats | None,
    seconds: float | None,
    previous: Mapping[str, Any] | None,
    cfg: Config,
    previous_label: str = "",
) -> None:
    """Section 4 of the report (docs/07 §7): how the deck plays on its own."""
    if sim is None:
        console.print(f"\n[bold]Come gira (sim)[/bold]: {NA} (--no-sim)")
        return
    took = f", {seconds:.2f} s" if seconds is not None else ""
    console.print(f"\n[bold]Come gira (sim)[/bold] — {sim.n_games} partite, seed {sim.seed}{took}")
    console.print(
        f"  mano da 7 tenuta subito {sim.keep7_rate:.0%} · mulligan medi {sim.avg_mulligans:.2f}"
    )
    drops = " ".join(f"T{t} {p:.0%}" for t, p in sim.p_land_drops.items())
    console.print(f"  terre in curva (≥ t terre al turno t): {drops}")
    avail = " ".join(f"T{t} {v:.1f}" for t, v in list(sim.mana_available.items())[:8])
    console.print(f"  mana disponibile: {avail} · speso {sim.mana_spent_ratio:.0%}")
    cmdr = sim.commander_cast_turn
    by = cmdr["p_by_turn"]
    mean = f"{cmdr['mean']:.1f}" if cmdr["mean"] is not None else NA
    median = f"{cmdr['median']:g}" if cmdr["median"] is not None else NA
    console.print(
        f"  commander: turno medio {mean} (mediana {median}) · entro T4 {by.get(4, 0):.0%}, "
        f"T6 {by.get(6, 0):.0%} · mai {cmdr['never']:.0%}"
    )
    keys = " ".join(f"T{t} {sim.p_key_by_turn.get(t, 0):.0%}" for t in cfg.report.sim_turns)
    combos = " ".join(f"T{t} {sim.p_combo_by_turn.get(t, 0):.0%}" for t in cfg.report.sim_turns)
    console.print(f"  pezzo chiave in mano/campo: {keys} · combo assemblata: {combos}")
    console.print(f"  carte lanciate entro T6 {sim.cards_cast_by_t6:.1f}")
    console.print(f"  screw {sim.screw_rate:.0%} · flood {sim.flood_rate:.0%}")
    if previous and previous_label:
        render_sim_deltas(console, previous, asdict(sim), cfg, previous_label)


def render_mana(console: Console, report: FullReport) -> None:
    base = report.base
    lands = base.lands
    cast = base.castability
    console.print("\n[bold]Mana[/bold]")
    console.print(
        f"  terre {lands.land_count:g} (base {lands.basic_count}, non base {lands.nonbasic_count}, "
        f"bicolor {lands.multicolor_land_count}, tappate {lands.tapped_land_count}, "
        f"utility {lands.utility_land_count})"
    )
    console.print(f"  consigliate {lands.l_rec:g} · delta {lands.land_delta:+g}")
    for col, have in lands.sources.items():
        wanted = cast.recommended_sources.get(col, {})
        console.print(
            f"  fonti {col}: {have:.1f} (consigliate 1/2/3 pip: "
            f"{wanted.get(1, '-')}/{wanted.get(2, '-')}/{wanted.get(3, '-')})"
        )
    console.print(f"  castabilità media {cast.castability_mean:.3f}")
    if cast.commander_on_curve is not None:
        console.print(f"  commander in curva {cast.commander_on_curve:.3f}")
    for card_name, value in cast.least_castable:
        console.print(f"    meno castabile: {escape(card_name)} ({value:.2f})", highlight=False)


def render_curve(console: Console, report: FullReport) -> None:
    c = report.base.curve
    console.print(
        f"\n[bold]Curva[/bold] — media {c.avg_mv:.2f} · mediana {c.median_mv:g} · {c.curve_label}"
    )
    peak = max(c.histogram, default=0)
    for i, n in enumerate(c.histogram):
        label = f"{i}+" if i == len(c.histogram) - 1 else str(i)
        bar = BAR_FULL * (round(n / peak * 24) if peak else 0)
        console.print(f"  {label:>2} {bar} {n}")


def render_roles(console: Console, report: FullReport, cfg: Config) -> None:
    base = report.base
    table = Table(title="Ruoli")
    for col in ("ruolo", "n", "efficace", "quota"):
        table.add_column(col, justify="left" if col == "ruolo" else "right")
    for role, rc in sorted(base.roles.items(), key=lambda kv: -kv[1].eff):
        quota = recommended_quota(role, cfg)
        table.add_row(
            role,
            str(rc.count),
            f"{rc.eff:.1f}",
            "-" if quota is None else f"{quota[0]:g}-{quota[1]:g}",
        )
    console.print(table)
    quota = recommended_quota("RAMP", cfg)
    console.print(
        f"  RAMP totale: {base.ramp.count} (efficace {base.ramp.eff:.1f}), quota "
        + ("-" if quota is None else f"{quota[0]:g}-{quota[1]:g}")
    )


def render_tutors_interaction(console: Console, report: FullReport) -> None:
    t = report.base.tutors
    console.print(f"\n[bold]Tutor[/bold] — {t.tutor_count} · qualità {t.tutor_quality:.1f}/20")
    for tname, intensity, scope, dest in t.tutors:
        console.print(
            f"  {escape(tname)} ({intensity:.2f}, scope {scope:g}, dest {dest:g})", highlight=False
        )
    i = report.base.interaction
    counts = ", ".join(f"{k} {v}" for k, v in i.counts.items())
    console.print(f"[bold]Interazione[/bold] — {counts} · istantanea {i.instant_ratio:.0%}")


def render_drain(console: Console, report: FullReport, limit: int) -> None:
    d = report.drain
    rounds = ", ".join(f"T{t} {v:.1f}" for t, v in d.drain_round.items())
    cum = ", ".join(f"T{t} {v:.1f}" for t, v in d.cum_per_opp.items())
    kill = f"T{d.turns_to_kill}" if d.turns_to_kill else ">20"
    source = "da simulazione" if report.sim else "stima senza simulazione"
    console.print(f"\n[bold]Drain[/bold] ({source})")
    console.print(f"  per round: {rounds}")
    console.print(
        f"  cumulato per avversario: {cum} · turni per uccidere: {kill} · score {d.drain_score:.2f}"
    )
    for card_name, value in d.sources[:limit]:
        console.print(f"    {escape(card_name)}: {value:.2f}", highlight=False)


def render_synergy(console: Console, report: FullReport, limit: int) -> None:
    s = report.synergy
    console.print(
        f"\n[bold]Sinergia[/bold] — {s.synergy_score:.1f}/100 "
        f"(interna {s.internal_synergy:.2f}, EDHREC {s.edhrec_synergy:.2f}, "
        f"inclusione media {s.avg_inclusion:.0%})"
    )
    console.print(
        f"  hub: {escape(', '.join(f'{n} ({v:.1f})' for n, v in s.hubs))}", highlight=False
    )
    console.print(
        f"  orfane ({len(s.orphans)}): {escape(_names(s.orphans, limit * 2))}", highlight=False
    )


def render_combos(console: Console, report: FullReport, prices: Mapping[str, int | None]) -> None:
    c = report.combos
    console.print(
        f"\n[bold]Combo[/bold] — {c.combos_complete} complete ({c.two_card_combos} a 2 carte, "
        f"{c.early_two_card} veloci), {c.combos_near} a una carta (per pezzo mancante, nei tuoi "
        f"colori) · score {c.combo_score:.2f}, accesso {c.combo_access:.2f}"
    )
    for combo in c.top_complete:
        result = escape(", ".join(combo.produces[:2]))
        console.print(f"  ✔ {escape(' + '.join(combo.pieces))} → {result}", highlight=False)
    for combo in c.top_near:
        cost = [prices.get(oid) for oid in combo.missing_ids]
        price = " ".join(_eur(p) if p is not None else NA for p in cost)
        console.print(
            f"  ◌ manca {escape(', '.join(combo.missing_names))} ({price}) → "
            f"{escape(', '.join(combo.produces[:1]))}",
            highlight=False,
        )


def source_tag(info: PriceInfo | None) -> str:
    """``CT(n)`` CardTrader with n valid listings, ``CM~`` Cardmarket estimate, ``—`` no price."""
    if info is None or info.cents is None:
        return "—"
    if info.source == "cardtrader":
        return f"CT({info.n_listings})"
    return "CM~" if info.source == "cardmarket" else ""


def estimated_total(entries: Sequence[DeckEntry], price_info: Mapping[str, PriceInfo]) -> int:
    """Part of the deck total that is only a Cardmarket estimate (docs/12 §5)."""
    return sum(
        e.qty * (price_info[e.card.oracle_id].cents or 0)
        for e in entries
        if e.board != "maybe"
        and e.card.oracle_id in price_info
        and price_info[e.card.oracle_id].source == "cardmarket"
    )


def render_price(
    console: Console,
    entries: Sequence[DeckEntry],
    prices: Mapping[str, int | None],
    price_info: Mapping[str, PriceInfo] | None = None,
) -> None:
    priced = sorted(
        (
            (prices.get(e.card.oracle_id) or 0, e.card.name, e.card.oracle_id)
            for e in entries
            if e.board != "maybe"
        ),
        reverse=True,
    )[:10]
    console.print("\n[bold]Prezzo — 10 carte più care[/bold]")
    for cents, card_name, oracle_id in priced:
        tag = source_tag((price_info or {}).get(oracle_id)) if price_info else ""
        console.print(
            f"  {cents / 100:>7.2f} €  {tag:<6} {escape(card_name)}"
            if price_info
            else f"  {cents / 100:>7.2f} €  {escape(card_name)}",
            highlight=False,
        )


def render_report(
    console: Console,
    name: str,
    version: int,
    note: str,
    entries: Sequence[DeckEntry],
    report: FullReport,
    prices: Mapping[str, int | None],
    cfg: Config,
    previous: Mapping[str, Any] | None = None,
    *,
    sim_seconds: float | None = None,
    previous_label: str = "",
    price_info: Mapping[str, PriceInfo] | None = None,
    profile_label: str = "",
) -> None:
    """Every section of docs/07 §7, in order."""
    render_header(
        console,
        name,
        version,
        note,
        report,
        report.base.price_total_cents,
        estimated_total(entries, price_info) if price_info else 0,
        profile_label,
    )
    render_pillars(console, report, previous, cfg)
    render_drivers(console, report.drivers)
    prev_sim = (previous or {}).get("sim")
    render_sim(console, report.sim, sim_seconds, prev_sim, cfg, previous_label)
    render_mana(console, report)
    render_curve(console, report)
    render_roles(console, report, cfg)
    render_tutors_interaction(console, report)
    render_drain(console, report, cfg.report.list_len)
    render_synergy(console, report, cfg.report.list_len)
    render_combos(console, report, prices)
    render_price(console, entries, prices, price_info)
