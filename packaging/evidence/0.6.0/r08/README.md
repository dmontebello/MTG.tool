# R08 — Prova finale dell’MSI ARM64 0.6.0, 17/12/2026

Windows 11 ARM64, utente senza diritti di amministratore. Installazione e terminali avviati tramite `explorer.exe`.

`deck list` fallisce perché la 0.5.1 non conosce le chiavi della 0.6.0 in `settings.toml`: ritorno a una versione precedente,
non supportato. Il confronto si fa al passo 5. Il comando ha riclassificato 35.073 carte in 48 secondi prima dell’errore.
[Decisione dell’architetto](https://github.com/dmontebello/MTG.tool/pull/64#issuecomment-7816615019).

La 0.6.0 si è installata sopra la 0.5.1. Il primo `deck list` dopo l’aggiornamento ha riclassificato 35.073 carte
in 47 secondi e ha restituito la stessa lista di 16 mazzi del passo 1. La prova si è fermata al controllo del registro
del passo 5. La voce `MTGtool` 0.6.0 è in `HKLM` a 64 bit. In `HKCU` il conteggio è zero in entrambe le viste.

| # | Passo | Risultato | File |
|---|---|---|---|
| 1 | Stato prima della disinstallazione | `mtgtool 0.6.0`, `deck list` con codice 0, 16 mazzi e 1.068 JPG. «Scarica immagini su richiesta» era già attiva. | [`1-before.txt`](1-before.txt) |
| 2 | Disinstallazione dell’MSI ARM64 di R07 | `msiexec /x` con codice 0. Il database `mtgtool.sqlite` è ancora presente (`True`). | [`2-uninstall-0.6.0.txt`](2-uninstall-0.6.0.txt), [`log MSI compresso`](2-uninstall-0.6.0.log.gz) |
| 3 | Reinstallazione della 0.5.1 | `msiexec /i` con codice 0 e `mtgtool --version` = 0.5.1. Passo valido secondo la decisione dell’architetto. Confronto della lista al passo 5. | [`3-reinstall-0.5.1.txt`](3-reinstall-0.5.1.txt) |
| 4 | Build ARM64 0.6.0 con WiX 5.0.2 | Codice 0, 121,2 s. MSI di 64.142.682 byte. | [`build.log`](build.log) |
| 5 | Aggiornamento alla nuova 0.6.0 | `msiexec /i` con codice 0. `mtgtool --version` = 0.6.0. `deck list` con codice 0 e 16 mazzi identici al passo 1. Criterio del registro non soddisfatto: zero voci in `HKCU`, una voce 0.6.0 in `HKLM` a 64 bit. | [`5-after-upgrade.txt`](5-after-upgrade.txt) |
| 6 | Impostazioni › Aspetto e Dati | In attesa della risoluzione del passo 5. | |
| 7 | Apertura di un altro mazzo durante il prefetch | In attesa della risoluzione del passo 5. | |
| 7b | Avanzamento nella barra di stato | In attesa della risoluzione del passo 5. | |
| 7c | Spesa per ruolo e nota Simulazione | In attesa della risoluzione del passo 5. | |
| 8 | Tooltip di un risultato `Swords` in `GAY&PAY` | In attesa della risoluzione del passo 5. | |
| 9 | Disattivazione delle immagini su richiesta | In attesa della risoluzione del passo 5. | |
| 10 | Stato finale della 0.6.0 | In attesa della risoluzione del passo 5. Al momento dell’arresto è installata la nuova 0.6.0. | |
