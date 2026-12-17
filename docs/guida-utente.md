# MTGtool — Guida utente

MTGtool ti aiuta a costruire e migliorare i tuoi mazzi Commander. **Il mazzo lo fai tu**:
il tool analizza, simula, misura e suggerisce. Non cambia mai il mazzo da solo: ogni carta che
entra o esce è una tua scelta, e ogni modifica diventa una nuova versione con una tua nota.

Tutto il calcolo avviene sul tuo PC, senza intelligenza artificiale e senza connessione.
La rete serve solo per aggiornare i dati (carte, statistiche EDHREC, combo, prezzi).

---

## 1. Installazione

1. Scarica `MTGtool-<versione>-x64.msi` (PC normali) oppure `-arm64.msi` (PC con processore ARM)
   dalla pagina Releases.
2. Fai doppio clic sul file. Non servono diritti di amministratore.
3. Se Windows mostra "Editore sconosciuto": *Ulteriori informazioni → Esegui comunque*
   (il pacchetto non è firmato digitalmente).

Dopo l'installazione trovi **MTGtool** nel menu Start. Da un terminale *nuovo* funziona anche
il comando `mtgtool`.

**Aggiornare:** installa il nuovo MSI sopra il vecchio. I tuoi mazzi e i dati restano.
Al primo avvio dopo un aggiornamento il tool ricalcola la classificazione delle carte
(circa 20–30 secondi, una volta sola).

**Disinstallare:** da *Impostazioni di Windows → App*. I tuoi dati restano in
`%LOCALAPPDATA%\MTGtool`: cancella quella cartella a mano se vuoi eliminarli.

---

## 2. Primo avvio

Una procedura guidata ti accompagna in quattro passi:

1. **Scarica e classifica i dati** — circa 1 GB da scaricare (carte, tag, combo, EDHREC).
   Può richiedere diversi minuti. Puoi annullare e riprendere più tardi.
2. **Token CardTrader (facoltativo)** — serve per i prezzi più precisi (vedi §8).
   Puoi lasciarlo vuoto e aggiungerlo dopo.
3. **Profilo d'acquisto** — lingue, condizione minima, foil… (vedi §8).
4. **Importa il primo mazzo** — oppure termina e fallo dopo.

---

## 3. Importare un mazzo da Moxfield

1. Su Moxfield: *Export → Copy as text* (oppure scarica il file .txt).
2. In MTGtool: **Importa** (o `Ctrl+I`), dai un nome al mazzo, una nota (es. "versione iniziale")
   e incolla la lista.
3. **Comandante.** Il tool lo riconosce se nella lista c'è:
   - una sezione `Commander`, oppure
   - `*CMDR*` alla fine della riga, oppure
   - una riga vuota che separa 1–2 carte all'inizio o alla fine della lista.

   Se non lo riconosce, scegli il comandante nel campo **Comandante**: il tool elenca le carte
   della lista che possono essere un comandante. Non ne sceglie mai uno al posto tuo.
4. Le carte a due facce vanno bene sia come `Nome A // Nome B` sia come `Nome A / Nome B`.

La lista deve avere 100 carte, comandante incluso, e rispettare singleton e identità di colore.
Se qualcosa non va, l'import si ferma e ti dice quale riga correggere: non viene salvato nulla.

Da terminale:

```
mtgtool deck import liesa lista.txt --note "versione iniziale"
mtgtool deck import liesa lista.txt --commander "Liesa, Shroud of Dusk" --note "v1"
```

---

## 4. Leggere l'analisi

Il programma ha **tre aree di lavoro**, che scegli dalla barra in alto (o con `Ctrl+1`, `Ctrl+2`,
`Ctrl+3`). Nell'area **Mazzo** scegli il mazzo dalla libreria a sinistra.

| Area | Cosa fai |
|---|---|
| **Mazzo** | Vedi la lista con ruoli, prezzo e **valore nel mazzo** (quanto perdi se togli la carta), aggiungi e togli carte, salvi una nuova versione (§6) |
| **Analisi** | Una sola pagina di riquadri: pilastri e power, mana, simulazione, drain, combo, storia delle versioni. In alto scegli con quale versione **confrontare** e *Dettagli*, dove presente, apre la pagina completa |
| **Suggerimenti** | Dici cosa vuoi ottenere (budget) e scegli tu le carte da cambiare (§7) |

