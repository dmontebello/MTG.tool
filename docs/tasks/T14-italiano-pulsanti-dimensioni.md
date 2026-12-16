# T14 — Pulsanti standard in italiano e dimensioni in MB con la virgola

> Agente: Codex. Parte **dopo** il merge di T13. Branch `task-t14-italiano`. PR «T14: pulsanti in italiano e
> dimensioni in MB». **Non mergiare.** Regole: `AGENTS.md` «Workflow git», `docs/tasks/README.md`.

## Cosa cambia (visto nella prova della 0.5.1)
1. Le conferme (es. «Svuota immagini…») mostrano i pulsanti standard di Qt in inglese («Yes», «No», «Cancel»).
   Devono essere in italiano («Sì», «No», «Annulla»), nell'app installata e lanciando da sorgente.
2. Impostazioni › Dati, riga «Dimensione»: oggi «7,549.5 MiB». Deve essere «7.549,5 MB» (punto per le migliaia,
   virgola per i decimali, unità «MB» come la riga «Immagini»).

## Passo 0
```powershell
git switch main; git pull --ff-only; git switch -c task-t14-italiano
git rm -q docs/tasks/T13-verifica-msi-x64.md
git add docs/tasks/T14-italiano-pulsanti-dimensioni.md docs/CODA.md
git commit -m "T14: task e documenti dell'architetto"
```

## Passo 1 — traduzione di Qt (`src/mtgtool/gui/app.py`)
- Nuova funzione `install_italian(app: QApplication) -> bool`: crea un `QTranslator` con genitore `app`, lo carica
  con `load(QLocale(QLocale.Language.Italian, QLocale.Country.Italy), "qtbase", "_", <cartella>)` dove la cartella è
  `QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)`. Se il caricamento riesce: `app.installTranslator(...)`
  e ritorna `True`. Se non riesce: `logging.warning` con la cartella cercata e ritorna `False` (l'app parte comunque).
- `application()` chiama `install_italian(app)` subito dopo aver creato `QApplication`.
- `packaging/mtgtool.spec`: verifica dopo la build (Passo 4) che nell'output ci sia `qtbase_it.qm`
  (`Get-ChildItem -Recurse dist\MTGtool -Filter qtbase_it.qm`). Se manca, aggiungi a `DATAS` il file
  `qtbase_it.qm` della cartella `translations` di PySide6, con destinazione uguale al percorso che
  `QLibraryInfo` dà nell'app congelata (`PySide6/Qt/translations` o `PySide6/translations`: guarda dove PyInstaller
  mette gli altri file di PySide6 in `dist\MTGtool\_internal`). Se non sei sicuro: fermati e scrivilo.

## Passo 2 — dimensioni (`src/mtgtool/gui/labels.py`, `src/mtgtool/gui/dialogs.py`)
- In `labels.py`, accanto a `thousands`, nuova funzione `megabytes(size: int) -> str`: byte → MB (diviso
  `1024**2`), una cifra decimale, punto per le migliaia, virgola per i decimali, suffisso `" MB"`.
  Esempi: `0` → `"0,0 MB"`; `int(41.2 * 1024**2)` → `"41,2 MB"`; `int(7549.5 * 1024**2)` → `"7.549,5 MB"`.
- `dialogs.py`: la riga «Dimensione» usa `megabytes(lib.size)`; `images_text(files, size)` diventa
  `f"Immagini: {files} file, {megabytes(size)}"` (stesso testo di oggi sotto i 1.000 MB).

## Passo 3 — test (nuovo file `tests/test_t14.py`, CRLF)
- `test_megabytes`: i tre esempi del Passo 2.
- `test_images_text_unchanged`: `images_text(0, 0) == "Immagini: 0 file, 0,0 MB"` e
  `images_text(312, int(41.2 * 1024**2)) == "Immagini: 312 file, 41,2 MB"`.
- `test_qt_buttons_in_italian(qtbot)`: `install_italian(QApplication.instance())` è `True`;
  `QCoreApplication.translate("QPlatformTheme", "&Yes")` non è più `"&Yes"` e contiene `"S"`; alla fine del test
  rimuovi il traduttore per non cambiare gli altri test: trovalo con `app.findChildren(QTranslator)` e chiama
  `app.removeTranslator(...)` per ciascuno.

## Verifica
```powershell
uv run ruff check src tests tools
$env:PYTHONPATH="src"; uv run mypy src
$env:QT_QPA_PLATFORM="offscreen"; uv run pytest -q -p no:cacheprovider
packaging/build.ps1 -Arch arm64        # solo per il controllo di qtbase_it.qm del Passo 1; non installare
Get-ChildItem -Recurse dist\MTGtool -Filter qtbase_it.qm | Select-Object FullName
```
Incolla tutto nella PR. La prova nell'app installata si fa nella prossima release, non qui.
