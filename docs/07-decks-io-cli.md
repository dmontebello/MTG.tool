# 07 — Mazzi: import/export, versioning, diff, CLI

## 1. Import testo (decks/io_text.py)

Accetta il testo esportato da Moxfield o scritto a mano. Regole di parsing, riga per riga:

1. Righe vuote e righe che iniziano con `//` o `#` → ignorate.
2. Intestazioni di sezione (case-insensitive, con o senza `:` finale):
   `commander`, `commanders` → board `commander`; `deck`, `main`, `mainboard` → `main`;
   `sideboard`, `maybeboard`, `considering` → `maybe`; `companion` → `maybe`.
   Board iniziale = `main`.
3. Riga carta, regex:
   ```
   ^\s*(?P<qty>\d+)\s*x?\s+(?P<name>.+?)(\s+\((?P<set>[A-Za-z0-9]{2,6})\)(\s+(?P<num>[^\s*]+))?)?(\s+\*F\*|\s+\*E\*)?(\s+\*CMDR\*)?\s*$
   ```
   Se la riga contiene `*CMDR*` → board `commander`. Il set/numero si salva solo come
   informazione (non usato per i prezzi).
4. Risoluzione nome → oracle_id: `name_norm` esatto; poi `front_name_norm`; poi, se non trovato,
   suggerire i 3 nomi più vicini (`difflib.get_close_matches`, cutoff 0.8) e fermare l'import
   con errore elencando tutte le righe non risolte (nessun import parziale).
5. Validazioni (errori bloccanti): 1 commander (o 2 se entrambi hanno "Partner"/"Background"/
   "Friends forever" coerenti); main + commander = 100 carte; singleton (eccetto basi e carte con
   testo `a deck can have any number of cards named`); identità di colore ⊆ quella del commander;
   `legal_commander`. Avvisi (non bloccanti): carte senza prezzo.
   Flag `--allow-invalid` per importare liste incomplete in costruzione (salva comunque).

Rev. 2026-12-14 (T01): `Nome A / Nome B` (export Moxfield) vale come `Nome A // Nome B`, poi come
faccia frontale. Comandante: sezione `Commander`, `*CMDR*`, blocco di 1-2 carte all'inizio o alla
fine, oppure scelto esplicitamente (`--commander` in CLI, campo "Comandante" nella GUI; mai
pre-selezionato).

Rev. 2026-12-14 (T04): ogni versione salvata ha esattamente 100 carte (comandante incluso,
maybeboard esclusa). `--allow-invalid` è stato rimosso da `deck import`, `deck save` e `deck edit`.
Anteprime e suggerimenti possono mostrare liste diverse da 100, ma non si salvano.

## 2. Export (formato per Moxfield)

```
1 Liesa, Shroud of Dusk

1 Arcane Signet
1 Swords to Plowshares
...
12 Plains
```
- Prima riga/e: commander; poi una riga vuota; poi main ordinato per nome (basi in fondo).
- Opzione `--sections` che produce invece le intestazioni `Commander` / `Deck` **[VERIFY]**
  quale formato Moxfield importa assegnando automaticamente il commander; il default resta quello
  sopra e il README spiega di marcare il commander su Moxfield se necessario.
- Maybeboard esportato solo con `--include-maybe`, dopo una riga `Maybeboard`.
- Copia negli appunti con `--clip` (pyperclip ≥ 1.9, opzionale).

## 3. Lista canonica e hash

`canonical(list)` = righe `"<board>|<oracle_id>|<qty>"` ordinate, unite con `\n`.
`list_hash = sha256(canonical).hexdigest()`. Due versioni con stesso hash = nessuna modifica
(il comando `save` rifiuta di creare una versione identica alla precedente).

## 4. Versioning (decks/versioning.py)

- `create_deck(name, text, note)` → deck + versione 1, slot assegnati 0..98 in ordine di
  `oracle_id` per il main.
- `new_version(deck, cards, note, parent=latest)` → versione = max+1; slot ereditati (doc 05 §6):
  per ogni coppia (rimossa, aggiunta) nell'ordine del diff, l'aggiunta prende lo slot della rimossa.
- `data_snapshot` = JSON con `max(finished_at)` per sorgente da `sync_run` (riproducibilità).
- Al salvataggio di una versione: calcolare Stats + SimStats e salvarli in `deck_version_stats`.
- Mai cancellare versioni; `deck archive` nasconde il mazzo.

## 5. Diff (decks/diff.py)

`diff(v_old, v_new)` → `added: list[(oracle_id, qty)]`, `removed: …`, `qty_changed: …`,
`board_moved: …`. Il report affianca il diff delle carte al delta delle metriche (doc 04 §14).

## 6. CLI (cli.py, typer)

Tutti i comandi accettano `--json` per output macchina e `--db PATH`.

