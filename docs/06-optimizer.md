# 06 — Ottimizzatore a budget (optimize/)

Il [paper, §§11.1–11.2](../motore-deckbuilder/algoritmo/src/mdPaper.md#raccomandazioni), è il riferimento per le future modalità di ricerca e la verifica dei consigli individuali e di gruppo. Il [§17.2](../motore-deckbuilder/algoritmo/src/mdPaper.md#motore-attuale) documenta la differenza rispetto ai delta attuali.

Comando: `mtgtool optimize <deck> --budget 200 [--max-changes 15] [--keep-theme] [--from-version N]`.
Output: una **proposta** (nuova DeckVersion non ancora salvata) + report dei delta. L'utente
conferma con `--apply` o `mtgtool deck accept <deck> <proposal_id>`.

> **Rev. 2026-12-13 (Fase S) — sostituisce le righe sopra e la parte "accept/discard" di §6.**
> Principio (AGENTS.md regola 9): il tool suggerisce, l'utente costruisce. L'ottimizzatore NON produce
> una versione da accettare ma un **insieme di suggerimenti** (§6bis). `--apply` e `deck accept` sono
> rimossi. Il calcolo (§2–§5) resta identico: cambia solo l'output.

Il problema "vero" (massimizzare il power level) non è lineare. Si risolve in due fasi:
1. **CP-SAT** su un modello lineare approssimato → buona soluzione ammissibile;
2. **Ricerca locale** con le metriche vere (doc 04) → rifinitura.

## 1. Input

- Versione di partenza `V0`, commander `C`, identità di colore `I`.
- `B` = budget totale in centesimi (comprende il commander, che non si può cambiare).
- `max_changes` (default 20): numero massimo di carte tolte (= aggiunte).
- `locked`: carte con `locked = 1` (sempre dentro); `banned_user`: lista in
  `config/user_exclude.txt` (mai dentro).
- Tema primario `θ` (doc 03 §7), se `--keep-theme` (default ON).

Rev. 2026-12-14 (T05) — modalità di budget (`--budget-mode`, GUI "Tipo di budget"):
- `total` (predefinita): costo dell'intero mazzo ≤ B (vincolo (2) come sopra);
- `spend`: Σ prezzo delle carte non in V0 + copie di base oltre quelle di V0 ≤ B (vincolo (2'));
- `net`: (carte nuove − carte tolte) ≤ B, implementato come `total` con B' = prezzo(V0) + B.
`--replace CARTA` (ripetibile): x_c = 0 per quelle carte di V0 (non rilassabile; vietato su carte
bloccate). Esempio "cosa metto al posto di Esper Sentinel con il suo valore":
`optimize liesa --budget-mode net --budget 0 --replace "Esper Sentinel"`.

## 2. Pool di candidati (optimize/candidates.py)

Unione, filtrata per `legal_commander`, `color_identity ⊆ I`, prezzo noto:
1. tutte le carte di `V0`;
2. carte in `edhrec_card` del commander con `inclusion ≥ ⟨opt.min_inclusion=0.03⟩`;
3. carte in `edhrec_theme_card` dei temi primario e secondari con `inclusion ≥ 0.05`;
4. per ogni ruolo in {RAMP_ROCK, RAMP_LAND, DRAW, TUTOR, REMOVAL, BOARD_WIPE, PROTECTION}:
   le ⟨opt.per_role_extra=40⟩ carte con intensità più alta e prezzo ≤ ⟨opt.cheap_cents=300⟩;
5. terre: tutte le terre non base nel colore `I` con prezzo ≤ B/20, più le base dei colori di I.
Escludere `banned_user`. Limitare il pool a ⟨opt.max_pool=1500⟩ carte (ordinando per valore v_c §3).

## 3. Valore lineare approssimato di una carta (v_c)

Calcolato UNA volta sul contesto di V0 (non cambia durante CP-SAT):

```
role_part(c)  = Σ_r ⟨opt.role_weight[r]⟩ × int(c,r) × castability_V0(c)^0.5
edh_part(c)   = ⟨opt.w_incl=2.0⟩ × inclusion(c) + ⟨opt.w_syn=3.0⟩ × max(0, edh_syn(c))
theme_part(c) = ⟨opt.w_theme=2.0⟩ × [is_on_theme(c)]   (con temi scelti, doc 03 §7.7: sul tema per almeno uno di essi)
syn_part(c)   = ⟨opt.w_internal=1.5⟩ × syn_card_V0(c)        # sinergia interna rispetto a V0
gc_part(c)    = ⟨opt.w_gc=0.5⟩ × [is_game_changer(c)]
v_c = role_part + edh_part + theme_part + syn_part + gc_part
```

`role_weight` default: FAST_MANA 3, TUTOR 2, DRAW 1.5, RAMP_* 1.5, REMOVAL 1.5,
BOARD_WIPE 1.5, COUNTER 1, PROTECTION 1, FINISHER 2, DRAIN 1.5, altri 0.5.

**Terre (rev. 2026-12-13, O2).** Le terre NON usano la formula sopra: le "gain 1 life" (Blighted Steppe,
terre tematiche di set) risultavano on-theme per LIFEGAIN e battevano sempre le base (v = 0), così il
modello sceglieva terre tappate qualunque. Per ogni terra (base comprese):
```
v_land(c) = ⟨opt.land.base=1.0⟩
          + ⟨opt.land.w_fix=0.8⟩ × max(0, n_colori_prodotti_in_I(c) − 1)
          − ⟨opt.land.w_tapped=0.6⟩ × enters_tapped(c)            # 0 se entra stappata a condizione (check/fast/shock)
          + Σ_{r ≠ LAND, int(c,r) ≥ ⟨opt.land.role_min=0.6⟩} ⟨opt.role_weight[r]⟩ × int(c,r)
          + edh_part(c)
```
Niente `theme_part` né `syn_part` per le terre.

**Rev. 2026-12-13 (O6, dopo la verifica O5).** Con la formula sopra le non base senza vantaggi reali
(Evolving Wilds, Terramorphic Expanse, Exotic Orchard) battevano le base solo per `edh_part` (le base
non ce l'hanno) e il cambio di una base non costava nulla: con 150 € la proposta toglieva 16 base per
19 non base economiche e la Consistency scendeva sotto V0. Correzioni:
1. Niente `edh_part` per le terre: al suo posto `+ ⟨opt.land.w_incl=0.5⟩ × inclusion(c)` SOLO se la terra
   ha già un vantaggio (`n_colori_prodotti_in_I ≥ 2` oppure un ruolo ≥ `role_min`).
2. Non base: `− ⟨opt.land.nonbasic_penalty=0.1⟩` (odio per le non base, nessun vantaggio = peggio di una base).
3. Fetch di base: una terra che cerca una terra base e la mette sul campo conta come produttrice dei colori
   che può cercare (`basic land card` generico = tutti i colori di I; tipi nominati = quei colori) e come
   `enters_tapped = 1` se la terra cercata entra tappata (Evolving Wilds, Terramorphic Expanse; non Fabled
   Passage, condizionata, né le fetch che pagano vita).
4. `w_tapped` passa a 0.7. Effetto voluto: duale tappata o fetch tappata = 1.0 + 0.8 − 0.7 − 0.1 = 1.0 = base (corretto 2026-12-13: pareggio,
   decide la penalità di cambio `d_b`, quindi la base resta);
   duale stappata (shock, check, fetch) = 1.7; Urborg/Cabal Coffers restano sopra per il ruolo.
5. Cambio delle base nel modello: variabili `d_b ≥ y_b⁰ − y_b`, `d_b ≥ 0` (y_b⁰ = copie in V0) e
   nell'obiettivo `− opt.change_penalty × Σ_b d_b`. Le base NON entrano in `max_changes` (vincolo 4).
   Il report elenca le base tolte/aggiunte. Una terra con un ruolo forte (es. Urborg, Cabal
Coffers, Bojuka Bog) resta preferibile; una base vale `opt.land.base`, quindi una non base tappata e
monocolore vale MENO di una base.

## 4. Modello (optimize/model.py)

Rev. 2026-12-12: il modello è un MIP lineare risolto tramite l'interfaccia `optimize/solver.py`
(doc 11 §8). Backend predefinito **HiGHS** (`highspy`), OR-Tools CP-SAT opzionale. Dove sotto si legge
"CP-SAT" intendere "il solver configurato"; i parametri `num_search_workers` valgono solo per OR-Tools,
con HiGHS usare `threads=1`.

Variabili:
- `x_c ∈ {0,1}` per ogni carta non base del pool;
- `y_b ∈ {0..40}` intero per ogni terra base b dei colori di I.

Costanti intere: `p_c` = prezzo in centesimi; `V_c = round(1000 × v_c)` (CP-SAT vuole interi).

Vincoli:
```
(1) Σ x_c + Σ y_b = 99                                    # 99 carte nel main
(2) Σ p_c x_c + Σ p_b y_b ≤ B − p_commander               # budget
(3) x_c = 1 per c ∈ locked;  x_c = 0 per c ∈ banned_user
(4) Σ_{c ∈ V0 non base} (1 − x_c) ≤ max_changes            # stabilità
(5) Terre: L_min ≤ Σ_{c LAND} x_c + Σ y_b ≤ L_max
        con L_min = min(L0, floor(L_rec_V0) − 1), L_max = max(L0, ceil(L_rec_V0) + 1),
        L0 = terre di V0 (rev. 2026-12-13, O1: "non peggiorare", come le quote; prima la finestra
        37–40 obbligava a +5 terre un mazzo a 32 terre e molto ramp). `--lands N` forza L_min = L_max = N.
(6) Quote per ruolo r con quota (q_min_r, q_max_r) in [opt.quota.<ROLE>]:
        q_min_r ≤ Σ_c round(10 × int(c,r)) x_c / 10 ≤ q_max_r
    (implementare moltiplicando per 10: Σ round(10·int) x_c ≥ 10·q_min)
    default: RAMP_* totale [10, 16], DRAW [8, 15], REMOVAL [6, 12], BOARD_WIPE [2, 5],
             TUTOR [0, 10], PROTECTION [2, 8], FINISHER [2, 8]
    se V0 è già sotto la quota minima, usare q_min = min(q_min, valore V0) (non peggiorare);
    simmetrico (rev. 2026-12-13, O1): se V0 è già sopra la quota massima, q_max = max(q_max, valore V0).
    Le quote massime servono a non AUMENTARE un ruolo oltre il sensato, non a obbligare a tagliare
    (con FINISHER [2, 8] e V0 = 10,6 il modello toglieva 4 drain da pochi centesimi senza motivo).
(7) Tema (se --keep-theme): Σ_{c on theme} x_c ≥ ⌈⟨opt.theme_keep=0.9⟩ × n_on_theme(V0)⌉
(8) Fonti colore: per ogni colore col ∈ I:
        Σ_{c land/rock con col} round(10·w_src(c)) x_c + Σ_{b di col} 10·y_b ≥ 10 × src_min(col)
    con src_min(col) = fonti consigliate (doc 04 §3) per il massimo numero di pips di col nel mazzo V0
(10) Combo (rev. 2026-12-12): sia K0 l'insieme delle combo complete di V0 con n_cards ≤ 3.
        Per ogni k ∈ K0 una variabile z_k ∈ {0,1} con z_k ≤ x_c per ogni pezzo c di k
        (il commander conta come sempre presente). Se K0 non è vuoto: Σ_k z_k ≥ 1.
        Nell'obiettivo: + ⟨opt.w_combo_kept=3000⟩ × Σ_k z_k.
        Rilassabile (ultimo, dopo (4)); con `--allow-break-combo` il vincolo Σ z_k ≥ 1 non si applica
        (resta il bonus). Il report deve dire esplicitamente "combo mantenute: …" o "combo perse: …".
(9) Bracket (opzionale --max-bracket K): se K ≤ 3: Σ_{GC} x_c ≤ 3; x_c = 0 per MASS_LAND_DENIAL;
        se K ≤ 2: Σ_{GC} x_c = 0, Σ EXTRA_TURN x_c ≤ 1
```

Obiettivo:
```
maximize  Σ V_c x_c − ⟨opt.change_penalty=200⟩ × Σ_{c ∈ V0} (1 − x_c)
```
(la penalità evita cambi inutili a parità di valore).

Solver: `solver.parameters.max_time_in_seconds = ⟨opt.time_limit_s=20⟩`,
`num_search_workers = 8`, `random_seed = sim.seed`. Se `INFEASIBLE`: rilassare in ordine
(7) → (6) → (8) → (4) aumentando max_changes di 10 → (10), riprovare, e riportare all'utente quale
vincolo è stato rilassato. Se ancora infeasible: errore "Budget insufficiente: minimo stimato X €"
calcolato come costo minimo con solo vincoli (1)(3)(5)(8).

## 5. Ricerca locale con metriche vere (optimize/local_search.py)

Partendo dalla soluzione CP-SAT `S0`:
```
best = S0; best_score = objective(best)
repeat until no improvement or ⟨opt.ls_max_iter=200⟩ iterations:
    out_candidates = 15 carte non locked di best con Δ_power più basso (doc 04 §13)
    in_candidates  = 30 carte del pool fuori da best con v_c più alto e
                     prezzo ≤ budget_residuo + prezzo(out)
    per ogni coppia (out, in) [max 450]:
        S' = best − out + in
        if violates ANY constraint of the final CP-SAT model, nella forma effettivamente usata
           (dopo gli eventuali rilassamenti): (1)(2)(3)(4)(5)(6)(7)(8)(9)(10): skip
        # (4) max_changes incluso: rev. 2026-12-12, prima mancava e la proposta faceva 31 cambi con limite 20
        score' = objective(S')
    prendi la coppia con score' più alto; se score' > best_score + ε: accetta
objective(S) = power(S) (doc 04, senza ri-simulazione: riusa SimStats di V0)
              + ⟨opt.ls_w_pillars=0.02⟩ × Σ pillars(S)
              − ⟨opt.ls_w_changes=0.05⟩ × changes(S, V0)
ε = 0.01
```
Alla fine: simulazione completa (doc 05) della proposta con lo stesso seed di V0.

Limite di tempo della ricerca locale: ⟨opt.ls_time_limit_s=15⟩ secondi totali (oltre si ferma e
tiene il migliore trovato). Ogni iterazione valuta le coppie in ordine di v_c e si interrompe alla
prima coppia che migliora l'obiettivo di almeno ε×5 (first-improvement), invece di provarle tutte.

## 6. Output della proposta

```
Proposta #<id> per "<deck>" (budget 200 € → spesa 198,40 €, risparmio 87,10 €)
Esce (12)                    | Entra (12)                 | Motivo
Mana Crypt      78,00 €      | Arcane Signet   0,90 €     | ramp: stesso ruolo, −77,10 €
...
Delta: Power 7.4 → 6.9 ↓  Consistency 72 → 70 ↓  Efficiency 81 → 74 ↓  ...
Vincoli rilassati: nessuno
```

"Motivo" = ruolo condiviso con intensità maggiore tra `out` e `in` + differenza di prezzo; se la
carta entra per tema: "tema <θ>".

Rev. 2026-12-13 (O4): le uscite e le entrate sono una scelta d'insieme del solver, non sostituzioni
1:1. Il report (CLI e GUI) affianca `out`/`in` SOLO se condividono un ruolo con intensità ≥ 0.5 in
entrambe (abbinamento greedy per intensità, poi prezzo); le carte rimaste vanno in due elenchi separati
"Altre uscite" / "Altre entrate", ognuna con il motivo proprio:
- uscita: `budget` (prezzo > quota media disponibile), `quota <ruolo>`, `terre`, `valore basso (v=…)`;
- entrata: ruolo principale, `tema <θ>`, `terre`, `fonti <colore>`.
Intestazione della tabella: "Esce / Entra (abbinamento indicativo)". La proposta si salva in tabella temporanea `proposal`
(stessa struttura di deck_version_card + JSON del report) fino ad accept/discard.

## 6bis. Suggerimenti (rev. 2026-12-13, Fase S)

L'esito del solver + ricerca locale (insieme S*) si scompone in **suggerimenti numerati** 1..n:
- **scambio** `esce X → entra Y` per ogni coppia dell'abbinamento indicativo di §6 (ruolo condiviso ≥ 0.5);
- **uscita** singola e **entrata** singola per le carte rimaste fuori dalle coppie;
  *Rev. S05 (2026-12-15):* prima di lasciarle singole, uscite ed entrate rimaste si abbinano in tre
  passaggi: (a) ruolo condiviso con intensità ≥ 0.2 in entrambe, (b) stesso gruppo di tipo
  (Creature/Terre/… come `services/decklist.group_cards`), (c) le restanti per valore (uscita a valore
  più basso con entrata a valore più alto). Lo scambio di questi passaggi ha il motivo con prefisso
  «abbinamento indicativo:». Restano singoli solo gli esuberi se uscite ed entrate sono in numero diverso;
- **base**: `−k Plains` / `+k Swamp` come suggerimenti a sé.
Per ognuno: motivo (§6), Δ prezzo, e **Δ se applicato DA SOLO a V0** su power, pilastri, terre,
castabilità, combo (calcolo deterministico senza simulazione, come `deck marginal`, doc 04 §13). Per i
suggerimenti singoli il conteggio a 100 si mantiene con una base: un'uscita singola è valutata come
"X → base del colore più richiesto", un'entrata singola come "base meno necessaria → Y"; la colonna lo
dice ("con base").
Ordinamento predefinito: Δ power del singolo decrescente, poi risparmio. In fondo, solo informativo:
"Se li applicassi tutti: spesa …, power …, pilastri … (simulato, stesso seed di V0)".
Salvataggio: tabella `proposal` (stessa struttura, nessuna migrazione) con `suggestions_json`
(elenco numerato) nel JSON del report; resta finché l'utente non la elimina o fa un nuovo `optimize`
sullo stesso mazzo (si tengono le ultime ⟨opt.keep_suggestion_sets=5⟩ per mazzo).
Applicazione: SOLO tramite la modifica normale (doc 07 §6 `deck edit`, doc 11 §5.8), con i suggerimenti
scelti esplicitamente dall'utente per numero; nulla è pre-selezionato.

## 7. Test obbligatori

- Budget enorme e max_changes = 0 → proposta identica a V0.
- Budget minore del costo di V0 → spesa ≤ budget e `locked` sempre presenti.
- Tutte le soluzioni rispettano (1) 99 carte, singleton (x binario), identità colore.
- Con `--keep-theme`, #carte on-theme ≥ 90% di V0.
- Determinismo: stesso input e seed → stessa proposta.
- (O1) V0 sopra una quota massima e budget enorme → il ruolo non scende; V0 con 32 terre e
  L_rec 38,5 → la proposta può restare a 32 terre.
- (O2) A parità di prezzo una base batte una terra non base tappata monocolore senza ruoli forti.
- (O6) Budget enorme, V0 con sole base: Evolving Wilds, Terramorphic Expanse, Exotic Orchard e le duali
  tappate senza ruolo non sostituiscono base; una shock/check land sì (se ammessa da max_changes).
- (O6) Liesa `--budget 150`: base tolte ≤ terre non base aggiunte con `v_land ≥ base + 0.5`;
  Consistency della proposta ≥ Consistency di V0 − 1.
- (O4) Nessuna coppia del report abbina carte senza un ruolo condiviso ≥ 0.5.
- (S) `optimize` (CLI e service) non scrive mai in `deck_version`/`deck_version_card` (conteggio righe
  invariato). L'unione dei suggerimenti applicati tutti dà esattamente S*. Ogni suggerimento ha un Δ.
- (O5) Liesa, `--budget 150`: nessuna uscita sotto 1 € motivata solo da quota/terre; documentare
  in `docs/OPEN_QUESTIONS.md` le uscite e i pilastri prima/dopo.

## 8. Rev. S04 — Obiettivi (bozza 2026-12-15)

Il mazzo può avere dei **playstyle** (tag) e dei **traguardi** (doc 04 §16), scelti dall'utente. Cambiano
COSA l'ottimizzatore considera «meglio» per quel mazzo; non cambiano i vincoli (1)–(10) di §4, né
l'output dei suggerimenti (§6bis), né la regola 9: i suggerimenti restano suggerimenti.

### 8.1 Playstyle (`config/playstyles.toml`)

Dieci tag, 0..n per mazzo. Per ogni tag:
- `label_it`: nome mostrato;
- `pillar_weights`: moltiplicatori dei 4 pilastri (Consistency, Efficiency, Interaction, Win; assente = 1,0);
- `role_boost`: moltiplicatore per ruolo applicato a `opt.role_weight[r]` (assente = 1,0);
- `default_goals`: traguardi che il dialogo «Obiettivi» PROPONE (precompilati, l'utente li toglie o li
  cambia) quando attiva il tag; non vengono salvati finché l'utente non preme «Salva obiettivi».
  Una proposta modificabile in una finestra non è una scelta fatta al posto dell'utente.

I tag attivi si combinano così: `peso_p` = prodotto dei `pillar_weights[p]` dei tag attivi (1,0 senza
tag), `boost_r` = prodotto dei `role_boost[r]`; entrambi limitati a
`[⟨goals.pillar_weight_min=0.5⟩, ⟨goals.pillar_weight_max=2.0⟩]` e a `[1/⟨goals.role_boost_max=3.0⟩,
⟨goals.role_boost_max⟩]`, perché tre tag insieme non portino un peso a 3,4 e lo rendano dominante.

Contenuto proposto di `config/playstyles.toml` (i numeri sono una proposta da approvare; ogni
`default_goals` usa le chiavi di doc 04 §16.1, le probabilità sono in 0–1):

```toml
# Playstyle (doc 06 §8). Ogni tag: pillar_weights, role_boost, default_goals.
# Nessun tag è mai attivo da solo (AGENTS.md regola 9): li sceglie l'utente.

[drain]
label_it = "Drain"
pillar_weights = { Win = 1.5 }
role_boost = { DRAIN = 2.0, LIFEGAIN = 1.3, FINISHER = 1.2 }
default_goals = [{ metric = "drain_per_turn", min = 4.0, max = 9.0 }]

[aristocrats]
label_it = "Aristocratici"
pillar_weights = { Win = 1.2, Consistency = 1.1 }
role_boost = { SAC_OUTLET = 2.0, DRAIN = 1.5, TOKEN_MAKER = 1.5, RECURSION = 1.5 }
default_goals = [{ metric = "drain_per_turn", min = 3.0 }]

[combo]
label_it = "Combo"
pillar_weights = { Win = 1.5, Consistency = 1.3 }
role_boost = { TUTOR = 1.5, PROTECTION = 1.3, DRAW = 1.2, FINISHER = 1.2 }
default_goals = [
  { metric = "combo_by_t8", min = 0.5 },
  { metric = "draw_count", min = 8 },
]

[early_commander]
label_it = "Comandante presto"
pillar_weights = { Efficiency = 1.5, Consistency = 1.2 }
role_boost = { RAMP_ROCK = 1.4, RAMP_DORK = 1.4, FAST_MANA = 1.3, COST_REDUCER = 3.0 }
default_goals = [
  { metric = "commander_by_t4", min = 0.6 },
  { metric = "commander_turn_mean", max = 3.5 },
]

[lifegain]
label_it = "Lifegain"
pillar_weights = { Win = 1.2 }
role_boost = { LIFEGAIN = 3.0, DRAIN = 1.3 }
default_goals = [{ metric = "drain_per_turn", min = 2.0 }]

[control]
label_it = "Controllo"
pillar_weights = { Interaction = 1.6, Consistency = 1.2, Win = 0.8 }
role_boost = { COUNTER = 1.8, REMOVAL = 1.4, BOARD_WIPE = 1.5, DRAW = 1.3, PROTECTION = 1.2 }
default_goals = [
  { metric = "removal_count", min = 10, max = 16 },
  { metric = "draw_count", min = 8 },
]

[tokens]
label_it = "Token"
pillar_weights = { Win = 1.2, Interaction = 0.9 }
role_boost = { TOKEN_MAKER = 3.0, SAC_OUTLET = 1.5, BOARD_WIPE = 0.5 }
default_goals = [{ metric = "ramp_count", min = 8 }]

[voltron]
label_it = "Voltron"
pillar_weights = { Win = 1.3, Consistency = 1.2, Efficiency = 1.1, Interaction = 0.8 }
role_boost = { PROTECTION = 1.8, COST_REDUCER = 3.0, TUTOR = 1.2, BOARD_WIPE = 0.5 }
default_goals = [
  { metric = "commander_by_t4", min = 0.65 },
  { metric = "commander_turn_mean", max = 3.5 },
]

[stax]
label_it = "Stax"
pillar_weights = { Efficiency = 1.3, Interaction = 1.2, Win = 0.8 }
role_boost = { STAX = 3.0, RAMP_ROCK = 1.3, FAST_MANA = 1.2, PROTECTION = 1.2 }
default_goals = [{ metric = "ramp_count", min = 10 }]

[ramp]
label_it = "Ramp"
pillar_weights = { Efficiency = 1.4, Consistency = 1.1, Interaction = 0.9 }
role_boost = { RAMP_ROCK = 1.4, RAMP_DORK = 1.4, RAMP_LAND = 1.6, FAST_MANA = 1.2, FINISHER = 1.2 }
default_goals = [
  { metric = "ramp_count", min = 10, max = 16 },
  { metric = "lands", min = 33, max = 37 },
]

# Mappa tema EDHREC → tag. Il dialogo «Obiettivi» la usa SOLO per mostrare «Proposti dal tema EDHREC»
# (non attivati: decide l'utente). Un tema non elencato non propone nulla.
[theme_to_playstyle]
"Lifegain" = ["lifegain"]
"Lifedrain" = ["drain"]
"Group Slug" = ["drain"]
"Aristocrats" = ["aristocrats"]
"Sacrifice" = ["aristocrats"]
"Tokens" = ["tokens"]
"Go Wide" = ["tokens"]
"Voltron" = ["voltron"]
"Stax" = ["stax"]
"Control" = ["control"]
"Counterspells" = ["control"]
"Combo" = ["combo"]
"Ramp" = ["ramp"]
"Lands" = ["ramp"]
```

Una mappa tema→tag può proporre più tag per lo stesso tema; i temi del mazzo sono quelli di doc 03 §7
(`theme.primary` e i secondari), nel nome che hanno in `edhrec_theme_card.theme`.

### 8.2 Valore dei candidati (§3)

Ovunque §3 usa `⟨opt.role_weight[r]⟩` (anche nel termine di ruolo di `v_land`) il peso diventa
`opt.role_weight[r] × boost_r`. Nessun altro termine di `v_c` cambia. È l'unico effetto degli obiettivi
sul modello lineare (§4): i traguardi non sono lineari e non entrano nel solver.

### 8.3 Ricerca locale (§5)

```
objective(S) = power(S)
             + ⟨opt.ls_w_pillars=0.02⟩ × Σ_p peso_p × pillar_p(S)
             + ⟨opt.w_goals=2.0⟩ × Σ_traguardi punteggio(traguardo, S)
             − ⟨opt.ls_w_changes=0.05⟩ × changes(S, V0)
```

Senza tag `peso_p = 1` e senza traguardi il termine dei traguardi è 0: l'obiettivo è esattamente quello di
oggi (§5). La somma dei punteggi conta i soli traguardi calcolabili.

**Limite dichiarato.** La ricerca locale non ri-simula (§5: riusa la `SimStats` di V0). I traguardi che
richiedono la simulazione (`commander_by_t4`, `commander_turn_mean`, `combo_by_t8`) valgono quindi, durante
la ricerca, come in V0 per ogni scambio: non spostano la scelta. Guidano la ricerca i traguardi
calcolabili dalle carte (`removal_count`, `draw_count`, `ramp_count`, `lands`, `avg_mv`, `price_total`,
`bracket`) e `drain_per_turn` (valutato con `onboard` di V0 per le carte già nel mazzo e con la stima
senza sim del §7 per quelle nuove). Dopo la simulazione finale (§5) lo stato di TUTTI i traguardi è
calcolato sull'insieme S* e mostrato nel report («traguardi: dentro/fuori/non calcolabile» prima → dopo).

**Ordine di grandezza.** `w_goals = 2.0` per traguardo è volutamente grande rispetto al guadagno tipico di
power di un cambio (centesimi–decimi di punto): un traguardo fuori fascia deve poter orientare la
ricerca. Con `n` traguardi il termine pesa fino a `2n` punti. Da verificare su Liesa (vedi test) e,
se domina, tarare `w_goals` (OPEN_QUESTIONS S04, c).

Sopra il «max» di una metrica «più è meglio» il punteggio resta 1 (doc 04 §16.2): il drain oltre 9 non
guadagna nulla, i cambi vanno su ciò che manca. Effetto atteso: su Liesa con tag Drain e traguardo drain
6–9 non viene proposto un cambio il cui unico guadagno è il drain sopra 9.

### 8.4 Opzione «Rispetta gli obiettivi del mazzo»

Nell'area Suggerimenti (doc 11 §5.9): parametro `respect_goals` di `optimize.optimize(...)` e
`suggestion_sets`. Attiva per impostazione predefinita SOLO se il mazzo ha almeno un tag o un
traguardo; se l'utente la toglie, si usa l'obiettivo di oggi (senza tag né traguardi). Il set salvato
ricorda se è stato calcolato con o senza obiettivi (campo `goals` nel JSON del report, con tag e
traguardi usati). CLI: `optimize --no-goals` (predefinito: rispetta, se ci sono).

### 8.5 Config proposta (`config/default.toml`)

```toml
[opt]
w_goals = 2.0                # peso di ogni traguardo nell'obiettivo della ricerca locale (§8.3)

[goals]
pillar_weight_min = 0.5
pillar_weight_max = 2.0
role_boost_max = 3.0         # il prodotto dei role_boost sta in [1/max, max]
```

### 8.6 Test obbligatori (S04)

- Senza tag né traguardi i suggerimenti sono identici a quelli di oggi (stesso seed): confronto su Liesa.
- Con i tag il `role_boost` cambia l'ordine di `v_c` come atteso (es. «Comandante presto» alza i rituali
  e le riduzioni di costo sopra il valore base); i limiti `pillar_weight_*` e `role_boost_max` valgono.
- Liesa, tag Drain, traguardo `drain_per_turn` 6–9: confronto con e senza obiettivi; nessun cambio
  proposto il cui unico guadagno sia il drain sopra 9. Risultato in `docs/OPEN_QUESTIONS.md`.
- I traguardi con sim mancante sono grigi e non entrano nella somma; i traguardi da sim non cambiano la
  scelta dentro la ricerca (valore costante di V0) ma compaiono nel report finale.
- Nessun tag è attivo da solo; `default_goals` si propongono ma non si salvano senza «Salva obiettivi».
- `optimize` continua a non scrivere in `deck_version` (regola 9).
