# 05 — Simulazione Monte Carlo "goldfish" (sim/goldfish.py)

Obiettivo: misurare "come gira" il mazzo giocando da solo, senza avversari.
Deterministica dato il seed. Parametri in `[sim]`.

Per il futuro confronto con avversari, il [paper, §12.6](../motore-deckbuilder/algoritmo/src/mdPaper.md#finestre), descrive finestre di risposta e valore dell’attesa. I [§§14.7–14.8](../motore-deckbuilder/algoritmo/src/mdPaper.md#tremazzi) forniscono casi di controllo distinti dai risultati della simulazione in solitario.

## 1. Parametri

| chiave | default | significato |
|---|---|---|
| `n_games` | 5000 | partite simulate |
| `max_turn` | 10 | turni per partita |
| `seed` | 20261212 | seed base |
| `draw_on_turn_one` | 1 | 1 = si pesca anche al turno 1 (multiplayer) |
| `free_mulligan` | 1 | primo mulligan gratuito (regola Commander comune) |
| `max_mulligans` | 2 | dopo, si tiene comunque |

## 2. Rappresentazione

- Mazzo: array di 99 `slot` (doc 05 §6) → ogni slot punta a una `SimCard` precomputata:
  `cmc:int`, `pips: dict[col,int]` (ibridi: colore con più fonti), `is_land`,
  `land_colors: frozenset`, `enters_tapped`, `mana_produced`, `mana_colors: frozenset`,
  `is_rock`, `is_dork`, `is_ritual`, `is_ramp_land` (mette 1 terra in gioco dal grimorio tappata),
  `draw_amount` (solo one-shot e "engine" con stima 1 carta/turno se `is_repeatable`),
  `is_tutor`, `key: bool` (pezzo chiave, §4), `priority: int` (ordine di lancio, §3).
- Commander: sempre disponibile nella zona di comando; costo = cmc + 2×(lanci precedenti).

## 3. Algoritmo di una partita

```
shuffle(deck, rng)                          # rng = numpy Generator(PCG64(seed + game_index))
hand = draw 7
mulligan:                                   # London semplificato
   keepable(hand) = 2 ≤ lands(hand) ≤ 5 and (lands ≥ 3 or ramp_cmc≤2(hand) ≥ 1)
   mulls = 0
   while not keepable(hand) and mulls < max_mulligans:
       mulls += 1; reshuffle; hand = draw 7
       bottom = mulls − free_mulligan (≥0) carte: metti in fondo le carte non-terra di cmc più alto
             (se lands(hand) > 4 metti in fondo terre in eccesso prima)
battlefield = []; tapped_next = []
for turn in 1..max_turn:
   untap all
   if turn > 1 or draw_on_turn_one: draw 1
   # terra: scegli la terra in mano che (a) non entra tappata se serve mana questo turno,
   #        (b) produce il colore più mancante rispetto ai pips in mano; gioca 1 terra
   mana_pool = sources untapped (terre, rock, dork senza summoning sickness)
   # lancio greedy, ripetuto finché qualcosa è lanciabile:
   ordine di priorità: 1) FAST_MANA e RAMP (cmc ≤ mana disponibile) 2) commander se lanciabile
   e turn ≥ ⟨commander_min_turn=2⟩ 3) DRAW 4) TUTOR (cerca il pezzo chiave mancante con
   priority più alta e lo mette in mano) 5) altre carte in ordine di cmc decrescente
   lanciabile(c) = can_pay(c.cmc, c.pips, pool)   # §3.1
   after cast: rock/dork aggiungono una fonte (rock subito disponibile se non "enters tapped";
               dork dal turno successivo); ramp land: aggiunge una terra tappata;
               ritual: +mana_produced nel pool del turno; draw one-shot: pesca draw_amount
   registra metriche (§5)
```

### 3.1 Pagamento colori (can_pay)

Fonti = lista di insiemi di colori (una per fonte non tappata; una base ha {W} ecc.).
1. Ordina i pips richiesti per colore con meno fonti disponibili.
2. Per ogni pip assegna la fonte che produce quel colore con **meno colori** (le fonti
   multicolore si preservano).
3. Il generico si paga con le fonti rimaste. Se mancano fonti → non lanciabile.
4. Se lanciabile: segna le fonti usate come tappate.
Greedy sufficiente (non serve matching ottimo).

## 4. Pezzi chiave

Rev. 2026-12-12 — la definizione precedente (finisher + hub + pezzi di combo) marcava ~20 carte e
rendeva `p_key_by_turn` ≈ 85% già al T1, inutile. Nuova definizione:
`key = True` solo per: pezzi delle combo complete con `n_cards ≤ 3`, carte con FINISHER = 1.0, e carte
marcate dall'utente (`mtgtool deck key`). Gli hub NON sono pezzi chiave.

Nuova metrica `p_combo_by_turn[t]`: P che entro il turno t, per almeno una combo completa, tutti i
pezzi siano in mano, in campo o nella zona di comando; un tutor in mano non ancora usato vale come
un pezzo mancante qualsiasi (al massimo uno per tutor). Riportarla nel report ("combo assemblata
entro T4/T6/T8") e nel delta tra versioni.

## 5. Metriche raccolte (SimStats)

```python
@dataclass(frozen=True, slots=True)
class SimStats:
    n_games: int; seed: int
    keep7_rate: float                 # % mani da 7 tenute subito
    avg_mulligans: float
    p_land_drops: dict[int, float]    # turno t (1..6) → P(giocate ≥ t terre entro t)
    p_land_drops_t4: float            # = p_land_drops[4]
    mana_available: dict[int, float]  # media del mana totale disponibile al turno t
    mana_spent_ratio: float           # Σ mana speso / Σ mana disponibile, turni 1..8
    commander_cast_turn: dict         # media, mediana, P(entro turno t)
    p_key_by_turn: dict[int, float]   # P(almeno 1 pezzo chiave in mano/campo entro t)
    p_combo_by_turn: dict[int, float] # P(una combo completa assemblata entro t), vedi §4
    onboard: dict[str, dict[int, float]]  # oracle_id → {T: P(in gioco al turno T)} per T in 1..10
    screw_rate: float                 # P(≤ 2 terre al turno 4)
    flood_rate: float                 # P(≥ 7 terre e ≤ 1 carta in mano al turno 6)
    cards_cast_by_t6: float           # media carte lanciate entro T6
```

`onboard` serve al drain (doc 04 §7).

## 6. Confronto tra versioni con numeri casuali comuni

Per confrontare due versioni con poco rumore:
- Ogni carta del main ha uno `slot` stabile (0..98) salvato in `deck_version_card.slot`.
- Quando una versione nuova sostituisce la carta A con la carta B, B **eredita lo slot** di A.
  Carte aggiunte senza rimozione corrispondente prendono il primo slot libero.
- La permutazione della partita g è generata dagli slot (`rng.permutation(99)` con seed
  `seed + g`), non dagli oracle_id → stesse mani per le due versioni, cambia solo la carta sostituita.
- Il report dei delta da simulazione usa sempre lo stesso `seed` e `n_games` per le due versioni.

## 7. Prestazioni

Obiettivo: 5000 partite × 10 turni in < 5 s su un portatile. Implementazione in Python puro con
strutture semplici (liste di int, niente oggetti per carta nel loop interno). Se > 5 s: profilare
con `cProfile`; come ultima risorsa compilare il loop con `numba` (≥ 0.60) dietro un flag
`[sim] use_numba = false`.

## 8. Test obbligatori

- Mazzo di 99 terre base: keep7_rate = 0 (mai 2–5 terre) → nessun lancio, nessun crash.
- Mazzo 40 terre + 59 carte da cmc 2 incolori: commander_cast_turn mediano ≤ 3 con commander cmc 3.
- Stesso seed → SimStats identiche (test di determinismo).
- Sostituzione di una carta non lanciata mai (cmc 15) con un'altra uguale: delta = 0 esatto.
