# 11 — App desktop: architettura, GUI, installer MSI

Rev. 2026-12-12 — decisione dell'utente: MTGtool è un'**app desktop locale** (niente web-app) distribuita
con **installer .msi**, in due versioni che condividono lo stesso motore:
- **CLI** `mtgtool.exe` (come oggi);
- **GUI** `MTGtoolGUI.exe` (rev. 2026-12-13: NTFS non distingue maiuscole, `MTGtool.exe` coinciderebbe con `mtgtool.exe`) per vedere e lavorare i mazzi, le versioni, grafici, statistiche e simulazioni live.

Questo documento **sostituisce doc 10** (WSL): il tool gira **nativo su Windows** (x64 e ARM64).

## 1. Decisioni tecniche (vincolanti)

| Tema | Scelta | Motivo |
|---|---|---|
| Runtime | Python 3.12 nativo Windows x64 e ARM64 (incorporato nell'app) | niente WSL, niente Python da installare |
| Ottimizzatore | **HiGHS** via `highspy ≥ 1.11` (backend predefinito) | ha wheel `win_arm64` e `win_amd64` (verificato su PyPI 2026-12-12, highspy 1.16.1); OR-Tools no su ARM64 |
| OR-Tools | backend **opzionale** (`pip install mtgtool[ortools]`), mai nell'MSI ARM64 | mantenere il codice CP-SAT esistente |
| GUI | **PySide6 ≥ 6.8** (Qt 6, LGPL) | wheel `win_arm64`/`win_amd64` (PySide6 6.12.1) |
| Grafici | **pyqtgraph ≥ 0.13.7** | puro Python + numpy, adatto ad aggiornamenti live |
| Segreti | **keyring ≥ 25** → Gestione credenziali di Windows | niente token in file |
| Pacchettizzazione | **PyInstaller ≥ 6.11** (cartella, non onefile) | avvio veloce, due exe nella stessa cartella |
| Installer | **WiX Toolset ≥ 5** (`dotnet tool install --global wix`) | MSI nativo, per-utente, aggiornamenti in-place |
| Test GUI | **pytest-qt ≥ 4.4** | fase F |

Tutte le dipendenze devono installarsi su Windows ARM64 **senza compilare** (`uv sync` su ARM64 nativo):
è un criterio di accettazione della fase H. Se una dipendenza non ha wheel ARM64 (es. il backend C di
`ijson`), usare il fallback puro Python e annotarlo in OPEN_QUESTIONS.

## 2. Architettura a strati

```
src/mtgtool/
  core…  (classify/, metrics/, sim/, optimize/, decks/, sync/, db/, domain/)   ← motore, invariato
  services/            ← NUOVO: API applicativa unica usata da CLI e GUI
    progress.py        # ProgressFn, CancelToken
    decks.py  stats.py  sim.py  sync.py  optimize.py  prices.py  settings.py  cards.py
  cli*.py              ← solo parsing argomenti + rendering rich, chiama services/
  gui/                 ← NUOVO: PySide6, chiama SOLO services/
    __main__.py  app.py  main_window.py  workers.py  theme.py
    pages/  overview.py  cards.py  mana.py  simulation.py  drain.py  combos.py
            versions.py  editor.py  optimize.py  prices.py
    dialogs/ import_deck.py  save_version.py  settings.py  first_run.py  card_detail.py
    widgets/ charts.py  pillar_bars.py  delta_table.py  card_search.py  driver_list.py
    assets/  icon.ico  icon.png
```

Regole:
- `services/` restituisce dataclass del dominio (mai oggetti rich/Qt, mai stampa a schermo).
- Ogni funzione lunga accetta `progress: ProgressFn | None` e `cancel: CancelToken | None`.
  `ProgressFn = Callable[[str, int, int, str], None]` → (fase, fatto, totale, messaggio).
  `CancelToken.cancelled: bool`; il motore lo controlla tra un blocco e l'altro e solleva `Cancelled`.
- CLI e GUI non accedono mai direttamente a `db/` o al motore.
- La GUI non blocca mai il thread UI per più di 100 ms: tutto ciò che legge/scrive il DB in modo
  non banale o calcola va in un worker (§4).

## 3. Percorsi, impostazioni, segreti (Windows)

| Cosa | Percorso |
|---|---|
| Programma (MSI) | `%LOCALAPPDATA%\Programs\MTGtool\` |
| Dati (DB, cache, immagini) | `%LOCALAPPDATA%\MTGtool\` → `mtgtool.sqlite`, `cache\`, `images\`, `logs\` |
| Impostazioni utente | `%APPDATA%\MTGtool\settings.toml` |
| Costanti del motore | `config\*.toml` inclusi nel pacchetto (sola lettura); override opzionale `%APPDATA%\MTGtool\config.override.toml` (merge profondo) |
| Token CardTrader | keyring: service `MTGtool`, username `cardtrader` |

Linux/macOS (sviluppo): `~/.local/share/mtgtool`, `~/.config/mtgtool`. Variabile `MTGTOOL_DATA_DIR`
continua a vincere su tutto. In sviluppo dal repo (`uv run`) resta `./data` se esiste.

`settings.toml` contiene: profili d'acquisto (doc 12), `ui.theme = "system"|"light"|"dark"`,
`ui.language = "it"`, `ui.group_by = "type"|"role"|"cost"|"none"` (raggruppamento della lista del mazzo), `sim.n_games_default = 5000`, `sim.live_batch = 250`, `images.enabled = true`,
`sync.auto_check_days = 7` (la GUI propone un sync se i dati sono più vecchi).
Migrazione: al primo avvio, se esiste `~/.config/mtgtool/secrets.env` (vecchio WSL) importare il token
nel keyring e cancellare il file.

## 4. Thread e worker (gui/workers.py)

- `Worker(QRunnable)` generico: esegue una funzione dei services in `QThreadPool.globalInstance()`,
  con segnali `progress(str,int,int,str)`, `result(object)`, `error(str)`, `finished()`; possiede un
  `CancelToken` esposto con `cancel()`.
- Ogni worker apre una **propria** connessione SQLite (WAL). Le scritture sono serializzate da un
  lock globale in `services` (una scrittura alla volta).
- Barra di stato: attività in corso, con pulsante Annulla.
  Il testo mostra «fatti/totale (percentuale) · tempo stimato» quando il totale è noto e il tempo trascorso altrimenti.

## 5. GUI — schermate

**Rev. 2026-12-14 (S01) — nuova struttura.** Riferimento visivo: `docs/ui-tavole/` (tavole 1–3).
Le dieci schede (Panoramica, Carte, Mana, Simulazione, Drain, Combo, Versioni, Modifica, Suggerimenti
budget, Prezzi) sono sostituite da **tre aree di lavoro** scelte da una barra in alto; i paragrafi
§5.1–§5.10 descrivono il contenuto delle pagine e restano validi dove indicato nella tabella.

Finestra principale (`gui/main_window.py`):
- **Barra in alto** (56 px, `gui/topbar.py`): nome app; pulsanti-area *Mazzo*, *Analisi*,
  *Suggerimenti* (uno attivo); a destra *Importa da Moxfield*, *Aggiorna dati*, *Impostazioni*,
  *? Aiuto* (Guida utente, Novità, Informazioni).
- **Sinistra** (S03, `gui/library_tree.py` `LibraryTree`): libreria **ad albero** — livello 1 i mazzi
  (nome, colori), livello 2 le versioni (vN · gg/mm, nota sotto in grigio con tooltip), la più recente
  in alto; cartella «Archiviati (N)» in fondo, chiusa di default; campo «Cerca mazzo…» (nome e note).
  Un clic su un mazzo apre l'ultima versione, su una versione apre quella (tutte le aree). Tasto destro
  su un **mazzo**: Apri ultima versione · Rinomina… · Obiettivi del mazzo… (apre il dialogo, §5.15) ·
  Copia lista per Moxfield · Archivia / Ripristina dall'archivio · Elimina mazzo… (dialogo con il numero
  di versioni, il nome da scrivere e «Archivia invece»). Su una **versione**: Apri · Confronta con quella
  aperta (Analisi con «Confronta con» impostato) · Riparti da questa (modifiche in sospeso = differenza
  tra la versione aperta e questa, `decklist.moves_between`; si salva solo con Salva versione) · Modifica
  la nota… · Copia lista per Moxfield. Il tasto destro non cambia ciò che è aperto. Servizi:
  `desktop.library_tree`, `rename_deck`, `set_version_note`. Visibile nell'area Mazzo (le tavole 2 e 3
  non la mostrano). Pulsante Nuovo sotto l'albero.
- **Centro**: l'area attiva (`QStackedWidget` con tre pagine: `gui/deck_area.py` `DeckArea`,
  `gui/analysis_area.py` `AnalysisArea`, `gui/suggestions_area.py` `SuggestionsArea`).
- **Destra** (320 px, aree Mazzo e Suggerimenti, nascosta in Analisi): `gui/status_panel.py`
  `StatusPanel`, "Stato del mazzo".
- Barra di stato in basso (sync, attività, profilo prezzi attivo). Tema chiaro/scuro.
- Scorciatoie: `Ctrl+1/2/3` aree, `Ctrl+I` importa, `Ctrl+S` salva versione, `Ctrl+E` copia lista
  per Moxfield, `F5` ricalcola, `F1` guida.

Dove sono finite le vecchie schede:

| Scheda | Ora |
|---|---|
| Panoramica | Analisi › riquadro "Pilastri e power" (Dettagli = pagina con i motivi); power e pilastri anche nello StatusPanel |
| Carte | Mazzo › lista unica (Q.tà, Carta, Costo, Ruoli, Valore nel mazzo, Prezzo); doppio clic = dettaglio carta (§5.11) |
| Mana | Analisi › riquadro "Mana" (Dettagli = §5.3); curva anche nello StatusPanel |
| Simulazione | Analisi › riquadro "Simulazione" con il pulsante (Dettagli = §5.4) |
| Drain | Analisi › riquadro "Drain" (Dettagli = §5.5) |
| Spesa per ruolo | Analisi › riquadro "Spesa per ruolo" (nessuna pagina Dettagli) |
| Combo | Analisi › riquadro "Combo" (Dettagli = §5.6; "Prova nel mazzo" aggiunge la carta alle modifiche in sospeso) |
| Versioni | Analisi › riquadro "Storia delle versioni" (Dettagli = §5.7) |
| EDHREC | Analisi › riquadro "EDHREC" (Dettagli = §5.16) |
| Modifica | Mazzo (§5.8) |
| Suggerimenti budget | Suggerimenti (§5.9) |
| Prezzi | Colonna Prezzo del Mazzo; totale e profilo nello StatusPanel; "Aggiorna dati" in alto |

**StatusPanel.** Per la versione aperta: power grande con il motivo di eventuali minimi/tetti, i 4
pilastri con barra, "Obiettivi" (un semaforo per traguardo: blu dentro la fascia, arancio fuori, grigio non calcolabile; link "modifica", §5.15), prezzo totale con il profilo
d'acquisto (con la fonte: «… · CardTrader» o «… · Cardmarket») e il link "cambia" (apre Impostazioni › Profili), curva di mana. `show_delta(delta)` scrive
accanto a ogni numero la differenza (blu se migliora, arancio se peggiora, grigio se uguale); senza
delta non c'è nessun numero accanto. Lo usano le modifiche in sospeso (Mazzo) e le scelte
(Suggerimenti).

**Area Mazzo.** Intestazione (nome · vN, chip "N / 100 carte" arancio se ≠ 100, Bracket, Tema),
campo "+ Aggiungi carta" con "Idee da EDHREC", lista carte con "−" per riga, barra "Modifiche in
sospeso" (chip "− Carta ×"/"+ Carta ×", Annulla tutto, Simula modifiche, Salva versione… attivo solo
con esattamente 100 carte e il calcolo pronto). La lista (S02, `gui/deck_list.py`
`DeckTree`/`DeckListModel`, dati da `services/decklist.py` `group_cards`) è raggruppata: *Per tipo*
(predefinito: Comandante · Creature · Planeswalker · Battaglie · Istantanei · Stregonerie · Artefatti ·
Incantesimi · Terre · Altro; una carta va nel primo gruppo che corrisponde alla faccia frontale, una
terra non creatura sempre in Terre), *Per ruolo* (il ruolo più intenso, nomi in `gui/labels.py`),
*Per costo di mana* (0 … 6+, Terre) o *Nessun gruppo*; il Comandante è sempre il primo gruppo. La scelta
è in `settings.toml` (`[ui] group_by`), i gruppi si aprono e chiudono (stato per sessione). L'ordinamento
(clic sull'intestazione, tasto destro «Rimuovi ordinamento») vale dentro ogni gruppo; all'apertura la
lista è ordinata per «Valore nel mazzo» decrescente, calcolato in background.

**Area Analisi.** Una pagina scorrevole a griglia (3 colonne, 2 sotto i 1100 px). "Confronta con"
(default la versione precedente, "nessuna"): power, pilastri, terre, costo medio, drain e combo
mostrano la differenza. Ogni riquadro ha "Dettagli" (pagina completa) e "← Indietro".

**Area Suggerimenti.** Colonna "Cosa vuoi ottenere?" (tipo di budget, cifra, massimo carte da
cambiare, carte da sostituire, opzioni), tabella dei suggerimenti (#, Tipo, Esce, Entra, Perché,
Δ prezzo, Δ power, Δ pilastro), barra "Scelti da te" con "Porta nel mazzo →".

### 5.1 Panoramica
Testata: commander, tema primario/secondari, bracket (tool e Spellbook), **Power X.X/10** grande,
prezzo totale (con quota stimata), versione e nota. Grafico a barre orizzontali dei 4 pilastri (0–100) con
il valore della versione precedente in trasparenza. Elenco motivazioni (Alzano / Abbassano / Tetti) con
le carte coinvolte cliccabili (aprono il dettaglio carta §5.11).

### 5.2 Carte
Tabella della lista: nome, quantità, tipo, CMC, ruoli (chip), prezzo + sorgente, inclusion EDHREC,
Δ marginale. Raggruppamento selezionabile (ruolo / tipo / CMC). Filtro testo. Doppio clic → dettaglio carta.

### 5.3 Mana
Istogramma curva; barre fonti per colore vs consigliate (1/2/3 pip); terre (base, non base, bicolor,
tappate, utility), terre consigliate e delta; tabella castabilità (le 10 meno castabili evidenziate).

### 5.4 Simulazione (live)
Controlli: numero partite (500–20000, default da settings), seed, pulsanti Avvia/Annulla.
Durante l'esecuzione i grafici si aggiornano ogni `sim.live_batch` partite:
- P(terre in curva) per turno 1–6 (linea);
- distribuzione del turno in cui si lancia il commander (istogramma);
- P(combo assemblata) per turno (linea);
- mana disponibile medio per turno (linea);
- indicatori: mano tenuta, mulligan medi, screw, flood, carte lanciate entro T6.
Motore: `sim.goldfish.simulate_iter(deck, n_games, seed, batch)` che produce SimStats cumulative dopo
ogni blocco; il risultato finale deve essere **identico** a `simulate(deck, n_games, seed)` (stessi seed
per partita). Il risultato finale si salva come statistiche della versione.

Se la simulazione mostrata ha partite o seed diversi dalle Impostazioni, la nota del riquadro
aggiunge "personalizzata".

### 5.5 Drain
Linea del danno cumulato per avversario per turno (1–20) con soglia a 40; drain per round a T4/T6/T8;
tabella delle fonti per contributo; turni per uccidere.

### 5.6 Combo
Combo complete (pezzi, produce, bracket tag, P assemblaggio entro T6). Combo a una carta (pezzo
mancante, prezzo nel profilo attivo, popolarità) con pulsante "Prova in modifica" (§5.8).

### 5.7 Versioni
Tabella versioni (n, data, nota, power, pilastri, prezzo). Grafico linee del power e del prezzo per
versione; selezionando due versioni: diff carte + delta metriche (stessa tabella della CLI). Azioni:
"Apri in modifica a partire da questa versione", "Esporta questa versione".

### 5.8 Modifica
Sinistra: lista attuale con rimozione rapida. Destra: ricerca carte (FTS5, §6) con filtri (ruolo,
prezzo max nel profilo, nei colori del commander — sempre attivo, solo legali) e colonne prezzo,
inclusion e synergy EDHREC per questo commander. Pannello "Modifiche in sospeso" (+/−) con annulla.
Pannello delta: ricalcolo deterministico automatico 300 ms dopo l'ultima modifica (power, pilastri,
terre, castabilità, prezzo, combo); pulsante "Simula modifiche" che lancia la simulazione live con
**gli stessi seed** della versione base e mostra i delta. "Salva versione" chiede la nota (obbligatoria).

### 5.9 Ottimizza
Budget (spinbox €), max cambi, mantieni tema, max bracket, consenti di rompere combo, profilo prezzi.
Avvio in worker con progress (pool, solver, ricerca locale). Risultato: tabella esce/entra/motivo/prezzi,
delta metriche, combo mantenute/perse, vincoli rilassati. Pulsanti "Applica come nuova versione" (chiede
nota) e "Apri in modifica" (porta la proposta nel pannello §5.8 per ritocchi).

**Rev. 2026-12-13 (Fase S) — sostituisce i pulsanti sopra.** La pagina si chiama "Suggerimenti budget".
Risultato = tabella dei suggerimenti (doc 06 §6bis): casella di scelta, n°, tipo, esce, entra, motivo,
Δ prezzo, Δ power e Δ pilastri del singolo; ordinabile e filtrabile per tipo/ruolo. **Nessuna casella
pre-spuntata, nessun "applica".** La casella nell'intestazione della prima colonna seleziona o
deseleziona tutti i suggerimenti visibili, solo quando l'utente la clicca (T10). Sotto la tabella: "Selezionati: n — spesa,
Δ stimati" (ricalcolo deterministico 300 ms dopo l'ultima scelta) e, solo informativo, il riquadro "Se li
applicassi tutti". Unico pulsante d'azione: "Porta in Modifica" (attivo con ≥ 1 selezionato), che apre
§5.8 con i suggerimenti scelti nel pannello "Modifiche in sospeso", dove l'utente li rivede, aggiunge
altro e salva con la nota. Elenco degli insiemi salvati (data, budget) con "Elimina".

### 5.15 Obiettivi del mazzo (S04, doc 04 §16 e doc 06 §8)
Dialogo da «modifica» nello Stato del mazzo o dal menu del mazzo. «Come deve girare»: i dieci playstyle
come pulsanti attivabili (nessuno attivo da solo); sotto, «Proposti dal tema EDHREC: … (non attivati:
decidi tu)». «Traguardi (fascia ideale)»: una riga per metrica con pallino (stato della versione aperta
rispetto alla fascia scritta), min, max (vuoto = aperto), valore «ora», ✕; «+ Aggiungi traguardo» (riga
con fascia vuota, che l'utente compila). Attivando un tag compaiono come righe i suoi traguardi di
partenza: si cambiano o si tolgono prima di «Salva obiettivi». Una fascia senza estremi o con min > max
non si salva. Gli obiettivi sono del mazzo (tabella `deck_goal`), non della versione: salvarli non crea
versioni. In Suggerimenti, «Rispetta gli obiettivi del mazzo» è attiva (e si può togliere) solo se il
mazzo ha obiettivi.

### 5.16 EDHREC e temi del mazzo (S07)
**Pagina «EDHREC»** (Analisi › riquadro «EDHREC» › Apri/Dettagli). Le carte che EDHREC elenca per il
comandante del mazzo, una riga per carta (la sezione dove ha l'inclusione più alta), solo nei colori
del comandante e legali in Commander. Colonne (ordinabili): Carta (suggerimento con il testo), Sezione
(«Più giocate», «Alta sinergia», «Nuove», «Lift alto», «Creature», …), Inclusione %, Sinergia (±%),
Mazzi («1.234 / 5.678»), Prezzo (profilo attivo), Ruoli (i due più forti), Nel mazzo (✓); ordine
iniziale: inclusione decrescente. Filtri: «Solo quelle che non ho» (spento all'apertura), menu
«Sezione», ricerca per nome. «Aggiungi al mazzo» (attivo con una sola riga di una carta non nel mazzo)
mette **una** carta tra le modifiche in sospeso dell'area Mazzo e vi porta; non salva nulla, non c'è
selezione multipla né «aggiungi tutte» (regola 9). Doppio clic: dettaglio carta. Senza dati EDHREC:
«Nessun dato EDHREC per questo comandante» e «Scarica dati EDHREC». Il riquadro nella griglia mostra
«Le 5 più giocate che non hai». «Idee da EDHREC» (area Mazzo) non cambia.

**Dialogo «Temi del mazzo»** (chip «Tema: …» nell'area Mazzo, o tasto destro sul mazzo › «Temi del
mazzo…»). Elenco spuntabile di tutti i temi EDHREC del comandante (nome, mazzi, «da scaricare» se le
carte non sono state scaricate), dal più giocato, con ricerca. All'apertura sono spuntati solo i temi
già scelti dall'utente (con tema automatico, nessuno: regola 9). Sotto: «Automatico: …» (ciò che
troverebbe il tool) e «Scelti: principale X, poi Y, Z». «Rendi principale» porta il tema selezionato
in prima posizione. «Salva temi» salva i temi nell'ordine scelto (tabella `deck_theme`, nessuna
versione); se alcuni sono «da scaricare» chiede «Scaricare ora le carte di N temi da EDHREC?» (Sì =
aggiornamento dati dei soli temi scelti, No = salva comunque). «Torna all'automatico» toglie la scelta.
Con temi scelti il chip dice «Tema: Lifegain · Stax (scelti)». Gli obiettivi (§5.15) propongono i tag
dei temi scelti.

### 5.17 Controllo all'avvio, carte bandite (S08)
**Controllo.** All'avvio, se in Impostazioni › Dati è accesa la casella «Controlla all'avvio se ci sono
carte nuove o cambi di ban (due ricerche su Scryfall, nessun download)» (accesa di default), un job in
background (messaggio «Controllo dati nuovi…») fa le due ricerche di doc 01 §1.bis. Se ci sono carte
nuove o cambi di ban e l'utente non ha già detto «Più tardi» per le stesse novità (impronta in `meta`),
sotto la barra in alto compare una barra non modale: «Su Scryfall ci sono 12 carte nuove e 2 cambi di
ban (bandite: …).» (al massimo 3 nomi, poi «e altre N») con **Aggiorna carte** (= «Aggiorna dati»
solo carte; l'unico modo in cui il controllo porta a un download) e **Più tardi**. Il pallino di
«Aggiorna dati ●» si accende anche. Rete assente o errori: nessun messaggio.

**Bannata.** Nell'elenco del mazzo la colonna Ruoli mostra, prima dei ruoli, il chip **Bannata** (colore
di avviso, tooltip «Bandita in Commander: la versione non si può salvare finché la carta è nel
mazzo.»); il tooltip della carta dice «Bandita in Commander». Il pannello Stato, sotto i pilastri,
scrive «⚠ 1 carta bandita: Nome» (fino a 3 nomi). Una versione con una carta bandita non si salva
(«Nome: bandita in Commander»).

### 5.10 Prezzi
Profilo attivo (menu a tendina) e pulsante "Gestisci profili" (§5.12). Totale, quota stimata
Cardmarket, carte senza prezzo, top 15 carte più care (barre), spesa per ruolo (barre).
Pulsante "Aggiorna prezzi" (sync prezzi in worker).

### 5.11 Dettaglio carta (finestra)
Immagine (se `images.enabled`), testo oracle, ruoli con intensità e sorgente, meccaniche, EDHREC per il
commander del mazzo, combo in cui compare, prezzo per profilo e le 5 inserzioni CardTrader valide più
economiche (condizione, lingua, paese, CT Zero, prezzo).

**Immagini nei tooltip (S09).** Il tooltip del nome di una carta (elenco del Mazzo, Suggerimenti «Esce»/«Entra»,
pagina EDHREC) mostra l'immagine (larga `gui.tooltip_image_width` = 244 px) sopra il testo, se è già in cache.
Selezionare una carta (e lasciarla selezionata 300 ms) la scarica in background, senza barra di avanzamento né
«Annulla»; a download finito cambia solo il tooltip di quella carta. Un errore di rete lascia il tooltip senza
immagine. Con `images.enabled` spento non si scarica niente.

**Passaggio del mouse, mazzi e cache (S10).** Anche il mouse **fermo** su una carta (`gui.image_hover_delay_ms` =
250 ms) scarica la sua immagine e, appena arriva, il tooltip si riapre con l'immagine senza muovere il mouse
(`HoverImages` sulle viste: elenco del Mazzo, risultati e Idee da EDHREC, Suggerimenti, pagina EDHREC). Un
download alla volta da selezione/passaggio, in attesa solo l'ultima richiesta; al massimo
`gui.image_downloads_per_minute` (60) download veri al minuto, gli altri si ignorano senza messaggi. Con
`images.prefetch_decks` (default sì) il tool scarica in anticipo, in background e una alla volta
(`gui.image_prefetch_gap_ms` di pausa), le immagini mancanti delle carte dei mazzi **non archiviati**
(versione corrente, prima il mazzo aperto): parte a ogni lettura della libreria (avvio, import, nuova
versione, salvataggio impostazioni). Le immagini dei mazzi restano sempre in cartella; le **altre** (ricerca,
suggerimenti, EDHREC) ruotano: oltre `images.max_cache_mb` (default 300, 50–5000) si cancellano le meno usate
(`mtime`, aggiornato a ogni uso) fino al 90 % del limite. Una sola cartella: una carta uscita da un mazzo, o
un mazzo archiviato, rende «altre» le sue immagini. Mai download in blocco del catalogo.

### 5.12 Impostazioni
Schede: **Dati** (ultimo sync per sorgente, "Aggiorna tutto", casella del controllo all'avvio §5.17, dimensione dati, cancella cache, «Immagini dei tuoi mazzi: N file, X MB» e «Altre immagini: N file, X MB su Y MB» con «Svuota immagini…» (S09/S10; «Cancella cache…» non tocca le immagini), spazio massimo per le altre immagini e «Scarica in anticipo le immagini dei tuoi mazzi», backup/
ripristino DB); **CardTrader** (token: inserisci/verifica con `GET /info`/rimuovi — salvato nel keyring);
**Profili d'acquisto** (CRUD dei profili di doc 12 a scelte chiuse: fonte del prezzo, lingue e paesi a spunte con nomi italiani, condizione a menu, foil e «Prezzo da usare» a pulsanti radio; il solo testo libero è il nome; `gui/choices.py`); **Simulazione** (partite default,
batch live, seed); **Aspetto** (tema); **Avanzate** (apri cartella dati, log, `config.override.toml`).

### 5.13 Primo avvio (wizard)
1. Benvenuto. 2. Download dati con progress (Scryfall carte + tag, classificazione, combo Spellbook;
mostrare dimensione stimata). 3. Token CardTrader (facoltativo, "Salta"). 4. Profilo d'acquisto
(precompilato col default di doc 12). 5. Importa il primo mazzo (incolla testo o file) o salta.

### 5.14 Import / export
Import: dialog con area di testo (incolla da Moxfield) o file; validazione con errori per riga e
suggerimenti di nome; nome del mazzo; nota della versione 1. Export: copia negli appunti (Qt clipboard,
niente `clip.exe`) e salva file `.txt`.

## 6. Supporto dati per la GUI

- Immagini: aggiungere a `printing` le colonne `image_small`, `image_normal` (da `image_uris` o
  `card_faces[0].image_uris` del bulk). Download **su richiesta** quando si apre il dettaglio carta,
  cache in `images\<scryfall_id>_<size>.jpg`, massimo 8 richieste/s; disattivabile. È l'unica rete
  fuori dal sync, solo se `images.enabled`. Dal S09 la logica è in `services/images.py` (stampa scelta:
  inglese, poi `set_type` di `[gui] image_set_types`; solo `https://cards.scryfall.io`; scrittura
  atomica) e le immagini si scaricano **a un gesto dell'utente**: apertura del Dettaglio o carta
  selezionata e ferma per `image_fetch_delay_ms` (300 ms); dal S10 anche mouse fermo su una carta
  (`image_hover_delay_ms`) e prefetch dei mazzi dell'utente. Mai in blocco il catalogo.
  Ogni immagine del prefetch è un job a sé: tra un download e l'altro il database è libero, così le
  altre operazioni non aspettano la fine del prefetch.
