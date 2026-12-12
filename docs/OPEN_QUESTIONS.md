# Domande aperte / da verificare

Formato: `- [ ] (doc §) domanda — stato / decisione`.

- [ ] (01 §1) Il bulk Scryfall espone il campo `game_changer`? Se no, mantenere `config/game_changers.txt` (lista ufficiale Wizards).
- [ ] (01 §2) Nomi esatti degli otag su tagger.scryfall.com (lista in config).
- [ ] (01 §3) Formato slug dei temi EDHREC e URL `.../commanders/<slug>/<theme>.json`; slug per coppie di partner.
- [ ] (01 §3) URL del salt per carta su EDHREC.
- [ ] (01 §4) URL e formato del dump bulk di Commander Spellbook; formato del body di `find-my-combos` / `estimate-bracket`.
- [ ] (01 §5) I blueprint CardTrader includono `scryfall_id`? Altrimenti join nome+set.
- [ ] (01 §6) URL del price guide Cardmarket e nomi dei campi.
- [ ] (07 §2) Quale formato di testo Moxfield importa riconoscendo automaticamente il commander.
- [ ] (04 §10) Pesi dei pilastri e driver: da tarare con tools/calibrate.py (M8).
- [ ] (00/09, A1) `ortools` non ha wheel per Windows ARM64: in `pyproject.toml` è escluso su `win32`+`ARM64` con un marker; l'ottimizzatore (fase E) richiede x64/Linux/macOS (o un Python x64).
- [ ] (01 §1, T0.3b) `config/game_changers.txt` è stata compilata a mano (non verificata sulla lista Wizards corrente): confrontarla con il campo `game_changer` del bulk Scryfall alla prima sync reale. Se il campo c'è, il file non è usato.
- [ ] (03 §3, A7) `card_feature.value` è REAL ma `drain_trigger` è un codice testuale: salvato come indice 1-based nell'ordine di `[drain.trigger_rate]` in `default.toml` (0 = assente). L'esempio di override in doc 03 §6 (`drain_trigger = "LIFELOSS_OPP"`) usa un valore che non è un codice di §5: in `overrides.toml` sono ammessi solo i codici di `[drain.trigger_rate]`.
- [ ] (03 §5, A7) Un DRAIN ripetibile il cui trigger non combacia con nessun pattern di §5 (es. "Whenever X or another creature you control dies") cade su `ONESHOT` (rate 0): da rivedere con la prima classificazione reale (aggiungere pattern in `roles_rules.toml`).
- [ ] (03 §2.3, A7) Le regex con `[^.]*` possono attraversare i ritorni a capo di `clean_text` (abilità diverse): applicate come da specifica; valutare `[^.\n]*` se compaiono falsi positivi.
- [ ] (03 §3.1, A7) FAST_MANA: i rituali (es. Dark Ritual, `mana_net_first_turn ≥ 1`) risultano FAST_MANA seguendo la regola alla lettera; le terre sono escluse. Confermare se i rituali devono contare.
- [ ] (03 §2.4, A7) FINISHER da combo (intensità 1.0) rinviato al task C4; otag come sorgente dei ruoli rinviato a E6.
