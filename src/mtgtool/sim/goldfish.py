"""Monte Carlo goldfish simulation (docs/05). Deterministic given the seed.

Game ``g`` shuffles with ``Generator(PCG64(seed + g))`` over the *slots* of the deck, so two
versions that swap a card (the new card inherits the slot) see identical hands and draws
except for the swapped card (docs/05 §6).
"""

from __future__ import annotations

from collections.abc import Iterator
from statistics import median

import numpy as np

from mtgtool.config import Sim
from mtgtool.domain.models import SimStats
from mtgtool.sim.deck import (
    CLASS_COMMANDER,
    DORK,
    DRAW,
    LAND,
    RAMP_LAND,
    RITUAL,
    ROCK,
    SORT_CLASS_WEIGHT,
    TUTOR,
    SimDeck,
)

POPCOUNT = [bin(i).count("1") for i in range(64)]
COMMANDER_SORT_KEY = CLASS_COMMANDER * SORT_CLASS_WEIGHT
Needs = tuple[tuple[int, int], ...]


def pay(cost: int, needs: Needs, n_colored: int, pool: list[int]) -> list[int] | None:
    """Pay ``cost`` from ``pool`` (sorted: least flexible sources first); remaining pool or None.

    Coloured pips are paid first, scarcest colour first, each with the source that has the
    fewest colours; the generic part uses what is left (docs/05 §3.1).
    """
    if cost > len(pool):
        return None
    rest = pool
    if needs:
        order = needs
        if len(needs) > 1:
            order = tuple(sorted(needs, key=lambda n: sum(1 for m in pool if m & n[0])))
        rest = pool[:]
        for bit, count in order:
            for _ in range(count):
                for i, mask in enumerate(rest):
                    if mask & bit:
                        del rest[i]
                        break
                else:
                    return None
    generic = cost - n_colored
    if generic > len(rest):
        return None
    return rest[generic:] if generic > 0 else rest


