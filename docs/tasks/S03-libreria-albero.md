# S03 — Libreria ad albero: mazzi come cartelle, versioni dentro

Branch `feat-ui-library-tree`. Tavole 1 (sinistra) e 4 (menu). Prerequisiti: S01, T06.

## Comportamento
- `QTreeView` al posto della lista: livello 1 = mazzo (nome, colori), livello 2 = versioni
  (vN · data gg/mm, nota sotto in grigio, troncata con tooltip completo), più recente in alto.
- Cartella "Archiviati (N)" in fondo, chiusa di default; dentro, i mazzi archiviati con le versioni.
- Campo "Cerca mazzo…" filtra per nome (e per testo della nota delle versioni).
- Clic su un mazzo = apre l'ultima versione; clic su una versione = apre quella (tutte le aree
  mostrano quella versione; l'intestazione dice "vN").
- Tasto destro su un **mazzo**: Apri ultima versione · Rinomina… · Obiettivi del mazzo… (disattivo
  fino a S04) · Copia lista per Moxfield · Archivia / Ripristina dall'archivio · — · Elimina mazzo…
  (dialogo della tavola 4: testo con numero di versioni, campo "scrivi il nome", pulsanti
  "Archivia invece", Annulla, Elimina; Elimina attivo solo se il nome coincide).
- Tasto destro su una **versione**: Apri · Confronta con quella aperta (va in Analisi con
  "Confronta con" impostato) · Riparti da questa (prepara le modifiche in sospeso = differenza fra la
  versione aperta e questa; si salva solo con Salva versione) · Modifica la nota… · Copia lista per
  Moxfield.

## Servizi da aggiungere (con test)
- `desktop.rename_deck(session, old, new)`: errore se `new` esiste già o è vuoto.
- `desktop.set_version_note(session, name, version, note)`: nota non vuota.
- `desktop.library_tree(session) -> list[DeckNode]` con versioni (numero, data, nota) e archiviati.
- CLI: `deck rename OLD NEW`, `deck note NAME VERSION "testo"`.

## Accettazione
Screenshot con albero aperto e menu; test dei servizi; test GUI: clic su v1 apre v1; Elimina mazzo
con nome sbagliato non elimina; Rinomina aggiorna l'albero senza perdere la selezione.
