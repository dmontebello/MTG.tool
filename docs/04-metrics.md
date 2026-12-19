# 04 — Metriche e formule

Il [paper, §17.2](../motore-deckbuilder/algoritmo/src/mdPaper.md#motore-attuale), riassume i calcoli attuali. I [§§8.9–8.10](../motore-deckbuilder/algoritmo/src/mdPaper.md#continuita) propongono metriche future per la dipendenza dai permanenti e la continuità di gioco.

Tutte le funzioni di questo documento sono **pure**: input = carte del mazzo (già classificate)
+ dati DB letti prima; output = numeri. Nessuna rete, nessuno stato globale.
Le costanti tra `⟨⟩` sono chiavi di `config/default.toml` sezione `[metrics]` con il valore
di default indicato. `clamp(x,a,b)` = limita x in [a,b].

Funzione di saturazione (rendimenti decrescenti), usata ovunque:

```
sat(n, k) = 1 - exp(-n / k)          # n ≥ 0, k > 0; sat(k,k)=0.632, sat(2k,k)=0.865
```

Notazione: `D` = carte del main (99, commander escluso salvo dove detto), `C` = commander/i,
`NL` = carte non-terra di D, `N = 99`, `int(c,r)` = intensità del ruolo r per la carta c (0 se assente).

## 1. Curva (metrics/curve.py)

Su `NL` (con molteplicità):
- `avg_mv` = media di cmc; `median_mv`; `histogram[0..7]` (7 = 7+).
- `peak_mv` = moda dell'istogramma (a parità, il cmc più basso).
- `cheap_count` = #carte con cmc ≤ 1; `top_end_count` = #carte con cmc ≥ 6.
- `curve_label`: `"bassa"` se avg_mv < 2.6, `"bilanciata"` se < 3.4, altrimenti `"alta"`.

## 2. Terre e fonti di colore (metrics/lands.py)

- `land_count` = Σ qty delle carte `LAND`. Carte MDFC con faccia terra: contano ⟨mdfc_land_weight=0.5⟩.
- `basic_count`, `nonbasic_count`, `tapped_land_count` (feature `enters_tapped`),
  `multicolor_land_count` = terre con `land_colors ≥ 2` (le "bicolor"), `utility_land_count` =
  terre non base con almeno un ruolo diverso da LAND.
- **Fonti per colore** `src[col]` per col ∈ identità del commander:
  `src[col] = Σ_c qty × w_src(c)` sulle carte che hanno `col` in `produced_mana`, con
  `w_src = 1.0` terra, ⟨rock_src_weight=0.75⟩ rock con cmc ≤ 2, ⟨rock_src_weight_hi=0.5⟩ rock cmc ≥ 3,
  ⟨dork_src_weight=0.5⟩ dork, 0 altrimenti. Una terra che produce "any color" conta per tutti.
- **Terre raccomandate** (formula di Frank Karsten per 99 carte):
  `L_rec = 31.42 + 3.13 × avg_mv − 0.28 × cheap_ramp_draw`
  dove `cheap_ramp_draw` = #carte con cmc ≤ 2 e ruolo in {RAMP_ROCK, RAMP_DORK, RAMP_LAND, DRAW}.
  Arrotondare a 1 decimale; mostrare anche `land_delta = land_count − L_rec`.

## 3. Probabilità ipergeometriche e castabilità (metrics/castability.py)

```
seen(t) = 7 + t − 1 + ⟨draw_on_turn_one=1⟩    # carte viste entro il turno t (multiplayer: si pesca al T1)
P_atleast(k, K, N, n) = Σ_{i=k..min(K,n)} C(K,i)·C(N−K,n−i) / C(N,n)   # math.comb, esatto
```

- **Requisito colore** di una carta: `pips[col]` = simboli colorati nel mana_cost; ibrido `{W/B}`
  conta 1 per il colore con più fonti; phyrexiano `{B/P}` conta 0.5; `{X}` = 0.
- **Turno obiettivo** `t(c) = max(1, ceil(cmc))`.
- **Castabilità** di una carta c non-terra:
  ```
  P_col(c) = Π_{col: pips>0} P_atleast(ceil(pips[col]), round(src[col]), N, seen(t))
  P_mana(c) = P_atleast(ceil(cmc), round(land_count + ⟨ramp_as_mana=0.5⟩ × n_cheap_ramp), N, seen(t))
  castability(c) = P_col(c) × P_mana(c)
  ```
  `n_cheap_ramp` = #carte RAMP_* con cmc ≤ 2. Per cmc = 0: castability = 1.
- `castability_mean` = media di castability su NL pesata con ⟨cast_weight_by_role⟩
  (default 1.0 per tutti).
- `commander_on_curve` = castability del commander (stessa formula; il commander è sempre
  disponibile, quindi solo P_col × P_mana).
- **Tabella fonti consigliate** (per la UI): per ogni colore e per pips 1..3, il minimo K tale che
  `P_atleast(pips, K, 99, seen(t)) ≥ ⟨color_target=0.90⟩` con t = pips + 1. Mostrare
  `src[col]` vs consigliato.

## 4. Tutor (metrics/tutors.py)

- `tutor_count` = #carte con ruolo TUTOR; `tutor_eff = Σ int(c,TUTOR)`.
- `tutor_quality` = 20 × media(int(c,TUTOR)) (scala 0–20, confrontabile con Commandersalt).
- Lista dei tutor con scope/dest per la UI.

## 5. Interazione e tempi

- Conteggi ed efficaci (`Σ int`) per REMOVAL, BOARD_WIPE, COUNTER, PROTECTION, GRAVEYARD_HATE.
- `instant_ratio` = #carte NL con `is_instant_speed` / #carte NL con ruolo di interazione
  (REMOVAL, BOARD_WIPE, COUNTER, PROTECTION); 0 se denominatore 0.

## 6. Sinergia (metrics/synergy.py)

### 6.1 Sinergia interna (grafo)

Per ogni carta i: vettori `prod_i[m]`, `cons_i[m]` (pesi da `card_mechanic`).

```
s(i,j) = Σ_m ( prod_i[m]·cons_j[m] + prod_j[m]·cons_i[m] )        # simmetrica, s(i,i)=0
s(i,C) moltiplicata per ⟨commander_synergy_mult=2.0⟩ se j è il commander
syn_raw(i) = Σ_{j ∈ D ∪ C, j≠i} s(i,j)
syn_card(i) = sat(syn_raw(i), ⟨syn_k=3.0⟩)                           # 0..1
internal_synergy = media di syn_card su NL
```

Meccaniche `TYPAL:<type>`: create solo per i sottotipi nominati dal commander o da ≥ 3 carte.

### 6.2 Sinergia EDHREC

Per le carte di D presenti in `edhrec_card` del commander (lista qualsiasi, prendere il max
synergy per carta): `edh_syn(c)`; assenti = 0.
`edhrec_synergy = clamp(media(max(0, edh_syn(c))) / ⟨edh_syn_ref=0.30⟩, 0, 1)` su NL.
`avg_inclusion` = media di inclusion (assenti = 0) — mostrata, non usata nel punteggio.

### 6.3 Punteggio

`synergy_score = 100 × (⟨w_internal=0.6⟩ × internal_synergy + ⟨w_edhrec=0.4⟩ × edhrec_synergy)`.

Liste per la UI:
- `hubs` = top 5 carte per syn_raw;
- `orphans` = carte NL con `syn_raw = 0`, `edh_syn ≤ 0` e nessun ruolo in
  {RAMP_*, FAST_MANA, DRAW, TUTOR, REMOVAL, BOARD_WIPE, COUNTER, PROTECTION, RECURSION} → candidati al taglio.

## 7. Drain (metrics/drain.py)

Input: carte con ruolo DRAIN o LIFELOSS_OPP, feature `drain_amount`, `drain_trigger`;
`onboard(c,T)` = probabilità che c sia in gioco al turno T, presa dalla simulazione
(doc 05 §5); senza simulazione: `onboard(c,T) ≈ (seen(T)/N) × castability(c)` se t(c) ≤ T, altrimenti 0.

```
opps(c)   = 3 se "each opponent"/"each player", 1 se "target opponent/player"  (⟨n_opponents=3⟩)
rate(c,T) = ⟨drain.trigger_rate[trigger]⟩ ;  per trigger LIFEGAIN:
            rate = 1 + Σ_{g ∈ LIFEGAIN repeatable, g≠c} onboard(g,T) × trigger_rate(g)
drain_round(T) = Σ_{c repeatable} onboard(c,T) × drain_amount(c) × opps(c) × rate(c,T)
drain_oneshot(T) = Σ_{c ONESHOT, t(c) ≤ T} onboard(c,T) × drain_amount(c) × opps(c)
cum_per_opp(T) = (Σ_{t=1..T} drain_round(t) + drain_oneshot(T)) / ⟨n_opponents⟩
turns_to_kill = min T ≤ 20 con cum_per_opp(T) ≥ 40, altrimenti None (">20")
```

Output: `drain_round` a T=4,6,8; `cum_per_opp` a T=6,8,10; `turns_to_kill`; lista delle fonti
ordinate per contributo a T=8. `drain_score = clamp(cum_per_opp(8) / 40, 0, 1)`.

## 8. Combo (metrics/combos.py)

Insieme S = oracle_id di D ∪ C.
- `combos_complete` = varianti con tutti i `combo_card` ∈ S.
- `combos_near` = varianti con esattamente 1 pezzo mancante, **filtrate per identità di colore**
  (il pezzo mancante e `combo.identity` ⊆ identità del commander) e legali in Commander.
  Deduplicare per pezzo mancante (tenere la variante con `popularity` più alta).
  Nel report: conteggio totale + le prime ⟨report.near_combos_top=10⟩ ordinate per
  `popularity` decrescente, poi prezzo crescente del pezzo mancante.
- Anche `combos_complete` va filtrato per identità (difesa in profondità).
- Per ogni combo completa: `pieces`, `total_cmc`, `produces`, `bracket_tag`.
- `two_card_combos` = complete con n_cards == 2 (il commander conta come pezzo).
- `early_two_card` = two_card con `total_cmc ≤ ⟨early_combo_cmc=6⟩` oppure bracket_tag in {S,R}.
- `combo_score`: 1.0 se esiste una two_card; 0.75 se esiste una combo ≤ 3 pezzi; 0.5 se esiste
  una combo qualsiasi; 0.25 se solo near; 0 altrimenti.
- `combo_access = combo_score × (0.6 + 0.4 × sat(tutor_eff, 4))`.

## 9. Pilastri (metrics/pillars.py)

Conteggio efficace di un ruolo, pesato per castabilità (una carta poco lanciabile conta meno):

```
eff(r) = Σ_{c ∈ D} qty × int(c,r) × castability(c)^⟨cast_exp=0.5⟩     # terre: castability=1
eff(RAMP) = eff(RAMP_ROCK) + eff(RAMP_DORK) + eff(RAMP_LAND) + 0.5 × eff(RAMP_RITUAL)
```

Valori in 0–100 (100 = riferimento "molto buono"). Pesi interni configurabili in `[pillars.*]`.

**Consistency**
```
land_ok    = clamp(1 − |land_count − L_rec| / 6, 0, 1)
keep_rate  = SimStats.keep7_rate         (senza sim: 0.85)
land_drops = SimStats.p_land_drops_t4    (senza sim: P_atleast(4, land_count, 99, seen(4)))
theme_red  = sat(n_on_theme, 15)         # n_on_theme da doc 03 §7.6
Consistency = 100 × (0.25·sat(tutor_eff,4) + 0.25·sat(eff(DRAW),8) + 0.15·land_ok
                     + 0.10·keep_rate + 0.10·land_drops + 0.15·theme_red)
```

**Efficiency**
```
curve_score = clamp((4.2 − avg_mv) / 2.2, 0, 1)
tapped_pen  = 1 − 0.3 × tapped_land_count / max(1, land_count)
Efficiency  = 100 × (0.30·curve_score·tapped_pen + 0.25·sat(eff(RAMP),8)
                     + 0.15·sat(eff(FAST_MANA),2) + 0.30·castability_mean)
```

**Interaction**
```
Interaction = 100 × (0.40·sat(eff(REMOVAL),8) + 0.20·sat(eff(BOARD_WIPE),2.5)
                     + 0.15·sat(eff(COUNTER),4) + 0.15·sat(eff(PROTECTION),4)
                     + 0.10·instant_ratio)
```

**Win** (capacità di chiudere)
```
Win = 100 × (0.35·combo_access + 0.25·sat(eff(FINISHER),5)
             + 0.25·drain_score + 0.15·synergy_score/100)
```

## 10. Power level, driver, tetti (metrics/power.py)

```
base = 10 × (0.30·Consistency + 0.30·Efficiency + 0.15·Interaction + 0.25·Win) / 100
power = clamp(base + Σ delta(driver boost/penalty), 1, 10), poi applicare cap/floor in ordine:
   prima i floor (power = max(power, floor)), poi i cap (power = min(power, cap)).
Arrotondare a 1 decimale.
```

Pesi pilastri in `[power.weights]`. Driver = regole valutate in ordine; ognuna produce un
`Driver(code, label_it, kind, delta|limit, severity, cards)` se la condizione è vera.
`severity`: "Major" se |delta| ≥ 0.5 o è un cap/floor che cambia il punteggio di ≥ 0.5;
"Notable" se ≥ 0.2; "Minor" altrimenti.

Driver iniziali (`config/drivers.toml`, stessi campi):

| code | kind | condizione | effetto | label_it |
|---|---|---|---|---|
| GC_DENSITY | boost | gc_count ≥ 1 | +min(0.9, 0.15×gc_count) | "Game Changer nel mazzo" |
| FAST_MANA_PKG | boost | count(FAST_MANA) ≥ 3 | +0.4 | "Pacchetto fast mana" |
| TUTORED_COMBO | boost | two_card_combos ≥ 1 e tutor_count ≥ 3 | +0.6 | "Combo cercabile con i tutor" |
| LEAN_CURVE | boost | avg_mv ≤ 2.6 e eff(RAMP) ≥ 10 | +0.3 | "Curva bassa con molto ramp" |
| COHESIVE | boost | synergy_score ≥ 70 | +0.3 | "Sinergia coesa" |
| LAND_MISMATCH | penalty | \|land_delta\| > 3 | −0.4 | "Numero di terre lontano dal consigliato" |
| CASTABILITY_LOW | penalty | castability_mean < 0.75 | −0.5 | "Base di mana insufficiente per i colori" |
| LOW_INTERACTION | penalty | eff(REMOVAL)+eff(BOARD_WIPE) < 5 | −0.3 | "Poca interazione" |
| NO_CLOSER | penalty | combo_score = 0 e eff(FINISHER) < 2 e drain_score < 0.3 | −0.5 | "Nessun modo chiaro di chiudere" |
| CAP_SLOW_FAIR | cap | combo_score = 0 e count(FAST_MANA) = 0 e tutor_count < 2 | max 7.0 | "Niente combo, fast mana o tutor" |
| CAP_PRECON | cap | gc_count = 0 e count(FAST_MANA) = 0 e avg_mv > 3.3 | max 6.0 | "Profilo da precon" |
| CAP_SYNERGY_NO_WIN | cap | synergy_score ≥ 70 e Win < 30 | max 6.5 | "Molta sinergia, nessuna chiusura" |
| FLOOR_EARLY_COMBO | floor | early_two_card ≥ 1 | min 7.0 | "Combo a 2 carte veloce" |

Driver con `cards` = carte che hanno attivato la regola (per la UI).

## 11. Bracket (metrics/bracket.py)

Regole Wizards (stima, non verdetto):
```
gc = gc_count; mld = count(MASS_LAND_DENIAL); xt = count(EXTRA_TURN)
if mld ≥ 1 or gc ≥ 4 or early_two_card ≥ 1:  bracket = 4
elif gc ≥ 1 or two_card_combos ≥ 1 or xt ≥ 2: bracket = 3
else: bracket = 2
```
Bracket 1 e 5 non si stimano (l'utente può impostarli). Se in `deck_combo_cache` c'è la stima
di Commander Spellbook, mostrarla accanto ("Spellbook: N").

## 12. Strutture di output (domain/models.py)

```python
@dataclass(frozen=True, slots=True)
class Driver:
    code: str; label_it: str; kind: Literal["boost","penalty","cap","floor"]
    value: float          # delta per boost/penalty, limite per cap/floor
    applied_delta: float  # variazione effettiva sul punteggio finale
    severity: Literal["Major","Notable","Minor"]; cards: tuple[str, ...]

@dataclass(frozen=True, slots=True)
class Stats:
    algo_version: str
    curve: dict; lands: dict; colors: dict; castability: dict
    tutors: dict; interaction: dict; synergy: dict; drain: dict; combos: dict
    pillars: dict[str, float]          # Consistency, Efficiency, Interaction, Win
    power_base: float; power: float; drivers: tuple[Driver, ...]
    bracket: int; bracket_spellbook: int | None
    theme: dict                        # primary, secondary, scores
    price_total_cents: int; price_missing: tuple[str, ...]
    salt_total: float | None           # Σ salt, solo informativo
```

`SimStats` è definito in doc 05 §5. Serializzazione JSON con `dataclasses.asdict`.
`algo_version = "metrics-1.0"`: incrementare quando cambia una formula.

## 13. Valore marginale Δ (metrics/marginal.py)

Per ogni carta c del main (non commander):
```
D' = D senza c  (se c è una terra: sostituita da una base del colore con meno fonti rispetto al consigliato)
Δ_power(c)   = power(D) − power(D')
Δ_pillar(c)  = pillar(D) − pillar(D')   per ogni pilastro
```
Per evitare di rilanciare la simulazione: in D' riusare `SimStats` di D (keep_rate, land_drops,
onboard); tutto il resto si ricalcola. Complessità: 99 valutazioni deterministiche, obiettivo < 2 s.
Ordinamento (rev. 2026-12-12): per `Δ_base` crescente (power **prima** di cap e floor), a parità per
`Σ Δ_pillar` crescente. Motivo: con un floor attivo (es. combo veloce → minimo 7.0) `Δ_power` è 0 per
quasi tutte le carte e la classifica non dice nulla. Mostrare comunque `Δ_power`.
Invariante da verificare a mano: togliere una carta NON-ramp con cmc > avg_mv non deve **abbassare**
Efficiency (la curva migliora, la castabilità media non peggiora). Se succede è un bug (es. N o
land_count ricalcolati in modo incoerente in D').

## 14. Delta tra versioni (metrics/report.py)

Per ogni metrica numerica m: `delta = m(v_new) − m(v_old)`; direzione:
`↑` se delta > soglia, `↓` se < −soglia, `=` altrimenti. Soglie in `[report.thresholds]`:
pilastri 2.0, power 0.1, avg_mv 0.05, castability_mean 0.01, prezzi 100 centesimi, altro 0.
Per ogni metrica è definito se "più alto è meglio" (`higher_is_better`: true per pilastri,
power, synergy, castability; false per avg_mv, prezzo, salt) → colore verde/rosso.

## 15. Taratura contro Commandersalt (tools/calibrate.py)

Input CSV `calibration.csv`: `deck_name,version,cs_power,cs_consistency,cs_efficiency,cs_interaction,cs_win`
(valori copiati a mano da Commandersalt incollando la stessa lista).
1. Per ogni riga calcolare i pilastri del tool.
2. Pesi del power: risolvere `cs_power ≈ 10 × Σ w_p × pillar_p / 100` con minimi quadrati
   (`numpy.linalg.lstsq`), poi pesi negativi → 0 e rinormalizzare a somma 1.
3. Stampare MAE e correlazione di Pearson per power e per ogni pilastro (i pilastri di
   Commandersalt hanno riferimenti diversi: 100/100/140/200 → confrontare la correlazione, non il valore).
4. Scrivere i pesi proposti in `config/calibrated.toml` (non sovrascrivere `default.toml`).
Minimo consigliato: 15 mazzi diversi, idealmente coppie "stesso mazzo ± una carta" per isolare gli effetti.

Rev. 2026-12-13 (G2, dettagli operativi):
- Cartella `calibration/` versionata: `calibration.csv` + `decks/<deck_name>.txt` (liste nel formato di
  import, doc 07 §2). Colonne CSV: `deck_name,list_file,cs_power,cs_consistency,cs_efficiency,
  cs_interaction,cs_win,cs_bracket,note` (`cs_bracket` e `note` facoltativi; righe con `#` ignorate).
- `uv run python tools/calibrate.py [--csv calibration/calibration.csv] [--sims 2000]` lavora su una COPIA
  temporanea del DB (mai sul DB utente): importa ogni lista, calcola stats complete con simulazione
  (seed fisso), poi butta la copia. Carte non riconosciute: elenco a video, riga esclusa se > 2.
- Output: tabella per mazzo (tool vs CS per power e pilastri, scarti), MAE e Pearson per power e per ogni
  pilastro, pesi del power proposti (con e senza la calibrazione) e MAE prima/dopo; inoltre per ogni
  pilastro la retta `cs ≈ a + b × tool` (solo diagnostica). Scrive `config/calibrated.toml` (solo le chiavi
  dei pesi in `[power]`/`[pillars]` effettivamente usate da `metrics/power.py`) e `calibration/report.md`.
- Applicazione: SOLO manuale, copiando le chiavi in `%APPDATA%\MTGtool\config.override.toml` (doc 11 §3);
  nessun caricamento automatico di `calibrated.toml`.
- Pavimenti/tetti (doc 04 §10) restano fuori dal fit: si fitta il power *base* (prima di floor/cap) contro
  `cs_power` solo per i mazzi in cui CS non è palesemente su un floor (riga con `note` contenente `floor`
  esclusa dal fit, ma riportata).
- Test: CSV sintetico di 6 mazzi della fixture con valori CS generati da pesi noti → i pesi stimati
  coincidono entro 0,02.

## 16. Rev. S04 — Obiettivi (metrics/goals.py, bozza 2026-12-15)

Un **traguardo** è una metrica del registro più una fascia `[min, max]` (uno dei due estremi può
mancare, non entrambi). I traguardi e i **playstyle** (tag, doc 06 §8) sono scelti dall'utente
(AGENTS.md regola 9): il tool li legge, li valuta e li mostra, non li imposta mai. Nulla qui cambia le
formule dei §1–§15: `algo_version` resta `metrics-1.0` e `Stats` non cambia (il registro legge i campi
già presenti; `draw_count` e `ramp_count` si calcolano dalle carte, vedi sotto).

### 16.1 Registro delle metriche

`metrics/goals.py` espone `REGISTRY: dict[str, GoalMetric]` (dataclass `frozen=True, slots=True`) e le
funzioni pure `metric_value(key, stats, sim, entries) -> float | None`, `goal_score(metric, value,
lo, hi, width) -> float` e `goal_status(...)`. Un valore `None` = non calcolabile (semaforo grigio).
Le ampiezze di riferimento sono in `config/default.toml` `[goals.reference]` (AGENTS.md regola 3), non
nel codice.

| chiave | nome italiano | unità | direzione | dove si legge | serve la sim | ampiezza rif. | Liesa (fixture) |
|---|---|---|---|---|---|---|---|
| `drain_per_turn` | Drain per turno | PV persi dal tavolo per giro | più è meglio | `Stats.drain["drain_round"][T]` con T = ⟨metrics.drain_score_turn=8⟩ (§7) | no (usa `onboard` se c'è, §7) | 3,0 | 2,2 |
| `commander_by_t4` | «<Comandante>» in campo entro T4 | probabilità (0–1, mostrata in %) | più è meglio | `SimStats.commander_cast_turn["p_by_turn"][4]` | sì | 0,30 | 42% |
| `commander_turn_mean` | Turno medio del comandante | turno | meno è meglio | `SimStats.commander_cast_turn["mean"]` (`None` se mai lanciato) | sì | 1,5 | 5,0 |
| `combo_by_t8` | Combo assemblata entro T8 | probabilità | più è meglio | `SimStats.p_combo_by_turn[8]` | sì | 0,30 | 24% |
| `removal_count` | Rimozioni | carte | più è meglio | `Stats.interaction["counts"]["REMOVAL"] + ["BOARD_WIPE"]` | no | 4 | 11 |
| `draw_count` | Pescate | carte | più è meglio | non-terre con ruolo DRAW (intensità > 0), per copia | no | 4 | — |
| `ramp_count` | Ramp | carte | più è meglio | non-terre con almeno uno fra RAMP_ROCK, RAMP_DORK, RAMP_LAND (intensità > 0), per copia; rituali e FAST_MANA esclusi | no | 4 | — |
| `lands` | Terre | carte | fascia | `Stats.lands["land_count"]` | no | 4 | 32 |
| `avg_mv` | Costo medio | valore di mana | fascia | `Stats.curve["avg_mv"]` | no | 0,5 | 3,25 |
| `price_total` | Prezzo totale | € | meno è meglio | `Stats.price_total_cents / 100` | no | 100 | 140,50 |
| `bracket` | Bracket massimo | bracket | meno è meglio | `Stats.bracket` (stima, §11) | no | 1 | 4 |

`draw_count` e `ramp_count` contano come `Stats.interaction["counts"]`: carte non-terra con intensità del
ruolo > 0, sommando le copie. La probabilità è conservata in 0–1; la GUI e la CLI la mostrano in
percentuale e il traguardo si scrive in percentuale (`commander_by_t4:70:` = almeno 70%).

Se una metrica richiede la simulazione e la versione non ne ha una salvata, `metric_value` dà `None`:
il semaforo è grigio e il traguardo non entra in nessun conteggio. Anche `commander_turn_mean` è `None`
se il comandante non viene mai lanciato nelle partite simulate.

### 16.2 Punteggio di un traguardo

La direzione dice da che parte la fascia dà punti. Con `w` = ampiezza di riferimento della metrica:

```
più è meglio:   x ≥ min        → 1          (sopra max NON si guadagna nulla, ma non si perde:
                                             drain oltre 9 vale 1 come a 9)
                x <  min       → max(0, 1 − (min − x) / w)
meno è meglio:  x ≤ max        → 1          (sotto min vale 1)
                x >  max       → max(0, 1 − (x − max) / w)
fascia:         min ≤ x ≤ max  → 1
                x <  min       → max(0, 1 − (min − x) / w)
                x >  max       → max(0, 1 − (x − max) / w)
```

Se manca un estremo la fascia è aperta da quel lato (nessuna penalità da quel lato). Il punteggio è in
`[0, 1]`. **Stato**: `ok` (blu nella GUI) se il punteggio è 1; `off` (arancio) se < 1; `unknown` (grigio)
se il valore è `None`. Nel codice e nei servizi lo stato si chiama `ok`/`off`/`unknown`: i nomi dei
colori sono solo della GUI (la tavola usa blu e arancio, non verde).

Nota: il testo del task dice che oltre il «max» una metrica non dà più punti. Vale per le metriche «più è
meglio»; per quelle «meno è meglio» (prezzo, bracket, turno medio) il «max» è un limite e superarlo costa
(altrimenti «prezzo massimo 150 €» non servirebbe a nulla). Vedi OPEN_QUESTIONS (S04, a).

### 16.3 Dati e servizi

- Migrazione `006_deck_goals.sql`: `deck_goal(deck_id INTEGER PRIMARY KEY REFERENCES deck, playstyles
  TEXT NOT NULL DEFAULT '[]', goals TEXT NOT NULL DEFAULT '[]', updated_at TEXT NOT NULL)`. Gli obiettivi
  sono del mazzo, non della versione; nessun mazzo ha obiettivi finché l'utente non li salva.
- `playstyles`: elenco JSON di chiavi di tag (`["drain", "aristocrats"]`); `goals`: elenco JSON di
  `{"metric": "drain_per_turn", "min": 6.0, "max": 9.0}` (`min`/`max` possono essere `null`, ma non
  entrambi). Chiavi di metrica o di tag sconosciute: errore di servizio.
- `services/goals.py`: `get(session, name) -> DeckGoals`, `set(session, name, playstyles, goals)`,
  `evaluate(session, name, version) -> list[GoalStatus]` con `GoalStatus(metric, label, value, lo, hi,
  score, state)`; `proposed_playstyles(session, name) -> list[str]` (tag coerenti col tema rilevato,
  §«Mappa tema→tag» di doc 06 §8; solo da MOSTRARE).
- `evaluate` usa le `Stats` e la `SimStats` salvate di quella versione; se la sim non c'è le metriche che
  la richiedono sono grigie (non la lancia). Nessuna delle funzioni crea o salva versioni (regola 9).
- CLI: `deck goals NAME` (mostra tag, traguardi, valori e stati), `deck goals NAME --set-playstyle
  Drain,Aristocratici` (sostituisce l'elenco; `--set-playstyle ""` lo svuota), `--goal
  drain_per_turn:6:9` (aggiunge o sostituisce; un estremo vuoto = aperto, es. `price_total::150`),
  `--remove-goal drain_per_turn`. Attivare un tag da CLI NON aggiunge i suoi traguardi di partenza: li
  aggiunge solo chi li scrive (il dialogo della GUI li propone, vedi doc 11 §5).

### 16.4 Config proposta (`config/default.toml`)

```toml
[goals.reference]            # ampiezza_rif per metrica (§16.2): quanto «lontano» azzera il punteggio
drain_per_turn = 3.0
commander_by_t4 = 0.30
commander_turn_mean = 1.5
combo_by_t8 = 0.30
removal_count = 4
draw_count = 4
ramp_count = 4
lands = 4
avg_mv = 0.5
price_total = 100
bracket = 1
```

(`opt.w_goals`, `goals.pillar_weight_min/max` e `playstyles.toml` sono in doc 06 §8.)

### 16.5 Test (Liesa)

- Il registro dà i valori di Liesa della tabella (terre 32, rimozioni 11, bracket 4, costo medio 3,25,
  prezzo 140,50 €; i valori da sim con la sim salvata).
- Punteggio: drain 6–9 con valore 7 → 1; 4,5 → 0,5 (ampiezza 3); 9,0 → 1; 12 → 1 (sopra il max, «più è
  meglio»); prezzo ≤ 150 con 175 → 0,75; terre 34–37 con 32 → 0,5 e con 39 → 0,5; valore `None` → grigio.
- `goals.set`/`goals.get` salvano e rileggono; una chiave sconosciuta o una fascia senza estremi è un
  errore; `goals.set` non crea versioni; nessun tag è attivo senza che l'utente lo salvi.