Il riquadro **Spesa per ruolo** mostra quanto costano le carte del mazzo per ruolo principale,
escludendo quelle senza prezzo.

A destra, nelle aree Mazzo e Suggerimenti, il pannello **Stato del mazzo** mostra sempre power, i
quattro pilastri, prezzo e curva di mana. Quando hai modifiche in sospeso (o suggerimenti scelti)
accanto a ogni numero compare la differenza: **blu** se il mazzo migliora, **arancio** se peggiora,
grigio se resta uguale.

Il prezzo di ogni carta è una colonna della lista nell'area Mazzo; il totale e il profilo d'acquisto
sono nel pannello Stato del mazzo (*cambia* apre i profili in Impostazioni).

In ogni tabella: **clic** sull'intestazione di una colonna = ordina (secondo clic: al contrario);
**tasto destro** sull'intestazione = *Rimuovi ordinamento*.

### I quattro pilastri (0–100)

- **Consistency** — quanto spesso il mazzo fa ciò che deve: mani buone, terre giuste, pescate, tutor.
- **Efficiency** — quanto è veloce ed economico: curva, ramp, costo medio.
- **Interaction** — quanto può fermare gli altri: rimozioni, wipe, counter, protezione.
- **Win** — quanto e quanto presto può chiudere la partita: finisher, combo, drain.

### Power (1–10) e bracket

Il **power** riassume i pilastri. Alcune caratteristiche lo alzano o lo limitano: per esempio una
combo veloce porta il power almeno a 7. Il **bracket** (1–5) segue le regole ufficiali Commander
(game changer, combo a due carte, extra turni, distruzione di terre).

> I numeri servono soprattutto a **confrontare** versioni dello stesso mazzo. Il valore assoluto
> non è ancora tarato su altri siti (es. Commandersalt): un 7 qui non è per forza un 7 altrove.

### Il valore di una carta dipende dal mazzo

La stessa carta può essere fondamentale in un mazzo e inutile in un altro. Nell'area **Mazzo**
la colonna del valore dice quanto peggiorerebbe *questo* mazzo senza quella carta: le carte con
valore più basso sono le prime da rivedere.

---

## 5. Simulazione

La simulazione gioca migliaia di partite da solo, senza avversari ("goldfish"): mescola, pesca,
fa mulligan, gioca terre, ramp e magie. Misura per esempio:

- quanto spesso tieni la mano iniziale;
- in che turno lanci il comandante;
- quanto spesso resti senza terre (*screw*) o con troppe terre (*flood*);
- la probabilità di avere una combo pronta entro un certo turno.

Non simula gli avversari né il combattimento: misura come "gira" il mazzo, non chi vince.
Usa sempre le stesse partite casuali (stesso *seed*), così la differenza tra due versioni dipende
dalle carte e non dal caso.

---

## 6. Modificare il mazzo

1. Area **Mazzo**: la lista delle carte, raggruppata per tipo (o per ruolo, per costo di mana, o
   senza gruppi: scegli in alto a destra, la scelta viene ricordata). Clic sul nome di un gruppo per
   aprirlo o chiuderlo; clic su un'intestazione per ordinare dentro ogni gruppo. Sopra la lista c'è il campo **+ Aggiungi carta** (solo carte legali
   nei colori del comandante, con prezzo e statistiche EDHREC; *Idee da EDHREC* propone le carte
   più usate che non hai). Passa il mouse sul nome di una carta per leggerne costo, tipo e testo
   (in inglese, come su Scryfall); sui ruoli per il loro significato. I ruoli hanno i nomi inglesi
   usati da EDHREC e Scryfall: *Draw* = pesca carte, *Removal* = rimozione, *Board wipe* = spazza il
   campo, *Ramp*, *Tutor*, *Finisher*…
2. Togli una carta con il **−** a fine riga, aggiungine una dal campo di ricerca: compaiono in
   **Modifiche in sospeso**, in basso, e puoi annullarle una per una (**×**) o tutte (*Annulla tutto*).
3. Nel pannello **Stato del mazzo** vedi subito cosa cambia (power, pilastri, prezzo). *Simula
   modifiche* rifà la simulazione con le stesse partite della versione di partenza e mostra tutte le
   differenze in una finestra.