class _Game:
    """State of one game; methods mutate it (hot path, so plain lists and ints)."""

    def __init__(self, deck: SimDeck, cfg: Sim, rng: np.random.Generator) -> None:
        self.d = deck
        self.cfg = cfg
        self.rng = rng
        self.hand: list[int] = []
        self.lib: list[int] = []
        self.perm_masks: list[int] = []  # one entry per mana source on the battlefield
        self.perm_ready: list[int] = []  # first turn each source can be used
        self.pool: list[int] = []
        self.lands_played = 0
        self.lands_on_bf = 0
        self.engines = 0
        self.casts = 0
        self.cmdr_casts = 0
        self.cmdr_turn = 0
        self.spent = 0
        self.key_seen = False
        self.first: dict[int, int] = {}

    # ----------------------------------------------------------------- setup
    def shuffled(self) -> list[int]:
        order = self.rng.permutation(len(self.d.library)).tolist()
        cards = [self.d.library[p] for p in order]
        cards.reverse()  # the top of the library is the end of the list
        return cards

    def keepable(self) -> bool:
        d, cfg = self.d, self.cfg
        lands = sum(1 for c in self.hand if d.kind[c] == LAND)
        if not cfg.keep_min_lands <= lands <= cfg.keep_max_lands:
            return False
        return lands >= cfg.keep_lands_ok or any(d.cheap_ramp[c] for c in self.hand)

    def bottom(self, count: int) -> list[int]:
        """Mulligan bottom: excess lands first, then the most expensive spell (docs/05 §3)."""
        d = self.d
        out: list[int] = []
        for _ in range(count):
            lands = [c for c in self.hand if d.kind[c] == LAND]
            if len(lands) > 4 or len(lands) == len(self.hand):
                pick = lands[0]
            else:
                pick = max((c for c in self.hand if d.kind[c] != LAND), key=lambda c: (d.cmc[c], c))
            self.hand.remove(pick)
            out.append(pick)
        return out

    def opening_hand(self) -> int:
        """Draw and mulligan; returns the number of mulligans taken."""
        cfg = self.cfg
        self.lib = self.shuffled()
        self.hand = [self.lib.pop() for _ in range(cfg.hand_size)]
        mulls = 0
        while not self.keepable() and mulls < cfg.max_mulligans:
            mulls += 1
            self.lib = self.shuffled()
            self.hand = [self.lib.pop() for _ in range(cfg.hand_size)]
            self.lib[0:0] = self.bottom(max(0, mulls - cfg.free_mulligan))
        self.key_seen = any(self.d.key[c] for c in self.hand)
        return mulls

    # ------------------------------------------------------------------ turn
    def draw(self, count: int) -> None:
        for _ in range(count):
            if self.lib:
                card = self.lib.pop()
                self.hand.append(card)
                self.key_seen = self.key_seen or self.d.key[card]

    def choose_land(self, turn: int) -> int | None:
        """Land to play: untapped if mana is needed now, covering the scarcest colour."""
        d = self.d
        lands = {c for c in self.hand if d.kind[c] == LAND}
        if not lands:
            return None
        if len(lands) == 1:
            return next(iter(lands))
        ready = sum(1 for r in self.perm_ready if r <= turn)
        demand: dict[int, int] = {}
        serve = False
        for c in self.hand:
            if d.kind[c] == LAND:
                continue
            serve = serve or d.cmc[c] <= ready + 1
            for bit, count in d.needs[c]:
                demand[bit] = demand.get(bit, 0) + count
        have = {bit: sum(1 for m in self.perm_masks if m & bit) for bit in demand}

        def score(card: int) -> tuple[int, int, int]:
            missing = sum(max(0, n - have[b]) for b, n in demand.items() if d.mana_mask[card] & b)
            untapped = 0 if d.enters_tapped[card] else 1
            return (untapped if serve else 1 - untapped, missing, -card)

        return max(sorted(lands), key=score)

    def play_land(self, turn: int) -> None:
        land = self.choose_land(turn)
        if land is None:
            return
        self.hand.remove(land)
        self.lands_played += 1
        self.lands_on_bf += 1
        self.perm_masks.append(self.d.mana_mask[land])
        self.perm_ready.append(turn + 1 if self.d.enters_tapped[land] else turn)
        self.first.setdefault(land, turn)

    def start_pool(self, turn: int) -> int:
        masks = (m for m, r in zip(self.perm_masks, self.perm_ready, strict=True) if r <= turn)
        self.pool = sorted(masks, key=POPCOUNT.__getitem__)
        self.spent = 0
        return len(self.pool)

    def _add_source(self, card: int, turn: int, *, summoning_sick: bool) -> None:
        d = self.d
        ready = turn + 1 if summoning_sick or d.enters_tapped[card] else turn
        for _ in range(d.amount[card]):
            self.perm_masks.append(d.mana_mask[card])
            self.perm_ready.append(ready)
            if ready == turn:
                self.pool.append(d.mana_mask[card])
        self.pool.sort(key=POPCOUNT.__getitem__)

    def _resolve(self, card: int, turn: int) -> None:
        """Effects of a spell that has just been paid for."""
        d = self.d
        k = d.kind[card]
        if k == ROCK:
            self._add_source(card, turn, summoning_sick=False)
        elif k == DORK:
            self._add_source(card, turn, summoning_sick=True)
        elif k == RITUAL:
            self.pool.extend([d.mana_mask[card]] * d.amount[card])
            self.pool.sort(key=POPCOUNT.__getitem__)
        elif k == RAMP_LAND:
            for i in range(len(self.lib) - 1, -1, -1):
                if d.kind[self.lib[i]] == LAND:
                    fetched = self.lib.pop(i)
                    self.perm_masks.append(d.mana_mask[fetched])
                    self.perm_ready.append(turn + 1)  # enters tapped
                    self.lands_on_bf += 1
                    break
        elif k == DRAW:
            if d.repeatable[card]:
                self.engines += self.cfg.engine_draws
            else:
                self.draw(d.draw_amount[card])
        elif k == TUTOR:
            best = -1
            for i in range(len(self.lib) - 1, -1, -1):
                if d.key[self.lib[i]] and (
                    best < 0 or d.priority[self.lib[i]] > d.priority[self.lib[best]]
                ):
                    best = i
            if best >= 0:
                self.hand.append(self.lib.pop(best))
                self.key_seen = True

    def try_cast(self, card: int, turn: int) -> bool:
        d = self.d
        rest = pay(d.cmc[card], d.needs[card], d.n_colored[card], self.pool)
        if rest is None:
            return False
        self.pool = rest
        self.spent += d.cmc[card]
        self.hand.remove(card)
        self.casts += 1
        self.first.setdefault(card, turn)
        self._resolve(card, turn)
        return True

    def try_commander(self, turn: int) -> bool:
        d = self.d
        for card in d.commanders:
            cost = d.cmc[card] + self.cfg.commander_tax * self.cmdr_casts
            rest = pay(cost, d.needs[card], d.n_colored[card], self.pool)
            if rest is not None:
                self.pool = rest
                self.spent += cost
                self.cmdr_casts += 1
                self.casts += 1
                self.cmdr_turn = self.cmdr_turn or turn
                return True
        return False

    def combo_assembled(self) -> bool:
        """A complete combo is in hand, on the battlefield or in the command zone.

        Each unused tutor in hand stands in for one missing piece (docs/05 §4).
        """
        present, tutors = self.combo_resources()
        return any(len(combo - present) <= tutors for combo in self.d.combos)

    def combo_resources(self) -> tuple[set[int], int]:
        d = self.d
        present = set(self.hand)
        present.update(self.first)
        present.update(d.commanders)
        tutors = sum(1 for c in self.hand if d.kind[c] == TUTOR)
        return present, tutors

    def cast_phase(self, turn: int) -> None:
        """Greedy casting in priority order, restarting after each success (docs/05 §3)."""
        d = self.d
        while True:
            spells = sorted((c for c in self.hand if d.kind[c] != LAND), key=d.sort_key.__getitem__)
            before = [c for c in spells if d.sort_key[c] < COMMANDER_SORT_KEY]
            after = spells[len(before) :]
            casted = False
            for card in before:
                if d.cmc[card] <= len(self.pool) and self.try_cast(card, turn):
                    casted = True
                    break
            if not casted and turn >= self.cfg.commander_min_turn and self.try_commander(turn):
                casted = True
            if not casted:
                for card in after:
                    if d.cmc[card] <= len(self.pool) and self.try_cast(card, turn):
                        casted = True
                        break
            if not casted:
                return


