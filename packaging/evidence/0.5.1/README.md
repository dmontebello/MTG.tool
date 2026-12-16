# Release 0.5.1 — prova dell’MSI ARM64 sopra la 0.5.0, 2026-12-16

Windows 11 ARM64. MSI per utente. Installazione e terminali avviati da `explorer.exe`. La prova si è fermata al punto 3 per una scrittura automatica nel database.

| # | Passo | Risultato | File |
|---|---|---|---|
| 0 | `packaging/build.ps1 -Arch arm64` | Exit **0**, 166,9 s, MSI di 64.130.394 byte | [`build.log`](build.log) |
| 1 | Stato prima dell’aggiornamento | `mtgtool 0.5.0`, due mazzi attivi, 21 JPG | [`1-before-upgrade.txt`](1-before-upgrade.txt) |
| 2 | Installazione silenziosa della 0.5.1 sopra la 0.5.0 | Exit **0** | [`2-install-0.5.1.log.gz`](2-install-0.5.1.log.gz) |
| 3 | Nuovo terminale da Explorer | `mtgtool 0.5.1`, tabella dei mazzi identica e 21 JPG. `deck list` ha riclassificato 35.073 carte in 23 s, scrivendo nel database. | [`3-after-upgrade.txt`](3-after-upgrade.txt) |
| 4 | Aiuto › Novità | Non eseguito | — |
| 5 | Immagini prima e dopo la selezione di una carta | Non eseguito | — |
| 6 | Svuotamento della cache e stato della finestra | Non eseguito | — |
| 7 | Stato finale | Non eseguito | — |
| 8 | `Test-Path` del changelog installato | Non eseguito | — |

## Cosa è emerso

`deck list` verifica la classificazione all’avvio. L’impronta delle regole include la versione dell’app, quindi il passaggio a 0.5.1 ha innescato la riclassificazione anche senza una migrazione dello schema. Il passo 2 di R06 ammette scritture solo nella cache immagini, ai punti 5 e 6 della tabella. Il blocco è registrato in `docs/OPEN_QUESTIONS.md`.
