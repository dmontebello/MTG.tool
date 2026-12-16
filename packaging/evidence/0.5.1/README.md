# Release 0.5.1 — prova dell’MSI ARM64 sopra la 0.5.0, 2026-12-16

Windows 11 ARM64. MSI per utente. Installazione, terminali e GUI avviati da `explorer.exe`.

| # | Passo | Risultato | File |
|---|---|---|---|
| 0 | `packaging/build.ps1 -Arch arm64` | Exit **0**, 166,9 s, MSI di 64.130.394 byte | [`build.log`](build.log) |
| 1 | Stato prima dell’aggiornamento | `mtgtool 0.5.0`, due mazzi attivi, 21 JPG | [`1-before-upgrade.txt`](1-before-upgrade.txt) |
| 2 | Installazione silenziosa della 0.5.1 sopra la 0.5.0 | Exit **0** | [`2-install-0.5.1.log.gz`](2-install-0.5.1.log.gz) |
| 3 | Nuovo terminale da Explorer | `mtgtool 0.5.1`, tabella dei mazzi identica e 21 JPG. `deck list` ha riclassificato 35.073 carte in 23 s, scrivendo nel database. | [`3-after-upgrade.txt`](3-after-upgrade.txt) |
| 4 | Aiuto › Novità | Finestra «Novità» con «0.5.1 — 16/12/2026» in cima | [`4-novita.jpg`](4-novita.jpg) |
| 5 | Impostazioni › Dati prima e dopo un clic su Indulging Patrician in `GAY&PAY` | Da **21 file, 2,0 MB** a **22 file, 2,1 MB**, senza riavvio | [`5a-immagini-prima.jpg`](5a-immagini-prima.jpg), [`5b-immagini-dopo.jpg`](5b-immagini-dopo.jpg) |
| 6 | Impostazioni › Dati › Svuota immagini… › conferma «Yes» | **0 file, 0,0 MB**. In basso non compaiono «Pulizia immagini» né «Annulla». Impostazioni chiuse con la X. | [`6-immagini-svuotate.jpg`](6-immagini-svuotate.jpg) |
| 7 | Stato finale | `mtgtool 0.5.1`, tabella dei mazzi identica al punto 1, **0 JPG** | [`7-final-state.txt`](7-final-state.txt) |
| 8 | `Test-Path` del changelog installato | **`True`** per `%LOCALAPPDATA%\Programs\MTGtool\_internal\CHANGELOG.md` | [`8-changelog-installato.txt`](8-changelog-installato.txt) |

## Cosa è emerso

Il primo `deck list` dopo l’aggiornamento ha riclassificato 35.073 carte in 23 s. L’impronta delle regole include la versione dell’app. L’architetto ha confermato che la riclassificazione automatica è prevista per R06. La tabella dei mazzi è identica prima e dopo l’aggiornamento.
