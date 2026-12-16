from dataclasses import dataclass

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
        (QPalette.ColorRole.PlaceholderText, "#8d9a98" if dark else "#6b7978"),
        (QPalette.ColorRole.Link, "#39ac96" if dark else "#166c5c"),
    ):
        palette.setColor(role, QColor(value))
    app.setPalette(palette)


@dataclass(frozen=True, slots=True)
class Tones:
    """Colours of the three work areas (docs/ui-tavole/README.md), dark or light."""

    background: str
    panel: str
    raised: str
    border: str
    text: str
    muted: str
    accent: str
    accent_text: str
    better: str  # a change that improves the deck (blue in the boards)
    worse: str  # a change that makes it worse (orange)


DARK = Tones(
    "#15171C",
    "#1A1D23",
    "#1D2027",
    "#2C313A",
    "#E6E8EC",
    "#9AA3AE",
    "#E0A33B",
    "#1A1407",
    "#8CC8F5",
    "#F08A4B",
)
LIGHT = Tones(
    "#F5F7F6",
    "#EEF1F0",
    "#FFFFFF",
    "#CBD2D0",
    "#202E2C",
    "#5B6866",
    "#B97A12",
    "#FFFFFF",
    "#1B6FA8",
    "#C25A14",
)


def tones() -> Tones:
    """The tones that match the lightness of the application palette."""
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    return DARK if app.palette().color(QPalette.ColorRole.Window).lightness() < 128 else LIGHT


def area_style() -> str:
    """Style sheet of the top bar, the status panel and the area chrome (by object name)."""
    t = tones()
    return f"""
    QFrame#topbar {{ background: {t.raised}; border-bottom: 1px solid {t.border}; }}
    QLabel#brand {{ color: {t.text}; font-weight: 700; }}
    QPushButton#area {{ background: transparent; color: {t.muted}; border: 0;
        border-radius: 6px; padding: 8px 16px; }}
    QPushButton#area:checked {{ background: {t.border}; color: {t.text}; font-weight: 600; }}
    QPushButton#bar {{ background: transparent; color: {t.text}; border: 1px solid {t.border};
        border-radius: 6px; padding: 8px 12px; }}
    QFrame#statuspanel {{ background: {t.panel}; border-left: 1px solid {t.border}; }}
    QFrame#statuspanel QLabel#caption {{ color: {t.muted}; font-size: 11px; font-weight: 600; }}
    QLabel#muted {{ color: {t.muted}; }}
    QFrame#sep {{ background: {t.border}; max-height: 1px; min-height: 1px; border: 0; }}
    QProgressBar#bar6 {{ background: {t.border}; border: 0; border-radius: 3px;
        max-height: 6px; min-height: 6px; }}
    QProgressBar#bar6::chunk {{ background: {t.better}; border-radius: 3px; }}
    QPushButton#link {{ background: transparent; color: {t.accent}; border: 0; padding: 0; }}
    QPushButton#link:disabled {{ color: {t.muted}; }}
    QPushButton#primary {{ background: {t.accent}; color: {t.accent_text}; border: 0;
        border-radius: 6px; padding: 8px 12px; font-weight: 600; }}
    QPushButton#primary:disabled {{ background: {t.border}; color: {t.muted}; }}
    QPushButton#ghost {{ background: transparent; color: {t.text};
        border: 1px solid {t.border}; border-radius: 6px; padding: 8px 10px; }}
    QPushButton#ghost:disabled {{ color: {t.muted}; }}
    QPushButton#tag {{ background: transparent; color: {t.text}; border: 1px solid {t.border};
        border-radius: 6px; padding: 6px 10px; }}
    QPushButton#tag:checked {{ background: {t.accent}; color: {t.accent_text};
        border-color: {t.accent}; font-weight: 600; }}
    QLabel#chip {{ background: {t.border}; border-radius: 10px; padding: 3px 10px; }}
    QFrame#notice {{ background: {t.border}; border-bottom: 1px solid {t.accent}; }}
    QPushButton#chipbtn {{ background: {t.border}; border: 0; border-radius: 10px;
        padding: 3px 10px; }}
    QPushButton#chipbtn:hover {{ background: {t.accent}; color: {t.accent_text}; }}
    QLabel#chipok {{ background: {t.border}; color: {t.better}; border-radius: 10px;
        padding: 3px 10px; }}
    QLabel#chipwarn {{ background: {t.border}; color: {t.worse}; border-radius: 10px;
        padding: 3px 10px; }}
    QPushButton#undoout {{ background: {t.border}; color: {t.worse}; border: 0;
        border-radius: 10px; padding: 3px 10px; }}
    QPushButton#undoin {{ background: {t.border}; color: {t.better}; border: 0;
        border-radius: 10px; padding: 3px 10px; }}
    QFrame#card {{ background: {t.raised}; border: 1px solid {t.border}; border-radius: 10px; }}
    QFrame#card QLabel#cardtitle {{ font-size: 14px; font-weight: 600; }}
    QFrame#cell {{ background: {t.background}; border-radius: 8px; }}
    QFrame#pendingbar {{ background: {t.raised}; border-top: 1px solid {t.border}; }}
    QLabel#h1 {{ font-size: 20px; font-weight: 700; }}
    QTableView::indicator {{ width: 14px; height: 14px; border: 1px solid #9AA3AE;
        border-radius: 3px; background: transparent; }}
    QTableView::indicator:checked {{ background: {t.accent}; border-color: {t.accent}; }}
    """


def delta_text(value: float, digits: int = 1, unit: str = "") -> str:
    """A signed number with the decimal comma and the real minus sign ("+0,8", "−1,2", "±0,0")."""
    if round(value, digits) == 0:
        return f"±{0:.{digits}f}".replace(".", ",") + unit
    sign = "+" if value > 0 else "−"
    return f"{sign}{abs(value):.{digits}f}".replace(".", ",") + unit


def delta_color(value: float, digits: int = 1, higher_is_better: bool = True) -> str:
    """Blue when the change improves the deck, orange when it worsens, grey when unchanged."""
    t = tones()
    if round(value, digits) == 0:
        return t.muted
    return t.better if (value > 0) == higher_is_better else t.worse
