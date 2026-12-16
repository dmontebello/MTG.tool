# R06 — Release 0.5.1: MSI ARM64 provato sopra la 0.5.0

> Agente: Codex, sul PC di Davide (Windows 11 ARM64, utente senza diritti di amministratore). Stesso metodo della
> 0.5.0 (`packaging/evidence/0.5.0/README.md`: avvii tramite `explorer.exe`, `WIX_EXE` per la build, screenshot
> della sola finestra). Base: `main` con T11 e T12. Branch `release-0.5.1`. PR «Release 0.5.1».
> **Non mergiare, non creare tag**: il tag `v0.5.1` lo crea Davide dopo il merge.

## Cosa entra nella 0.5.1
T11 (riga «Immagini: N file» riletta a ogni apertura di Impostazioni; nessun testo «Pulizia immagini» dopo
«Svuota immagini…») e T12 (`CHANGELOG.md`, menu Aiuto › Novità, file incluso nell'MSI). Nessuna migrazione.

## Passo 0 — documenti dell'architetto
```powershell
git switch main; git pull --ff-only; git switch -c release-0.5.1
git add docs/tasks/R06-release-0.5.1.md docs/tasks/T13-verifica-msi-x64.md docs/CODA.md AGENTS.md docs/HANDOFF-ARCHITETTO.md docs/tasks/README.md
git commit -m "R06: task e documenti dell'architetto"
```

## Passo 1 — versione
- `pyproject.toml`: `version = "0.5.1"`; `src/mtgtool/__init__.py`: `__version__ = "0.5.1"`; `uv lock` (deve cambiare
  solo la versione di `mtgtool`; se cambia altro, fermati e scrivilo nella PR).
- `CHANGELOG.md`: subito prima della riga `## 0.5.0 — 16/12/2026` inserisci (data = giorno del commit, formato gg/mm/aaaa):
```markdown
## 0.5.1 — <data>

- Impostazioni: la riga «Immagini: N file, X MB» si aggiorna ogni volta che apri la finestra.
- Dopo «Svuota immagini…» non resta più la scritta «Pulizia immagini» in basso.
- Nuova voce **Aiuto › Novità**: l'elenco delle novità di ogni versione.

```
- Commit `R06: versione 0.5.1`. Verifiche: `uv run ruff check src tests tools`; `$env:PYTHONPATH="src"; uv run mypy src`;
  `$env:QT_QPA_PLATFORM="offscreen"; uv run pytest -q -p no:cacheprovider`. Tutte verdi (il test
  `test_changelog_lists_this_version` deve passare con 0.5.1).

## Passo 2 — prova reale (cartella `packaging/evidence/0.5.1/`, README con la tabella come la 0.5.0)
Non creare, modificare o eliminare mazzi; non salvare versioni, obiettivi, temi o impostazioni (chiudi con «Annulla»
o con la X). Uniche scritture ammesse: la **riclassificazione automatica** delle carte al primo comando dopo
l'aggiornamento (comportamento voluto, `fix-reclassify-on-update`: l'impronta include `__version__`; registrane
numero di carte e durata), l'immagine scaricata al passo 5 e lo svuotamento al passo 6.

| # | Passo | Cosa registrare |
|---|---|---|
| 0 | `packaging/build.ps1 -Arch arm64` | durata, dimensione MSI, `build.log` |
| 1 | Prima: `mtgtool --version` (0.5.0), `mtgtool deck list`, numero di `.jpg` in `%LOCALAPPDATA%\MTGtool\images` | `1-before-upgrade.txt` |
| 2 | `msiexec /i MTGtool-0.5.1-arm64.msi /qn /l*v` sopra la 0.5.0 | exit code, log compresso |
| 3 | Terminale nuovo da Explorer: `mtgtool --version` (0.5.1), `mtgtool deck list` (identico al passo 1) | `3-after-upgrade.txt` |
| 4 | GUI › Aiuto › Novità | screenshot: titolo «Novità», in alto «0.5.1 — <data>» | 
| 5 | GUI aperta: Impostazioni › Dati, leggi la riga «Immagini», chiudi con la X; nel Mazzo `GAY&PAY` clic su una carta mai aperta, attesa 3 s; riapri Impostazioni › Dati | screenshot prima e dopo: il numero di file **cresce di 1 senza riavviare l'app** (T11) |
| 6 | Impostazioni › Dati › «Svuota immagini…» › Sì, attesa 3 s | screenshot: riga «Immagini: 0 file, 0,0 MB»; **nessuna** scritta «Pulizia immagini» e nessun pulsante «Annulla» in basso (T11). Chiudi con la X |
| 7 | Stato finale: `mtgtool --version`, `mtgtool deck list` uguale al passo 1 | `7-final-state.txt` |
| 8 | Contenuto dell'installazione: `Test-Path "$env:LOCALAPPDATA\Programs\MTGtool\_internal\CHANGELOG.md"` (se la cartella d'installazione è un'altra, usa quella del log del passo 2 e scrivila) | output (`True`) |

## Passo 3 — PR
Commit `R06: prova reale 0.5.1` con la cartella delle prove (MSI escluso). PR «Release 0.5.1» con elenco dei commit,
output delle verifiche, tabella del README e cosa è emerso. **Non mergiare, non creare tag.**
