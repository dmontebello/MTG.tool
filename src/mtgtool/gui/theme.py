from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication, QLabel


def heading(label: QLabel, size: int) -> None:
    font = QFont(label.font())
    font.setPointSize(size)
    font.setWeight(QFont.DemiBold)
    label.setFont(font)


def apply_theme(name: str) -> None:
    app = QApplication.instance()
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
        (QPalette.Window, surface),
        (QPalette.Base, base),
        (QPalette.AlternateBase, surface),
        (QPalette.Button, surface),
        (QPalette.WindowText, ink),
        (QPalette.Text, ink),
        (QPalette.ButtonText, ink),
        (QPalette.Highlight, "#257b6c"),
        (QPalette.HighlightedText, "#ffffff"),
        (QPalette.Link, "#39ac96" if dark else "#166c5c"),
    ):
        palette.setColor(role, QColor(value))
    app.setPalette(palette)
