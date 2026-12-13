from __future__ import annotations

from html import escape
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QRect, Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
)

from mtgtool.gui.charts import Chart
from mtgtool.gui.widgets import Page, Table, eur, row
from mtgtool.services import card_detail, compute, live, stats

if TYPE_CHECKING:
    from mtgtool.gui.main_window import MainWindow


def source(info: Any) -> str:
    return {"cardtrader": f"CT ({info.n_listings})", "cardmarket": "CM~", "basic": "Base"}.get(
        info.source, "—"
    )


class DeckPage(Page):
    def __init__(self, window: MainWindow, title: str) -> None:
        super().__init__(title)
        self.main_window = window
        self.title = title

    def load(self, name: str, version: int) -> None:
        self.main_window.jobs.start(
            self.title,
            self.title,
            lambda s, p, c: live.view_report(s, name, version),
            self.display,
        )

    def display(self, report: Any) -> None:
        raise NotImplementedError

    def detail(self, name: str) -> None:
        deck = self.main_window.name
        self.main_window.jobs.start(
            "detail", name, lambda s, p, c: card_detail.detail(s, deck, name, c), self.show_detail
        )

    def show_detail(self, detail: card_detail.Detail) -> None:
        sheet = detail.sheet
        dialog = QDialog(self.main_window)
        dialog.setWindowTitle(sheet.card.name)
        dialog.resize(920, 590)
        box = QHBoxLayout(dialog)
        if detail.image:
            pic = QLabel()
            pic.setPixmap(
                QPixmap(str(detail.image)).scaled(
                    300,
                    450,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
            box.addWidget(pic)
        right = QVBoxLayout()
        box.addLayout(right, 1)
        title = QLabel(sheet.card.name)
        title.setObjectName("heading")
        right.addWidget(title)
        right.addWidget(QLabel(f"{sheet.card.type_line}    {sheet.card.mana_cost}"))
        oracle = QLabel(sheet.card.oracle_text)
        oracle.setWordWrap(True)
        right.addWidget(oracle)
        if detail.edhrec:
            right.addWidget(
                QLabel("EDHREC · inclusion {:.1%}   synergy {:+.1%}".format(*detail.edhrec))
            )
        if detail.image_error:
            right.addWidget(QLabel("Immagine non disponibile offline"))
        tabs = QTabWidget()
        right.addWidget(tabs)
        for label, headers, rows in (
            ("Ruoli", ("Ruolo", "Intensità", "Sorgente"), sheet.roles),
            ("Meccaniche", ("Meccanica", "Direzione", "Peso"), sheet.mechanics),
            ("Combo", ("Pezzi",), [(c,) for c in detail.combos]),
            (
                "Prezzi",
                ("Profilo", "Prezzo", "Fonte"),
                [(k, eur(v.cents), source(v)) for k, v in detail.prices.items()],
            ),
            (
                "Inserzioni",
                ("Condizione", "Lingua", "Paese", "CT Zero", "Prezzo"),
                [
                    (
                        x.condition,
                        x.language,
                        x.seller_country,
                        "Sì" if x.ct_zero else "No",
                        eur(x.price_cents),
                    )
                    for x in detail.listings
                ],
            ),
        ):
            table = Table(*headers)
            table.fill(rows)
            tabs.addTab(table, label)
        self.main_window.show_dialog(dialog)


class Overview(DeckPage):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(window, "Panoramica")
        self.header = QLabel()
        self.score = QLabel()
        self.score.setStyleSheet("font-size: 32px; font-weight: 650; color: #369886")
        self.box.addLayout(row(self.header, self.score))
        self.pillars = Chart("Pilastri · punti su 100")
        self.box.addWidget(self.pillars, 2)
        self.drivers = QTextBrowser()
        self.drivers.setOpenLinks(False)
        self.drivers.anchorClicked.connect(lambda url: self.detail(url.path()))
        self.box.addWidget(self.drivers, 2)

    def display(self, r: stats.DeckReport) -> None:
        a, d = r.analysis, r.payload
        commander = ", ".join(e.card.name for e in r.deck.entries if e.board == "commander")
        theme = d["theme"]
        estimated = sum(
            (a.prices[e.card.oracle_id] or 0) * e.qty
            for e in a.entries
            if e.board != "maybe" and a.price_info[e.card.oracle_id].source == "cardmarket"
        )
        self.header.setText(
            f"{commander}   ·   v{r.deck.version}   {r.deck.note}\n"
            f"{theme['primary']}   {' · '.join(theme['secondary'])}\n"
            f"Bracket {d['bracket']}   ·   Spellbook {a.context.spellbook_tag or '—'}"
            f"   ·   {eur(d['price_total_cents'])} (CM~ {eur(estimated)})"
        )
        self.score.setText(f"Power  {d['power']:.1f} / 10")
        pillars = d["pillars"]
        previous = (r.previous or {}).get("pillars", {})
        self.pillars.bars(
            list(pillars),
            list(pillars.values()),
            True,
            [previous[k] for k in pillars] if isinstance(previous, dict) and previous else [],
        )
        self.pillars.setXRange(0, 100, padding=0)
        lines = []
        for kinds, title in (
            (("boost", "floor"), "Alzano"),
            (("penalty",), "Abbassano"),
            (("cap",), "Tetti"),
        ):
            lines.append(f"<h3>{title}</h3>")
            for driver in d["drivers"]:
                if driver["kind"] in kinds:
                    links = " · ".join(
                        f'<a href="{escape(n, quote=True)}">{escape(n)}</a>'
                        for n in driver["cards"]
                    )
                    lines.append(
                        f"<p>{driver['applied_delta']:+.1f}  "
                        f"{escape(driver['label_it'])}   {links}</p>"
                    )
        self.drivers.setHtml("".join(lines))


class RoleChips(QStyledItemDelegate):
    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        painter.save()
        painter.setClipRect(option.rect)
        left = option.rect.left() + 3
        for role in str(index.data()).split(" · "):
            if not role or left >= option.rect.right():
                break
            width = option.fontMetrics.horizontalAdvance(role) + 10
            rect = QRect(left, option.rect.top() + 4, width, option.rect.height() - 8)
            painter.setBrush(QColor("#245f56"))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(rect, 4, 4)
            painter.setPen(Qt.GlobalColor.white)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, role)
            left += width + 3
        painter.restore()


class Cards(DeckPage):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(window, "Carte")
        self.query = QLineEdit()
        self.query.setPlaceholderText("Filtra per nome")
        self.group = QComboBox()
        self.group.addItems(["Ruolo", "Tipo", "CMC"])
        self.box.addLayout(row(self.query, self.group))
        self.table = Table(
            "Gruppo",
            "Carta",
            "Qtà",
            "Tipo",
            "CMC",
            "Ruoli",
            "Prezzo",
            "Fonte",
            "Inclusion",
            "Δ marginale",
        )
        self.table.setColumnWidth(1, 200)
        self.table.setColumnWidth(5, 170)
        self.table.setItemDelegateForColumn(5, RoleChips(self.table))
        self.table.doubleClicked.connect(lambda index: self.detail(self.table.selected()[1]))
        self.box.addWidget(self.table)
        self.rows: list[tuple[Any, ...]] = []
        self.query.textChanged.connect(self.filter)
        self.group.currentIndexChanged.connect(self.filter)

    def load(self, name: str, version: int) -> None:
        def read(s: Any, p: Any, c: Any) -> Any:
            report = stats.deck_report(s, name, version, simulate=False)
            c.check()
            p("marginal", 0, 0, "Calcolo dei valori marginali")
            return report, compute.run(s, "marginal", (name, version), p, c)

        self.main_window.jobs.start(self.title, self.title, read, self.display)

    def display(self, result: Any) -> None:
        report, marg = result
        self.rows = []
        a = report.analysis
        for e in a.entries:
            oid = e.card.oracle_id
            price = a.price_info[oid]
            inc = a.context.edhrec.get(oid)
            roles = sorted(e.roles, key=e.roles.__getitem__, reverse=True)
            self.rows.append(
                (
                    e.card.name,
                    e.qty,
                    e.card.type_line,
                    e.card.cmc,
                    " · ".join(roles),
                    eur(price.cents),
                    source(price),
                    f"{inc[0]:.1%}" if inc else "—",
                    f"{marg[oid]:+.3f}" if oid in marg else "—",
                )
            )
        self.filter()

    def filter(self) -> None:
        groups = [(r[4].split(" · ")[0] or "—", r[2].split(" — ")[0], r[3]) for r in self.rows]
        index = self.group.currentIndex()
        self.table.fill(
            sorted(
                (g[index], *r)
                for g, r in zip(groups, self.rows, strict=True)
                if self.query.text().casefold() in r[0].casefold()
            )
        )


class Mana(DeckPage):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(window, "Mana")
        self.lands = QLabel()
        self.box.addWidget(self.lands)
        self.curve = Chart("Curva · numero di carte per valore di mana")
        self.sources = Chart("Fonti effettive e consigliate")
        self.box.addLayout(row(self.curve, self.sources), 1)
        self.table = Table("Carta", "Probabilità in curva", "Priorità")
        self.table.setColumnWidth(0, 300)
        self.box.addWidget(self.table, 1)

    def display(self, r: stats.DeckReport) -> None:
        b = r.analysis.report.base
        lands = b.lands
        self.lands.setText(
            f"{lands.land_count:g} terre   ·   {lands.basic_count} base   ·   "
            f"{lands.nonbasic_count} non base   ·   {lands.multicolor_land_count} "
            f"multicolore   ·   {lands.tapped_land_count} tappate   ·   "
            f"{lands.utility_land_count} utility\nConsigliate {lands.l_rec:g}   "
            f"Δ {lands.land_delta:+g}"
        )
        hist = b.curve.histogram
        self.curve.bars([str(i) for i in range(len(hist) - 1)] + ["7+"], hist)
        values = {
            label: n
            for color, rec in b.castability.recommended_sources.items()
            for label, n in [
                (color, lands.sources.get(color, 0)),
                *((f"{color}·{p}", v) for p, v in rec.items()),
            ]
        }
        self.sources.bars(list(values), list(values.values()))
        names = {e.card.oracle_id: e.card.name for e in r.analysis.entries}
        lowest = self.main_window.require_library().gui.lowest_castability
        self.table.fill(
            (names[k], f"{v:.1%}", f"●  Tra le {lowest} più difficili" if i < lowest else "")
            for i, (k, v) in enumerate(sorted(b.castability.by_card.items(), key=lambda kv: kv[1]))
        )
