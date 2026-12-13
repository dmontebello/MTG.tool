from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication, QLabel


def heading(label: QLabel, size: int) -> None:
    font = QFont(label.font())
    font.setPointSize(size)
    font.setWeight(QFont.Weight.DemiBold)
    label.setFont(font)


def apply_theme(name: str) -> None:
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    previous = app.property("appliedTheme")
    if name == previous:
        return
    app.setProperty("appliedTheme", name)
    if name == "system":
        if previous is not None:
            app.setPalette(QPalette())
        return
    dark = name == "dark"
    surface = "#222829" if dark else "#f5f7f6"
    ink = "#ebf2ef" if dark else "#202e2c"
    base = "#181e1f" if dark else "#ffffff"
    palette = QPalette()
    for role, value in (
        (QPalette.ColorRole.Window, surface),
        (QPalette.ColorRole.Base, base),
        (QPalette.ColorRole.AlternateBase, surface),
        (QPalette.ColorRole.Button, surface),
        (QPalette.ColorRole.WindowText, ink),
        (QPalette.ColorRole.Text, ink),
        (QPalette.ColorRole.ButtonText, ink),
        (QPalette.ColorRole.Highlight, "#257b6c"),
        (QPalette.ColorRole.HighlightedText, "#ffffff"),
        (QPalette.ColorRole.Link, "#39ac96" if dark else "#166c5c"),
    ):
        palette.setColor(role, QColor(value))
    app.setPalette(palette)
