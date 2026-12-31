"""Quiet dark theme: flat surfaces, one vermilion accent."""

QSS = """
QWidget { background: #141519; color: #dcdde3; font-family: "Segoe UI", "Yu Gothic UI", sans-serif; font-size: 10pt; }
QLabel { background: transparent; }
#globalNav { border-bottom: 1px solid #25262d; }
#brandTitle { font-size: 11.5pt; font-weight: 600; }
#appMark { background: #e0536a; color: #ffffff; border-radius: 6px; font-weight: 700; }
#navButton { background: transparent; border: 0; color: #9a9ca8; padding: 6px 10px; }
#navButton:hover { color: #ffffff; }
#projectHeading, #pageHeading { font-size: 13pt; font-weight: 600; }
#muted, #sectionLabel { color: #7d808c; }
#sectionLabel { font-size: 8.5pt; font-weight: 600; }
#warning { color: #e3b25c; }
QPushButton, QToolButton { background: #1d1e24; border: 1px solid #2b2d35; border-radius: 6px; padding: 6px 13px; }
QPushButton:hover, QToolButton:hover { background: #25262e; }
QPushButton:disabled, QToolButton:disabled { color: #53555f; }
#primaryButton { background: #e0536a; border-color: #e0536a; color: #ffffff; font-weight: 600; }
#primaryButton:hover { background: #e8677c; }
#primaryButton:disabled { background: #4b2a32; border-color: #4b2a32; color: #a9878e; }
#filterButton { background: transparent; border: 0; border-bottom: 2px solid transparent; border-radius: 0; color: #8a8d99; padding: 5px 9px; }
#filterButton:checked { color: #ffffff; border-bottom-color: #e0536a; }
#tabButton { background: transparent; border: 0; color: #9a9ca8; }
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTextEdit, QListWidget {
    background: #191a1f; border: 1px solid #2b2d35; border-radius: 6px; padding: 5px 8px; selection-background-color: #7a3443; }
QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus { border-color: #e0536a; }
QComboBox::drop-down { border: 0; width: 20px; }
QComboBox QAbstractItemView, QMenu { background: #1d1e24; border: 1px solid #343640; selection-background-color: #33353f; }
QMenu::item { padding: 7px 22px; }
QMenu::item:selected { background: #33353f; }
QTableWidget { border: 0; selection-background-color: #24252d; selection-color: #ffffff; outline: 0; }
QTableWidget::item { border-bottom: 1px solid #202127; padding: 8px 10px; }
QHeaderView::section { background: #141519; color: #6f7280; border: 0; border-bottom: 1px solid #25262d; padding: 8px; font-size: 8.5pt; font-weight: 600; }
QTreeWidget { outline: 0; border: 0; }
QTreeWidget::item { padding: 5px 4px; }
QTreeWidget::item:selected, QListWidget::item:selected { background: #24252d; color: #ffffff; }
QListWidget::item { padding: 8px; border-bottom: 1px solid #202127; }
#detailPanel { border: 0; border-top: 1px solid #25262d; border-radius: 0; }
QScrollBar:vertical { background: transparent; width: 9px; margin: 0; }
QScrollBar:horizontal { background: transparent; height: 9px; margin: 0; }
QScrollBar::handle { background: #30323b; border-radius: 4px; min-height: 40px; min-width: 40px; }
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page { width: 0; height: 0; background: transparent; }
QSplitter::handle { background: #25262d; width: 1px; }
#projectCard { border: 1px solid #25262d; border-radius: 8px; }
"""
