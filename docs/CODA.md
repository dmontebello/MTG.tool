# Coda dei task di MTG.tool

La aggiorna solo l'architetto. Gli agenti eseguono il task che il prompt di Davide indica (o il primo `pronto`)
secondo `AGENTS.md` «Workflow git». Agente: `codex` = task piccoli alla lettera, `sonnet` = task più grandi,
`davide` = serve lui (dati, hardware, decisione).

| ID | Titolo | Agente | Stato | Specifica |
|---|---|---|---|---|
| R06 | Release 0.5.1 (T11 + T12), MSI ARM64 provato sopra la 0.5.0 | codex | fatto (PR #44) | — |
| T13 | Verifica dell'MSI x64 prodotto dalla GitHub Action | codex | fatto (PR #45): run verdi, MSI x64 estratto, `--version` 0.5.1 | — |
| T14 | Pulsanti standard di Qt in italiano («Sì» invece di «Yes») e riga «Dimensione» in MB con la virgola («7.549,5 MB») | codex | pronto | `docs/tasks/T14-italiano-pulsanti-dimensioni.md` |
| T15 | Area Mazzo, risultati e «Idee da EDHREC»: doppio clic e tasto destro → «Apri scheda carta»; si aggiunge solo con «Aggiungi selezionata» o dal menu; la selezione scarica l'immagine | codex | pronto dopo il merge di T14 | `docs/tasks/T15-scheda-dai-risultati.md` |
| S10 | Immagine nel tooltip già al passaggio del mouse (download singolo al mouse fermo, tooltip aggiornato da solo), immagini dei propri mazzi sempre in cartella (prefetch), le altre in rotazione con limite in MB, tetto di download al minuto | sonnet | pronto dopo il merge di T15 | `docs/tasks/S10-immagini-al-passaggio.md` |
| S11 | Colori e distinzione grafica dell'interfaccia: prima le tavole, poi il task | sonnet | da specificare | — |
| D1 | Collaudo dell'MSI x64 su un PC x64 (installazione sopra la precedente, dati intatti) | davide | serve un PC x64 | — |
| D2 | G2: taratura con almeno 15 mazzi vari e valori Commandersalt (`calibration/`) | davide → sonnet | servono i dati | doc 04 §15 |
| D3 | Distribuzione a terzi: repo pubblico o MSI in un repo pubblico separato | davide | decisione | — |
| D4 | Grafici «15 carte più care» e «Spesa per ruolo» (tolti in S01): servono ancora? | davide | decisione | — |