4. **Salva versione** (`Ctrl+S`) funziona solo se il mazzo ha **esattamente 100 carte** e chiede una
   nota (obbligatoria). La versione precedente resta salvata.

Da terminale:

```
mtgtool deck edit liesa --remove "Sol Ring" --add "Arcane Signet" --preview
mtgtool deck edit liesa --remove "Sol Ring" --add "Arcane Signet" --save --note "meno salt"
```

**La libreria** (area Mazzo, a sinistra) è un albero: ogni mazzo contiene le sue versioni, la più
recente in alto, con la nota in grigio. Un clic su un mazzo apre l'ultima versione, un clic su una
versione apre quella. Il campo *Cerca mazzo…* cerca nel nome e nelle note. Il tasto destro su un mazzo
offre *Rinomina…*, *Copia lista per Moxfield*, *Archivia* e *Elimina mazzo…*; sulle versioni: *Apri*,
*Confronta con quella aperta* (porta in Analisi), *Riparti da questa* (prepara in *Modifiche in
sospeso* le differenze tra la versione aperta e questa: salvi solo tu, con *Salva versione*),
*Modifica la nota…*. Da terminale: `mtgtool deck rename VECCHIO NUOVO`,
`mtgtool deck note NOME 2 "nuova nota"`.

**Archiviare o eliminare un mazzo:** tasto destro sul mazzo nella libreria. *Archivia* lo nasconde
(lo ritrovi con `mtgtool deck unarchive`); *Elimina mazzo…* lo cancella con tutte le versioni e
chiede di scriverne il nome per conferma. L'eliminazione non si può annullare.

**EDHREC e temi:** in *Analisi* il riquadro *EDHREC* mostra le 5 carte più giocate che non hai; *Apri*
elenca tutte le carte di EDHREC per il tuo comandante (filtri «Solo quelle che non ho», sezione, nome).
Seleziona una riga e *Aggiungi al mazzo* la mette tra le modifiche in sospeso (una per volta; non salva
niente). Il chip «Tema: …» nell'area *Mazzo* (o tasto destro sul mazzo › *Temi del mazzo…*) apre il
dialogo in cui scegli tu i temi, in ordine (il primo è il principale): *Salva temi*, oppure *Torna
all'automatico*. Se un tema non è ancora scaricato ti chiede se scaricarlo. Da riga di comando:
`mtgtool deck theme NOME --set Lifegain --set Stax`, `--clear`, `--list`.

**Obiettivi del mazzo:** nello *Stato del mazzo* (a destra) il link *modifica* sotto «Obiettivi», o il
tasto destro sul mazzo › *Obiettivi del mazzo…*, apre il dialogo in cui dici al tool che cosa è «meglio»
per questo mazzo. Scegli tu i **playstyle** (Drain, Aristocratici, Combo, Comandante presto, Lifegain,
Controllo, Token, Voltron, Stax, Ramp: nessuno è attivo da solo; il tema EDHREC ti mostra solo quali
sembrano adatti) e i **traguardi**, cioè una metrica con la sua fascia ideale (min e max, uno dei due può
mancare). Quando attivi un playstyle compaiono come righe i suoi traguardi di partenza: li cambi o li
togli prima di *Salva obiettivi*. Nello Stato un pallino per traguardo: blu = dentro la fascia, arancio
= fuori, grigio = non calcolabile (serve la simulazione, che si lancia da Analisi). Sopra il «max» una
metrica non dà più punti (il drain oltre 9 non conta, i cambi vanno su ciò che manca); per prezzo,
bracket e turno medio del comandante il «max» è invece un limite. In *Suggerimenti*, «Rispetta gli
obiettivi del mazzo» orienta la ricerca verso i tuoi playstyle e traguardi (si può togliere). Gli
obiettivi sono del mazzo, non della versione, e non creano mai versioni. Da terminale:
`mtgtool deck goals NOME --set-playstyle Drain,Combo --goal drain_per_turn:4:9`.

---

## 7. Suggerimenti budget

Vuoi che il mazzo costi meno, o vuoi spendere un budget nel modo migliore?

