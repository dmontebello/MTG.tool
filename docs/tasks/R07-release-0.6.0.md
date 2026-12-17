# R07 — Release 0.6.0: MSI ARM64 provato sopra la 0.5.1

> Agente: Codex, sul PC di Davide (Windows 11 ARM64, utente senza diritti di amministratore). Stesso metodo della
> 0.5.1 (`packaging/evidence/0.5.1/README.md`: avvii tramite `explorer.exe`, `WIX_EXE` per la build, screenshot
> della sola finestra). Base: `main` con S10 (`e171d6e`). Branch `release-0.6.0`. PR «Release 0.6.0».
> **Non mergiare, non creare tag**: il tag `v0.6.0` lo crea Davide dopo il merge.

## Cosa entra nella 0.6.0
T14 (pulsanti standard di Qt in italiano, «Dimensione» in MB con la virgola), T15 (scheda carta dai risultati e da
«Idee da EDHREC»), S10 (immagini al passaggio del mouse, prefetch dei mazzi, cache con limite). Nessuna migrazione.

## Passo 0 — documenti dell'architetto
```powershell
git switch main; git pull --ff-only; git switch -c release-0.6.0
git rm -q docs/tasks/S10-immagini-al-passaggio.md docs/tasks/README.md docs/tasks/S00-README.md docs/HANDOFF-ARCHITETTO.md
git add docs/tasks/R07-release-0.6.0.md docs/CODA.md docs/OPEN_QUESTIONS.md docs/BACKLOG.md AGENTS.md .gitignore .claude/skills/architetto/SKILL.md
git commit -m "R07: task e documenti dell'architetto"
```
Dopo il commit `git status --short` non deve mostrare altri file di `docs/`, `AGENTS.md`, `.gitignore` o `.claude/`.

## Passo 1 — versione
- `pyproject.toml`: `version = "0.6.0"`; `src/mtgtool/__init__.py`: `__version__ = "0.6.0"`; `uv lock` (deve cambiare
  solo la versione di `mtgtool`; se cambia altro, fermati e scrivilo nella PR).
- `CHANGELOG.md`: sostituisci la riga `## Non rilasciato` con `## 0.6.0 — <data>` (data = giorno del commit,
  gg/mm/aaaa); lascia le tre voci di S10 come sono e aggiungi sotto, in quest'ordine:
```markdown
- **Scheda carta dai risultati**: nell'area Mazzo, nei risultati della ricerca e in «Idee da EDHREC» il doppio clic
  o il tasto destro › «Apri scheda carta» apre la scheda; la carta entra nel mazzo solo con «Aggiungi selezionata»
  o dal menu.
- Pulsanti delle finestre in italiano («Sì», «No», «Annulla» invece di «Yes», «No», «Cancel»).
- Impostazioni › Dati: dimensioni in MB con la virgola (es. «7.549,5 MB»).
```
- Commit `R07: versione 0.6.0`. Verifica di AGENTS.md, tutta verde (`test_changelog_lists_this_version` deve passare
  con 0.6.0).

## Passo 2 — prova reale (cartella `packaging/evidence/0.6.0/`, README con la tabella come la 0.5.1)
Non creare, modificare o eliminare mazzi; non salvare versioni, obiettivi, temi o impostazioni (chiudi con «Annulla»
o con la X). Uniche scritture ammesse: le immagini scaricate (prefetch e passaggio del mouse).

| # | Passo | Cosa registrare |
|---|---|---|
| 0 | `packaging/build.ps1 -Arch arm64` | durata, dimensione MSI, `build.log` |
| 1 | Prima: `mtgtool --version` (0.5.1), `mtgtool deck list`, numero di `.jpg` in `%LOCALAPPDATA%\MTGtool\images` | `1-before-upgrade.txt` |
| 2 | `msiexec /i MTGtool-0.6.0-arm64.msi /qn /l*v` sopra la 0.5.1 | exit code, log compresso |
| 3 | Terminale nuovo da Explorer: `mtgtool --version` (0.6.0), `mtgtool deck list` (identico al passo 1) | `3-after-upgrade.txt` |
| 4 | Apri la GUI e non toccare niente per 60 s; poi conta i `.jpg` | `4-prefetch.txt`: numero prima e dopo (deve **crescere** fino alle carte dei mazzi attivi; S10 prefetch); screenshot della barra di stato: **nessun** testo «Immagini dei mazzi» né «Annulla» |
| 5 | Aiuto › Novità | screenshot: in alto «0.6.0 — <data>» |
| 6 | Impostazioni › Dati | screenshot: righe «Immagini dei tuoi mazzi: N file, X MB (tenute sempre)» e «Altre immagini: N file, X MB su 300 MB», spinbox «Spazio massimo per le altre immagini (MB)» = 300, casella «Scarica in anticipo le immagini dei tuoi mazzi» spuntata, «Dimensione» con la virgola (T14). Chiudi con la X |
| 7 | Mazzo `GAY&PAY`, ricerca carte: scrivi `Swords`, nei risultati **doppio clic** su una carta | screenshot: si apre la scheda carta; la lista del mazzo **non** cambia (T15). Chiudi la scheda |
| 8 | Nei risultati del passo 7, mouse **fermo** sul nome di una carta mai vista (non nei mazzi), senza clic, 2 s | screenshot del tooltip **con l'immagine** comparsa senza muovere il mouse (S10, criterio 1). Se non riesci a muovere il mouse con uno strumento automatico, scrivi «passo 8 da provare a mano» nel README e nella PR |
| 9 | Impostazioni › Dati › «Svuota immagini…» | screenshot della conferma: pulsanti **«Sì»/«No»** (T14). Premi **«No»**, chiudi con la X |
| 10 | Stato finale: `mtgtool --version`, `mtgtool deck list` uguale al passo 1 | `10-final-state.txt` |

## Passo 3 — PR
Commit `R07: prova reale 0.6.0` con la cartella delle prove (MSI escluso). PR «Release 0.6.0» con elenco dei commit,
output della Verifica, tabella del README e cosa è emerso. **Non mergiare, non creare tag.**
