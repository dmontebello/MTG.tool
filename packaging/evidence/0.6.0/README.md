# Release 0.6.0 — prova dell’MSI ARM64 sopra la 0.5.1, 2026-12-17

Windows 11 ARM64, utente senza diritti di amministratore. Installazione, terminali e GUI avviati da `explorer.exe`;
build con `WIX_EXE` (WiX 5.0.2). Screenshot della sola finestra (o dello schermo, dove indicato).

| # | Passo | Risultato | File |
|---|---|---|---|
| 0 | `packaging/build.ps1 -Arch arm64` | Exit **0**, 112,8 s, MSI di 64.138.586 byte | [`build.log`](build.log) |
| 1 | Stato prima | `mtgtool 0.5.1`, EMMARA e GAY&PAY, **7** JPG | [`1-before-upgrade.txt`](1-before-upgrade.txt) |
| 2 | `msiexec /i … /qn /l*v` sopra la 0.5.1 | Exit **0** (ProductVersion 0.5.1 → 0.6.0) | [`2-install-0.6.0.log.gz`](2-install-0.6.0.log.gz) |
| 3 | Nuovo terminale da Explorer | `mtgtool 0.6.0`, tabella dei mazzi identica al passo 1. `deck list` ha riclassificato 35.073 carte in 23 s (regole cambiate con la versione, come in R06). | [`3-after-upgrade.txt`](3-after-upgrade.txt) |
| 4 | GUI aperta, 60 s senza toccare niente (poi altri ~90 s) | **NON VERIFICATO**: JPG **7 → 7**, non crescono. Nella barra di stato nessun «Immagini dei mazzi» né «Annulla». Causa: vedi sotto. | [`4-barra-di-stato.jpg`](4-barra-di-stato.jpg) |
| 5 | Aiuto › Novità | In alto «0.6.0 — 17/12/2026» con le voci di S10, T15, T14 | [`5-novita.jpg`](5-novita.jpg) |
| 6 | Impostazioni › Dati | «Immagini dei tuoi mazzi: 7 file, 0,7 MB (tenute sempre)», «Altre immagini: 0 file, 0,0 MB su 300 MB», spinbox = 300 MB, casella «Scarica in anticipo…» spuntata, «Dimensione 7.966,9 MB» con la virgola (T14). Chiusa con la X. | [`6a-impostazioni-dati.jpg`](6a-impostazioni-dati.jpg) |
| 7 | GAY&PAY, ricerca `Swords`, doppio clic su «Mind Swords» | Si apre la scheda carta; chiusa, il mazzo resta 100/100, v1 (T15) | [`7-scheda-carta.jpg`](7-scheda-carta.jpg) |
| 8 | Mouse fermo su una carta dei risultati, 4 s e poi 9 s | **NON VERIFICATO**: compare solo il tooltip testuale, **senza immagine**; nessun JPG scaricato. Causa: vedi sotto. | [`8-tooltip-senza-immagine.jpg`](8-tooltip-senza-immagine.jpg) |
| 9 | Impostazioni › Dati › «Svuota immagini…» | Conferma con pulsanti **«Sì»/«No»** (T14). Premuto «No», chiusa con la X; le immagini sono rimaste. | [`9-conferma-svuota.jpg`](9-conferma-svuota.jpg) |
| 10 | Stato finale | `mtgtool 0.6.0`, tabella dei mazzi uguale al passo 1, **8** JPG (vedi sotto) | [`10-final-state.txt`](10-final-state.txt) |

## Cosa è emerso

- **Passi 4 e 8 non provati.** Su questo PC Impostazioni › Aspetto ha «Scarica immagini su richiesta» **disattivato**
  ([`6b-impostazioni-aspetto.jpg`](6b-impostazioni-aspetto.jpg)), scelta salvata dall’utente. Con quell’interruttore spento il
  prefetch e il passaggio del mouse non scaricano (comportamento voluto: `images.enabled` governa entrambi). Il task vieta di
  salvare impostazioni, quindi non l’ho acceso. Serve la prova con l’interruttore attivo: a mano (passi 4 e 8) o con un via
  libera di Davide a cambiarlo.
- Controllo a parte, fuori dalla GUI: con le immagini abilitate in un processo di prova, `prefetch_list` sul database reale
  elenca 152 carte mancanti e `fetch_image` ne scarica una senza errori. Quel download (`0ff767b1-…_normal.jpg`) è l’unica
  scrittura in più e spiega gli **8** JPG finali invece di 7.
- Nessun mazzo, versione, obiettivo, tema o impostazione è stato creato, modificato o salvato.
- Per la build: `uv` non era nel PATH (usato `python -m uv` tramite uno shim) e `WIX_EXE` puntava a un WiX 5.0.2 già scaricato.
