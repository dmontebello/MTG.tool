# Release 0.4.0 — prova reale dell'MSI ARM64 sopra la 0.3.0, 2026-12-16

PC: Windows 11 Pro ARM64, utente **senza** diritti di amministratore. MSI costruito con
`packaging/build.ps1 -Arch arm64` dal branch `release-0.4.0` (versione 0.4.0 da `pyproject.toml`). Come nella 0.3.0,
installazione, terminali e GUI sono stati avviati tramite `explorer.exe` (come un doppio clic), non come processi
figli di Claude (che vedono un `%LOCALAPPDATA%` virtualizzato). Interazione con la GUI: clic sulle coordinate della
finestra; screenshot della sola finestra di MTGtool.

**Punto di partenza.** 0.3.0 installata; dati dell'utente in `%LOCALAPPDATA%\MTGtool` con due mazzi attivi
(`EMMARA`, `GAY&PAY`) e 4 archiviati. **Il mazzo `liesa` citato dal task non esiste più su questo PC**: i passi 7 e 9
sono stati fatti su `GAY&PAY` (comandante Liesa, Shroud of Dusk, v1, 100 carte). La prova **non ha creato né
modificato mazzi**: nessuna versione salvata, nessun obiettivo o tema salvato, nessun mazzo eliminato.

| # | Passo | Risultato | File |
|---|---|---|---|
| 0 | `build.ps1 -Arch arm64` (145 s) | `dist/MTGtool-0.4.0-arm64.msi`, 64,1 MB. Il primo tentativo si è fermato a «wix non riconosciuto» (WiX non è nel PATH di questo PC: ho rilanciato con `WIX_EXE` che punta a un `wix.cmd` che esegue `wix.dll` estratto dal pacchetto NuGet 5.0.2, come nella 0.2.0) | `build.log` |
| 1 | Prima dell'aggiornamento | `mtgtool 0.3.0`; `deck list`: EMMARA 4,2 / 101,84 €, GAY&PAY 7,0 / 290,98 € | `1-before-upgrade.txt` |
| 2 | `msiexec /i MTGtool-0.4.0-arm64.msi /qn /l*v` sopra la 0.3.0 | exit code **0** | `2-install-0.4.0.log.gz` |
| 3 | Terminale nuovo da Explorer: `where`, `--version`, `deck list`, `card "Dockside Extortionist"` | `mtgtool 0.4.0`; primo comando: «Regole cambiate: aggiorno la classificazione delle carte…» (35.073 carte in 23 s); `deck list` **identico** al passo 1; la migrazione 008 è passata senza errori (le carte non risultano ancora bandite: «commander legal: no» anche per Dockside, che il vecchio database non distingueva) | `3-after-upgrade.txt` |
| 4 | `mtgtool sync --check` (rete vera) | **Le due query Scryfall funzionano** (nessun HTTP 400), exit 0: «new cards (since 2026-12-15): 0», **81 «newly banned»** (carte bandite non ancora distinte nel database), «unbanned: -» | `4-sync-check.txt` |
| 5 | Avvio di `MTGtoolGUI.exe` | barra: «Su Scryfall ci sono 81 cambi di ban (bandite: Adriana's Valor, Advantageous Proclamation, Amulet of Quoz e altre 78).» con «Aggiorna carte» e «Più tardi»; pallino su «Aggiorna dati ●». Nessuna carta nuova dal 15/12 | `5-barra-avvio.png` |
| 6 | Clic su «Aggiorna carte» | sync carte + classificazione partiti da soli; «Ultimo sync» passa a 16/12/2026 19:22 (clic alle 19:22:38; il sync era già registrato al primo screenshot, ~20 s dopo, con la classificazione al 28%; tutto finito entro ~1 minuto). Barra chiusa, pallino spento. `sync --check` dopo: «new cards 0», «newly banned: -», «unbanned: -» | `6-sync-check-dopo.txt` |
| 7 | Mazzo `GAY&PAY` (al posto di `liesa`) | nessuna carta bandita nel mazzo: nessun chip «Bannata», nessuna riga nel pannello Stato (la funzione è provata dai test e dagli screenshot di S08) | `7-mazzo-gaypay.png` |
| 8 | Analisi › riquadro EDHREC; pagina EDHREC; chip «Tema:» › «Temi del mazzo…» | riquadro «Le 5 più giocate che non hai» (Talisman of Hierarchy 60 % …); pagina con 265 carte, migliaia col punto («13.386 / 13.692»), colonna «Nel mazzo» ✓; dialogo: **nessuna casella spuntata**, «Automatico: Lifegain · Lifedrain», «Scelti: nessuno (tema automatico)», i temi senza carte scaricate marcati «da scaricare». Chiuso con «Annulla» | `8a-riquadro-edhrec.png`, `8b-pagina-edhrec.png`, `8c-dialogo-temi.png` |
| 9 | Suggerimenti su `GAY&PAY`: «Costo totale del mazzo» 150 €, massimo «Predefinito», Cerca | 33 suggerimenti, **«20 cambi su 20 consentiti, terre base escluse»** (N ≤ M ✓), «se li applicassi tutti» spesa 149,45 € su 150,00 €; nessuna casella spuntata, «Scelti da te: 0». Nulla portato nel mazzo | `9-suggerimenti.png` |
| 10 | Impostazioni › Dati | casella «Controlla all'avvio se ci sono carte nuove o cambi di ban (due ricerche su Scryfall, nessun download)» presente e **spuntata**. La finestra non ha un «Annulla» (solo «Salva impostazioni»): chiusa con la X, senza salvare | `10-impostazioni.png` |
| 11 | Stato finale | `mtgtool 0.4.0`; `deck list` identico al passo 1; obiettivi di `GAY&PAY` quelli di prima (4 traguardi); tema automatico (`source: edhrec`) | `11-final-state.txt` |

## Cosa è emerso
1. **Query Scryfall.** La sintassi `f:commander not:reprint date>=… date<=…` e `banned:commander` è accettata da Scryfall;
   nessun errore e nessun timeout (5 s). Dopo «Aggiorna carte» le bandite sono allineate (nessuna differenza).
2. **Barra della prima apertura.** Come previsto elenca le carte bandite (81): al primo avvio dopo l'aggiornamento
   l'utente vede subito un numero alto; il testo mostra solo i primi 3 nomi.
3. **`mtgtool card` non dice «bandita».** Il comando stampa solo «commander legal: yes/no» (vale «no» anche per
   `banned`): lo stato `banned` si vede solo nella GUI (chip, pannello Stato). Non è un difetto del task.
4. **Colonna «Sezione»** della pagina EDHREC: «Artefatti di mana» è tagliato («Artefatti di ma…») alla larghezza
   iniziale (cosmetico, il tooltip della cella ha il testo intero).
5. **Mazzo di prova.** Il mazzo `liesa` non c'è più: passi 7 e 9 su `GAY&PAY` (stesso comandante). Il passo 9 non mostra
   il «21 cambi su 20» visto negli screenshot di S08 (qui 20 su 20).
6. **Dati lasciati sul PC.** Nessuna versione, obiettivo o tema salvati. Restano nel database i dati scaricati dal
   passo 6 (carte aggiornate al 16/12) e **un insieme di suggerimenti** creato dalla prova (9). 0.4.0 installata,
   GUI chiusa. Nessun tag creato (`v0.4.0` lo crea l'utente dopo il merge).
