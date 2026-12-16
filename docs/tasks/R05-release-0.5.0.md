# R05 — Release 0.5.0: MSI ARM64 provato sopra la 0.4.0

> Task per l'agente che lavora sul PC di Davide (Windows 11 ARM64, utente senza diritti di amministratore),
> con lo stesso metodo della 0.4.0 (`packaging/evidence/0.4.0/README.md`: avvii tramite `explorer.exe`,
> `WIX_EXE` per la build, screenshot della sola finestra). Base: `main` con S09. Branch `release-0.5.0`.
> PR "Release 0.5.0". **Non mergiare e non creare tag**: la PR la rivede l'architetto, il tag `v0.5.0` lo crea
> Davide dopo il merge.

## Cosa entra nella 0.5.0
S09: immagini delle carte nei tooltip (scaricate alla selezione), cache delle immagini nelle Impostazioni,
`mtgtool card` con «banned», colonna «Sezione» intera, riga delle combo accorciata, testo della barra di avvio
per i database senza bandite. Nessuna migrazione nuova.

## 0. Primo commit: i file dell'architetto
Committa senza modificarli `docs/tasks/R05-release-0.5.0.md` (questo file) e `docs/OPEN_QUESTIONS.md`
(nota di revisione S09 già in fondo). Messaggio: `R05: task e nota di revisione S09`.

## 1. Versione
- `pyproject.toml`: `version = "0.5.0"`; `src/mtgtool/__init__.py`: `__version__ = "0.5.0"`; `uv lock` (cambia solo
  la versione di `mtgtool`; se cambia altro, fermati e scrivilo nella PR).
- `docs/HANDOFF-ARCHITETTO.md`, sezione release: riga «0.5.0: S09, prove in `packaging/evidence/0.5.0/`».
- Commit `R05: versione 0.5.0`. Verifiche: `uv run ruff check src tests tools`, `uv run mypy src`, `uv run pytest -q`.

## 2. Prova reale (cartella `packaging/evidence/0.5.0/`, README con la tabella come la 0.4.0)
Non creare, modificare o eliminare mazzi; non salvare versioni, obiettivi, temi o impostazioni (chiudi con
«Annulla» o con la X). Uniche scritture ammesse: le immagini scaricate ai passi 5–7 e lo svuotamento al passo 9.

| # | Passo | Cosa registrare |
|---|---|---|
| 0 | `packaging/build.ps1 -Arch arm64` | durata, dimensione MSI, `build.log` |
| 1 | Prima: `mtgtool --version`, `mtgtool deck list`; numero e dimensione dei file in `%LOCALAPPDATA%\MTGtool\images` | `1-before-upgrade.txt` |
| 2 | `msiexec /i MTGtool-0.5.0-arm64.msi /qn /l*v` sopra la 0.4.0 | exit code, log compresso |
| 3 | Terminale nuovo da Explorer: `mtgtool --version`, `mtgtool deck list` (identico al passo 1), `mtgtool card "Dockside Extortionist"` (deve dire «commander: banned») | `3-after-upgrade.txt` |
| 4 | Avvio GUI, Impostazioni › Dati: riga «Immagini: N file, X MB» coerente con il passo 1; casella «Scarica immagini su richiesta» accesa | `4-impostazioni.png` |
| 5 | Mazzo `GAY&PAY`: clic su una carta mai aperta prima, attesa 2 s, poi mouse sul nome | screenshot del tooltip con l'immagine vera; il file nuovo in `images` (nome e dimensione) | 
| 6 | Suggerimenti su `GAY&PAY` («Spesa per le carte nuove» 50 €): clic su una cella «Entra», attesa, mouse sul nome | screenshot del tooltip con immagine; nessuna casella spuntata |
| 7 | Analisi › pagina EDHREC: clic su una riga, attesa, mouse sul nome; colonna «Sezione» con «Artefatti di mana» intero | screenshot |
| 8 | Scorrere 10 righe del Mazzo con la freccia giù senza fermarsi, poi fermarsi | quanti file nuovi in `images` (atteso: uno solo, l'ultima carta) |
| 9 | Impostazioni › Dati › «Svuota immagini…» › Sì; poi «Annulla»/X | riga che torna a «0 file»; la cartella `images` senza `.jpg` |
| 10 | Stato finale: `mtgtool --version`, `mtgtool deck list` uguale al passo 1 | `10-final-state.txt` |

## 3. PR
Commit `R05: prova reale 0.5.0` con la cartella delle prove. PR "Release 0.5.0" con elenco dei commit, output delle
verifiche, tabella del README e cosa è emerso. **Non mergiare, non creare tag.**
