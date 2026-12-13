# T03 — Release 0.2.1

Branch: `release-0.2.1` (da `main` aggiornato, DOPO il merge di T01 e T02). PR: "Release 0.2.1".

## Passo 1 — versione
- `pyproject.toml`: `version = "0.2.1"`.
- `src/mtgtool/__init__.py`: `__version__ = "0.2.1"`.
- `uv lock`.
Commit: "Release 0.2.1: version".

## Passo 2 — build
```
powershell -File packaging\build.ps1 -Arch arm64
```
Deve produrre `dist\MTGtool-0.2.1-arm64.msi`. Salva l'output in `packaging/evidence/0.2.1/build.log`.

## Passo 3 — installazione sopra la 0.2.0
Avvia tutto tramite `explorer.exe` come in P4 (non come processo figlio).
1. `msiexec /i dist\MTGtool-0.2.1-arm64.msi /qn` → exit code 0.
2. Terminale nuovo aperto da Explorer: `mtgtool --version` → deve stampare `mtgtool 0.2.1`.
3. `mtgtool card "Colossal Plow"` → la tabella ruoli NON deve contenere FAST_MANA né RAMP_ROCK
   (la riclassificazione automatica parte al primo comando). Salva l'output.
4. `mtgtool deck list` → `liesa` presente con le sue versioni.
5. Avvia `MTGtoolGUI.exe`: premi F1 → la guida si apre. Screenshot.
6. Importa nella GUI una lista con il comandante come ultima riga e una carta scritta
   `Unholy Annex / Ritual Chamber`: scegli il comandante nel campo "Comandante", importa. Screenshot
   prima e dopo. Poi archivia quel mazzo di prova.

## Passo 4 — evidenze
Metti tutto in `packaging/evidence/0.2.1/` con un `README.md` a tabella (passo, risultato, file),
come in `packaging/evidence/0.2.0/README.md`. Commit: "Release 0.2.1: evidence".

NON creare tag: il tag `v0.2.1` lo crea l'utente dopo il merge.

## Verifica
```
uv run ruff check src tests
uv run mypy src
uv run pytest -q
```
