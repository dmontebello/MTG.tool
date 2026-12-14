# S04 — Obiettivi e playstyle del mazzo

Branch `feat-deck-goals`. Tavola 4 (dialogo "Obiettivi") e tavola 1 (sezione Obiettivi dello Stato).
Prerequisiti: S01, S03. **Prima di scrivere codice**: aggiungi la sezione "Rev. S04 — Obiettivi" a
`docs/04-metrics.md` e `docs/06-optimizer.md` con quanto sotto, e apri la PR in bozza con solo i doc:
l'utente/architetto li approva, poi implementi.

## Concetti
- **Playstyle** (tag, 0..n per mazzo) scelti dall'utente: Drain, Aristocratici, Combo, Comandante
  presto, Lifegain, Controllo, Token, Voltron, Stax, Ramp. Definiti in `config/playstyles.toml`:
  per ogni tag `pillar_weights` (moltiplicatori dei 4 pilastri, default 1.0), `role_boost`
  (moltiplicatore per ruolo nel valore v_c dei candidati, doc 06 §3) e `default_goals` (traguardi
  proposti quando si attiva il tag, che l'utente può togliere).
- **Traguardo** = metrica + fascia `[min, max]` (uno dei due può mancare). Metriche disponibili
  (registro in `metrics/goals.py`, ognuna con nome italiano, unità, dove si legge nel report):
  drain per turno · probabilità comandante in campo entro T4 · turno medio del comandante ·
  combo entro T8 · numero rimozioni · numero pescate · numero ramp · terre · costo medio · prezzo
  totale · bracket massimo. Se una metrica richiede la simulazione e non c'è, il semaforo è grigio.
- **Punteggio di un traguardo**: 1 dentro la fascia; fuori, `max(0, 1 − distanza / ampiezza_rif)`
  dove `ampiezza_rif` è definita per metrica nel registro. Sopra `max` NON si guadagna nulla
  (es. drain oltre 9: punteggio 1 come a 9).

## Dati
Migrazione `006_deck_goals.sql`: tabella `deck_goal(deck_id, playstyles TEXT JSON, goals TEXT JSON,
updated_at)` — gli obiettivi sono del mazzo, non della versione. Servizi `goals.get(session, name)`,
`goals.set(session, name, playstyles, goals)`, `goals.evaluate(session, name, version) ->
list[GoalStatus]` (valore, fascia, punteggio, stato verde/arancio/grigio). CLI:
`deck goals NAME` (mostra), `deck goals NAME --set-playstyle Drain,Aristocratici`,
`deck goals NAME --goal drain_per_turn:6:9`, `--remove-goal drain_per_turn`.

## Effetto sull'ottimizzatore
- Ricerca locale (doc 06 §5): obiettivo = `power + w_pillars × Σ_p peso_p × pilastro_p
  + w_goals × Σ punteggio_traguardo − w_changes × cambi`, con `peso_p` = prodotto dei
  `pillar_weights` dei tag attivi (1.0 senza tag) e `w_goals` in `[opt]` (proposta: 2.0).
- Valore dei candidati (doc 06 §3): `role_boost` dei tag attivi moltiplica `role_weight[r]`.
- Opzione "Rispetta gli obiettivi del mazzo" nell'area Suggerimenti: se tolta, si usa l'obiettivo
  attuale senza tag né traguardi (comportamento di oggi). Default: attiva se il mazzo ha obiettivi.

## Regola 9
I tag e i traguardi li sceglie l'utente. Il dialogo può MOSTRARE come "Proposti dal tema EDHREC" i
tag coerenti con il tema rilevato (mappa tema→tag in `playstyles.toml`), ma non li attiva.

## GUI
Dialogo "Obiettivi" come tavola 4 (tag come pulsanti attivabili, traguardi con min/max e valore
attuale). Sezione Obiettivi dello StatusPanel con semafori (blu = dentro, arancio = fuori, grigio =
non calcolabile) e link "modifica". Voce di menu "Obiettivi del mazzo…" (S03) attiva.

## Accettazione
Test: registro metriche su Liesa; punteggio fascia (dentro, sotto, sopra il max = 1); su Liesa con
tag Drain e traguardo drain 6–9 l'ottimizzatore non propone cambi il cui unico guadagno è il drain
sopra 9 (confronto con e senza obiettivi, documentato in OPEN_QUESTIONS); salvataggio/lettura
obiettivi; nessun tag attivato da solo.
