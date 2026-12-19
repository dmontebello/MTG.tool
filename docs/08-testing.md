# 08 — Testing

Per la futura validazione dei suggerimenti, il [paper, §15](../motore-deckbuilder/algoritmo/src/mdPaper.md#falsificazione), definisce il confronto fra strategie. Le [appendici B.6–B.7](../motore-deckbuilder/algoritmo/src/mdPaper.md#replica-interazioni) raccolgono prove replicabili e casi attesi per difesa e continuità.

Comando: `uv run pytest -q`. Copertura minima 85% su `classify/`, `metrics/`, `sim/`, `optimize/`,
`decks/` (`pytest-cov ≥ 5`). Nessun test fa richieste di rete: i test di `sync/` usano
risposte salvate in `tests/fixtures/http/` con `respx ≥ 0.21` per mockare httpx.

## 1. Fixture

`tests/fixtures/cards_mini.json`: ~150 carte reali in formato Scryfall (estratte una volta con
uno script `tools/make_fixture.py` dal bulk), che includono almeno:
- Liesa, Shroud of Dusk; Sol Ring; Arcane Signet; Mana Crypt; Orzhov Signet; Talisman of Hierarchy;
- Swords to Plowshares; Path to Exile; Vindicate; Anguished Unmaking; Wrath of God; Farewell;
- Demonic Tutor; Vampiric Tutor; Enlightened Tutor; Diabolic Intent;
- Exquisite Blood; Sanguine Bond; Vito, Thorn of the Dusk Rose; Blood Artist; Zulaport Cutthroat;
  Kambal, Consul of Allocation; Bastion of Remembrance; Viscera Seer; Carrion Feeder;
- Phyrexian Arena; Night's Whisper; Sign in Blood; Esper Sentinel;
- Counterspell (per test identità colore); Armageddon; Time Warp;
- terre: Plains, Swamp, Scrubland, Caves of Koilos, Orzhov Basilica, Godless Shrine, Command Tower,
  Silent Clearing, Scoured Barrens (tapped), Fetid Heath.
`tests/fixtures/edhrec_liesa.json`: risposta reale di EDHREC per Liesa (salvata dal primo sync).
`tests/fixtures/decks/liesa_v1.txt`: mazzo completo da 100 carte composto con le carte della fixture
(ripetere basi per arrivare a 100).

`conftest.py`: fixture `db` = SQLite in memoria con schema + `cards_mini` caricate e classificate.

## 2. Casi obbligatori per modulo

**classify**
- Sol Ring: RAMP_ROCK, FAST_MANA (mana_produced=2, mana_net_first_turn=1).
- Arcane Signet: RAMP_ROCK, NON FAST_MANA.
- Swords to Plowshares: REMOVAL con intensità ≥ 0.7 (istantaneo, cmc 1, exile; scope creatura 0.8).
- Wrath of God: BOARD_WIPE.
- Demonic Tutor: TUTOR intensità ≥ 0.9; Diabolic Intent: TUTOR; Enlightened Tutor: TUTOR con dest top (0.8).
- Exquisite Blood: DRAIN 1.0 (da override), consume LIFELOSS_OPP, produce LIFEGAIN; Sanguine Bond: DRAIN, consume LIFEGAIN.
- Liesa, Shroud of Dusk: DRAIN ("they lose 2 life", trigger SPELLCAST); Kambal: DRAIN ("that player loses").
- Time Warp: EXTRA_TURN ("takes an extra turn").
- Blood Artist e Zulaport Cutthroat: DRAIN con trigger CREATURE_DIES/OWN_CREATURE_DIES, consume CREATURE_DIES, produce LIFELOSS_OPP (testo "this creature or another creature dies"); Viscera Seer: SAC_OUTLET.
- Scoured Barrens: LAND, enters_tapped=1, land_colors=2; Command Tower: produce tutti i colori.
- Armageddon: MASS_LAND_DENIAL; Time Warp: EXTRA_TURN.
- Idempotenza: due esecuzioni → stesse righe.

**metrics**
- `P_atleast`: confronto con valori calcolati a mano (es. K=37, N=99, n=10, k=3 → valore con 6 decimali
  calcolato in test con `math.comb` indipendente) e somma delle probabilità = 1.
- `sat(k,k) = 1 − e^-1` con tolleranza 1e-12.
- L_rec: avg_mv=3.0, cheap_ramp_draw=10 → valore grezzo 31.42 + 9.39 − 2.8 = 38.01; il valore restituito
  dalle metriche è arrotondato a 1 decimale (doc 04 §2) → **38.0**. Il test verifica 38.0 (rev. 2026-12-13,
  risolve l'incoerenza tra doc 04 e doc 08: niente xfail).
- Castabilità: carta {W}{W} con 0 fonti bianche → 0; carta incolore cmc 0 → 1.
- Sinergia: Exquisite Blood + Sanguine Bond nel mazzo → s(i,j) > 0 per entrambe le direzioni.
- Combo: Exquisite Blood + Sanguine Bond (se presente nel dump fixture) → two_card_combos = 1.
- Pilastri sempre in [0,100]; power in [1,10].
- Ogni driver: un test che lo attiva e uno che non lo attiva.
- Marginale: togliere una terra base da un mazzo con 37 terre → Δ_power ≥ 0 (non migliora).
- Report delta: freccia ↑/↓/= secondo le soglie.

**sim**: casi in doc 05 §8.

**optimize**: casi in doc 06 §7, eseguiti sulla fixture con prezzi finti in `tests/fixtures/prices.json`.

**decks**
- Parser: righe `1 Sol Ring`, `1x Sol Ring`, `1 Sol Ring (C21) 263`, `1 Sol Ring (C21) 263 *F*`,
  `1 Liesa, Shroud of Dusk *CMDR*`, sezioni `Commander`/`Deck`, nomi con apostrofo tipografico.
- Errore con suggerimenti per `1 Sol Rnig`.
- Validazioni: 99+1, singleton, identità colore (Counterspell nel mazzo di Liesa → errore).
- Round-trip: import → export → import = stesso `list_hash`.
- Slot: v1→v2 sostituendo A con B, B ha lo slot di A.

## 3. Test di regressione dei numeri

`tests/golden/liesa_v1_stats.json`: Stats del mazzo fixture. Il test confronta con tolleranza
(1e-6 per valori deterministici). Se una formula cambia volutamente: rigenerare il golden con
`uv run python tools/regen_golden.py` e incrementare `algo_version`.
