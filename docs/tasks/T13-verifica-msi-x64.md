# T13 — Verifica dell'MSI x64 prodotto dalla GitHub Action

> Agente: Codex, sul PC di Davide (Windows 11 ARM64). Parte **dopo** il merge di R06 e dopo che Davide ha creato il
> tag `v0.5.1`. Branch `task-t13-verifica-x64`. PR «T13: verifica dell'MSI x64 della Action». **Non mergiare.**
> Non installare l'MSI x64 (sul PC c'è la versione ARM64 con i dati veri di Davide). Non modificare codice né
> `.github/workflows/`: questo task scrive solo il resoconto.

## Passo 0
```powershell
git switch main; git pull --ff-only; git switch -c task-t13-verifica-x64
git rm -q docs/tasks/R06-release-0.5.1.md
git add docs/CODA.md docs/HANDOFF-ARCHITETTO.md AGENTS.md docs/tasks/README.md 2>$null
git commit -m "T13: task e documenti dell'architetto"
```
(Se `git add` non trova modifiche va bene: committa solo il `git rm`.)

## Passo 1 — esecuzioni della Action
Con `gh` (già autenticato sul PC), per i tag `v0.5.0` e `v0.5.1`:
```powershell
gh run list --workflow release.yml --limit 10
gh run view <id della run del tag> --log-failed   # solo se la run è fallita
gh release view v0.5.1 --json tagName,assets
gh release view v0.5.0 --json tagName,assets
```
Registra: stato di ogni run (success/failure), quali MSI sono allegati alla release (nome e dimensione).

## Passo 2 — controllo dell'MSI x64 senza installarlo
Se la release `v0.5.1` ha un MSI x64:
```powershell
$d = "$env:TEMP\mtg-x64-check"; New-Item -ItemType Directory -Force $d | Out-Null
gh release download v0.5.1 -p "*x64*.msi" -D $d
Get-FileHash "$d\*.msi" -Algorithm SHA256
msiexec /a (Get-ChildItem "$d\*.msi").FullName /qn TARGETDIR="$d\extract" /l*v "$d\admin.log"
Get-ChildItem -Recurse "$d\extract" -Filter *.exe | Select-Object FullName, Length
& (Get-ChildItem -Recurse "$d\extract" -Filter mtgtool.exe | Select-Object -First 1).FullName --version
Test-Path (Join-Path (Get-ChildItem -Recurse "$d\extract" -Directory -Filter _internal | Select-Object -First 1).FullName "CHANGELOG.md")
```
`msiexec /a` estrae i file senza installare. `mtgtool.exe --version` x64 gira in emulazione su ARM64: atteso
`mtgtool 0.5.1`. Non avviare `MTGtoolGUI.exe` e nessun altro comando di `mtgtool`.
Alla fine cancella `$env:TEMP\mtg-x64-check`.

## Passo 3 — resoconto e PR
File `packaging/evidence/0.5.1/x64-action.md`: tabella con run (tag, id, stato, durata), asset delle due release,
SHA256 e dimensione dell'MSI x64, elenco degli `.exe` estratti, output di `--version` e di `Test-Path`. Se una run è
fallita: la parte rilevante di `--log-failed` (massimo 40 righe) e nessuna correzione.
Commit `T13: verifica dell'MSI x64 della Action`, push, PR con il contenuto del resoconto. **Non mergiare.**

## Verifica
Nessun codice cambiato: `git diff main --stat` deve elencare solo `docs/` e `packaging/evidence/0.5.1/x64-action.md`.
