from __future__ import annotations

from collections.abc import Mapping, Sequence

import pyqtgraph as pg  # type: ignore[import-untyped]
from PySide6.QtGui import QPalette

TEAL = "#39ad99"
GOLD = "#d6994c"


class Chart(pg.PlotWidget):  # type: ignore[misc]
    def __init__(self, title: str) -> None:
        super().__init__(background=None)
        self.caption = title
        self.ink: tuple[str, str] | None = None
        self.setMouseEnabled(x=False, y=False)
        self.setMenuEnabled(False)
        self.hideButtons()
        self.showGrid(x=False, y=True, alpha=0.15)
        self.recolor()

    def recolor(self) -> None:
        ink = self.palette().color(QPalette.ColorRole.WindowText)
        colors = (ink.name(), self.palette().color(QPalette.ColorRole.Base).name())
        if self.ink == colors:
            return
        self.ink = colors
        self.setBackground(self.palette().color(QPalette.ColorRole.Base))
        self.setTitle(self.caption, color=ink.name(), size="10pt")
        for key in ("left", "bottom"):
            axis = self.getAxis(key)
            axis.setPen(pg.mkPen(ink))
            axis.setTextPen(pg.mkPen(ink))

    def line(self, values: Mapping[int, float], color: str = TEAL) -> None:
        self.clear()
        self.recolor()
        self.plot(
            list(values),
            list(values.values()),
            pen=pg.mkPen(color, width=2),
            symbol="o",
            symbolSize=5,
            symbolBrush=color,
        )

    def bars(
        self,
        labels: Sequence[str],
        values: Sequence[float],
        horizontal: bool = False,
        previous: Sequence[float] = (),
    ) -> None:
        self.clear()
        self.recolor()
        axis = self.getAxis("left" if horizontal else "bottom")
        axis.setTicks([list(enumerate(labels))])
        coords = list(range(len(labels)))

        def plot(vals: Sequence[float], shade: str, width: float) -> None:
            args = (
                {"y": coords, "x0": 0, "width": vals, "height": width}
                if horizontal
                else {"x": coords, "y0": 0, "height": vals, "width": width}
            )
            self.addItem(pg.BarGraphItem(**args, brush=shade, pen=None))

        if previous:
            plot(previous, "#9fa8aa88", 0.8)
        plot(values, TEAL, 0.52)
