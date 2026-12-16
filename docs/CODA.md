# Coda dei task di MTG.tool

La aggiorna solo l'architetto. Gli agenti eseguono il task che il prompt di Davide indica (o il primo `pronto`)
secondo `AGENTS.md` «Workflow git». Agente: `codex` = task piccoli alla lettera, `sonnet` = task più grandi,
`davide` = serve lui (dati, hardware, decisione).

| ID | Titolo | Agente | Stato | Specifica |
|---|---|---|---|---|
| R06 | Release 0.5.1 (T11 + T12), MSI ARM64 provato sopra la 0.5.0 | codex | fatto (PR #44) | `docs/tasks/R06-release-0.5.1.md` |
| T13 | Verifica dell'MSI x64 prodotto dalla GitHub Action | codex | in corso | `docs/tasks/T13-verifica-msi-x64.md` |
| T14 | Pulsanti standard di Qt in italiano («Sì» invece di «Yes») e riga «Dimensione» in MB con la virgola («7.549,5 MB») | codex | pronto dopo il merge di T13 | `docs/tasks/T14-italiano-pulsanti-dimensioni.md` |
| D1 | Collaudo dell'MSI x64 su un PC x64 (installazione sopra la precedente, dati intatti) | davide | serve un PC x64 | — |
| D2 | G2: taratura con almeno 15 mazzi vari e valori Commandersalt (`calibration/`) | davide → sonnet | servono i dati | doc 04 §15 |
| D3 | Distribuzione a terzi: repo pubblico o MSI in un repo pubblico separato | davide | decisione | — |
| D4 | Grafici «15 carte più care» e «Spesa per ruolo» (tolti in S01): servono ancora? | davide | decisione | — |
