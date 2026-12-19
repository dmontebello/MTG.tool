# MTG.tool

## Per chi usa il tool

- Installazione: scarica l'MSI dalla pagina Releases del repository e aprilo (non servono diritti
  di amministratore).
- Guida: [docs/guida-utente.md](docs/guida-utente.md), disponibile anche nell'app (menu Aiuto → F1). Le novità di ogni versione: menu Aiuto → Novità (file [CHANGELOG.md](CHANGELOG.md)).

Tool locale per costruire, analizzare e ottimizzare mazzi Magic: The Gathering Commander.

- Statistiche deterministiche (curva, mana, castabilità, tutor, drain, sinergia, 4 pilastri, power level con motivazioni, bracket)
- Simulazione Monte Carlo "goldfish"
- Delta a ogni modifica, versioning locale con note
- Suggerimenti a budget mantenendo il tema: l'ottimizzatore propone, numerati e con il loro Δ; il mazzo lo costruisci tu
- Import/export testo compatibile Moxfield

Dati da Scryfall, EDHREC, Commander Spellbook, CardTrader, Cardmarket (solo durante `mtgtool sync`); tutto il calcolo è offline.

Per sviluppatori e agenti: leggere `AGENTS.md` e la specifica in `docs/`.

Il [paper sul modello matematico per i mazzi Commander](motore-deckbuilder/algoritmo/src/mdPaper.md) è il riferimento per lo sviluppo futuro dei suggerimenti. L’[indice A0–A9](motore-deckbuilder/algoritmo/src/index.md) raccoglie le specifiche proposte per componente. Il [confronto con il motore attuale](motore-deckbuilder/algoritmo/src/mdPaper.md#motore-attuale) spiega quali calcoli sono già disponibili e quali richiedono ancora una verifica.

## Il tool suggerisce, non costruisce
Nessuna funzione (CLI, GUI) crea o salva una versione di un mazzo senza una tua scelta esplicita, carta per
carta (regola 9 di `AGENTS.md`). L'ottimizzatore produce un insieme di **suggerimenti numerati**, ciascuno con
il proprio Δ di prezzo, power e pilastri se applicato da solo:

```powershell
mtgtool optimize liesa --budget 150                      # suggerimenti numerati, nessuna modifica
mtgtool optimize list liesa                              # insiemi salvati (gli ultimi 5)
mtgtool optimize show liesa 12                           # rivedi un insieme
mtgtool deck edit liesa --suggestions 12 --pick 1,4,7    # anteprima dei SOLI suggerimenti scelti
mtgtool deck edit liesa --suggestions 12 --pick 1,4,7 --save --note "scelte dal budget"
```
Nella GUI la pagina "Suggerimenti budget" ha una casella per riga, tutte vuote, e un solo pulsante d'azione:
"Porta in Modifica", attivo con almeno un suggerimento selezionato.

## Taratura contro Commandersalt (`tools/calibrate.py`)

Lo strumento confronta power e pilastri del tool con i valori di Commandersalt e propone nuovi pesi del
power (doc 04 §15). Lavora su una **copia temporanea** del database: non tocca mai il DB dell'utente.

### Come compilare `calibration/calibration.csv`
1. Per ogni mazzo salva la lista (formato di import, come `examples/liesa.txt`) in
   `calibration/decks/<deck_name>.txt`.
2. Incolla la stessa lista su Commandersalt e **copia a mano** i numeri che mostra. Non inventare né
   stimare valori: lascia la cella vuota se non ce l'hai.
3. Aggiungi una riga al CSV (separatore `,`, decimali con il punto o la virgola, righe che iniziano con `#`
   ignorate):

| Colonna | Contenuto |
|---|---|
| `deck_name` | nome del mazzo (anche il nome del file in `decks/`) |
| `list_file` | percorso della lista, relativo alla cartella del CSV (es. `decks/liesa.txt`) |
| `cs_power` | power level di Commandersalt |
| `cs_consistency`, `cs_efficiency`, `cs_interaction`, `cs_win` | i quattro pilastri di Commandersalt |
| `cs_bracket` | bracket di Commandersalt (facoltativo) |
| `note` | testo libero (facoltativo); se contiene `floor` la riga è riportata ma esclusa dal fit |

Il file di esempio contiene solo l'intestazione e la riga di Liesa con i valori `cs_*` vuoti. Servono almeno
4 mazzi con `cs_power` per il fit (consigliati 15 o più, anche coppie "stesso mazzo ± una carta").

### Esecuzione
```powershell
uv run python tools/calibrate.py            # usa calibration/calibration.csv e 2000 partite per mazzo
uv run python tools/calibrate.py --csv altro.csv --sims 1000 --db percorso\mtgtool.sqlite --no-optimize
```
Scrive `calibration/report.md` (tabella tool/Commandersalt, MAE e Pearson, pesi proposti, prova
dell'ottimizzatore al 50 % del prezzo di ogni mazzo con le anomalie) e, se i dati bastano,
`config/calibrated.toml`. Quel file **non viene caricato da solo**: per applicare i pesi copia le chiavi
`[power.weights]` in `%APPDATA%\MTGtool\config.override.toml`.
