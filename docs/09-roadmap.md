# 09 — Roadmap (ordine di sviluppo)

Ogni task = una PR. "Fatto" = test del task verdi + ruff + mypy. Non iniziare una milestone
prima che la precedente sia completa.

## M0 — Scheletro
- [ ] T0.1 `pyproject.toml` (uv, Python 3.12, dipendenze doc 00 §2), `ruff.toml`, `mypy.ini` (strict), `.gitignore` (`data/`, `.venv/`, `*.sqlite`).
- [ ] T0.2 `config/default.toml` con TUTTE le chiavi indicate con ⟨chiave=valore⟩ e nelle sezioni "Config" dei documenti; `config.py` che la carica in dataclass tipizzate (errore se manca una chiave).
- [ ] T0.3 `db/schema.sql` (doc 02, tabella `proposal` inclusa) + `connection.py` con migrazioni.
- [ ] T0.3b `config/game_changers.txt` (un nome per riga, lista ufficiale Wizards corrente) — usata solo se Scryfall non espone `game_changer`.
- [ ] T0.4 `domain/models.py` e `domain/parsing.py` (mana cost → pips, gestione ibridi/phyrexiani/X).
- [ ] T0.5 CLI vuota con `mtgtool --version`.

## M1 — Dati
- [ ] T1.1 `sync/http.py` (rate limit, retry, cache su disco) + test con respx.
- [ ] T1.2 `sync/scryfall.py` bulk oracle_cards + default_cards (ijson) → card, printing.
- [ ] T1.3 `sync/edhrec.py` commander + temi; mappa nomi; `sync_unresolved`.
- [ ] T1.4 `sync/spellbook.py` bulk combo (fallback API).
- [ ] T1.5 `sync/cardmarket.py`, `sync/cardtrader.py`, `sync/prices.py` consolidamento.
- [ ] T1.6 `sync/scryfall_tags.py`.
- [ ] T1.7 `mtgtool sync --all` + riepilogo; prima esecuzione reale, risolvere le voci [VERIFY] e aggiornare OPEN_QUESTIONS.

## M2 — Classificazione
- [ ] T2.1 `config/roles_rules.toml` con le regole di doc 03 §2.3 e §4.
- [ ] T2.2 `classify/roles.py` (otag + regex + override + modificatori) e feature.
- [ ] T2.3 `classify/mechanics.py`.
- [ ] T2.4 `classify/theme.py`.
- [ ] T2.5 `mtgtool card NAME` e `mtgtool classify --card` per controllo manuale.

## M3 — Mazzi
- [ ] T3.1 Parser/export testo (doc 07 §1–2) + validazioni.
- [ ] T3.2 Versioning, hash, slot, diff.
- [ ] T3.3 Comandi `deck import/list/show/export/diff/history`.

## M4 — Metriche
- [ ] T4.1 curve, lands, castability (+ tabella fonti consigliate).
- [ ] T4.2 tutors, interaction, combos.
- [ ] T4.3 synergy (interna + EDHREC), hubs/orphans.
- [ ] T4.4 drain (versione senza sim).
- [ ] T4.5 pillars, power, drivers (`config/drivers.toml`), bracket.
- [ ] T4.6 report `deck stats` + golden test.
- [ ] T4.7 marginal (`deck marginal`) e `deck edit --preview` con delta.

## M5 — Simulazione
- [ ] T5.1 goldfish + SimStats + determinismo.
- [ ] T5.2 integrazione con pilastri (keep_rate, land_drops) e drain (onboard).
- [ ] T5.3 numeri casuali comuni tra versioni (slot) e delta nel report.

## M6 — Ottimizzatore
- [ ] T6.1 candidates + v_c.
- [ ] T6.2 modello CP-SAT + rilassamenti.
- [ ] T6.3 ricerca locale + proposta + `optimize`/`accept`.
- [ ] T6.4 `deck suggest`.

## M7 — Interfaccia web locale (opzionale)
- [ ] T7.1 FastAPI su `127.0.0.1:8765`, pagine: elenco mazzi, report (stesse sezioni di doc 07 §7), diff, editor con anteprima delta (htmx), ottimizzatore.
- [ ] T7.2 Grafici: power nel tempo, curva, fonti per colore (Chart.js da CDN).

## M8 — Taratura
- [ ] T8.1 `tools/calibrate.py` (doc 04 §15).
- [ ] T8.2 raccolta 15+ mazzi di confronto e prima taratura dei pesi.
