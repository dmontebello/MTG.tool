# T12 — Novità (CHANGELOG) e voce «Aiuto › Novità»

Codice già provato dall'architetto su `main` 0.5.0 + T11 (ruff, mypy, pytest verdi). Branch: `feat-changelog`, da creare **dopo** che T11 è stata mergiata dall'architetto. Titolo PR: «T12: CHANGELOG e voce Aiuto › Novità». **Non mergiare la PR.**

## Cosa cambia

Aggiunge `CHANGELOG.md` (novità di ogni versione, in italiano, per l'utente) e una voce «Novità» nel menu Aiuto che lo mostra in una finestra. Il file viene incluso nell'MSI.

## Passo 0 — Commit dei documenti dell'architetto

```powershell
git switch main; git pull --ff-only; git switch -c feat-changelog
git add docs/tasks/T12-changelog-novita.md docs/HANDOFF-ARCHITETTO.md
git commit -m "docs: task T12 e coda del lavoro nelle issue"
```

## Passo 1 — nuovo file `CHANGELOG.md` nella radice (CRLF, UTF-8)

Copia esattamente:

```markdown
# Novità di MTGtool

Le versioni più recenti sono in alto. Per aggiornare installa il nuovo MSI sopra il vecchio:
i tuoi mazzi e i dati restano.

## 0.5.0 — 16/12/2026

- **Immagini delle carte nei tooltip**: passando sul nome di una carta vedi la sua immagine.
  L'immagine si scarica quando selezioni la carta (una alla volta, solo quelle che guardi).
- **Impostazioni**: riga «Immagini: N file, X MB» e pulsante «Svuota immagini…».
- `mtgtool card` dice se una carta è bannata nel Commander.
- Pagina EDHREC: colonna «Sezione» leggibile per intero.
- Riga «combo mantenute» accorciata (massimo 2 combo, le altre nel tooltip).
- Barra di avvio: testo chiaro quando il database non ha ancora l'elenco dei ban.

## 0.4.0 — 16/12/2026

- **Controllo all'avvio**: il tool avvisa se ci sono carte nuove o ban cambiati
  e ti propone di aggiornare. Le carte bannate hanno l'etichetta «Bannata».
- **EDHREC più ricco**: pagina EDHREC in Analisi (aggiungi una carta alla volta)
  e temi del mazzo scelti da te, anche più di uno.
- **Profili d'acquisto** con scelte fisse, fonte CardTrader o Cardmarket,
  e spiegazioni (tooltip) su tutti i comandi.
- Testo Oracle della carta passando sul nome; nomi dei ruoli in italiano chiaro,
  anche nella colonna «Perché».
- Suggerimenti: casella per selezionare o deselezionare tutto (mai pre-spuntata).
- Numeri con il punto delle migliaia (8.035).
- Correzioni: Invio nella finestra di eliminazione archivia invece di cancellare,
  impostazioni della simulazione applicate subito, «terra base» al singolare,
  date di aggiornamento in ora locale, combo non più duplicate, terre base contate.

## 0.3.0 — 15/12/2026

- **Tre aree di lavoro**: Mazzo, Analisi, Suggerimenti.
- Libreria ad albero: mazzi, versioni con nota, cartella «Archiviati».
- **Obiettivi e stile di gioco** del mazzo, usati da analisi e suggerimenti.
- Elimina o archivia un mazzo.
- Tabelle ordinabili cliccando sull'intestazione.
- Grafica rifinita in tutta l'app.

## 0.2.1 — 14/12/2026

- Import da Moxfield con carte a due facce e scelta esplicita del comandante.
- Menu **Aiuto** con la guida utente (F1) e «Informazioni».
- Il mazzo ha sempre 100 carte: un salvataggio diverso viene rifiutato.
- Budget in tre modi: costo totale, spesa per carte nuove, spesa netta.
- Ruoli delle carte ricalcolati dopo un aggiornamento del tool.

## 0.2.0 — 13/12/2026

- **Suggerimenti, non modifiche**: il tool propone, tu scegli carta per carta.
- Ottimizzatore più accurato.

## 0.1.0 — 13/12/2026

- Prima versione installabile: import dei mazzi, aggiornamento dati (Scryfall, EDHREC,
  combo, prezzi), statistiche, simulazione di partite, ottimizzatore e prezzi per profilo.
- Procedura guidata al primo avvio.
```

## Passo 2 — applica queste modifiche

Il diff seguente (già applicato e provato) riguarda `help.py`, `topbar.py`, `main_window.py`, `packaging/mtgtool.spec`, `tests/test_help.py`. Applicalo riga per riga; il metodo nuovo in `main_window.py` si chiama `show_changelog` (esiste già un `show_news`: non toccarlo).

```diff
diff --git a/packaging/mtgtool.spec b/packaging/mtgtool.spec
index 8498cef..0f5fd0b 100644
--- a/packaging/mtgtool.spec
+++ b/packaging/mtgtool.spec
@@ -54,4 +54,5 @@ DATAS = [
     (str(SRC / "gui" / "assets" / "*"), "mtgtool/gui/assets"),
     (str(ROOT / "docs" / "guida-utente.md"), "docs"),
+    (str(ROOT / "CHANGELOG.md"), "."),
 ]
 HIDDEN = ["keyring.backends.Windows", "keyring.backends.fail", "pyqtgraph"]
diff --git a/src/mtgtool/gui/help.py b/src/mtgtool/gui/help.py
index e60d01b..076de9f 100644
--- a/src/mtgtool/gui/help.py
+++ b/src/mtgtool/gui/help.py
@@ -1,3 +1,3 @@
-"""Help menu: the user guide (rendered from Markdown, offline) and the about box."""
+"""Help menu: the user guide and the changelog (rendered from Markdown, offline), the about box."""
 
 from __future__ import annotations
@@ -18,4 +18,11 @@ def guide_path() -> Path:
 
 
+def changelog_path() -> Path:
+    """CHANGELOG.md in the repository root, or next to the frozen executable's data."""
+    frozen = getattr(sys, "_MEIPASS", None)
+    base = Path(frozen) if frozen else Path(__file__).resolve().parents[3]
+    return base / "CHANGELOG.md"
+
+
 def about_text() -> str:
     return (
@@ -39,2 +46,16 @@ class GuideDialog(QDialog):
             self.view.setPlainText(f"Guida non trovata: {path}")
         QVBoxLayout(self).addWidget(self.view)
+
+
+class ChangelogDialog(QDialog):
+    def __init__(self, parent: QWidget | None = None) -> None:
+        super().__init__(parent)
+        self.setWindowTitle("Novità")
+        self.resize(800, 600)
+        self.view = QTextBrowser()
+        path = changelog_path()
+        if path.exists():
+            self.view.setMarkdown(path.read_text(encoding="utf-8"))
+        else:
+            self.view.setPlainText(f"Elenco delle novità non trovato: {path}")
+        QVBoxLayout(self).addWidget(self.view)
diff --git a/src/mtgtool/gui/main_window.py b/src/mtgtool/gui/main_window.py
index 9ae1c8d..16e6fcd 100644
--- a/src/mtgtool/gui/main_window.py
+++ b/src/mtgtool/gui/main_window.py
@@ -31,5 +31,5 @@ from mtgtool.gui.dialogs import DeleteDeckDialog, FirstRun, ImportDialog, Settin
 from mtgtool.gui.edhrec_page import ThemesDialog
 from mtgtool.gui.goals_dialog import GoalsDialog
-from mtgtool.gui.help import GuideDialog, about_text
+from mtgtool.gui.help import ChangelogDialog, GuideDialog, about_text
 from mtgtool.gui.image_fetch import ImageFetcher
 from mtgtool.gui.labels import it_error
@@ -73,4 +73,5 @@ class MainWindow(QMainWindow):
             self.settings,
             self.show_guide,
+            self.show_changelog,
             self.show_about,
         )
@@ -170,4 +171,7 @@ class MainWindow(QMainWindow):
         self.show_dialog(GuideDialog(self))
 
+    def show_changelog(self) -> None:
+        self.show_dialog(ChangelogDialog(self))
+
     def show_about(self) -> None:
         QMessageBox.about(self, "MTGtool", about_text())
diff --git a/src/mtgtool/gui/topbar.py b/src/mtgtool/gui/topbar.py
index 264aec5..ff7a492 100644
--- a/src/mtgtool/gui/topbar.py
+++ b/src/mtgtool/gui/topbar.py
@@ -24,4 +24,5 @@ class TopBar(QFrame):
         settings: Callable[[], object],
         guide: Callable[[], object],
+        news: Callable[[], object],
         about: Callable[[], object],
     ) -> None:
@@ -67,7 +68,8 @@ class TopBar(QFrame):
         self.help_button = QPushButton("? Aiuto")  # the only Aiuto: the F1 shortcut is the window's
         self.help_button.setObjectName("bar")
-        self.help_button.setToolTip("Guida utente e informazioni su MTGtool.")
+        self.help_button.setToolTip("Guida utente, novità e informazioni su MTGtool.")
         self.help_menu = QMenu(self.help_button)
         self.help_menu.addAction("Guida utente (F1)").triggered.connect(lambda: guide())
+        self.help_menu.addAction("Novità").triggered.connect(lambda: news())
         self.help_menu.addAction("Informazioni su MTGtool").triggered.connect(lambda: about())
         self.help_button.setMenu(self.help_menu)
diff --git a/tests/test_help.py b/tests/test_help.py
index 3942422..e4c48d4 100644
--- a/tests/test_help.py
+++ b/tests/test_help.py
@@ -1,5 +1,5 @@
 from pytestqt.qtbot import QtBot
 
-from mtgtool.gui.help import GuideDialog, about_text, guide_path
+from mtgtool.gui.help import ChangelogDialog, GuideDialog, about_text, changelog_path, guide_path
 
 
@@ -26,10 +26,23 @@ def test_help_is_one_button_with_a_menu_and_f1(qtbot: QtBot) -> None:
     bar = TopBar(
         lambda: None, lambda: None, lambda: None, lambda: calls.append("guide"),
-        lambda: calls.append("about"),
+        lambda: calls.append("news"), lambda: calls.append("about"),
     )  # fmt: skip
     qtbot.addWidget(bar)
     texts = [a.text() for a in bar.help_menu.actions()]
-    assert texts == ["Guida utente (F1)", "Informazioni su MTGtool"]
-    bar.help_menu.actions()[0].trigger()
-    bar.help_menu.actions()[1].trigger()
-    assert calls == ["guide", "about"]
+    assert texts == ["Guida utente (F1)", "Novità", "Informazioni su MTGtool"]
+    for action in bar.help_menu.actions():
+        action.trigger()
+    assert calls == ["guide", "news", "about"]
+
+
+def test_changelog_file_exists() -> None:
+    assert changelog_path().exists()
+
+
+def test_changelog_lists_this_version(qtbot: QtBot) -> None:
+    from mtgtool import __version__
+
+    dialog = ChangelogDialog()
+    qtbot.addWidget(dialog)
+    assert dialog.windowTitle() == "Novità"
+    assert f"{__version__} —" in dialog.view.toPlainText()
```

## Passo 3 — documenti

- `README.md`: sulla riga che termina con `(menu Aiuto → F1).` aggiungi in fondo ` Le novità di ogni versione: menu Aiuto → Novità (file [CHANGELOG.md](CHANGELOG.md)).`
- `docs/11-desktop-app.md`: nella riga con `*? Aiuto*.` scrivi `*? Aiuto* (Guida utente, Novità, Informazioni).`

## Verifica

```powershell
uv run ruff check src tests tools
$env:PYTHONPATH="src"; uv run mypy src
$env:QT_QPA_PLATFORM="offscreen"; uv run pytest -q -p no:cacheprovider
```

Tutto deve essere verde. Se un passo non corrisponde al file reale: fermati e scrivi in `docs/OPEN_QUESTIONS.md`, non improvvisare.