class _Accumulator:
    """Running totals of the simulated games; ``stats()`` aggregates the games played so far."""

    def __init__(self, deck: SimDeck, cfg: Sim) -> None:
        self.deck = deck
        self.cfg = cfg
        self.n = 0
        self.keep7 = self.mulligans_total = self.screw = self.flood = self.cast_total = 0
        self.land_ok = [0] * (cfg.land_drop_turns + 1)
        self.avail_sum = [0] * (cfg.max_turn + 1)
        self.spent_sum = [0] * (cfg.max_turn + 1)
        self.key_by = [0] * (cfg.max_turn + 1)
        self.combo_by = [0] * (cfg.max_turn + 1)
        self.cmdr_by = [0] * (cfg.max_turn + 1)
        self.cmdr_turns: list[int] = []
        self.first_counts = [[0] * (cfg.max_turn + 2) for _ in range(len(deck.names))]

    def play(self, index: int, by_combo: list[int] | None = None) -> None:
        """Play game number ``index`` (seeded ``seed + index``: order of play never matters)."""
        deck, cfg = self.deck, self.cfg
        game = _Game(deck, cfg, np.random.Generator(np.random.PCG64(cfg.seed + index)))
        mulls = game.opening_hand()
        self.keep7 += mulls == 0
        self.mulligans_total += mulls
        cast_by_t = 0
        combo_done = not deck.combos
        assembled: set[int] = set()
        for turn in range(1, cfg.max_turn + 1):
            game.draw((1 if turn > 1 or cfg.draw_on_turn_one else 0) + game.engines)
            game.play_land(turn)
            self.avail_sum[turn] += game.start_pool(turn)
            game.cast_phase(turn)
            if by_combo is not None and turn <= cfg.cast_count_turn:
                present, tutors = game.combo_resources()
                assembled.update(i for i, pieces in enumerate(deck.combos)
                                 if len(pieces - present) <= tutors)
            self.spent_sum[turn] += game.spent
            self.key_by[turn] += game.key_seen
            combo_done = combo_done or game.combo_assembled()
            self.combo_by[turn] += combo_done and bool(deck.combos)
            self.cmdr_by[turn] += game.cmdr_turn > 0
            if turn == cfg.cast_count_turn:
                cast_by_t = game.casts
            if turn == cfg.screw_turn:
                self.screw += game.lands_on_bf <= cfg.screw_max_lands
            if turn == cfg.flood_turn:
                self.flood += (
                    game.lands_on_bf >= cfg.flood_min_lands and len(game.hand) <= cfg.flood_max_hand
                )
            if turn <= cfg.land_drop_turns:
                self.land_ok[turn] += game.lands_played >= turn
        self.cast_total += cast_by_t
        if game.cmdr_turn:
            self.cmdr_turns.append(game.cmdr_turn)
        for card, turn in game.first.items():
            self.first_counts[card][turn] += 1
        self.n += 1
        if by_combo is not None:
            for i in assembled:
                by_combo[i] += 1

    def stats(self) -> SimStats:
        deck, cfg, n = self.deck, self.cfg, self.n
        turns = range(1, cfg.max_turn + 1)
        onboard: dict[str, dict[int, float]] = {}
        for card in range(len(deck.names)):
            if card in deck.commanders:
                continue
            running = 0
            series: dict[int, float] = {}
            for turn in turns:
                running += self.first_counts[card][turn]
                series[turn] = running / n
            onboard[deck.oracle_ids[card]] = series
        spent_turns = range(1, cfg.mana_spent_turns + 1)
        available = sum(self.avail_sum[t] for t in spent_turns)
        p_drops = {t: self.land_ok[t] / n for t in range(1, cfg.land_drop_turns + 1)}
        cmdr = self.cmdr_turns
        return SimStats(
            n_games=n,
            seed=cfg.seed,
            keep7_rate=self.keep7 / n,
            avg_mulligans=self.mulligans_total / n,
            p_land_drops=p_drops,
            p_land_drops_t4=p_drops.get(4, 0.0),
            mana_available={t: self.avail_sum[t] / n for t in turns},
            mana_spent_ratio=(
                sum(self.spent_sum[t] for t in spent_turns) / available if available else 0.0
            ),
            commander_cast_turn={
                "mean": sum(cmdr) / len(cmdr) if cmdr else None,
                "median": float(median(cmdr)) if cmdr else None,
                "p_by_turn": {t: self.cmdr_by[t] / n for t in turns},
                "never": 1.0 - len(cmdr) / n,
            },
            p_key_by_turn={t: self.key_by[t] / n for t in turns},
            p_combo_by_turn={t: self.combo_by[t] / n for t in turns},
            onboard=onboard,
            screw_rate=self.screw / n,
            flood_rate=self.flood / n,
            cards_cast_by_t6=self.cast_total / n,
        )


