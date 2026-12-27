"""Local model settings, single-line test and benchmark."""
from __future__ import annotations

import csv
import time
from pathlib import Path

from PySide6.QtCore import QSettings, QThread, Signal
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout, QHeaderView, QLineEdit,
    QMessageBox, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from kotobridge.local_llm import GGUFTranslator, chrf, load_model

SAMPLES = [
    ("おはよう。よく眠れた？", "Good morning. Did you sleep well?"),
    ("べ、別にあんたのためじゃないんだからね！", "I-It's not like I did it for you!"),
    ("先輩、今日は一緒に帰りませんか？", "Senpai, would you like to walk home together today?"),
    ("雨が降りそうだから、傘を持っていこう。", "It looks like rain, so let's take an umbrella."),
    ("……もう、誰も失いたくないんだ。", "...I don't want to lose anyone else."),
    ("冗談だよ。そんなに怒るなって。", "I'm joking. Don't get so mad."),
]


def settings() -> QSettings:
    return QSettings("KotoBridge", "KotoBridge")


def make_translator() -> GGUFTranslator:
    s = settings()
    return GGUFTranslator(
        s.value("gguf/path", ""), s.value("gguf/style", "chat"), s.value("gguf/ctx", 4096, int),
        s.value("gguf/gpu", 0, int), s.value("gguf/temp", 0.0, float),
    )


class Job(QThread):
    row = Signal(int, str, float, int)
    failed = Signal(str)

    def __init__(self, translator, lines, parent):
        super().__init__(parent)
        self.translator, self.lines = translator, lines

    def run(self):
        try:
            t = self.translator
            load_model(t.path, t.n_ctx, t.gpu_layers)  # keep load time out of the timings
            for i, text in enumerate(self.lines):
                if self.isInterruptionRequested():
                    break
                before, start = t.tokens, time.perf_counter()
                out = t.translate([text], "JA", "EN-US")[0]
                self.row.emit(i, out, time.perf_counter() - start, t.tokens - before)
        except Exception as exc:
            self.failed.emit(str(exc))


class LocalModelDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Local model · test and benchmark")
        self.resize(900, 600)
        self.job, self.pairs, self.stats = None, list(SAMPLES), []
        s = settings()
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)
        self.path = QLineEdit(s.value("gguf/path", ""))
        browse = QPushButton("Browse…")
        browse.clicked.connect(self.browse)
        row = QHBoxLayout()
        row.addWidget(self.path)
        row.addWidget(browse)
        form.addRow("GGUF model", row)
        self.style = QComboBox()
        self.style.addItem("Model's chat template", "chat")
        self.style.addItem("VNTL raw format", "vntl")
        self.style.setCurrentIndex(max(0, self.style.findData(s.value("gguf/style", "chat"))))
        self.ctx, self.gpu, self.temp = QSpinBox(), QSpinBox(), QDoubleSpinBox()
        self.ctx.setRange(512, 32768)
        self.ctx.setValue(s.value("gguf/ctx", 4096, int))
        self.gpu.setRange(-1, 999)
        self.gpu.setValue(s.value("gguf/gpu", 0, int))
        self.temp.setRange(0, 1.5)
        self.temp.setSingleStep(0.1)
        self.temp.setValue(s.value("gguf/temp", 0.0, float))
        for label, widget in (("Prompt format", self.style), ("Context size", self.ctx),
                              ("GPU layers (-1 = all)", self.gpu), ("Temperature", self.temp)):
            form.addRow(label, widget)
        self.line = QLineEdit()
        self.line.setPlaceholderText("Type a Japanese line, then press Test line")
        layout.addWidget(self.line)
        buttons = QHBoxLayout()
        layout.addLayout(buttons)
        self.actions = []
        for label, slot in (("Test line", self.test), ("Run benchmark", self.benchmark),
                            ("Load benchmark file…", self.load_file), ("Export CSV…", self.export),
                            ("Stop", self.stop), ("Save and close", self.accept)):
            button = QPushButton(label)
            button.setAutoDefault(False)
            button.clicked.connect(slot)
            buttons.addWidget(button)
            if label not in ("Stop", "Export CSV…"):
                self.actions.append(button)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Japanese", "Model output", "Reference", "Seconds", "Score"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setWordWrap(True)
        layout.addWidget(self.table)

    def browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose model", "", "GGUF models (*.gguf)")
        if path:
            self.path.setText(path)

    def save(self):
        s = settings()
        for key, value in (("path", self.path.text().strip()), ("style", self.style.currentData()),
                           ("ctx", self.ctx.value()), ("gpu", self.gpu.value()), ("temp", self.temp.value())):
            s.setValue(f"gguf/{key}", value)

    def test(self):
        if self.line.text().strip():
            self.start([(self.line.text().strip(), "")])

    def benchmark(self):
        self.start(self.pairs)

    def start(self, pairs):
        self.save()
        try:
            translator = make_translator()
        except ValueError as exc:
            QMessageBox.warning(self, "Local model", str(exc))
            return
        self.stats = []
        self.table.setRowCount(len(pairs))
        for i, (ja, ref) in enumerate(pairs):
            for column, value in enumerate((ja, "", ref, "", "")):
                self.table.setItem(i, column, QTableWidgetItem(value))
        self.job = Job(translator, [ja for ja, _ in pairs], self)
        self.job.row.connect(self.show_row)
        self.job.failed.connect(lambda message: QMessageBox.warning(self, "Model error", message))
        self.job.finished.connect(lambda: [b.setEnabled(True) for b in self.actions])
        for button in self.actions:
            button.setEnabled(False)
        self.setWindowTitle("Loading model and translating…")
        self.job.start()

    def show_row(self, i, output, seconds, tokens):
        reference = self.table.item(i, 2).text()
        score = chrf(output, reference) if reference else None
        for column, value in ((1, output), (3, f"{seconds:.2f}"), (4, "" if score is None else f"{score:.1f}")):
            self.table.setItem(i, column, QTableWidgetItem(value))
        self.table.resizeRowsToContents()
        self.stats.append((seconds, tokens, score))
        total = sum(x[0] for x in self.stats)
        scores = [x[2] for x in self.stats if x[2] is not None]
        average = f" · avg score {sum(scores) / len(scores):.1f}" if scores else ""
        self.setWindowTitle(f"{len(self.stats)} lines · {total / len(self.stats):.2f} s/line · "
                            f"{sum(x[1] for x in self.stats) / max(total, 1e-9):.1f} tok/s{average}")

    def load_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Japanese<TAB>English per line", "", "Text (*.tsv *.txt)")
        if not path:
            return
        try:
            rows = [r.split("\t") for r in Path(path).read_text(encoding="utf-8-sig").splitlines() if r.strip()]
        except (OSError, UnicodeError) as exc:
            QMessageBox.warning(self, "Benchmark file", str(exc))
            return
        if rows:
            self.pairs = [(r[0], r[1] if len(r) > 1 else "") for r in rows]
            self.benchmark()

    def export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export results", "benchmark.csv", "CSV (*.csv)")
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.writer(handle)
            writer.writerow(["model", Path(self.path.text()).name])
            writer.writerow(["japanese", "output", "reference", "seconds", "score"])
            for i in range(self.table.rowCount()):
                writer.writerow([self.table.item(i, c).text() for c in range(5)])

    def stop(self):
        if self.job:
            self.job.requestInterruption()

    def done(self, result):
        if self.job and self.job.isRunning():
            self.stop()
            QMessageBox.information(self, "Still working", "Wait for the current line to finish, then close.")
            return
        self.save()
        super().done(result)
