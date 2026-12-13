# Release 0.2.0 — prova reale dell'MSI ARM64, 2026-12-13

PC: Windows 11 Pro ARM64, utente **senza** diritti di amministratore. MSI costruito con
`packaging/build.ps1 -Arch arm64` dal branch `release-0.2.0` (versione 0.2.0 da `pyproject.toml`, senza
`-Version`: ora la versione viene solo dal file). Come in P4, le app e i terminali sono stati avviati
tramite `explorer.exe` (come un doppio clic) e non come processi figli di Claude, che vedono un
`%LOCALAPPDATA%` virtualizzato. Interazione con la GUI: UI Automation e clic sulle coordinate della finestra.

**Punto di partenza.** Nessuna versione installata (l'MSI 0.1.0/0.2.0 di P4 era stato disinstallato);
dati dell'utente già presenti in `%LOCALAPPDATA%\MTGtool` (database di 303 MB creato da P4, mazzo `liesa` v1).
Quindi installazione **da zero** con i dati esistenti.

| # | Passo | Prova |
|---|---|---|
| 0 | `build.ps1 -Arch arm64` (PyInstaller + WiX, 127 s): `dist/MTGtool-0.2.0-arm64.msi`, 63,8 MB | `build.log` |
| 1 | Stato prima dell'installazione: nessuna versione, `mtgtool` non nel PATH, dati presenti (`mtgtool.sqlite` 303.497.216 byte) | `1-state-before-install.txt` |
| 2 | `msiexec /i MTGtool-0.2.0-arm64.msi /qn` (exit 0, senza admin). Poi da un terminale aperto da Explorer: `mtgtool --version` → `mtgtool 0.2.0`, `deck list` mostra `liesa v1` intatto, cartella programma con i due exe | `2-install-0.2.0.log.gz`, `2-state-after-install.txt` |
| 3 | `MTGtoolGUI.exe` avviato da Explorer: il wizard di primo avvio **non** compare (dati e impostazioni già presenti), si apre Liesa | `3-gui-liesa-opened.png` |
| 4 | Analisi: Carte e Mana (poi riprese su v2, dopo il salvataggio) | `4-analysis-carte.png`, `4-analysis-mana.png` |
| 5 | Versioni con la sola v1 | `5-versioni.png` |
| 6 | Suggerimenti budget: pagina vuota all'apertura, budget 150 € predefinito, "Porta in Modifica" disattivo | `6-suggestions-page-empty.png` |
| 7 | "Cerca suggerimenti" a 150 €: insieme #2, 41 suggerimenti, **nessuna casella spuntata** (tutti i 13 elementi visibili `Off`; "Selezionati: 0", "Porta in Modifica" disattivo). Durante la ricerca 2 processi `MTGtoolGUI` (il figlio di calcolo), poi 1 e 1 sola finestra | `7-suggestions-150-nothing-checked.png`, `7-suggestions-checkbox-state-before.txt`, `7-suggestions-run-processes.log` |
| 8 | Scelti **a mano** 3 suggerimenti (n° 4 Animate Dead → Scrounge for Eternity, n° 6 Phyrexian Arena → Silent Clearing, n° 8 Grave Pact → Northampton Farm) con 3 clic sulle caselle: "Selezionati: 3 · Δ prezzo −24,68 € · C +7,1 · E +2,2 · I +1,8 · W +1,9", "Porta in Modifica" attivo | `8-suggestions-3-picked.png`, `8-suggestions-3-picked-state.txt` |
| 9 | "Porta in Modifica": il pannello Modifica contiene **solo** le 3 coppie scelte (−/+ ×3) con i delta; la versione è ancora la v1 | `9-editor-with-3-picked.png` |
| 10 | "Salva versione…" chiede la nota obbligatoria; nota: "Release 0.2.0 prova: 3 scelte dai suggerimenti budget" | `10-save-note-dialog.png` |
| 11 | Salvata **v2** (688,16 €, power 7,0); il pannello Modifica riparte da v2 senza modifiche | `11-after-save.png`, `12-versioni-after-save.png` |
| 12 | CLI (terminale aperto da Explorer): `mtgtool optimize liesa --budget 150` → insieme #3 (da v2, 41 suggerimenti) e "Se li applicassi tutti" informativo. `deck history` identico prima e dopo (v1, v2): nessuna versione creata | `13-cli-optimize-150.txt` |
| 13 | `mtgtool deck edit liesa --suggestions 3 --pick 1 --preview`: anteprima (`+ 1 Sol Talisman`, avviso "101 carte" perché è una sola entrata), "nothing was saved", `deck history` invariato. Senza `--pick` rifiuta ("nothing is pre-selected"); `deck accept` e `optimize --apply` non esistono (exit 2) | `14-cli-deck-edit-suggestions-preview.txt` |

## Cosa è emerso

1. **Dati già classificati da una versione precedente.** Dopo l'aggiornamento il database contiene i ruoli
   calcolati da 0.1.0: Colossal Plow risulta ancora FAST_MANA/RAMP_ROCK (guardia O3 non applicata) e
   compare tra i suggerimenti ("Exquisite Blood → Colossal Plow", n° 1). La correzione agisce solo dopo
   `mtgtool classify` (o un sync completo). Nessun passo dell'installazione o del primo avvio lo fa:
   conviene ripetere la classificazione quando cambia `algo_version`/le regole. Prova: `15-roles-after-upgrade-colossal-plow.txt`.
   **Non ho eseguito `classify` sul database dell'utente.**
2. **Terminali e PATH.** `mtgtool` è risolto nei terminali aperti da Explorer dopo l'installazione (come in P4).
3. La pagina Suggerimenti budget ha richiesto un clic sulla cella della casella: l'automazione UI "toggle"
   non cambia lo stato (Qt non lo espone), quindi le selezioni sono state fatte con il mouse. È un limite
   dello strumento di prova, non della GUI.
4. **Dati lasciati sul PC.** Il mazzo `liesa` ora ha **v2** (la prova richiesta) e il database contiene gli insiemi
   di suggerimenti #2 e #3; la v1 è intatta. L'app è lasciata installata (0.2.0), GUI chiusa.
