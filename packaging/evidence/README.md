# P4 — prova reale dell'MSI ARM64 (0.1.0 → 0.2.0), 2026-12-13

PC: Windows 11 Pro ARM64, utente **senza** diritti di amministratore. MSI costruiti con
`packaging/build.ps1 -Arch arm64` (0.1.0 e `-Version 0.2.0`; stesso codice, cambia solo la versione MSI).
Le app sono state avviate tramite `explorer.exe` (come un doppio clic), non come processi figli di Claude,
perché i processi figli dell'app Claude scrivono in un `%LOCALAPPDATA%` virtualizzato.

| # | Passo | Prova |
|---|---|---|
| 1 | `msiexec /i MTGtool-0.1.0-arm64.msi /qn` (exit 0): `%LOCALAPPDATA%\Programs\MTGtool\{mtgtool.exe, MTGtoolGUI.exe, _internal}`, voce nel menu Start, cartella in PATH utente | `p4-1-install-0.1.0.log.gz` |
| 2 | Primo avvio di `MTGtoolGUI.exe`: wizard (benvenuto → scarica e classifica ≈ 1 GB → token facoltativo → profilo → primo mazzo `liesa`) | `p4-2-first-run-wizard.png`, `p4-2b-…`, `p4-2c-…`, `p4-2d-…`, `p4-2e-…`, `p4-3-main-overview.png` |
| 3 | `mtgtool --version` da un **nuovo terminale** (Windows Terminal aperto da Explorer): `where mtgtool` → `…\Programs\MTGtool\mtgtool.exe`, `mtgtool 0.1.0` | `p4-3-new-terminal.png`, `p4-3-mtgtool-version.txt` |
| 4 | Simulazione 5000 partite dalla GUI: 1 solo `MTGtoolGUI.exe` con finestra; il processo figlio `--multiprocessing-fork` compare ≈ 1 s e sparisce; nessuna finestra in più | `p4-4-simulation-processes.log`, `p4-4-simulation-running.png` |
| 5 | Ottimizzazione (budget 150 €) dalla GUI: figlio presente durante il calcolo, poi 1 solo processo e 1 sola finestra; max 2 processi in contemporanea | `p4-5-optimize-processes.log`, `p4-5-optimize-result.png` |
| 6 | Aggiornamento: doppio clic su `MTGtool-0.2.0-arm64.msi` (MajorUpgrade): un solo prodotto registrato (0.2.0), file sostituiti, `mtgtool.sqlite` (303.497.216 byte, 13:44) e mazzo `liesa` intatti; la GUI riparte con il mazzo | `p4-6-state-before-upgrade.txt`, `p4-6-state-after-upgrade.txt`, `p4-6-msi-registration-after-upgrade.txt`, `p4-6-gui-after-upgrade.png` |
| 7 | `msiexec /x` (exit 0): cartella programma, voce Start e PATH rimossi; `%LOCALAPPDATA%\MTGtool` (database 303 MB, cache, log) **ancora presente** | `p4-7-uninstall.log.gz`, `p4-7-state-after-uninstall.txt` |

`p2-build-0.2.0.log`: output di `build.ps1 -Arch arm64 -Version 0.2.0` (PyInstaller + WiX, 114 s).
