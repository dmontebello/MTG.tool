# Release 0.3.0 — prova reale dell'MSI ARM64 sopra la 0.2.1, 2026-12-15

PC: Windows 11 Pro ARM64, utente **senza** diritti di amministratore. MSI costruito con
`packaging/build.ps1 -Arch arm64` dal branch `release-0.3.0` (versione 0.3.0 da `pyproject.toml`).
Come nella 0.2.1, app e terminali sono stati avviati tramite `explorer.exe` (come un doppio clic), non come
processi figli di Claude, che vedono un `%LOCALAPPDATA%` virtualizzato. Interazione con la GUI: clic sulle
coordinate della finestra; screenshot della sola finestra di MTGtool.

**Punto di partenza.** 0.2.1 installata, dati dell'utente in `%LOCALAPPDATA%\MTGtool` con tre mazzi
(`GAIN&PAIN`, `LIESA-MIO`, `liesa`) più `prova-0.2.1` archiviato. La prova **non ha creato né modificato mazzi**:
nessuna versione salvata, nessun mazzo eliminato, nessun obiettivo salvato, nessun tag creato.

| # | Passo | Risultato | File |
|---|---|---|---|
| 0 | `build.ps1 -Arch arm64` (130 s) | `dist/MTGtool-0.3.0-arm64.msi`, 64,0 MB | `build.log` |
| 1 | Prima dell'aggiornamento | `mtgtool 0.2.1`; `deck list`: tre mazzi | `1-before-upgrade.txt` |
| 2 | `msiexec /i MTGtool-0.3.0-arm64.msi /qn` sopra la 0.2.1 | exit code **0** | `2-install-0.3.0.log.gz` |
| 3.2 | Terminale nuovo da Explorer: `where mtgtool`, `mtgtool --version` | `…\Programs\MTGtool\mtgtool.exe`, **`mtgtool 0.3.0`** | `3-version-colossal-plow-decklist.txt` |
| 3.3 | `mtgtool card "Colossal Plow"` (primo comando dopo l'aggiornamento) | parte da sola "Regole cambiate: aggiorno la classificazione delle carte…"; la tabella ruoli contiene **solo LIFEGAIN**: niente FAST_MANA né RAMP_ROCK | `3-version-colossal-plow-decklist.txt` |
| 3.4 | `mtgtool deck list`, `deck history liesa` | `liesa` presente con v1 e v2 | `3-version-colossal-plow-decklist.txt` |
| a | `MTGtoolGUI.exe`: si aprono le tre aree Mazzo, Analisi, Suggerimenti (mazzo `liesa`) | tutte e tre si aprono e mostrano dati (power 7,0; pilastri C 62 / E 56 / I 50 / W 59; 690,13 €) | `a1-area-mazzo-liesa.png`, `a2-area-analisi.png`, `a3-area-suggerimenti.png` |
| b | Tasto destro su `liesa` nella libreria | menu: Apri ultima versione, Rinomina…, Obiettivi del mazzo…, Copia lista per Moxfield, Archivia, **Elimina mazzo…**. Menu chiuso senza eliminare nulla | `b-menu-mazzo-elimina.png` |
| c | Menu → Obiettivi del mazzo… su `liesa`; clic sul tag **Drain** | il tag diventa attivo e compare il traguardo "Drain per turno" (min 4, max 9, ora 2,5). **Annulla**: nessun obiettivo salvato; il pannello Stato torna a "Nessun obiettivo — imposta" e `mtgtool deck goals liesa` dice "playstyle: nessuno, nessun traguardo" | `c-obiettivi-tag-drain.png`, `c2-dopo-annulla-nessun-obiettivo.png`, `4-final-state.txt` |
| d | Suggerimenti su `liesa`: "Spesa per le carte nuove", 50 €, Cerca suggerimenti | 38 suggerimenti, "se li applicassi tutti" **spesa 49,58 €** (≤ 50 €), vincoli rilassati: nessuno; **nessuna casella spuntata**, "Scelti da te: 0", "Porta nel mazzo" disattivato. Nulla portato nel mazzo | `d-suggerimenti-spesa-50.png` |
| e | Mazzo: clic sull'intestazione **Prezzo** → ordinato per prezzo crescente (0,11 € … 19,98 €), poi tasto destro sull'intestazione → **Rimuovi ordinamento** | menu con Ordina crescente / decrescente / Rimuovi ordinamento; dopo la scelta la lista torna all'ordine naturale (per nome entro il tipo) e la freccia sull'intestazione sparisce | `e1-ordinato-per-prezzo.png`, `e2-menu-intestazione-prezzo.png`, `e3-ordinamento-rimosso.png` |
| 4 | Stato finale | `mtgtool 0.3.0`; `deck list` identico a prima; `liesa` ancora a v2; nessun obiettivo salvato | `4-final-state.txt` |

## Cosa è emerso
1. **Riclassificazione dopo l'aggiornamento.** Il primo comando dopo l'installazione ha rigenerato i ruoli
   (`Classificazione carte…`) e ha richiesto più tempo che nella 0.2.1 (nell'ordine dei minuti; non cronometrato:
   la prima esecuzione è stata interrotta da me durante l'attesa e ripetuta, la seconda è terminata). Non ha cambiato
   i valori dei mazzi: `deck list` è identico a quello pre-aggiornamento (7,7 / 7,0 / 7,0).
2. **Dati lasciati sul PC.** Nessuna nuova versione dei mazzi; non è stato salvato alcun obiettivo.
   Resta nel database **un insieme di suggerimenti** creato dalla prova (d) (come gli insiemi #7/#8 della 0.2.1).
   L'app 0.3.0 è installata, GUI chiusa. Nessun tag creato (`v0.3.0` lo crea l'utente dopo il merge).
3. **Strumento di prova.** Gli screenshot sono ripresi dalla sola finestra di MTGtool; il menu contestuale di (b)
   e il menu a tendina di (e) compaiono come finestre figlie e sono nel file. Il tooltip visibile in `a1` è del
   puntatore del mouse, non un difetto.