1. Area **Suggerimenti** (la terza della barra): nella colonna *Cosa vuoi ottenere?* imposta
   il budget, il numero massimo di cambi e le opzioni (mantieni tema, bracket massimo, combo).
   Le terre base non contano nel massimo dei cambi: la riga dei conteggi dice quante ne escono.

   **Tipo di budget** — scegli cosa significa la cifra:
   - *Costo totale del mazzo*: l'intero mazzo deve costare al massimo quella cifra
     (es. "voglio una versione da 150 €");
   - *Spesa per le carte nuove*: quanto sei disposto a spendere per migliorarlo
     (es. "ho 50 €, cosa compro?");
   - *Spesa netta*: come la precedente, ma il valore delle carte che togli compensa quelle che compri.

   **Carte da sostituire** — scrivi una o più carte del mazzo (separate da `;`) che vuoi togliere.
   Esempio: "Esper Sentinel vale 50 €, cosa metto al suo posto con quei soldi?" → Tipo di budget
   *Spesa netta*, budget 0, carte da sostituire `Esper Sentinel`.
2. **Cerca suggerimenti**: il tool cerca la combinazione migliore di carte che rispetta budget,
   numero di terre, fonti di colore, tema e combo.
3. Il risultato è un **elenco numerato di suggerimenti** ("togli X, metti Y", oppure un'uscita o
   un'entrata singola). Ognuno mostra il motivo, la differenza di prezzo e l'effetto sul mazzo
   **se lo applichi da solo**.
4. **Nessun suggerimento è selezionato.** Spunta tu quelli che ti convincono: sotto vedi spesa e
   delta della tua selezione. La casella nell'intestazione della prima colonna li spunta tutti (o li
   toglie tutti) con un clic, se preferisci partire da lì. Passa il mouse su una carta di *Esce* o
   *Entra* per leggerne costo, tipo e testo.
5. **Porta nel mazzo →**: i suggerimenti scelti arrivano in *Modifiche in sospeso* dell'area Mazzo.
   Lì puoi aggiungere altro, togliere qualcosa e salvare la versione con la tua nota.

Il riquadro "Se li applicassi tutti" è solo informativo: non c'è un pulsante "applica tutto".

Da terminale:

```
mtgtool optimize liesa --budget 150
mtgtool optimize liesa --budget-mode net --budget 0 --replace "Esper Sentinel"
mtgtool deck edit liesa --suggestions 3 --pick 1,4,7 --preview
mtgtool deck edit liesa --suggestions 3 --pick 1,4,7 --save --note "budget 150, scelte 1-4-7"
```

---

## 8. Prezzi e profili d'acquisto

Il prezzo di una carta dipende da come la compri. Un **profilo d'acquisto** dice al tool quali
offerte considerare: lingue ammesse, condizione minima, foil sì/no, firmate/alterate/gradate,
paesi dei venditori, set esclusi, come calcolare il prezzo (es. media delle 3 offerte più basse).

- Il profilo predefinito **"Gioco"** accetta italiano e inglese, condizione almeno *Slightly
  Played*, niente foil.
- Gestisci i profili da **Impostazioni → Profili d'acquisto**; cambia il profilo attivo da *cambia* nel pannello Stato del mazzo (si apre la scheda Profili di Impostazioni).
- Ogni campo del profilo è una scelta chiusa; passa il mouse su una voce per leggerne la spiegazione:
  - **Fonte del prezzo**: *CardTrader* usa le offerte reali dei venditori (serve il token); *Cardmarket* usa il prezzo di tendenza e non guarda le offerte.
  - **Lingue**: spunta quelle che accetteresti; nessuna spunta = qualsiasi lingua.
  - **Condizione minima accettata**: le carte in condizioni peggiori sono ignorate.
  - **Foil**: *No* ignora le offerte foil, *Sì, solo foil* conta solo quelle, *Indifferente* le conta tutte.
  - **Accetta carte firmate / alterate / gradate** e **Solo venditori CardTrader Zero**: caselle che allargano o restringono le offerte valide.
  - **Paesi dei venditori** (con ricerca) e **Escludi questi tipi di set**: elenchi a spunte; nessuna spunta tra i paesi = qualsiasi paese.
  - **Prezzo da usare**: *Il più basso* prende l'offerta più economica; *Media delle N offerte più economiche* ne fa la media (di solito più stabile).
  - **Copie minime disponibili nell'offerta**: ignora le offerte con meno copie.
  - **Se CardTrader non ha offerte valide, usa il prezzo Cardmarket**: attiva solo con la fonte CardTrader.

