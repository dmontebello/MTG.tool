# S06 — Profili d'acquisto a scelte chiuse, fonte dei prezzi, spiegazioni al passaggio del mouse

> Task per Sonnet (regole comuni in `docs/tasks/S00-README.md`, AGENTS.md regole 1–10).
> Origine: feedback di Davide del 2026-12-15, `docs/BACKLOG.md` §3. Base: `main` con T09.
> Branch `feat-profiles-tooltips`. PR "S06: profili d'acquisto e spiegazioni". **Non mergiare**: la
> rivede l'architetto.

## Obiettivo
Oggi il profilo d'acquisto (Impostazioni → Profili d'acquisto, `gui/dialogs.py` `ProfileForm`) è una
fila di campi di testo generati dai campi della dataclass: «Lingue» = `it, en`, «Foil» = `exclude`,
«Strategia» = `avg_cheapest`… L'utente deve conoscere i codici interni. Dopo S06 ogni campo è una
**scelta chiusa** con etichette in italiano, ogni comando dell'interfaccia ha una **spiegazione breve**
al passaggio del mouse, e l'utente sceglie **da dove viene il prezzo** (CardTrader o Cardmarket).

## 1. Modulo del profilo (gui/dialogs.py: sostituisce `ProfileForm`)
Un widget scritto a mano (non più generato da `fields()`), stessi dati di `PurchaseProfile`.

