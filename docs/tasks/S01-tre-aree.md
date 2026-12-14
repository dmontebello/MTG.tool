# S01 — Struttura a 3 aree di lavoro (Mazzo, Analisi, Suggerimenti)

Branch `feat-ui-three-areas`. Tavole: 1, 2, 3. Prerequisiti: T06, T07 su main.

## Obiettivo
Sostituire le 10 schede attuali (Panoramica, Carte, Mana, Simulazione, Drain, Combo, Versioni,
Modifica, Suggerimenti budget, Prezzi) con 3 aree scelte da una barra in alto, più un pannello
"Stato del mazzo" sempre uguale a destra.

## Struttura della finestra (`gui/main_window.py`)
- Barra in alto (altezza ~56 px): nome app; 3 pulsanti-area (Mazzo, Analisi, Suggerimenti, uno
  attivo); a destra: Importa da Moxfield, Aggiorna dati, Impostazioni, Aiuto. Scorciatoie: Ctrl+1/2/3
  per le aree; quelle esistenti (Ctrl+I, Ctrl+S, Ctrl+E, F1) restano.
- Sinistra: libreria (per ora la lista attuale con il menu di T06; diventa albero in S03).
- Centro: l'area attiva (`QStackedWidget` con 3 pagine).
- Destra (larghezza fissa ~320 px, visibile nelle aree Mazzo e Suggerimenti, nascosta in Analisi):
  nuovo widget `gui/status_panel.py` `StatusPanel`.

## StatusPanel (tavola 1, colonna destra)
Mostra per la versione aperta: power (grande) con il motivo di eventuali minimi/tetti in una riga;
4 barre dei pilastri con valore; sezione "Obiettivi" (in S01 solo il segnaposto "Nessun obiettivo —
imposta" che apre il dialogo di S04 quando esisterà; fino ad allora disattivato); prezzo totale con
il profilo d'acquisto e link "cambia" (apre la scheda profili di Impostazioni); curva di mana.
Metodo `show_delta(delta)`: accanto a ogni numero mostra la differenza (blu se migliora, arancio se
peggiora, grigio se uguale) — usato dalle modifiche in sospeso (area Mazzo) e dalle scelte (area
Suggerimenti). Senza delta, nessun numero accanto.

## Area Mazzo (tavola 1, centro)
- Intestazione: nome mazzo · vN; chip "N / 100 carte" (arancio se ≠ 100), "Bracket N", "Tema: …".
- Campo "+ Aggiungi carta" (riusa la ricerca dell'Editor attuale: solo carte legali nei colori) e
  pulsante "Idee da EDHREC" (i suggerimenti EDHREC attuali dell'Editor).
- Lista carte: in S01 una `Table` unica con colonne Q.tà, Carta, Costo, Ruoli, Valore nel mazzo,
  Prezzo e un pulsante "−" per riga che mette la carta in "Modifiche in sospeso". Il raggruppamento
  per tipo arriva in S02.
- Barra in basso "Modifiche in sospeso": chip "− Carta ×" / "+ Carta ×" (× annulla quella modifica),
  contatore carte, Annulla tutto, Simula modifiche, Salva versione… (attivo solo con 100 carte;
  dialogo nota come oggi). Riusa la logica dell'Editor attuale (`services.decks.prepare_edit/save_edit`).
- La pagina Prezzi sparisce: il prezzo per carta è una colonna, il totale e il profilo sono nello
  StatusPanel; l'aggiornamento prezzi resta in "Aggiorna dati".

## Area Analisi (tavola 2)
Una sola pagina scorrevole, griglia di 3 colonne (2 sotto i 1100 px di larghezza), riquadri:
Pilastri e power · Mana · Simulazione (con pulsante e risultati live attuali) · Drain · Combo ·
Storia delle versioni. In alto "Confronta con: [versione]" (default: la precedente; "nessuna"):
ogni riquadro mostra i delta rispetto a quella. Ogni riquadro ha "Dettagli" che sostituisce la
griglia con la tabella/grafico completo attuale (riusa le pagine esistenti) e un "← Indietro".

## Area Suggerimenti (tavola 3)
- Colonna sinistra "Cosa vuoi ottenere?": Tipo di budget (3 radio, testi della tavola), Cifra,
  Massimo carte da cambiare con la riga "È un limite: cambia solo ciò che migliora il mazzo.",
  Carte da sostituire, opzioni (rispetta obiettivi — disattivato fino a S04, mantieni tema, combo,
  bracket massimo), pulsante "Cerca suggerimenti".
- Centro: riepilogo "N suggerimenti · N cambi su M consentiti", "Se li applicassi tutti: …", vincoli
  allentati. Tabella dei suggerimenti con colonne della tavola (casella, #, Tipo, Esce, Entra, Perché,
  Δ prezzo, Δ power, Δ pilastro), ordinabile come le altre (T07), NESSUNA casella spuntata
  all'apertura, nessun "seleziona tutti".
- Barra in basso: "Scelti da te: N", spesa/risparmio, N / 100 carte (con l'avviso di T04 se ≠ 100),
  pulsante "Porta nel mazzo →": passa all'area Mazzo con le scelte in "Modifiche in sospeso".
- StatusPanel a destra con `show_delta` delle sole scelte.

## Da rimuovere
Le classi pagina non più raggiungibili restano solo se riusate dai "Dettagli"; il resto si cancella.
Aggiorna `docs/11-desktop-app.md` §5 (nuova struttura) e `docs/guida-utente.md` §4, §6, §7
(nomi delle aree al posto delle schede).

## Accettazione
- Le 3 aree corrispondono alle tavole 1–3 (screenshot offscreen nella PR, 1440×900).
- `tests/test_gui.py`: ogni area si apre su Liesa senza errori; nell'area Suggerimenti dopo una
  ricerca nessuna casella è spuntata; "Porta nel mazzo" porta le scelte nelle Modifiche in sospeso;
  Salva versione disattivo con 101 carte.
- Nessuna funzione persa: per ogni pagina vecchia, nella PR una riga "dove è finita".
