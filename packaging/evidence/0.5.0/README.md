# Release 0.5.0 — prova reale dell'MSI ARM64 sopra la 0.4.0, 2026-12-16

PC: Windows 11 Pro ARM64, utente **senza** diritti di amministratore. MSI costruito con
`packaging/build.ps1 -Arch arm64` dal branch `release-0.5.0` (versione 0.5.0). Come nella 0.4.0, installazione,
terminali e GUI sono stati avviati tramite `explorer.exe`; clic su coordinate della finestra; screenshot della sola
finestra di MTGtool (i tooltip compaiono nello screenshot perché è una cattura dello schermo).

**Punto di partenza.** 0.4.0 installata; mazzi attivi `EMMARA` e `GAY&PAY` (comandante Liesa, Shroud of Dusk, v1, 100
carte), 4 archiviati. La cartella `images` **non esisteva** (0 file). La prova non ha creato né modificato mazzi, non
ha salvato versioni, obiettivi, temi o impostazioni (finestra Impostazioni chiusa con la X).

| # | Passo | Risultato | File |
|---|---|---|---|
| 0 | `build.ps1 -Arch arm64` (con `WIX_EXE` → `wix.cmd`, come nella 0.4.0) | `dist/MTGtool-0.5.0-arm64.msi`, 64,1 MB (64.122.110 byte), ~3 min | `build.log` |
| 1 | Prima: `--version`, `deck list`, cartella `images` | `mtgtool 0.4.0`; EMMARA 4,2 / 101,84 €, GAY&PAY 7,0 / 290,98 €; `images`: assente (0 file) | `1-before-upgrade.txt` |
| 2 | `msiexec /i MTGtool-0.5.0-arm64.msi /qn /l*v` sopra la 0.4.0 | exit code **0** | `2-install-0.5.0.log.gz` |
| 3 | Terminale nuovo da Explorer | `mtgtool 0.5.0`; primo comando: riclassificazione («Regole cambiate…», 35.073 carte in 33 s); `deck list` **identico** al passo 1; `card "Dockside Extortionist"` → «identity: R · **commander: banned**» | `3-after-upgrade.txt` |
| 4 | GUI › Impostazioni › Dati / Aspetto | «Immagini: 0 file, 0,0 MB» (coerente col passo 1), «Svuota immagini…» presente; «Scarica immagini su richiesta» **accesa** | `4-impostazioni.png`, `4b-impostazioni-aspetto.png` |
| 5 | Mazzo `GAY&PAY`: clic su Esper Sentinel (mai aperta), attesa 2,5 s, mouse sul nome | tooltip con **l'immagine vera** della carta sopra il testo; nuovo file `9415defa-…_normal.jpg`, 91.342 byte | `5-tooltip-mazzo.png` |
| 6 | Suggerimenti «Spesa per le carte nuove» 50 € → 36 suggerimenti; clic su «Entra» riga 3 (Absorb Vis), attesa, mouse | tooltip con immagine vera; nuovo file `5528886e-…`, 110.632 byte; **nessuna casella spuntata**, «Scelti da te: 0»; la riga combo è accorciata («… e altre 12», «… e altre 4») | `6a-suggerimenti-combo-accorciata.png`, `6b-tooltip-suggerimenti.png` |
| 7 | Analisi › EDHREC › Apri; clic su Talisman of Hierarchy, attesa, mouse | colonna «Sezione» con «**Artefatti di mana**» intero; tooltip con immagine vera; nuovo file `0c959368-…`, 74.312 byte | `7-edhrec-tooltip-sezione.png` |
| 8 | Mazzo: 10 pressioni di freccia giù senza fermarsi, poi fermo | **un solo file nuovo** (`642e0c48-…`, 93.547 byte, l'ultima carta); le carte attraversate (es. Soul Warden) restano senza immagine | `8-frecce-poi-fermo.png`, `8-images-dopo-frecce.txt` |
| 9 | Impostazioni › Dati › «Svuota immagini…» › Sì | conferma «Cancellare le immagini scaricate? Si riscaricano quando servono.»; la cartella `images` resta **vuota (0 `.jpg`)**; riga «0 file, 0,0 MB». Chiusa con la X | `9a-…`, `9b-conferma.png`, `9c-…` |
| 10 | Stato finale | `mtgtool 0.5.0`; `deck list` identico al passo 1; nessun `.jpg` in `images` | `10-final-state.txt` |

## Cosa è emerso
1. **Funziona sui dati veri** in tutti e tre i punti (Mazzo, Suggerimenti, EDHREC): download alla selezione ferma,
   tooltip con l'immagine, un solo file per la sequenza di frecce.
2. **Riga «Immagini» non aggiornata.** Nel passo 9a (dopo 4 download, Impostazioni riaperta) la riga diceva ancora
   «0 file, 0,0 MB»: il conteggio si legge all'avvio con la libreria e non si ricarica dopo i download. Dopo
   «Svuota immagini…» il valore è corretto per caso. Non c'è stato modo di vedere un valore non zero nella GUI.
3. **Testo «Pulizia immagini» in fondo alla finestra Impostazioni** dopo lo svuotamento (nome del job, rimasto
   visibile); cosmetico.
4. **Clic che si perde.** Dopo un tooltip il primo clic su una linguetta (Analisi, Suggerimenti) viene a volte
   ignorato: vale per l'automazione (la finestra era riportata in primo piano a ogni clic), non provato a mano.
5. **Dati lasciati sul PC.** Nessuna versione, obiettivo o tema salvati. Restano gli ultimi suggerimenti calcolati
   al passo 6 come insieme (come nella 0.4.0). `images` vuota. 0.5.0 installata, GUI chiusa. Nessun tag creato
   (`v0.5.0` lo crea l'utente dopo il merge).
