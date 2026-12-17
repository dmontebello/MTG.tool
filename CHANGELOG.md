# Novità di MTGtool

Le versioni più recenti sono in alto. Per aggiornare installa il nuovo MSI sopra il vecchio:
i tuoi mazzi e i dati restano.

## Non rilasciato

- Analisi: nuovo riquadro **Spesa per ruolo**.
- Barra di stato: avanzamento con numeri, percentuale e tempo stimato.
- Analisi: la simulazione con partite o seed diversi dalle Impostazioni è segnata come **personalizzata**.

## 0.6.0 — 17/12/2026

- **Immagini già al passaggio del mouse**: fermando il mouse su una carta l'immagine si scarica e compare
  nel tooltip da sola (una alla volta, massimo 60 download al minuto).
- **Immagini dei tuoi mazzi in anticipo**: le carte dei mazzi non archiviati si scaricano in background
  (disattivabile) e restano sempre in cartella.
- **Altre immagini a spazio limitato**: ruotano in una cache da 300 MB (impostabile in
  Impostazioni › Dati): oltre il limite si cancellano le meno usate.
- **Scheda carta dai risultati**: nell'area Mazzo, nei risultati della ricerca e in «Idee da EDHREC» il doppio clic
  o il tasto destro › «Apri scheda carta» apre la scheda; la carta entra nel mazzo solo con «Aggiungi selezionata»
  o dal menu.
- Pulsanti delle finestre in italiano («Sì», «No», «Annulla» invece di «Yes», «No», «Cancel»).
- Impostazioni › Dati: dimensioni in MB con la virgola (es. «7.549,5 MB»).

## 0.5.1 — 16/12/2026

- Impostazioni: la riga «Immagini: N file, X MB» si aggiorna ogni volta che apri la finestra.
- Dopo «Svuota immagini…» non resta più la scritta «Pulizia immagini» in basso.
- Nuova voce **Aiuto › Novità**: l'elenco delle novità di ogni versione.

## 0.5.0 — 16/12/2026

- **Immagini delle carte nei tooltip**: passando sul nome di una carta vedi la sua immagine.
  L'immagine si scarica quando selezioni la carta (una alla volta, solo quelle che guardi).
- **Impostazioni**: riga «Immagini: N file, X MB» e pulsante «Svuota immagini…».
- `mtgtool card` dice se una carta è bannata nel Commander.
- Pagina EDHREC: colonna «Sezione» leggibile per intero.
- Riga «combo mantenute» accorciata (massimo 2 combo, le altre nel tooltip).
- Barra di avvio: testo chiaro quando il database non ha ancora l'elenco dei ban.

## 0.4.0 — 16/12/2026

- **Controllo all'avvio**: il tool avvisa se ci sono carte nuove o ban cambiati
  e ti propone di aggiornare. Le carte bannate hanno l'etichetta «Bannata».
- **EDHREC più ricco**: pagina EDHREC in Analisi (aggiungi una carta alla volta)
  e temi del mazzo scelti da te, anche più di uno.
- **Profili d'acquisto** con scelte fisse, fonte CardTrader o Cardmarket,
  e spiegazioni (tooltip) su tutti i comandi.
- Testo Oracle della carta passando sul nome; nomi dei ruoli in italiano chiaro,
  anche nella colonna «Perché».
- Suggerimenti: casella per selezionare o deselezionare tutto (mai pre-spuntata).
- Numeri con il punto delle migliaia (8.035).
- Correzioni: Invio nella finestra di eliminazione archivia invece di cancellare,
  impostazioni della simulazione applicate subito, «terra base» al singolare,
  date di aggiornamento in ora locale, combo non più duplicate, terre base contate.

## 0.3.0 — 15/12/2026

- **Tre aree di lavoro**: Mazzo, Analisi, Suggerimenti.
- Libreria ad albero: mazzi, versioni con nota, cartella «Archiviati».
- **Obiettivi e stile di gioco** del mazzo, usati da analisi e suggerimenti.
- Elimina o archivia un mazzo.
- Tabelle ordinabili cliccando sull'intestazione.
- Grafica rifinita in tutta l'app.

## 0.2.1 — 14/12/2026

- Import da Moxfield con carte a due facce e scelta esplicita del comandante.
- Menu **Aiuto** con la guida utente (F1) e «Informazioni».
- Il mazzo ha sempre 100 carte: un salvataggio diverso viene rifiutato.
- Budget in tre modi: costo totale, spesa per carte nuove, spesa netta.
- Ruoli delle carte ricalcolati dopo un aggiornamento del tool.

## 0.2.0 — 13/12/2026

- **Suggerimenti, non modifiche**: il tool propone, tu scegli carta per carta.
- Ottimizzatore più accurato.

## 0.1.0 — 13/12/2026

- Prima versione installabile: import dei mazzi, aggiornamento dati (Scryfall, EDHREC,
  combo, prezzi), statistiche, simulazione di partite, ottimizzatore e prezzi per profilo.
- Procedura guidata al primo avvio.