- Ricerca carte: tabella virtuale `card_fts` (SQLite FTS5) su `name`, `type_line`, `oracle_text`,
  aggiornata a fine sync. Ricerca per prefisso, risultati in < 50 ms.

## 7. Pacchettizzazione e MSI

### 7.1 PyInstaller (`packaging/mtgtool.spec`)
- Due `Analysis`: CLI (`src/mtgtool/__main__.py`) e GUI (`src/mtgtool/gui/__main__.py`); un solo
  `COLLECT` → `dist/MTGtool/` con `mtgtool.exe` (console) e `MTGtoolGUI.exe` (windowed, icona).
- Dati inclusi: `config/*.toml`, `config/game_changers.txt`, `src/mtgtool/db/schema.sql`,
  `src/mtgtool/db/migrations/*.sql`, `src/mtgtool/gui/assets/*`.
- Il codice risolve i file del pacchetto con `importlib.resources` / `sys._MEIPASS`, mai con percorsi
  relativi alla cartella corrente.
- **multiprocessing**: `services/compute.py` usa processi figli con contesto `spawn`. In un eseguibile
  PyInstaller è obbligatorio chiamare `multiprocessing.freeze_support()` come **prima istruzione** dentro
  `if __name__ == "__main__":` sia in `gui/__main__.py` sia nel `__main__` della CLI, altrimenti ogni
  processo figlio riapre la GUI. Test di accettazione P: avviare la simulazione e l'ottimizzatore dall'exe
  e verificare con Task Manager che non compaiano finestre o processi `MTGtoolGUI.exe` in più dopo la fine.
