"""One dark theme for the whole app."""

QSS = """
QWidget { background: #15161c; color: #e4e5ee; font-family: "Segoe UI", "Inter", sans-serif; font-size: 10pt; }
QLabel { background: transparent; }
#globalNav, #projectHeader, #toolbarPanel, #tabBar, #progressStrip, #filterBar { background: #1b1d25; border: 0; }
#globalNav { border-bottom: 1px solid #272a35; }
#filePanel, #fileTree { background: #181a21; border: 0; }
#brandTitle { font-size: 12pt; font-weight: 700; }
#appMark { background: #7c6cf6; color: white; border-radius: 8px; font-weight: 800; }
#projectHeading, #pageHeading { font-size: 15pt; font-weight: 700; }
#muted, #sectionLabel { color: #8d91a5; }
#sectionLabel { font-size: 8.5pt; font-weight: 700; letter-spacing: 1px; }
#warning { color: #f0b35a; }
QPushButton, QToolButton { background: #242733; border: 1px solid #303443; border-radius: 8px; padding: 7px 14px; }
QPushButton:hover, QToolButton:hover { background: #2d3140; border-color: #454a5e; }
QPushButton:disabled, QToolButton:disabled { color: #5d6173; }
#primaryButton { background: #7c6cf6; border-color: #7c6cf6; color: white; font-weight: 600; }
#primaryButton:hover { background: #8d7ff8; }
#primaryButton:disabled { background: #3b3766; border-color: #3b3766; color: #9a97c0; }
#navButton, #filterButton, #tabButton { background: transparent; border: 0; color: #a7abbd; }
#navButton:hover, #filterButton:hover { background: #242733; color: #ffffff; }
#filterButton { border-radius: 13px; padding: 5px 12px; }
#filterButton:checked { background: #322d5e; color: #c9c1ff; font-weight: 600; }
#tabButton { color: #c9c1ff; font-weight: 600; }
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTextEdit, QListWidget {
    background: #111218; border: 1px solid #303443; border-radius: 8px; padding: 6px 9px; selection-background-color: #5b4fd1; }
QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus { border-color: #7c6cf6; }
QComboBox::drop-down { border: 0; width: 22px; }
QComboBox QAbstractItemView, QMenu { background: #1f212b; border: 1px solid #363a4b; selection-background-color: #373168; }
QMenu::item { padding: 7px 22px; }
QMenu::item:selected { background: #373168; }
QTableWidget { background: #15161c; border: 0; gridline-color: transparent; selection-background-color: #2b2850; selection-color: #ffffff; }
QTableWidget::item { border-bottom: 1px solid #23252f; padding: 8px 10px; }
QTableWidget QLineEdit { border-radius: 0; }
QHeaderView::section { background: #15161c; color: #7f8396; border: 0; border-bottom: 1px solid #2d303d; padding: 9px; font-size: 8.5pt; font-weight: 700; }
QTreeWidget::item { padding: 6px 4px; border-radius: 6px; }
QTreeWidget::item:selected, QListWidget::item:selected { background: #2b2850; color: #ffffff; }
QListWidget::item { padding: 8px; border-bottom: 1px solid #23252f; }
#detailPanel { background: #1b1d25; border: 0; border-top: 1px solid #2d303d; border-radius: 0; font-size: 10.5pt; }
QProgressBar { background: #242733; border: 0; border-radius: 3px; min-height: 6px; max-height: 6px; }
QProgressBar::chunk { background: #7c6cf6; border-radius: 3px; }
QScrollBar:vertical { background: transparent; width: 11px; margin: 0; }
QScrollBar:horizontal { background: transparent; height: 11px; margin: 0; }
QScrollBar::handle { background: #343848; border-radius: 5px; min-height: 40px; min-width: 40px; }
QScrollBar::handle:hover { background: #474c61; }
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page { width: 0; height: 0; background: transparent; }
QSplitter::handle { background: #272a35; width: 1px; }
#projectCard { background: #1b1d25; border: 1px solid #2d303d; border-radius: 12px; }
"""
