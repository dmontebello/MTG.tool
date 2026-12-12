# Domande aperte / da verificare

Formato: `- [ ] (doc §) domanda — stato / decisione`.

- [x] (01 §1) Il bulk Scryfall espone `game_changer`? **Sì** (verificato 2026-12-12: 53 carte). `config/game_changers.txt` è solo un fallback e la lista scritta a mano differisce da quella di Scryfall.
- [ ] (01 §2) Nomi esatti degli otag su tagger.scryfall.com (lista in config).
- [ ] (01 §3) Formato slug dei temi EDHREC e URL `.../commanders/<slug>/<theme>.json`; slug per coppie di partner.
- [ ] (01 §3) URL del salt per carta su EDHREC.
- [ ] (01 §4) URL e formato del dump bulk di Commander Spellbook; formato del body di `find-my-combos` / `estimate-bracket`.
- [ ] (01 §5) I blueprint CardTrader includono `scryfall_id`? Altrimenti join nome+set.
- [ ] (01 §6) URL del price guide Cardmarket e nomi dei campi.
- [ ] (07 §2) Quale formato di testo Moxfield importa riconoscendo automaticamente il commander.
- [ ] (04 §10) Pesi dei pilastri e driver: da tarare con tools/calibrate.py (M8).
- [x] (00/09, A1) `ortools` non ha wheel per Windows ARM64 — **Decisione 2026-12-12**: su Windows il tool gira in WSL2 (doc 10). Il marker in `pyproject.toml` resta per lo sviluppo nativo fasi A–D.
- [ ] (01 §1) Il listing `bulk-data` reale non ha `download_uri`: usa `jsonl_download_uri` (JSON Lines gzip: oracle ≈ 25 MB, default ≈ 81 MB). Il parser supporta entrambi i formati. Il listing include anche un bulk `oracle_tags` (da valutare per E6 al posto delle ricerche otag).
- [ ] (03 §3, A7) `card_feature.value` è REAL ma `drain_trigger` è un codice testuale: salvato come indice 1-based nell'ordine di `[drain.trigger_rate]` in `default.toml` (0 = assente; es. 3 = OWN_CREATURE_DIES, 4 = CREATURE_DIES, 7 = SPELLCAST). In `overrides.toml` sono ammessi solo i codici di `[drain.trigger_rate]` (l'esempio di Exquisite Blood in doc 03 §6 non usa più `drain_trigger`).
- [ ] (03 §5, A7; ridotto da A9) Un DRAIN ripetibile il cui trigger non combacia con nessun pattern di §5 (es. "Whenever X or another creature you control dies") cade su `ONESHOT` (rate 0): da rivedere con la prima classificazione reale (aggiungere pattern in `roles_rules.toml`).
- [ ] (03 §2.3, A7) Le regex con `[^.]*` possono attraversare i ritorni a capo di `clean_text` (abilità diverse): applicate come da specifica; valutare `[^.\n]*` se compaiono falsi positivi.
- [ ] (03 §3.1, A7) FAST_MANA: i rituali (es. Dark Ritual, `mana_net_first_turn ≥ 1`) risultano FAST_MANA seguendo la regola alla lettera; le terre sono escluse. Confermare se i rituali devono contare.
- [ ] (03 §2.4, A7) FINISHER da combo (intensità 1.0) rinviato al task C4; otag come sorgente dei ruoli rinviato a E6.
- [ ] (10 §5) Formato accettato da `clip.exe` (UTF-16LE con BOM?) per `--clip` da WSL.
- [ ] (10 §3) Versione minima di WSL che supporta `wsl --install --name`; testare il fallback export/import.
- [ ] (03 §2.4, A9) La regex FINISHER `each opponent loses (\d+|x|half)` assegna 0.8 a qualunque drain "each opponent loses 1 life" (es. Zulaport Cutthroat, FINISHER 0.8 > 0.6 del drain ripetibile): applicata alla lettera; valutare di limitarla a perdite grandi/`half`.
- [ ] (03 §2.3, A9) Enlightened Tutor: `tutor_scope` 0.6 ("artifact or enchantment card") ⇒ intensità 0.44 (0.8·0.6·0.8·1.15): coerente con le formule ma bassa per un tutor a cmc 1; da rivedere in taratura.
- [ ] (07 §2) Import senza commander marcato: se il primo blocco della lista (fino alla prima riga vuota) ha 1–2 righe ed è seguito da altro, viene usato come commander (è il formato del nostro export e di Moxfield "copy"); l'import avvisa. Da confermare con un export reale di Moxfield.
- [ ] (07 §1.5, B1) Validazione partner semplificata: ammessi `Partner`, `Partner with`, `Friends forever` e `Choose a Background` + Background; non gestiti Doctor's companion e simili.
- [ ] (05 §6 / 07 §4, B2) `deck_version_card.slot` è un solo intero: per le righe `main` con qty > 1 (basi) si usano `qty` slot consecutivi a partire da `slot`; l'ereditarietà vale per righe con stessa qty, altrimenti si assegna la prima serie libera.
- [ ] (07 §4, B2) Il calcolo e il salvataggio di Stats/SimStats in `deck_version_stats` al salvataggio di una versione sono rinviati a C7 (le statistiche complete non esistono ancora).
- [ ] (04 §5, B4) `instant_ratio` letta alla lettera (istantanee tra TUTTE le NL / carte di interazione) può superare 1: implementato come istantanee *tra le carte di interazione* / carte di interazione.
- [ ] (04 §2, B4) `L_rec = 31.42 + 3.13·avg_mv − 0.28·cheap_ramp_draw` dà 38.8 terre per un mazzo con avg_mv 3.25 (formula applicata alla lettera, tarabile in `[metrics]`): verificare che i coefficienti siano quelli intesi.
- [ ] (07 §6, B3) `deck history`: la sparkline del power arriva con la fase C; per ora mostra la tendenza del prezzo.
- [ ] (07 §6, B3) `deck diff` mostra i delta delle sole metriche di fase B (avg_mv, terre, castabilità, ramp, tutor, interazione, prezzo).
