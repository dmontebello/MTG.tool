# Coda dei task di MTG.tool

La aggiorna solo l'architetto. Agente: `codex` = specifica completa senza decisioni (eseguita alla lettera),
`sonnet` = task con scelte da fare, `davide` = serve lui (dati, hardware, decisione).
Stati: `da specificare`, `pronto`, `in corso`, `PR #N`, `fatto (PR #N)`, `bloccato: <motivo>`.

| ID | Titolo | Agente | Stato | Specifica |
|---|---|---|---|---|
| S10 | Immagini al passaggio del mouse, prefetch dei mazzi, cache con limite | sonnet | fatto (PR #49) | — |
| R07 | Release 0.6.0 (T14, T15, S10): CHANGELOG con le voci mancanti di T14 e T15, MSI ARM64 sopra la 0.5.1, prova a mano del criterio 1 di S10 | codex | pronto | `docs/tasks/R07-release-0.6.0.md` |
| T16 | Rifiniture della cache immagini (review S10): `deck_image_files` con una sola query invece di una per carta; `cache_split` protetto da `OSError`; passaggio del mouse e prefetch che scaricano la stessa carta sullo stesso `.part` | codex | da specificare | — |
| S11 | Colori e distinzione grafica dell'interfaccia: prima le tavole, poi il task | sonnet | da specificare | — |
| D1 | Collaudo dell'MSI x64 su un PC x64 (installazione sopra la precedente, dati intatti) | davide | serve un PC x64 | — |
| D2 | G2: taratura con almeno 15 mazzi vari e valori Commandersalt (`calibration/`) | davide → sonnet | servono i dati | doc 04 §15 |
| D3 | Distribuzione a terzi: repo pubblico o MSI in un repo pubblico separato | davide | decisione | — |
| D4 | Grafici «15 carte più care» e «Spesa per ruolo» (tolti in S01): servono ancora? | davide | decisione | — |