- Versione file Windows (VSVersionInfo) = `project.version` di `pyproject.toml`.

### 7.2 WiX (`packaging/wix/Package.wxs`)
- `Package Name="MTGtool" Manufacturer="MTGtool" Version="$(Version)" Scope="perUser"`,
  `UpgradeCode` = GUID fisso generato una volta e scritto nel file (MAI cambiarlo), `MajorUpgrade`
  con messaggio di downgrade.
- Cartella `LocalAppDataFolder\Programs\MTGtool`; file da `dist\MTGtool\**` (elemento `Files` di WiX ≥ 5).
- Collegamento nel menu Start "MTGtool" → `MTGtoolGUI.exe`; collegamento sul desktop opzionale (feature).
- Variabile `PATH` utente: aggiunta della cartella di installazione (per `mtgtool` da terminale).
- Disinstallazione: rimuove il programma, **non** i dati in `%LOCALAPPDATA%\MTGtool` (scriverlo nel README).
- Comando: `wix build packaging/wix/Package.wxs -arch x64|arm64 -d Version=<v> -o dist/MTGtool-<v>-<arch>.msi`.

### 7.3 Build
- Script `packaging/build.ps1 -Arch x64|arm64`: `uv sync --frozen --no-dev --extra gui` →
  `pyinstaller packaging/mtgtool.spec` → `wix build`. Va eseguito sull'architettura di destinazione.
