# 09 — Roadmap (ordine di sviluppo "fast track")

Il [paper sul modello matematico](../motore-deckbuilder/algoritmo/src/mdPaper.md) raccoglie le ipotesi per il futuro algoritmo di suggerimento. L’[indice A0–A9](../motore-deckbuilder/algoritmo/src/index.md) collega ogni fase alla sua specifica. La [sequenza di validazione del §17.3](../motore-deckbuilder/algoritmo/src/mdPaper.md#sviluppo) orienta la stesura delle prossime specifiche. Le attività di sviluppo restano definite nelle issue.

Modalità attuale: **sviluppo veloce, test alla fine (fase F)**. Ogni task = una PR.
"Fatto" in questa fase = il comando indicato gira su dati reali senza errori + `ruff check` pulito.
pytest e mypy non bloccano fino alla fase F, MA restano obbligatori fin da subito:
funzioni pure in `metrics/`, seed fissi, nessuna costante hardcoded (così i test finali costano poco).

## Fase A — Scheletro e carte (risultato: `mtgtool card "Sol Ring"`)
1. **A1** `pyproject.toml` (uv, Python 3.12, dipendenze doc 00 §2), `ruff.toml`, `.gitignore` (`data/`, `.venv/`, `*.sqlite`).
2. **A2** `config/default.toml` con TUTTE le chiavi ⟨chiave=valore⟩ dei documenti + `config.py`.
3. **A3** `db/schema.sql` (doc 02, incl. `proposal`) + `connection.py`; `config/game_changers.txt`.
4. **A4** `domain/models.py`, `domain/parsing.py` (pips, ibridi, phyrexiani, X).
5. **A5** `sync/http.py` (rate limit, retry, cache su disco).
6. **A6** `sync/scryfall.py` bulk → `card`, `printing` (doc 01 §1).
7. **A7** `config/roles_rules.toml` + `classify/roles.py` (solo regex + override + modificatori) + feature + `classify/mechanics.py` (doc 03 §1–6).
8. **A8** CLI: `sync --cards`, `classify`, `card NAME`.

## Hotfix A9 (prima di B1)
- **A9** Allineare `config/roles_rules.toml`, `config/overrides.toml` e `classify/` alle correzioni di doc 03 (2026-12-12):
  auto-riferimenti `this creature/…` → `cardname`; DRAIN/LIFELOSS_OPP con `they lose`/`that player loses`/`target player loses`;
  EXTRA_TURN `takes? an extra turn`; CREATURE_DIES con `cardname or another creature`; trigger di drain aggiornati;
  `tutor_dest` 0.8 anche per "on top"; override di Exquisite Blood (DRAIN 1.0, consume LIFELOSS_OPP, produce LIFEGAIN).
  Poi `mtgtool classify` e verifica a mano con `mtgtool card` sulle carte elencate in doc 08 §2 (classify).

## Fase B — Mazzi e prime statistiche (risultato: `mtgtool deck stats liesa --no-sim`)
9. **B1** `decks/io_text.py` import/export + validazioni (doc 07 §1–3).
10. **B2** `decks/versioning.py`, `decks/diff.py`, slot (doc 07 §4–5).
11. **B3** CLI `deck import/list/show/export/diff/history`.
12. **B4** `metrics/curve.py`, `lands.py`, `castability.py`, `tutors.py`, interazione (doc 04 §1–5).
13. **B5** `metrics/report.py` versione base + `deck stats --no-sim`.

## Fase I — Installazione Windows/WSL2 (risultato: `mtgtool card "Sol Ring"` da PowerShell via WSL)
14a. **I1** `config.py`: `[paths] data_dir` automatico + `MTGTOOL_DATA_DIR`; secrets in `~/.config/mtgtool/secrets.env`; `to_local_path()` e appunti WSL (doc 10 §4–5).
14b. **I2** `install/provision.sh` (doc 10 §4).
14c. **I3** `install/install.ps1` + template `mtgtool.cmd` (doc 10 §2–3, §5–6), con `-Update`, `-Uninstall`, `-Resume`, `-DistroName`.
14d. **I4** comandi `mtgtool db migrate`, `backup`, `restore`, `config set-token` (doc 10 §6–7).
14e. **I5** prova reale sul PC Windows ARM: installazione da zero con `-DistroName MTGtoolTest`, poi `-Update`, poi `-Uninstall`.

## Fase C — EDHREC, tema, sinergia, combo (risultato: pilastri e power level)
14. **C1** `sync/edhrec.py` commander + temi (doc 01 §3).
15. **C2** `classify/theme.py` (doc 03 §7) + `deck theme`.
16. **C3** `metrics/synergy.py` (doc 04 §6).
17. **C4** `sync/spellbook.py` + `metrics/combos.py` (doc 01 §4, doc 04 §8).
18. **C5** `metrics/drain.py` versione senza sim (doc 04 §7).
19. **C6** `metrics/pillars.py`, `power.py` + `config/drivers.toml`, `bracket.py` (doc 04 §9–11).
20. **C7** report completo (doc 07 §7) + salvataggio Stats in `deck_version_stats`.
20b. **C8** fix dopo review: tema con correzione per popolarità (doc 03 §7.3), combo "a una carta" filtrate per identità e deduplicate (doc 04 §8), `RECURSION` aggiunto ai ruoli che escludono una carta dalle "orfane" (doc 04 §6.3).

## Fase D — Simulazione e modifiche (risultato: `deck edit --preview` con delta)
21. **D1** `sim/goldfish.py` + SimStats (doc 05).
22. **D2** integrazione sim → pilastri (keep_rate, land_drops) e drain (onboard).
23. **D3** numeri casuali comuni tra versioni (slot) + delta nel report (doc 04 §14).
24. **D4** `metrics/marginal.py` + `deck marginal` + `deck edit --preview`.
24b. **D5** fix dopo review: ordinamento marginale per Δ_base e bug di Efficiency in D' (doc 04 §13), nuova definizione di pezzo chiave e `p_combo_by_turn` (doc 05 §4–5).

## Fase E — Prezzi e ottimizzatore (risultato: `mtgtool optimize liesa --budget 200`)
25. **E1** `sync/cardmarket.py`, `sync/cardtrader.py`, `sync/prices.py` (doc 01 §5–7).
26. **E2** `optimize/candidates.py` + v_c (doc 06 §2–3).
27. **E3** `optimize/model.py` CP-SAT + rilassamenti (doc 06 §4).
28. **E4** `optimize/local_search.py` + proposta + `optimize`/`accept` (doc 06 §5–6).
29. **E5** `deck suggest`.
30b. **E7** fix dopo review: guardia otag TUTOR sulle carte che cercano solo terre (doc 03 §2.1b); ricerca locale che rispetta tutti i vincoli incluso max_changes (doc 06 §5); vincolo e bonus di mantenimento combo (doc 06 §4 (10)); limite di tempo e first-improvement nella ricerca locale (doc 06 §5).
30. **E6** `sync/scryfall_tags.py` (otag) + priorità otag nella classificazione + `sync --all` completo; risolvere tutte le voci [VERIFY] e aggiornare OPEN_QUESTIONS.

## Fase H — Windows nativo e prezzi per profilo (doc 11 §1–4, §6, §8; doc 12)
H1. **H1** `optimize/solver.py` con backend HiGHS (default) e OR-Tools opzionale; `ortools` diventa extra; il modello di doc 06 §4 costruito come `MipModel`.
H2. **H2** percorsi Windows (`%LOCALAPPDATA%`, `%APPDATA%`), `settings.toml` utente, `config.override.toml`, token nel keyring (+ migrazione da `secrets.env`).
H3. **H3** rimozione di `install/` e dei riferimenti WSL dal runtime (to_local_path, clip.exe, shim); `uv sync` nativo su Windows ARM64 senza compilazione.
H4. **H4** profili d'acquisto: migrazione 003, `ct_listing`, strategia di chiamata per espansione/blueprint, `card_price_profile`, `get_price(profile)`, comandi `mtgtool prices profile …`, sorgente prezzo nel report (doc 12).
H5. **H5** migrazione 004: URL immagini in `printing`, `card_fts` FTS5; `mtgtool card search "<testo>"`.
H6. **H6** strato `services/` con ProgressFn e CancelToken; la CLI usa solo services (nessun cambiamento di output).
H7. **H7** `sim.goldfish.simulate_iter` (risultato finale identico a `simulate`).

## Fase U — GUI PySide6 (doc 11 §5)
U1. **U1** scheletro: finestra principale, elenco mazzi, worker/thread, barra di stato, tema, impostazioni (§5.12), primo avvio (§5.13), import/export (§5.14).
U2. **U2** Panoramica, Carte, Mana con grafici (§5.1–5.3) e dettaglio carta con immagini e inserzioni (§5.11).
U3. **U3** Simulazione live e Drain (§5.4–5.5).
U4. **U4** Versioni: storico, grafici, diff tra due versioni (§5.7).
U5. **U5** Modifica: ricerca, modifiche in sospeso, delta automatico, simulazione delle modifiche, salvataggio versione (§5.8).
U6. **U6** Combo, Ottimizza, Prezzi e gestione profili (§5.6, §5.9, §5.10).
U7. **U7** rifiniture dopo review (2026-12-13):
   - date e ore in formato locale italiano (`13/12/2026 11:14`) ovunque: barra di stato, Impostazioni → Dati, Versioni;
   - grafici Versioni: asse X con soli numeri interi di versione (niente 0.6, 0.7…);
   - Mana → "Fonti effettive e consigliate": due serie distinte con legenda (effettive per colore vs consigliate per 1/2/3 pip), non barre tutte dello stesso colore;
   - Panoramica: cap e floor (es. "Combo a 2 carte veloce, minimo 7.0") vanno nel gruppo "Tetti", non in "Alzano";
   - Impostazioni → Dati: elencare anche le date di sync di CardTrader e Cardmarket;
   - Modifica: con la ricerca vuota mostrare i suggerimenti del commander (EDHREC, ordinati per synergy) invece di una tabella vuota.

## Fase F — Test e consolidamento (obbligatoria prima di considerare il tool "stabile")
31. **F1** fixture (`tools/make_fixture.py`, `cards_mini.json`, `edhrec_liesa.json`, mazzo `liesa_v1.txt`), `conftest.py`.
32. **F2** test classify, decks, metrics, sim, optimize: tutti i casi di doc 08 §2, doc 05 §8, doc 06 §7.
33. **F3** golden test `liesa_v1_stats.json` + `tools/regen_golden.py`.
34. **F4** test sync con respx; copertura ≥ 85% sui moduli indicati in doc 08.
35. **F5** `mypy --strict src` pulito; correzione dei bug trovati.
35c. **F7** fix dopo review (2026-12-13): (a) test L_rec allineato a doc 08 (38.0, rimuovere l'xfail e chiudere la voce in OPEN_QUESTIONS); (b) `mypy --strict` pulito anche su Linux/macOS, non solo su Windows: guardie `if sys.platform == "win32":` attorno a `ctypes.WinDLL` in `platform.py` e API OR-Tools in snake_case (`new_int_var`, `add`, `maximize`) in `optimize/solver.py`.
35b. **F6** test dei services, dei profili d'acquisto (doc 12 §6), equivalenza HiGHS/OR-Tools (doc 11 §8), smoke test GUI con pytest-qt (apertura di ogni pagina sul mazzo fixture, simulazione live breve).

## Fase P — Pacchettizzazione MSI (doc 11 §7)
P1. **P1** `packaging/mtgtool.spec` (PyInstaller, due exe), risorse via importlib.resources.
P2. **P2** `packaging/wix/Package.wxs` + `packaging/build.ps1`; MSI x64 e ARM64 costruiti in locale.
P3. **P3** GitHub Actions `release.yml` su tag `v*`.
P4. **P4** prova reale sul PC dell'utente: installazione, primo avvio, aggiornamento con dati mantenuti, disinstallazione.

## Fase O — Qualità dell'ottimizzatore (rev. 2026-12-13; da `fix-optimizer-budget-notes` e P4(g))
Branch `phase-o-optimizer` da main. Riferimenti: doc 06 §3–§7, doc 03 §2.1c, voci "analisi budget 150 €"
in OPEN_QUESTIONS.
O0. **O0** pulizia: integrare nel branch le note di `origin/fix-optimizer-budget-notes` (merge, conflitto
    in OPEN_QUESTIONS = tenere entrambe le parti); `.claude/` in `.gitignore`; `build.ps1`: togliere
    `-Version` (la versione viene SOLO da `pyproject.toml`, così MSI ed exe non divergono).
O1. **O1** quote e finestra terre "non peggiorare" simmetriche (doc 06 §4 (5)(6)).
O2. **O2** valore delle terre `v_land` (doc 06 §3) + chiavi `[opt.land]` in `default.toml`.
O3. **O3** guardia mana condizionato (doc 03 §2.1c) + golden.
O4. **O4** report proposta con abbinamento indicativo e motivi (doc 06 §6), CLI e GUI.
O5. **O5** verifica su Liesa: `optimize --budget 150` e `--budget 300` prima/dopo (uscite, entrate,
    terre, pilastri, power, tempi) in `docs/OPEN_QUESTIONS.md`; test di doc 06 §7; pytest/mypy/ruff puliti.

## Hotfix O6 (branch `fix-land-values` da main)
O6. **O6** valore terre e cambio delle base (doc 06 §3 "Rev. O6", §7): chiavi `[opt.land]` (w_incl,
    nonbasic_penalty, w_tapped 0.7), fetch di base, variabili `d_b` nel modello e nel report; ripetere il
    confronto O5 su Liesa (150 e 300 €: terre, base tolte, pilastri) e aggiornare OPEN_QUESTIONS.

## Fase S — Suggerimenti, non modifiche (rev. 2026-12-13; AGENTS.md regola 9)
Branch `phase-s-suggestions` da main.
S1. **S1** services: `optimize` restituisce l'insieme di suggerimenti numerati con Δ del singolo (doc 06
    §6bis); salvataggio in `proposal`; rimuovere accept/apply dai services.
S2. **S2** CLI: `optimize` (stampa suggerimenti), `optimize list/show/drop`, `deck edit --suggestions ID
    --pick …` (doc 07); rimuovere `--apply` e `deck accept`.
S3. **S3** GUI: pagina "Suggerimenti budget" (doc 11 §5.9 rev. S) e passaggio a Modifica; verificare che
    nessuna pagina abbia azioni "applica/accetta/seleziona tutti" (anche wizard e suggerimenti EDHREC).
S4. **S4** test (doc 06 §7 "(S)", test GUI: nessuna casella spuntata all'apertura, "Porta in Modifica"
    disattivo con 0 selezionati), aggiornare README e la sezione ottimizzatore di calibration/report.

## Task piccoli (dal 2026-12-14, in `docs/tasks/`, uno per PR, in quest'ordine)
- **T01** import Moxfield: carte a due facce `A / B`, scelta esplicita del comandante.
- **T02** menu Aiuto con la guida utente (`docs/guida-utente.md`) e "Informazioni".
- **T03** release 0.2.1 (MSI ARM64, prova sopra la 0.2.0).

## Fase G — Extra
36. ~~**G1** Web UI locale~~ — annullato (2026-12-12): sostituito dalla GUI desktop (fase U).
37. **G2** `tools/calibrate.py` (doc 04 §15) + taratura su 15+ mazzi.
