"""Ink black, paper white, vermilion and cyan. Hard edges."""

QSS = """
QWidget { background: #0d0d12; color: #f4efe2; font-family: "Segoe UI", "Yu Gothic UI", sans-serif; font-size: 10pt; }
QLabel { background: transparent; }
#globalNav { background: #f4efe2; border-bottom: 4px solid #ff2e55; }
#globalNav QWidget, #globalNav QLabel { background: transparent; color: #0d0d12; }
#brandTitle { font-size: 15pt; font-weight: 900; font-style: italic; letter-spacing: 1px; }
#globalNav #appMark { background: #ff2e55; color: #f4efe2; font-size: 14pt; font-weight: 900; border-radius: 0; }
#globalNav #navButton { background: transparent; border: 0; border-bottom: 3px solid transparent; color: #0d0d12; font-weight: 700; padding: 6px 12px; }
#globalNav #navButton:hover { background: #0d0d12; color: #f4efe2; }
#projectHeading, #pageHeading { font-size: 19pt; font-weight: 900; font-style: italic; }
#projectHeader { border-left: 8px solid #ff2e55; }
#muted, #sectionLabel { color: #9b97a8; }
#sectionLabel { font-size: 8.5pt; font-weight: 900; letter-spacing: 3px; color: #27e0d0; }
#warning { color: #ffc247; }
QPushButton, QToolButton { background: #0d0d12; border: 2px solid #3b3a4a; border-radius: 0; padding: 7px 14px; font-weight: 700; }
QPushButton:hover, QToolButton:hover { border-color: #27e0d0; color: #27e0d0; }
QPushButton:disabled, QToolButton:disabled { color: #55536a; border-color: #23232e; }
#primaryButton { background: #ff2e55; border-color: #ff2e55; color: #f4efe2; font-weight: 900; font-style: italic; padding: 7px 24px; }
#primaryButton:hover { background: #f4efe2; border-color: #f4efe2; color: #ff2e55; }
#primaryButton:disabled { background: #5a1f30; border-color: #5a1f30; color: #b9909a; }
#filterButton { background: transparent; border: 0; border-bottom: 3px solid transparent; color: #9b97a8; padding: 5px 10px; }
#filterButton:checked { color: #f4efe2; border-bottom-color: #ff2e55; }
#tabButton { background: #27e0d0; color: #0d0d12; border: 0; font-weight: 900; }
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTextEdit, QListWidget {
    background: #15151d; border: 2px solid #2b2a38; border-radius: 0; padding: 6px 9px; selection-background-color: #ff2e55; }
QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus { border-color: #27e0d0; }
QComboBox::drop-down { border: 0; width: 22px; }
QComboBox QAbstractItemView, QMenu { background: #15151d; border: 2px solid #f4efe2; selection-background-color: #ff2e55; }
QMenu::item { padding: 8px 24px; }
QMenu::item:selected { background: #ff2e55; }
QTableWidget { border: 0; selection-background-color: #241a2c; selection-color: #ffffff; outline: 0; }
QTableWidget::item { border-bottom: 1px solid #22222d; padding: 8px 10px; }
QHeaderView::section { background: #0d0d12; color: #ff2e55; border: 0; border-bottom: 3px solid #f4efe2; padding: 9px; font-size: 8.5pt; font-weight: 900; }
QTreeWidget { outline: 0; border: 0; }
QTreeWidget::item { padding: 6px 4px; }
QTreeWidget::item:selected, QListWidget::item:selected { background: #ff2e55; color: #ffffff; }
QListWidget::item { padding: 8px; border-bottom: 1px solid #22222d; }
#detailPanel { border: 0; border-top: 3px solid #27e0d0; font-size: 11pt; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 0; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 0; }
QScrollBar::handle { background: #45435a; min-height: 40px; min-width: 40px; }
QScrollBar::handle:hover { background: #ff2e55; }
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page { width: 0; height: 0; background: transparent; }
QSplitter::handle { background: #2b2a38; width: 2px; }
#projectCard { border: 2px solid #2b2a38; }
"""