- CI GitHub Actions `.github/workflows/release.yml` su tag `v*`: job `windows-latest` (x64) e runner
  Windows ARM64 (`windows-11-arm` **[VERIFY]** nome del runner); artefatti: i due MSI.
- Firma: opzionale (`signtool` se c'è un certificato in secret); senza firma Windows SmartScreen mostra
  "Editore sconosciuto" — accettabile per uso personale.

### 7.4 Dipendenze opzionali in pyproject
`[project.optional-dependencies]`: `gui = ["PySide6>=6.8", "pyqtgraph>=0.13.7"]`,
`ortools = ["ortools>=9.10"]`. `highspy` e `keyring` vanno nelle dipendenze base.

## 8. Solver (optimize/solver.py)

Interfaccia indipendente dal backend: il modello di doc 06 §4 è lineare intero (binarie, intere, vincoli
lineari), quindi si esprime come MIP:
```python
@dataclass
class MipModel:
    var_names: list[str]; lb: list[float]; ub: list[float]; integer: list[bool]
    obj: list[float]              # da MASSIMIZZARE
    rows: list[tuple[list[int], list[float], float, float]]  # (indici, coeff, lo, hi)
def solve(model: MipModel, *, time_limit_s: float, seed: int, backend: str) -> MipSolution
```
- Backend `highs` (default): `highspy.Highs()`, `passModel`/`addVars`+`addRows`, opzioni
  `time_limit`, `random_seed=seed`, `threads=1` (determinismo), `mip_rel_gap=1e-6`, output disattivato.
- Backend `ortools`: il codice CP-SAT esistente, se il pacchetto è installato.
- Config `[opt] solver = "highs"`. Stessa proposta (a parità di ottimo) con entrambi i backend su Linux:
  test di equivalenza in fase F (valore obiettivo uguale entro 1e-6).

## 9. Accettazione (per le fasi H, U, P)

- H: su Windows ARM64 nativo `uv sync` senza compilazione; `mtgtool optimize liesa --budget 150` con
  HiGHS dà vincoli rispettati e combo mantenuta in < 25 s; token nel keyring; nessun riferimento a WSL
  nel codice di runtime.
- U: tutte le schermate di §5 funzionanti sul mazzo Liesa; simulazione live 5000 partite con grafici
  che si aggiornano e risultato identico alla CLI; nessun blocco della UI > 100 ms (misurato con un
  timer di heartbeat nel log di debug).
- P: MSI ARM64 e x64; installazione per-utente senza diritti di amministratore; `mtgtool` da un nuovo
  terminale; app nel menu Start; aggiornamento da una versione precedente mantenendo i dati;
  disinstallazione pulita che lascia i dati.
