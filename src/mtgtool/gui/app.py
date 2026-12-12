from __future__ import annotations

import logging
import sys

from PySide6.QtWidgets import QApplication

from mtgtool.gui.main_window import MainWindow


def main() -> int:
    logging.basicConfig(level=logging.DEBUG if "--debug" in sys.argv else logging.WARNING)
    app = QApplication(sys.argv)
    app.setApplicationName("MTGtool")
    app.setStyle("Fusion")
    app.setStyleSheet("""
        QWidget {font-family: 'Segoe UI'; font-size: 13px;}
        QLabel#brand {font-size: 28px; font-weight: 700; color: #369886; padding: 8px 0;}
        QLabel#heading {font-size: 24px; font-weight: 600; margin-bottom: 6px;}
        QPushButton, QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {padding: 4px 7px;}
        QTabBar::tab {padding: 7px 8px;}
        QListWidget::item {padding: 8px;}
    """)
    window = MainWindow()
    window.show()
    return app.exec()
