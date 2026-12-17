# Release 0.6.0 — prova dell’MSI ARM64 sopra la 0.5.1, 2026-12-17

Windows 11 ARM64, utente senza diritti di amministratore. Installazione, terminali e GUI avviati da `explorer.exe`;
build con `WIX_EXE` (WiX 5.0.2). Screenshot della sola finestra (o dello schermo, dove indicato).

| # | Passo | Risultato | File |
|---|---|---|---|
| 0 | `packaging/build.ps1 -Arch arm64` | Exit **0**, 112,8 s, MSI di 64.138.586 byte | [`build.log`](build.log) |
| 1 | Stato prima | `mtgtool 0.5.1`, EMMARA e GAY&PAY, **7** JPG | [`1-before-upgrade.txt`](1-before-upgrade.txt) |
| 2 | `msiexec /i … /qn /l*v` sopra la 0.5.1 | Exit **0** (ProductVersion 0.5.1 → 0.6.0) | [`2-install-0.6.0.log.gz`](2-install-0.6.0.log.gz) |
| 3 | Nuovo terminale da Explorer | `mtgtool 0.6.0`, tabella dei mazzi identica al passo 1. `deck list` ha riclassificato 35.073 carte in 23 s (regole cambiate con la versione, come in R06). | [`3-after-upgrade.txt`](3-after-upgrade.txt) |
| 4 | GUI aperta, 60 s senza toccare niente; poi conta i `.jpg` | Prima con l'interruttore spento: **7 → 7** (non verificabile, vedi sotto). Dopo aver acceso «Scarica immagini su richiesta» (con il tuo ok): **8 → 98 in 60 s**, poi **161** a prefetch finito (tutte le carte dei mazzi). Nessun «Immagini dei mazzi» né «Annulla» per il prefetch (resta quiet). Il «Annulla» visibile nello screenshot è del calcolo «Obiettivi del mazzo» dopo il salvataggio. | [`4-barra-di-stato.jpg`](4-barra-di-stato.jpg), [`4b-prefetch-60s-barra-di-stato.jpg`](4b-prefetch-60s-barra-di-stato.jpg) |
| 5 | Aiuto › Novità | In alto «0.6.0 — 17/12/2026» con le voci di S10, T15, T14 | [`5-novita.jpg`](5-novita.jpg) |
| 6 | Impostazioni › Dati | «Immagini dei tuoi mazzi: 7 file, 0,7 MB (tenute sempre)», «Altre immagini: 0 file, 0,0 MB su 300 MB», spinbox = 300 MB, casella «Scarica in anticipo…» spuntata, «Dimensione 7.966,9 MB» con la virgola (T14). Chiusa con la X. | [`6a-impostazioni-dati.jpg`](6a-impostazioni-dati.jpg) |
| 7 | GAY&PAY, ricerca `Swords`, doppio clic su «Mind Swords» | Si apre la scheda carta; chiusa, il mazzo resta 100/100, v1 (T15) | [`7-scheda-carta.jpg`](7-scheda-carta.jpg) |
| 8 | Mouse fermo su una carta dei risultati (`Swords`), senza clic | Interruttore acceso: il passaggio del mouse **scarica** l'immagine (161 → 162), ma il tooltip dei **risultati di ricerca resta solo testo**, anche rimettendo il mouse sulla carta già in cache. Nella **lista del mazzo** il tooltip con immagine compare da solo (Lotho, Corrupt Shirriff). Criterio 1 di S10 **non soddisfatto sui risultati**. | [`8a-…`](8a-tooltip-senza-immagine-interruttore-spento.jpg), [`8b-risultati-tooltip-senza-immagine.jpg`](8b-risultati-tooltip-senza-immagine.jpg), [`8c-lista-mazzo-tooltip-con-immagine.jpg`](8c-lista-mazzo-tooltip-con-immagine.jpg) |
| 9 | Impostazioni › Dati › «Svuota immagini…» | Conferma con pulsanti **«Sì»/«No»** (T14). Premuto «No», chiusa con la X; le immagini sono rimaste. | [`9-conferma-svuota.jpg`](9-conferma-svuota.jpg) |
| 10 | Stato finale | `mtgtool 0.6.0`, tabella dei mazzi uguale al passo 1, **162** JPG; `settings.toml`: `enabled = false` come prima | [`10-final-state.txt`](10-final-state.txt) |

## Cosa è emerso

- **Interruttore immagini.** Su questo PC «Scarica immagini su richiesta» (Impostazioni › Aspetto) era **spento** ([`6b`](6b-impostazioni-aspetto.jpg)); così prefetch e passaggio del mouse non scaricano (voluto). Con il via libera di Davide l'ho acceso, salvato, rifatto i passi 4 e 8 e **rimesso spento e salvato** (`enabled = false`). È l'unica impostazione salvata.
- **Prefetch (passo 4): ok.** 8 → 98 JPG in 60 s, 161 alla fine.
- **Possibile difetto di S10 (passo 8).** Il tooltip delle carte nei **risultati di ricerca** non mostra l'immagine, benché il download parta; `ImageFetcher.fetched` aggiorna solo il tooltip della lista del mazzo (`DeckArea.image_ready`). Decisione all'architetto.
- **UI lenta durante il prefetch.** Selezionando GAY&PAY mentre il prefetch girava, il mazzo è rimasto a «0 / 100 carte» (barra «Valori marginali») per circa un minuto, poi si è caricato.
- Il primo `deck list` dopo l'aggiornamento ha riclassificato 35.073 carte in 23 s (come in R06).
- Nessun mazzo, versione, obiettivo o tema creato, modificato o salvato. Immagini scaricate: 162 in tutto (7 iniziali + prefetch + hover + 1 di prova da script).
- Build: `uv` non era nel PATH (shim su `python -m uv`) e `WIX_EXE` puntava a un WiX 5.0.2 già scaricato.

Prova finale dopo T16: [`r08/`](r08/README.md).
