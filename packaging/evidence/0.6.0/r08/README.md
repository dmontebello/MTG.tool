# R08 — Prova finale dell’MSI ARM64 0.6.0, 17/12/2026

Windows 11 ARM64, utente senza diritti di amministratore. Installazione e terminali avviati tramite `explorer.exe`.

`deck list` fallisce perché la 0.5.1 non conosce le chiavi della 0.6.0 in `settings.toml`: ritorno a una versione precedente,
non supportato. Il confronto si fa al passo 5. Il comando ha riclassificato 35.073 carte in 48 secondi prima dell’errore.
[Decisione dell’architetto](https://github.com/dmontebello/MTG.tool/pull/64#issuecomment-7816615019).

La 0.6.0 si è installata sopra la 0.5.1. Il primo `deck list` dopo l’aggiornamento ha riclassificato 35.073 carte
in 47 secondi e ha restituito la stessa lista di 16 mazzi del passo 1.
[Decisione dell’architetto sul registro](https://github.com/dmontebello/MTG.tool/pull/64#issuecomment-7818000498).

| # | Passo | Risultato | File |
|---|---|---|---|
| 1 | Stato prima della disinstallazione | `mtgtool 0.6.0`, `deck list` con codice 0, 16 mazzi e 1.068 JPG. «Scarica immagini su richiesta» era già attiva. | [`1-before.txt`](1-before.txt) |
| 2 | Disinstallazione dell’MSI ARM64 di R07 | `msiexec /x` con codice 0. Il database `mtgtool.sqlite` è ancora presente (`True`). | [`2-uninstall-0.6.0.txt`](2-uninstall-0.6.0.txt), [`log MSI compresso`](2-uninstall-0.6.0.log.gz) |
| 3 | Reinstallazione della 0.5.1 | `msiexec /i` con codice 0 e `mtgtool --version` = 0.5.1. Passo valido secondo la decisione dell’architetto. Confronto della lista al passo 5. | [`3-reinstall-0.5.1.txt`](3-reinstall-0.5.1.txt) |
| 4 | Build ARM64 0.6.0 con WiX 5.0.2 | Codice 0, 121,2 s. MSI di 64.142.682 byte. | [`build.log`](build.log) |
| 5 | Aggiornamento alla nuova 0.6.0 | `msiexec /i` con codice 0. `mtgtool --version` = 0.6.0. `deck list` con codice 0 e 16 mazzi identici al passo 1. Una sola voce MTGtool 0.6.0 nel registro (HKLM 64 bit, dove Windows Installer registra anche l'MSI per-utente): criterio soddisfatto (decisione dell'architetto). | [`5-after-upgrade.txt`](5-after-upgrade.txt) |
| 6 | Impostazioni › Aspetto e Dati | Salvato con «Scarica immagini su richiesta» già attiva. Dopo «Svuota immagini…», entrambe le categorie in Dati mostrano `0 file`. GUI chiusa. | [`6-dati-immagini-vuote.jpg`](6-dati-immagini-vuote.jpg) |
| 7 | Apertura di un altro mazzo durante il prefetch | Primo cambio da Anhelo a GAY&PAY: clic dopo 9,19 s dalla prima osservazione della libreria, lista a `100 / 100 carte` entro 6,2 s dal clic. Un secondo cambio è rimasto a `0 / 100 carte` per almeno 151 s e il prefetch si è fermato. Dopo il riavvio di recupero, la lista ha impiegato 1,59 s e i download sono ripartiti. Conteggi: 7 al clic, 71 a 60 s e 1.057 JPG a coda percorsa. | [`7-prefetch.txt`](7-prefetch.txt), [`7-mazzo-caricato.jpg`](7-mazzo-caricato.jpg), [`7-caricamento-ripetuto.jpg`](7-caricamento-ripetuto.jpg) |
| 7b | Avanzamento nella barra di stato | Durante la lettura della libreria al riavvio di recupero, la barra mostra `16/16 (100%)` e `circa 0 s alla fine`. | [`7b-avanzamento.jpg`](7b-avanzamento.jpg) |
| 7c | Spesa per ruolo e nota Simulazione | Tutte le etichette sono leggibili. La nota mostra `5000 partite · seed 20261212 · personalizzata`. Le Impostazioni usano 7.000 partite con lo stesso seed. La verifica in sola lettura ha trovato zero simulazioni salvate corrispondenti alle Impostazioni fra le versioni non archiviate. | [`7c-analisi.jpg`](7c-analisi.jpg) |
| 8 | Tooltip di un risultato `Swords` in `GAY&PAY` | passo 8 da provare a mano | |
| 9 | Disattivazione delle immagini su richiesta | In attesa dello sblocco del desktop Windows. | |
| 10 | Stato finale della 0.6.0 | In attesa del passo 9. | |
