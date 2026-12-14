# Release 0.2.1 — prova reale dell'MSI ARM64 sopra la 0.2.0, 2026-12-14

PC: Windows 11 Pro ARM64, utente **senza** diritti di amministratore. MSI costruito con
`packaging/build.ps1 -Arch arm64` dal branch `release-0.2.1` (versione 0.2.1 da `pyproject.toml`).
Come in P4 e nella 0.2.0, app e terminali sono stati avviati tramite `explorer.exe` (come un doppio clic),
non come processi figli di Claude, che vedono un `%LOCALAPPDATA%` virtualizzato. Interazione con la GUI:
UI Automation e clic sulle coordinate della finestra.

**Punto di partenza.** 0.2.0 installata, dati dell'utente in `%LOCALAPPDATA%\MTGtool` con tre mazzi
(`GAIN&PAIN`, `LIESA-MIO`, `liesa`). La prova non ha toccato i mazzi dell'utente: ha creato e poi
archiviato un solo mazzo di prova (`prova-0.2.1`) e non ha salvato versioni.

| # | Passo | Risultato | File |
|---|---|---|---|
| 0 | `build.ps1 -Arch arm64` (120 s) | `dist/MTGtool-0.2.1-arm64.msi`, 63,9 MB | `build.log` |
| 1 | Prima dell'aggiornamento | `mtgtool 0.2.0`; `deck list`: tre mazzi | `1-before-upgrade.txt` |
| 2 | `msiexec /i MTGtool-0.2.1-arm64.msi /qn` sopra la 0.2.0 | exit code **0** | `2-install-0.2.1.log.gz` |
| 3.2 | Terminale nuovo da Explorer: `where mtgtool`, `mtgtool --version` | `…\Programs\MTGtool\mtgtool.exe`, **`mtgtool 0.2.1`** | `3-version-colossal-plow-decklist.txt` |
| 3.3 | `mtgtool card "Colossal Plow"` (primo comando dopo l'aggiornamento) | parte da sola "Regole cambiate: aggiorno la classificazione delle carte…"; la tabella ruoli contiene **solo LIFEGAIN**: niente FAST_MANA né RAMP_ROCK | `3-version-colossal-plow-decklist.txt` |
| 3.4 | `mtgtool deck list`, `deck history liesa` | `liesa` presente con v1 e v2 (v2: nota "Release 0.2.0 prova…") | `3-version-colossal-plow-decklist.txt` |
| 3.5 | `MTGtoolGUI.exe`, **F1** | si apre la finestra "Guida utente" con la guida (`docs/guida-utente.md` incluso nell'MSI) | `4-gui-opened.png`, `5-help-guide-F1.png` |
| 3.6 | Import nella GUI di una lista con il comandante come **ultima riga** e `Unholy Annex / Ritual Chamber`; campo "Comandante" scelto a mano: Liesa, Shroud of Dusk | importato `prova-0.2.1` v1, Power 7,0, 714,42 €; la carta a due facce è riconosciuta (compare in Panoramica come `Unholy Annex // Ritual Chamber`). Poi **archiviato** (conferma "Archiviare prova-0.2.1…?" → Sì); non è più in `deck list` | `6-import-dialog-before.png`, `6-import-after.png`, `6-archive-confirm.png`, `10-final-state.txt` |
| 3.7 | (T04) Modifica su `liesa`: aggiunta di Mortify senza toglierne nessuna → 101 carte | l'editor mostra "deck has 101 cards, expected 100 (commander included)"; **Salva versione…** è rifiutato ("Per salvare occorre una lista valida con modifiche calcolate", nessuna finestra della nota). Modifica poi annullata | `7-editor-101-cards.png`, `7-save-refused.png` |
| 3.8 | (T05) Suggerimenti budget su `liesa`: Tipo di budget "Spesa per le carte nuove", 50 €, Cerca suggerimenti | insieme #7, "Se li applicassi tutti": **spesa 49,58 €** (≤ 50 €), vincoli rilassati: nessuno, **Selezionati: 0**. Nulla salvato | `8-suggestions-spend-50.png`, `8-suggestions-spend-50-state.txt` |
| 3.9 | (T05) Terminale: `mtgtool optimize liesa --budget-mode net --budget 0 --replace "Esper Sentinel"` | **errore previsto** (exit 1): "Esper Sentinel is not in the main deck: it cannot be replaced". Come dice il task, ripetuto con la carta più costosa del mazzo, **Imperial Seal**: exit 0, insieme #8, "se li applicassi tutti" toglie Imperial Seal | `9-cli-budget-net-replace.txt` |
| 4 | Stato finale | `mtgtool 0.2.1`; `deck list` senza il mazzo di prova; `liesa` ancora a v2 (nessuna versione salvata dalle prove) | `10-final-state.txt` |

## Cosa è emerso
1. **Punti 3.7 e T04.** Nella GUI il rifiuto avviene prima ancora della richiesta della nota, con il messaggio
   generico dell'editor; il messaggio specifico sui 100 carte compare nell'intestazione dell'editor
   ("deck has 101 cards, expected 100") e nel servizio (`deck_size_error`). Comportamento coerente con il task.
2. **Riclassificazione dopo l'aggiornamento.** Il primo comando dopo l'installazione ha rigenerato i ruoli
   (circa 20-30 s) e il pannello ora mostra i valori ricalcolati: ad esempio la potenza di `GAIN&PAIN` è passata da
   8,2 a 7,7 (cache delle statistiche svuotata, ricalcolo al primo uso). Atteso, ma conviene saperlo.
3. **Strumento di prova.** F1 inviato da tastiera apre la guida, ma una finestra di errore di sistema estranea
   (`linguist.exe`, di Cisco Packet Tracer, già in esecuzione dalle 18:49) si sovrapponeva allo schermo: lo screenshot
   `5-help-guide-F1.png` è stato ripreso spostando la finestra della guida. Non riguarda MTGtool.
   Inoltre la selezione di una riga della libreria via UI Automation non cambia il mazzo attivo dell'app (serve un
   clic vero): è un limite dell'automazione, non della GUI.
4. **Dati lasciati sul PC.** Nessuna nuova versione di `liesa`; i mazzi dell'utente sono invariati (salvo i valori
   ricalcolati del punto 2); il mazzo `prova-0.2.1` è archiviato (con la sua v1, nel database) e gli insiemi di
   suggerimenti #7 e #8 restano nel database. L'app 0.2.1 è installata, GUI chiusa. Nessun tag creato.
