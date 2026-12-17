# Coda dei task di MTG.tool

La aggiorna solo l'architetto. Agente: `codex` = specifica completa senza decisioni (eseguita alla lettera),
`sonnet` = task con scelte da fare, `davide` = serve lui (dati, hardware, decisione).
Stati: `da specificare`, `pronto`, `in corso`, `PR #N`, `fatto (PR #N)`, `bloccato: <motivo>`.

| ID | Titolo | Agente | Stato | Specifica |
|---|---|---|---|---|
| R07 | Release 0.6.0 (T14, T15, S10): versione, CHANGELOG, prova reale | codex | fatto (PR #50); tag sospeso: app ferma durante il prefetch | — |
| T16 | Prefetch con un job per immagine (l'app non si blocca), immagine nel tooltip dei risultati, `deck_image_files` in una query, riga vuota nel CHANGELOG | codex | pronto | `docs/tasks/T16-prefetch-senza-blocchi.md` |
| R08 | Release 0.6.0 dopo T16: data del CHANGELOG, MSI ARM64, prova reale dei passi 4, 7, 8 di R07, poi tag `v0.6.0` di Davide | codex | da specificare (dopo T16) | — |
| S11 | Colori e distinzione grafica dell'interfaccia: prima le tavole, poi il task | sonnet | da specificare | — |
| D1 | Collaudo dell'MSI x64 su un PC x64 (installazione sopra la precedente, dati intatti) | davide | serve un PC x64 | — |
| D2 | G2: taratura con almeno 15 mazzi vari e valori Commandersalt (`calibration/`) | davide → sonnet | servono i dati | doc 04 §15 |
| D3 | Distribuzione a terzi: repo pubblico o MSI in un repo pubblico separato | davide | decisione | — |
| D4 | Grafici «15 carte più care» e «Spesa per ruolo» (tolti in S01): servono ancora? | davide | decisione | — |
