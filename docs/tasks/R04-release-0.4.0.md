# R04 — Release 0.4.0: MSI ARM64 provato sopra la 0.3.0

> Task per l'agente che lavora sul PC di Davide (Windows 11 ARM64, utente senza diritti di amministratore),
> come la release 0.3.0 (`packaging/evidence/0.3.0/README.md`: stesso metodo, stessi accorgimenti).
> Base: `main` con S08. Branch `release-0.4.0`. PR "Release 0.4.0". **Non mergiare e non creare tag**:
> la PR la rivede l'architetto, il tag `v0.4.0` lo crea Davide dopo il merge.

## Cosa entra nella 0.4.0
T08 rifiniture, T09 bug, T10 testo carte e ruoli in inglese, S06 profili d'acquisto e spiegazioni,
S07 pagina EDHREC e temi scelti, S08 controllo all'avvio e carte bandite. Migrazioni nuove sul database
dell'utente: 006 (se mancava), 007 `deck_theme`, 008 `commander_status`.

## 0. Primo commit: i file dell'architetto
Committa senza modificarli `docs/tasks/R04-release-0.4.0.md` (questo file) e `docs/OPEN_QUESTIONS.md`
(nota di revisione S08 già in fondo). Messaggio: `R04: task e nota di revisione S08`.

## 1. Versione
- `pyproject.toml`: `version = "0.4.0"`; `src/mtgtool/__init__.py`: `__version__ = "0.4.0"`; `uv lock`
  (cambia solo la versione di `mtgtool` in `uv.lock`; se cambia altro, fermati e scrivilo nella PR).
- `docs/HANDOFF-ARCHITETTO.md`, sezione release: una riga «0.4.0: T08–T10, S06–S08, prove in
  `packaging/evidence/0.4.0/`».
- Commit `R04: versione 0.4.0`. Verifiche: `uv run ruff check src tests tools`, `uv run mypy src`,
  `uv run pytest -q` puliti.

## 2. Prova reale (cartella `packaging/evidence/0.4.0/`, README con la tabella come la 0.3.0)
Non creare, modificare o eliminare mazzi dell'utente; non salvare versioni, obiettivi o temi; chiudi
ogni dialogo con «Annulla». Unica scrittura ammessa: l'aggiornamento delle carte al passo 6 e lo
scaricamento EDHREC al passo 8 (sono dati, non mazzi).

| # | Passo | Cosa registrare |
|---|---|---|
| 0 | `packaging/build.ps1 -Arch arm64` | durata, dimensione MSI, `build.log` |
| 1 | Prima: `mtgtool --version`, `mtgtool deck list` | `1-before-upgrade.txt` |
| 2 | `msiexec /i MTGtool-0.4.0-arm64.msi /qn /l*v 2-install.log` sopra la 0.3.0 | exit code, log compresso |
| 3 | Terminale nuovo da Explorer: `mtgtool --version`, `mtgtool deck list` (valori identici al passo 1), `mtgtool card "Dockside Extortionist"` | `3-after-upgrade.txt`; la migrazione 008 deve essere passata senza errori |
| 4 | `mtgtool sync --check` (rete vera: **verifica che le due query Scryfall funzionino**) | output; se Scryfall rifiuta la sintassi (`HTTP 400`), fermati e incolla l'errore nella PR |
| 5 | Avvio di `MTGtoolGUI.exe`: barra «Su Scryfall ci sono…» (alla prima apertura dopo l'aggiornamento deve elencare le carte bandite, perché il database non le distingue ancora) | screenshot `5-barra-avvio.png`; testo esatto nel README |
| 6 | Clic su «Aggiorna carte» nella barra | durata; poi `mtgtool sync --check` di nuovo: «newly banned: -», «unbanned: -» | 
| 7 | Mazzo `liesa`: elenco con eventuali chip «Bannata», pannello Stato | screenshot `7-mazzo-liesa.png` (se nessuna carta del mazzo è bandita, scrivilo) |
| 8 | Analisi › riquadro EDHREC e pagina EDHREC (migliaia col punto); menu del mazzo › «Temi del mazzo…»: nessuna spunta all'apertura se l'utente non ha scelto temi; «Annulla» | screenshot `8a-riquadro-edhrec.png`, `8b-pagina-edhrec.png`, `8c-dialogo-temi.png` |
| 9 | Suggerimenti su `liesa`: «Costo totale del mazzo» 150 €, massimo carte «Predefinito», Cerca | screenshot `9-suggerimenti.png`; copia nel README la riga «N cambi su M consentiti…». **Controlla che N ≤ M**: negli screenshot di S08 (dati di prova) compare «21 cambi su 20»; se succede anche qui, scrivilo nel README con i parametri esatti (è un bug da correggere prima del tag) |
| 10 | Impostazioni › Dati: casella del controllo all'avvio presente e spuntata; «Annulla» | screenshot `10-impostazioni.png` |
| 11 | Stato finale: `mtgtool --version`, `mtgtool deck list` uguale al passo 1 | `11-final-state.txt` |

## 3. PR
Commit `R04: prova reale 0.4.0` con la cartella delle prove. PR "Release 0.4.0" con: elenco dei commit,
output delle verifiche, tabella del README, cosa è emerso. **Non mergiare, non creare tag.**
