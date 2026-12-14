# S02 — Lista carte stile Moxfield, raggruppata

Branch `feat-ui-grouped-list`. Tavola 1 (centro). Prerequisito: S01.

## Comportamento
- Selettore "Raggruppa per": **Tipo** (default), Ruolo, Costo di mana, Nessuno. Scelta ricordata
  nelle impostazioni utente (`settings.toml`, sezione `[ui]`, chiave `group_by`).
- Gruppi apribili/chiudibili (▸/▾) con il conteggio delle copie: "Creature (24)". Stato aperto/chiuso
  ricordato per sessione. Il Comandante è sempre il primo gruppo, a sé.
- Gruppi per Tipo, in quest'ordine, una carta va nel PRIMO che corrisponde alla sua type line
  (faccia frontale): Comandante · Creature · Planeswalker · Battaglie · Istantanei · Stregonerie ·
  Artefatti · Incantesimi · Terre · Altro. Eccezione: una carta con "Land" nella type line e senza
  "Creature" va in Terre (es. Artifact Land).
- Gruppi per Ruolo: il ruolo con intensità più alta della carta (nomi italiani dei ruoli, mappa in
  `gui/labels.py`); per Costo: 0, 1, 2, 3, 4, 5, 6+, Terre.
- Colonne: Q.tà, Carta, Costo (simboli come testo "2WB" per ora), Ruoli (max 2, i più intensi),
  Valore nel mazzo (barra + numero, = Δ power base se la carta viene tolta, dal servizio del valore
  marginale già esistente), Prezzo (profilo attivo, con "CM~" se stima), pulsante "−".
- Ordinamento (clic sull'intestazione, tasto destro "Rimuovi ordinamento" come T07) **dentro ogni
  gruppo**; i gruppi restano nel loro ordine.
- Doppio clic su una carta: dettaglio carta (dialogo esistente).
- Il valore nel mazzo si calcola in background (worker), la lista appare subito e la colonna si
  riempie dopo; mai bloccare la UI.

## Implementazione
`QTreeView` + modello proprio (`gui/deck_list.py`, `DeckListModel`), righe-gruppo non selezionabili.
Il raggruppamento è una funzione pura testabile `group_cards(entries, mode) -> list[Group]` in
`services/decklist.py` (non nella GUI), con test su Liesa: somma dei gruppi = 100; Comandante primo;
"Arcane Signet" in Artefatti; una Artifact Land in Terre; "Dryad Arbor" (se nel DB di test, altrimenti
una carta finta) in Creature.

## Accettazione
Screenshot per Tipo e per Ruolo; test `group_cards`; test GUI: clic su "Prezzo" ordina dentro i
gruppi e "Rimuovi ordinamento" ripristina.
