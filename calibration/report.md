# Report di taratura

Generato il 2026-12-13 22:18 UTC da `tools/calibrate.py` (2000 partite per mazzo, seed della configurazione). Lavora su una copia temporanea del DB.

## Tool contro Commandersalt

| Mazzo | Prezzo | Power tool (base / finale) | CS power | Δ | Consistency | Efficiency | Interaction | Win | Bracket tool / CS | Note |
|---|---|---|---|---|---|---|---|---|---|---|
| liesa | 712.17 € | 5.39 / 7.0 | n/d | n/d | 54.5 | 53.6 | 48.2 | 57.0 | 4 / – |  |

Nelle colonne dei pilastri: valore del tool / valore Commandersalt (riferimenti diversi: confrontare la correlazione, non il valore).

## Pesi del power

Mazzi usati nel fit: nessuno

**dati insufficienti: servono almeno 4 mazzi con cs_power (trovati 0); minimo consigliato 15**

Pearson power (base) tool vs CS: n/d

| Pilastro | N | MAE (riferimenti diversi) | Pearson | cs ≈ a + b × tool |
|---|---|---|---|---|
| Consistency | 0 | n/d | n/d | n/d |
| Efficiency | 0 | n/d | n/d | n/d |
| Interaction | 0 | n/d | n/d | n/d |
| Win | 0 | n/d | n/d | n/d |

`config/calibrated.toml` NON scritto (dati insufficienti).

## Ottimizzatore al 50 % del prezzo

Budget = 50% del prezzo del mazzo. L'ottimizzatore produce suggerimenti (nessuna versione è salvata): le colonne descrivono lo stato che si avrebbe applicandoli TUTTI, solo a titolo di verifica. Anomalia = un pilastro sotto V0 di oltre 5 punti.

| Mazzo | Budget → spesa (tutti applicati) | Vincoli | Rilassati | Terre prima → dopo | Base tolte | Combo (mantenute / perse) | Δ Consistency | Δ Efficiency | Δ Interaction | Δ Win | Tempi (solver / ricerca / totale) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| liesa | 356.08 → 354.12 € | rispettati | nessuno | 32 → 33 | 7× Plains, 8× Swamp | 10 / 0 | +5.0 | +9.7 | +6.8 | +1.4 | 0.3 / 1.3 / 4.2 s |

### Anomalie

Nessuna.
