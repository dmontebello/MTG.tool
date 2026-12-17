# R08 — Prova finale dell’MSI ARM64 0.6.0, 17/12/2026

Windows 11 ARM64, utente senza diritti di amministratore. Installazione e terminali avviati tramite `explorer.exe`.

La prova si è fermata al passo 3. La 0.5.1 si installa, ma `mtgtool deck list` termina con codice 1 perché la 0.5.1
rifiuta le chiavi `max_cache_mb` e `prefetch_decks` in `[settings.images]`. Il comando ha riclassificato
35.073 carte in 48 secondi prima di riportare l’errore. Per proseguire serve una decisione sulla compatibilità
delle impostazioni nel passaggio temporaneo alla 0.5.1.

| # | Passo | Risultato | File |
|---|---|---|---|
| 1 | Stato prima della disinstallazione | `mtgtool 0.6.0`, `deck list` con codice 0, 16 mazzi e 1.068 JPG. «Scarica immagini su richiesta» era già attiva. | [`1-before.txt`](1-before.txt) |
| 2 | Disinstallazione dell’MSI ARM64 di R07 | `msiexec /x` con codice 0. Il database `mtgtool.sqlite` è ancora presente (`True`). | [`2-uninstall-0.6.0.txt`](2-uninstall-0.6.0.txt), [`log MSI compresso`](2-uninstall-0.6.0.log.gz) |
| 3 | Reinstallazione della 0.5.1 | `msiexec /i` con codice 0. In un nuovo terminale `mtgtool --version` restituisce `mtgtool 0.5.1`. `deck list` con codice 1 per `ConfigError`. Confronto della lista bloccato. | [`3-reinstall-0.5.1.txt`](3-reinstall-0.5.1.txt) |
| 4 | Build ARM64 0.6.0 | In attesa della risoluzione del passo 3. | |
| 5 | Aggiornamento alla nuova 0.6.0 | In attesa della risoluzione del passo 3. | |
| 6 | Impostazioni › Aspetto e Dati | In attesa della risoluzione del passo 3. | |
| 7 | Apertura di un altro mazzo durante il prefetch | In attesa della risoluzione del passo 3. | |
| 7b | Avanzamento nella barra di stato | In attesa della risoluzione del passo 3. | |
| 7c | Spesa per ruolo e nota Simulazione | In attesa della risoluzione del passo 3. | |
| 8 | Tooltip di un risultato `Swords` in `GAY&PAY` | In attesa della risoluzione del passo 3. | |
| 9 | Disattivazione delle immagini su richiesta | In attesa della risoluzione del passo 3. | |
| 10 | Stato finale della 0.6.0 | In attesa della risoluzione del passo 3. Al momento dell’arresto è installata la 0.5.1. | |
