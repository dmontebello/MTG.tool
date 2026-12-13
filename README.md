# MTG.tool

Tool locale per costruire, analizzare e ottimizzare mazzi Magic: The Gathering Commander.

- Statistiche deterministiche (curva, mana, castabilità, tutor, drain, sinergia, 4 pilastri, power level con motivazioni, bracket)
- Simulazione Monte Carlo "goldfish"
- Delta a ogni modifica, versioning locale con note
- Ricostruzione a budget mantenendo il tema
- Import/export testo compatibile Moxfield

Dati da Scryfall, EDHREC, Commander Spellbook, CardTrader, Cardmarket (solo durante `mtgtool sync`); tutto il calcolo è offline.

Per sviluppatori e agenti: leggere `AGENTS.md` e la specifica in `docs/`.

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
