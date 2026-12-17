# Backlog (dopo la 0.3.0, feedback del 2026-12-15)

> **Storico, non più usato.** La coda è `docs/CODA.md`.

Ordine proposto. T = Codex (task piccolo, codice provato dall'architetto); S = Sonnet (specifica + criteri).

## 1. T09 — Bug (prima di tutto)
| # | Problema | Causa verificata | Correzione |
|---|---|---|---|
| 1 | «Ho eliminato i mazzi ma sono finiti in Archiviati» | Nel dialogo *Elimina mazzo* il tasto **Invio** attiva il primo pulsante, «Archivia invece». Provato offscreen: nome scritto + Invio → archivia; campo vuoto + Invio → archivia | «Elimina» pulsante predefinito (attivo solo col nome giusto), gli altri senza `autoDefault`. Provato: nome + Invio → elimina; vuoto + Invio → niente |
| 2 | Impostazioni 7000 partite, ma l'Analisi mostra «Simula 5000 partite» | `AnalysisArea` rilegge le impostazioni solo quando cambia mazzo; *Dettagli* le rilegge all'apertura. Il pulsante quindi non solo mostra 5000, **ne simula 5000** | Rileggere le preferenze dopo il salvataggio delle Impostazioni |
| 3 | «(1 terre base)» | Plurale fisso in `count_text` (T08) | «1 terra base» / «N terre base» |
| 4 | Token CardTrader: non dice se c'è già | Il token è già cifrato: sta nel Gestore credenziali di Windows (`keyring`, cifratura DPAPI per utente), mai su file | In Impostazioni: «Token salvato ✓» + «Sostituisci…» con conferma |

## 2. T10 — Piccoli miglioramenti di lettura
- Hover su una carta (lista mazzo, suggerimenti, combo): tooltip con costo, tipo e **testo Oracle inglese** (già nel database da Scryfall).
- Ruoli con i nomi inglesi (Draw, Ramp, Removal, Board wipe, Tutor…), come su EDHREC/Scryfall: solo `gui/labels.py` + guida.
- Checkbox nell'intestazione dei Suggerimenti: seleziona / deseleziona tutto (deciso da Davide il 2026-12-15). Mai spuntato all'apertura; cambia la regola 9 di AGENTS.md: «seleziona tutti» diventa ammesso come scelta esplicita dell'utente, restano vietati pre-selezioni, «applica tutto» e salvataggi automatici.

## 3. S06 — Profili d'acquisto e spiegazioni (Sonnet)
- Profili con scelte chiuse: condizioni (lista NM…PO, multipla), lingue (multipla), foil **Sì / No / Indifferente**, set esclusi (lista dei set, multipla con ricerca). Niente campi di testo libero.
- «Strategia» = come si sceglie il prezzo di una carta: *prezzo più basso* oppure *media delle offerte più economiche* (`price_strategy = min | avg_cheapest`). Rinominarla «Prezzo da usare» con le due opzioni spiegate.
- Fonte prezzi a scelta nel profilo: CardTrader (offerte reali, serve il token) / Cardmarket (prezzo *trend* del listino pubblico). Oggi è un ordine fisso in config.
- Tooltip brevi su **ogni** pulsante, campo ed etichetta (regola nuova per tutte le PR GUI, da aggiungere a S00-README).

## 4. S07 — EDHREC più ricco (Sonnet)
- Pagina/riquadro «Più giocate con <comandante>»: inclusione %, sinergia, prezzo, «già nel mazzo». I dati ci sono già (`edhrec_card`, sync esistente).
- Tag: EDHREC elenca **290 theme tag** (edhrec.com/tags/themes, con numero di mazzi). Proposta: i tag EDHREC diventano **temi selezionabili (più d'uno)** che allargano i candidati e il «tema» dell'ottimizzatore; i 10 playstyle di MTG.tool restano quelli con traguardi e metriche (un traguardo serve una formula: non si può fare per 290 tag). EDHREC non ha un'API pubblica documentata: stesso accesso cauto di oggi (cache, rate limit).

## 5. S08 — Dati aggiornati e ban (Sonnet) — **fatto** (S08, 2026-12-16)
- All'avvio: chiedere a Scryfall solo la data dei bulk data (una richiesta piccola); se più recente dell'ultimo sync → avviso «Nuove carte / cambi di legalità: aggiorna?». Nessun download senza conferma. Va cambiata la regola 4 di AGENTS.md (oggi rete solo nel sync).
- Ban: Scryfall dà già `legalities.commander` = legal / not_legal / banned; oggi salviamo solo «legale sì/no». Salvare lo stato e mostrare il tag **Bannata**; un mazzo con carte bannate lo dice nel pannello Stato.

## 6. Già fatto (da spiegare, non da rifare)
- **Karsten**: le terre consigliate usano già la sua formula per Commander, `31,42 + 3,13 × CMC medio − 0,28 × ramp/pescate economiche` (doc 04 §2), e le fonti di colore usano l'ipergeometrica al 90%. Si può solo mostrare la formula nel tooltip (T10).
- **Cardmarket** è già collegato (listino prezzi pubblico, prezzo *trend*); **CardTrader** pure (offerte reali con token). Ci sono entrambi.

## 7. Rimandati
- **Moxfield account**: nessuna API pubblica ufficiale (richiesta aperta sul loro feedback, senza risposta). Resta l'import della lista; niente scraping.
- **Cardmarket offerte reali**: l'API non accetta nuove richieste di accesso (help.cardmarket.com).
- **Immagini delle carte**: **fatto in S09** (tooltip con l'immagine, download alla selezione, cache in Impostazioni; doc 11 §6 e §5.11).
