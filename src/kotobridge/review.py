"""Review one line at a time: read it, pick another translation or edit it, approve."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit,
    QPushButton, QVBoxLayout,
)

from kotobridge.segments import readable
from kotobridge.vn_format import entry_speaker, format_src, pick_glossary
from kotobridge.vn_scenes import previous_lines
from kotobridge.vn_text import translate_line


def suggestions(translator, entries, index, glossary, source_language, target_language) -> list[str]:
    """Up to four different translations of one entry, with its control codes intact."""
    entry = entries[index]
    speaker, body, tag = entry_speaker(entry)
    name = glossary.get(speaker, speaker) if speaker else None
    context = previous_lines(entries, index, glossary)
    pieces: list[str] = []
    translate_line(body, target_language, lambda text: (pieces.append(text), text)[1], quotes=False)
    pieces = list(dict.fromkeys(pieces))
    if not pieces:
        return []
    if hasattr(translator, "alternatives"):
        prompts = [format_src(text, name, context, pick_glossary(text, speaker, glossary))
                   if translator.vn_format else text for text in pieces]
        found = dict(zip(pieces, translator.alternatives(prompts, source_language, target_language, glossary)))
    else:
        found = {text: translator.translate_with_context(
            [text], ["\n".join(context)], source_language, target_language, glossary=glossary) for text in pieces}
    if any(not choices for choices in found.values()):
        raise ValueError("The model could not translate part of this line.")
    out = [tag + translate_line(body, target_language, lambda text, k=k: found[text][min(k, len(found[text]) - 1)],
                                quotes=False) for k in range(4)]
    return list(dict.fromkeys(out))


class ReviewDialog(QDialog):
    def __init__(self, window, queue: list[int]):
        super().__init__(window)
        self.window_, self.queue, self.position = window, queue, 0
        self.setWindowTitle("Review")
        self.resize(820, 700)
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        self.title, self.problems = QLabel(), QLabel()
        self.title.setObjectName("muted")
        self.problems.setObjectName("warning")
        self.problems.setWordWrap(True)
        self.source = QPlainTextEdit(readOnly=True)
        self.target = QPlainTextEdit()
        self.choices = QListWidget()
        self.choices.setWordWrap(True)
        for widget in (self.title, QLabel("Japanese"), self.source, QLabel("Translation (keep codes like \\a\\6)"),
                       self.target, self.problems, self.choices):
            layout.addWidget(widget, 1 if widget in (self.source, self.target, self.choices) else 0)
        buttons = QHBoxLayout()
        layout.addLayout(buttons)
        for label, slot in (("← Back", lambda: self.step(-1)), ("Skip →", lambda: self.step(1)),
                            ("Show other translations", self.suggest)):
            button = QPushButton(label)
            button.clicked.connect(slot)
            buttons.addWidget(button)
        buttons.addStretch()
        approve = QPushButton("Approve (Ctrl+Enter)")
        approve.setObjectName("primaryButton")
        approve.clicked.connect(self.approve)
        buttons.addWidget(approve)
        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self.approve)
        self.choices.itemClicked.connect(lambda item: self.target.setPlainText(item.data(Qt.ItemDataRole.UserRole)))
        self.show_line()

    def entry(self):
        return self.window_.project.entries[self.queue[self.position]]

    def show_line(self):
        entry = self.entry()
        self.title.setText(f"{self.position + 1:,} of {len(self.queue):,}   ·   {entry.file}")
        self.source.setPlainText(readable(entry.source))
        self.target.setPlainText(entry.target)
        found = self.window_._problems(entry)
        self.problems.setText("⚠ " + " · ".join(found) if found else "")
        self.choices.clear()

    def step(self, direction: int):
        self.position = max(0, min(len(self.queue) - 1, self.position + direction))
        self.show_line()

    def approve(self):
        entry, text = self.entry(), self.target.toPlainText()
        if text.strip():
            entry.target, entry.status = text, "edited"
            self.window_._save_project_quietly()
        if self.position == len(self.queue) - 1:
            self.accept()
        else:
            self.step(1)

    def suggest(self):
        window = self.window_
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            options = suggestions(window._make_translator(), window.project.entries, self.queue[self.position],
                                  window.project.glossary, window.source_language.currentData(),
                                  window.target_language.currentData())
        except Exception as exc:  # the model or server explains itself
            QMessageBox.warning(self, "Review", str(exc))
            return
        finally:
            QApplication.restoreOverrideCursor()
        self.choices.clear()
        for option in options:
            item = QListWidgetItem(readable(option))
            item.setData(Qt.ItemDataRole.UserRole, option)
            self.choices.addItem(item)