| comando | effetto |
|---|---|
| `mtgtool sync [--all\|--cards\|--tags\|--edhrec SLUG [--theme NOME]...\|--combos\|--prices\|--check] [--reparse]` | doc 01; `--check` (S08) fa le due ricerche del controllo all'avvio e stampa «new cards», «newly banned», «unbanned» (non scarica niente; esce con 1 se non c'è un sync carte o Scryfall non risponde); con `--edhrec SLUG --theme A --theme B` scarica solo le pagine di quei temi (il comandante deve essere già scaricato) |
| `mtgtool classify [--card NAME]` | ricalcola ruoli/feature/meccaniche; con `--card` stampa il dettaglio |
| `mtgtool card NAME` | scheda carta: legalità («commander: legal», «banned» o «not legal», S09), ruoli, intensità, meccaniche, prezzo, EDHREC per i commander dei miei mazzi |
| `mtgtool deck import NAME FILE\|- [--note TEXT] [--allow-invalid]` | crea mazzo da file o stdin |
| `mtgtool prices profile list\|show\|set\|use\|create\|delete [NOME] [--source cardtrader\|cardmarket ...]` | profili d'acquisto (doc 12 §1); `--source` sceglie da dove viene il prezzo |
| `mtgtool deck list` | mazzi con ultima versione, power, prezzo |
| `mtgtool deck show NAME [--version N]` | lista carte raggruppata per ruolo |
| `mtgtool deck stats NAME [--version N] [--no-sim]` | report completo (§7) |
| `mtgtool deck edit NAME --add "Card" --remove "Card" [...] --note TEXT [--preview]` | con `--preview` mostra solo i delta senza salvare |
| `mtgtool deck save NAME FILE --note TEXT` | nuova versione da lista completa |
| `mtgtool deck diff NAME V1 V2` | diff carte + delta metriche |
| `mtgtool deck history NAME` | versioni con nota, power, prezzo, sparkline del power |
| `mtgtool deck archive NAME` / `deck unarchive NAME` | nasconde / rimette in lista un mazzo (versioni conservate) |
| `mtgtool deck rename OLD NEW` | cambia il nome di un mazzo (versioni, statistiche e suggerimenti lo seguono); errore se `NEW` esiste già o è vuoto |
| `mtgtool deck note NAME VERSION "testo"` | cambia la nota di una versione salvata (non vuota); le carte non cambiano |
| `mtgtool deck goals NAME [--set-playstyle Drain,Combo] [--goal metrica:min:max] [--remove-goal metrica]` | mostra o cambia playstyle e traguardi scelti dall'utente (doc 04 §16); le probabilità si scrivono in %, un estremo vuoto è aperto (`price_total::150`); attivare un tag da CLI non aggiunge i suoi traguardi |
| `mtgtool deck delete NAME [--confirm NAME]` | elimina mazzo e versioni; senza `--confirm` chiede di scrivere il nome |
| `mtgtool deck marginal NAME [--top 15]` | Δ marginale per carta (doc 04 §13) |
| `mtgtool deck suggest NAME [--role ROLE] [--max-price EUR]` | carte del pool con v_c più alto non nel mazzo, con Δ stimato |
| `mtgtool deck theme NAME [--set THEME]... [--clear] [--list]` | mostra il tema; `--set` (ripetibile, il primo è il principale) sostituisce la scelta dell'utente, `--clear` torna all'automatico, `--list` elenca tutti i temi del comandante con i mazzi EDHREC e «da scaricare» (doc 03 §7.7) |
| `mtgtool deck key NAME "Card"` / `lock NAME "Card"` | pezzo chiave / blocca per ottimizzatore |
| `mtgtool deck export NAME [--version N] [--clip] [--sections]` | testo per Moxfield |
| `mtgtool optimize NAME --budget EUR [...]` | suggerimenti numerati con Δ (doc 06 §6bis); non modifica il mazzo |
| `mtgtool optimize NAME --budget EUR --no-goals` | ignora playstyle e traguardi del mazzo (predefinito: li rispetta, se ci sono; doc 06 §8) |
| `mtgtool optimize list NAME` / `optimize show NAME ID` / `optimize drop NAME ID` | insiemi di suggerimenti salvati |
| `mtgtool deck edit NAME --suggestions ID --pick 1,4,7 [--add …] [--remove …] --preview` | parte dai suggerimenti scelti (si combinano con `--add/--remove`); salva SOLO con `--save --note TEXT` |

Rev. 2026-12-13 (Fase S): rimossi `optimize --apply` e `deck accept` (AGENTS.md regola 9). `--pick`
è obbligatorio con `--suggestions` (niente "tutti"); numeri inesistenti o in conflitto (stessa carta
tolta due volte) → errore con l'elenco.

## 7. Report `deck stats` (metrics/report.py)

Sezioni, in quest'ordine (rich, tabelle compatte):
1. Testata: nome, versione, nota, commander, tema primario (+ secondari), bracket (tool / Spellbook),
   **Power X.X/10**, prezzo totale (e carte senza prezzo).
2. Pilastri: 4 barre 0–100 con valore e, se c'è una versione precedente, delta con freccia.
3. Motivazioni: driver ordinati per |applied_delta|, raggruppati "Alzano" / "Abbassano" / "Tetti".
4. Come gira (sim): keep7, P(terre in curva) t1..t6, turno medio del commander, screw/flood,
   P(pezzo chiave entro T4/T6).
5. Mana: terre (base/non base/bicolor/tappate), L_rec e delta, fonti per colore vs consigliate,
   castabilità media e 5 carte meno castabili.
6. Curva: istogramma testuale, avg/median MV.
7. Ruoli: tabella ruolo → conteggio, efficace, quota consigliata (doc 06 §4 (6)).
8. Tutor: elenco con qualità. Interazione: conteggi + % istantanea.
9. Drain: per round a T4/T6/T8, cumulato per avversario, turni per uccidere, top fonti.
10. Sinergia: punteggio, hub, orfane.
11. Combo: complete e "a una carta" (con prezzo del pezzo mancante).
12. Prezzo: top 10 carte più care.