def combo_samples(deck: SimDeck, cfg: Sim, batch: int) -> Iterator[tuple[int, list[float]]]:
    """Probability of each individual variant by the configured cast-count turn."""
    counts = [0] * len(deck.combos)
    acc = _Accumulator(deck, cfg)
    for i in range(cfg.n_games):
        acc.play(i, counts)
        if acc.n % batch == 0 or acc.n == cfg.n_games:
            yield acc.n, [count / acc.n for count in counts]


def simulate(deck: SimDeck, cfg: Sim) -> SimStats:
    """Play ``cfg.n_games`` games and aggregate the statistics of docs/05 §5."""
    acc = _Accumulator(deck, cfg)
    for index in range(cfg.n_games):
        acc.play(index)
    return acc.stats()


def simulate_iter(deck: SimDeck, cfg: Sim, batch: int) -> Iterator[SimStats]:
    """Like :func:`simulate`, yielding the cumulative statistics after every ``batch`` games.

    The last item is identical to ``simulate(deck, cfg)`` (same seeds, same totals): a GUI can
    show the estimate converging and stop reading at any time (docs/11).
    """
    if batch < 1:
        raise ValueError("batch must be >= 1")
    acc = _Accumulator(deck, cfg)
    for index in range(cfg.n_games):
        acc.play(index)
        if acc.n % batch == 0 or acc.n == cfg.n_games:
            yield acc.stats()