**Fonti dei prezzi:**
- **CT** — CardTrader, offerte reali filtrate dal tuo profilo (serve il token).
- **CM~** — stima dal listino Cardmarket, quando CardTrader non ha offerte valide o manca il token.

**Token CardTrader:** su CardTrader genera un token API dalle impostazioni del tuo account; in MTGtool
incollalo in **Impostazioni → CardTrader** (oppure `mtgtool config set-token`, che lo chiede senza mostrarlo). Il token viene
salvato in Gestione credenziali di Windows. Non condividerlo e non incollarlo in chat o in file.

---

## 9. Aggiornare i dati

- **GUI:** pulsante *Aggiorna dati* (in alto a destra). In Impostazioni vedi
  la data dell'ultimo aggiornamento di ogni fonte.
- **Terminale:** `mtgtool sync --all` (tutto) oppure `mtgtool sync --prices` (solo prezzi).

Aggiorna i prezzi prima di usare i Suggerimenti budget, e tutto dopo l'uscita di un nuovo set.

**Controllo all'avvio.** Quando apri il programma, se è acceso, fa due piccole ricerche su Scryfall (non
scarica niente) e ti avvisa con una barra se ci sono carte nuove o cambi nella lista dei ban di
Commander. *Aggiorna carte* scarica le carte; *Più tardi* chiude l'avviso (non lo rivedi finché le novità
sono le stesse). Lo spegni in *Impostazioni › Dati* («Controlla all'avvio…»). Da terminale:
`mtgtool sync --check`.

**Immagini delle carte.** Passando il mouse sul nome di una carta (nel Mazzo, nei Suggerimenti, nella pagina
EDHREC) vedi l'immagine sopra il testo, se è già stata scaricata. Si scarica da sola quando **selezioni** una
carta (e la lasci selezionata un istante), ne apri il Dettaglio o **fermi il mouse** sul nome: compare
da sola, senza muovere il mouse. In più il tool scarica in anticipo, in background, le immagini delle carte
dei tuoi mazzi (non archiviati); non scarica mai il catalogo intero. Le immagini dei tuoi mazzi restano
sempre; le altre (ricerca, suggerimenti, EDHREC) ruotano in uno spazio che scegli tu (300 MB ≈ 3.000 carte):
oltre il limite si cancellano le meno usate. Per spegnerle: *Impostazioni › Aspetto › Scarica immagini su
richiesta*. In *Impostazioni › Dati* vedi quanto spazio occupano («Immagini dei tuoi mazzi», «Altre
immagini»), imposti lo spazio massimo, spegni lo scaricamento in anticipo e cancelli tutto con
*Svuota immagini…* (si riscaricano quando servono).

**Bannata.** Una carta **bandita** in Commander ha il chip *Bannata* nell'elenco del mazzo e il pannello
*Stato del mazzo* la elenca con ⚠. Una versione che la contiene non si può salvare finché non la togli.
Le carte già nel database risultano bandite solo dopo un *Aggiorna carte*.

---

## 10. Esportare verso Moxfield

**Copia lista** (`Ctrl+E`) copia la versione selezionata negli appunti, nel formato che Moxfield
importa (*Import → incolla*). Da terminale: `mtgtool deck export liesa --clip`.

---

## 11. Backup

Il tool non cancella mai i tuoi dati, ma un backup non costa nulla:

```
mtgtool backup            # copia il database nella cartella Documenti
mtgtool restore <file>    # ripristina un backup
```

Dalla GUI: **Impostazioni → Dati**.

---

## 12. Problemi comuni

| Problema | Cosa fare |
|---|---|
| `mtgtool` non è riconosciuto | Apri un terminale **nuovo** dopo l'installazione |
| "unknown card" all'import | Controlla l'ortografia; il tool propone i nomi più simili |
| "no commander found" | Scegli il comandante nel campo **Comandante** (o `--commander`) |
| Carta senza prezzo | Aggiorna i prezzi; alcune carte rare non hanno offerte valide per il tuo profilo |
| Numeri diversi da Commandersalt | Normale: i valori assoluti non sono ancora tarati (§4) |
| Prima apertura dopo un aggiornamento lenta | Riclassificazione delle carte, una volta sola |

I log sono in `%LOCALAPPDATA%\MTGtool\logs`: allegali se segnali un problema.