| Campo | Controllo | Etichetta / valori mostrati |
|---|---|---|
| `name` | testo (l'unico) | «Nome del profilo» |
| `source` (NUOVO, §3) | 2 pulsanti radio | «CardTrader (offerte reali, serve il token)» / «Cardmarket (prezzo di tendenza)» |
| `languages` | elenco a spunte (multipla) | nomi italiani: Inglese, Italiano, Francese, Tedesco, Spagnolo, Portoghese, Giapponese, Coreano, Russo, Cinese semplificato, Cinese tradizionale, Olandese, Ceco, Ungherese, Polacco. Nessuna spuntata = «qualsiasi lingua» (scritto sotto l'elenco) |
| `min_condition` | menu a tendina | «Mint (MT)», «Near Mint (NM)», … «Poor (PO)»; etichetta «Condizione minima accettata» |
| `foil` | 3 pulsanti radio | «No» = `exclude`, «Sì, solo foil» = `only`, «Indifferente» = `allow` |
| `allow_signed`, `allow_altered`, `allow_graded` | caselle | «Accetta carte firmate / alterate / gradate» |
| `cardtrader_zero_only` | casella | «Solo venditori CardTrader Zero» |
| `seller_countries` | elenco a spunte con campo di ricerca | nomi dei paesi; l'elenco viene dai paesi presenti in `ct_listing.seller_country` più i 27 UE (unione, ordinata per nome). Nessuno = qualsiasi |
| `exclude_set_types` | elenco a spunte | tipi di set Scryfall con nome italiano (memorabilia = «Oggetti da collezione», funny = «Set umoristici (Un-set)», token = «Pedine», promo = «Promo», …): i valori sono i `set_type` distinti nel database. Etichetta «Escludi questi tipi di set» |
| `price_strategy` + `avg_n` | 2 pulsanti radio + numero | etichetta «Prezzo da usare»: «Il più basso» = `min`; «Media delle [N] offerte più economiche» = `avg_cheapest` (il numero è attivo solo con questa scelta) |
| `min_quantity` | numero | «Copie minime disponibili nell'offerta» |
| `fallback` | casella | «Se CardTrader non ha offerte valide, usa il prezzo Cardmarket» (spuntata = `cardmarket`, no = `none`); attiva solo con fonte CardTrader |

- «Strategia» sparisce come parola: diventa «Prezzo da usare» con le due opzioni spiegate.
- Il modulo produce un `PurchaseProfile` già tipato: aggiungi in `services/prices.py` una funzione
  `build_profile(base, **fields)` che accetta tuple e valori interni (non CSV) e valida come
  `apply_changes`; la CLI continua a usare `apply_changes` (CSV), invariata.
- Le etichette italiane di lingue, condizioni, tipi di set e paesi stanno in un modulo nuovo
  `gui/choices.py` (dizionari puri, testati). I nomi dei paesi: tabella fissa ISO-3166 alpha-2 → nome
  italiano per i paesi UE + UK, CH, NO, US, CA, JP; un codice sconosciuto si mostra com'è.
- Il riepilogo nel pannello Stato («Profilo: Gioco (it, en · ≥ SP · no foil)») aggiunge la fonte:
  «… · CardTrader» oppure «… · Cardmarket».

## 2. Spiegazioni al passaggio del mouse (tutta la GUI)
- Ogni `QPushButton`, `QToolButton`, `QCheckBox`, `QRadioButton`, `QComboBox`, `QSpinBox`,
  `QDoubleSpinBox`, `QLineEdit` e ogni etichetta di campo nei moduli ha un `toolTip` non vuoto: una
  frase sola, cosa fa o cosa significa, in italiano (es. «Salva token: memorizza il token nel Gestore
  credenziali di Windows, cifrato»; «Prezzo da usare: come si calcola il prezzo di una carta dalle
  offerte valide»).
- Vale per finestra principale, tre aree, pannello Stato, Impostazioni (tutte le schede), Primo avvio,
  Importa, Obiettivi del mazzo, Elimina mazzo, menu della libreria.
- Le spiegazioni dei campi del profilo stanno in `gui/choices.py` accanto alle etichette (una sola fonte).
- Aggiungi la regola a `docs/tasks/S00-README.md`: «Ogni comando nuovo ha il suo tooltip».

## 3. Fonte dei prezzi (`source`, nuovo campo del profilo)
- `PurchaseProfile.source: str` = `"cardtrader"` | `"cardmarket"`, default `"cardtrader"`
  (`config/default.toml`, profilo «Gioco»). Un `settings.toml` esistente senza `source` si legge con il
  default: nessuna migrazione manuale, test con un file vecchio.
- `prices/profile.py`: con `source = "cardmarket"` il prezzo è quello Cardmarket (`price_quote`
  source `cardmarket`) e le inserzioni CardTrader non si guardano; le terre base restano `basic`.
  Con `"cardtrader"` tutto come oggi (filtri, strategia, `fallback`).
- `validate_profile`: `source` in `SOURCES = ("cardtrader", "cardmarket")`.
- CLI: `mtgtool prices profile set NOME --source cardmarket` (doc 07 e doc 12 §1 aggiornati).
- Cambio di fonte = ricalcolo offline dei prezzi del profilo (come oggi al salvataggio), nessuna rete.

## 4. Pulsante «Annulla operazione» delle Impostazioni
Come la barra di stato dopo T08: visibile solo mentre un'operazione è in corso, con tooltip.

## Fuori dal task (non farlo)
Esclusione di singoli set per codice, nuove sorgenti di prezzo, cambio di come si scaricano le
inserzioni, tooltip con il testo delle carte (è T10).

## Criteri di accettazione
1. Nel modulo del profilo non c'è nessun campo di testo libero tranne il nome. Test GUI: per il
   profilo «Gioco» le lingue spuntate sono Inglese e Italiano, la condizione è «Slightly Played (SP)»,
   Foil = «No», Prezzo da usare = media delle 3, fonte = CardTrader.
2. Salvare il modulo senza modifiche produce un `PurchaseProfile` uguale a quello di partenza
   (test round-trip per «Gioco» e per un profilo con tutti i campi diversi dal default).
3. Test: con `source = "cardmarket"` il prezzo di una carta del fixture è quello Cardmarket anche se
   ci sono inserzioni CardTrader valide più basse; con `"cardtrader"` i test esistenti di
   `tests/test_profiles.py` passano invariati.
4. Test: un `settings.toml` senza `source` si carica con `source = "cardtrader"`.
5. Test di copertura dei tooltip: apre la finestra principale col fixture, le tre aree, le Impostazioni
   (ogni scheda), Obiettivi, Importa, Elimina mazzo, e verifica che ogni widget dei tipi del §2 visibile
   abbia `toolTip()` non vuoto. Elenco dei widget senza tooltip nel messaggio di errore.
6. Screenshot in `.github/review/s06/`: scheda Profili d'acquisto (intera), un tooltip visibile
   (es. su «Prezzo da usare»), pannello Stato con la fonte.
7. `uv run ruff check src tests tools`, `uv run mypy src`, `uv run pytest -q` puliti; output nella PR.
8. Doc aggiornati: doc 12 §1 (campo `source`, etichette), doc 11 §5.8 (modulo a scelte chiuse),
   `docs/guida-utente.md` (sezione profili: cosa vuol dire ogni scelta, «Prezzo da usare»).
