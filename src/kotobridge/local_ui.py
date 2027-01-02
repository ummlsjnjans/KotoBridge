"""Local model settings, single-line test and benchmark."""
from __future__ import annotations

import csv
import json
import threading
import time

import requests
from pathlib import Path

from PySide6.QtCore import Qt, QSettings, QThread, Signal
from PySide6.QtWidgets import (
    QApplication,
    QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout, QHeaderView, QLineEdit,
    QMessageBox, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from kotobridge import autotune
from kotobridge.bench import SAMPLES, load_link, load_pairs
from kotobridge.vntl import download, model_input
from kotobridge.ct2 import CT2Translator, model_folder
from kotobridge.gguf_info import engine_for
from kotobridge.server_llm import DEFAULT_URL, ServerTranslator
from kotobridge.local_llm import GGUFTranslator, chrf
from kotobridge.voxnexus import VoxNexusTranslator

def settings() -> QSettings:
    return QSettings("KotoBridge", "KotoBridge")


def api_key() -> str:
    try:
        import keyring

        return keyring.get_password("KotoBridge", "server") or ""
    except Exception:  # no credential store: same as no key
        return ""


def make_translator():
    s = settings()
    if s.value("server/model", ""):
        return ServerTranslator(s.value("server/url", DEFAULT_URL), s.value("server/model", ""), api_key())
    path, gpu = s.value("gguf/path", ""), s.value("gguf/gpu", -1, int)
    if not path:
        raise ValueError("Choose a model first (Local model button).")
    if model_folder(path):
        translator = CT2Translator(path, gpu, speed=s.value("ct2/speed", "balanced"))
        autotune.apply(translator, json.loads(s.value(autotune.model_key(path), "{}")))
        return translator
    if engine_for(path) == "voxnexus":
        return VoxNexusTranslator(path, gpu)
    return GGUFTranslator(path, s.value("gguf/style", "auto"), s.value("gguf/ctx", 4096, int),
                          gpu, s.value("gguf/temp", 0.0, float))


class TuneJob(QThread):
    step = Signal(int, int, str)
    result = Signal(list)
    failed = Signal(str)

    def __init__(self, translator, rows, check=()):
        super().__init__()
        self.check = check
        self.translator, self.rows, self.cancel = translator, rows, threading.Event()

    def run(self):
        try:
            if hasattr(self.translator, "load"):
                self.translator.load()
            self.result.emit(autotune.run(
                self.translator, self.rows, cancel=self.cancel, check=self.check,
                progress=lambda done, total, r: self.step.emit(done, total, f"score {r['score']:.1f}")))
        except Exception as exc:
            self.failed.emit(str(exc))


class Job(QThread):
    row = Signal(int, str, float, int)
    failed = Signal(str)
    device = Signal(str)

    def __init__(self, translator, lines, parent):
        super().__init__(parent)
        self.translator, self.lines = translator, lines

    def run(self):
        try:
            t = self.translator
            t.load()  # keep load time out of the timings
            self.device.emit(getattr(t, "device", ""))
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
        self.job, self.pairs, self.stats, self.prefixes = None, list(SAMPLES), [], []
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
        form.addRow("Model file", row)
        self.style = QComboBox()
        self.style.addItem("Automatic (recommended)", "auto")
        self.style.addItem("Model's chat template", "chat")
        self.style.addItem("VNTL raw format", "vntl")
        self.style.setCurrentIndex(max(0, self.style.findData(s.value("gguf/style", "auto"))))
        self.ctx, self.gpu, self.temp = QSpinBox(), QSpinBox(), QDoubleSpinBox()
        self.ctx.setRange(512, 32768)
        self.ctx.setValue(s.value("gguf/ctx", 4096, int))
        self.gpu.setRange(-1, 999)
        self.gpu.setValue(s.value("gguf/gpu", -1, int))
        self.temp.setRange(0, 1.5)
        self.temp.setSingleStep(0.1)
        self.temp.setValue(s.value("gguf/temp", 0.0, float))
        for label, widget in (("Prompt format", self.style), ("Context size", self.ctx),
                              ("GPU layers (-1 = all, 0 = CPU)", self.gpu), ("Temperature", self.temp)):
            form.addRow(label, widget)
        self.form = form
        self.link = QLineEdit()
        self.link.setPlaceholderText("Paste a benchmark link (VNTL leaderboard page, or a .tsv / .jsonl file) and press Enter")
        self.link.returnPressed.connect(self.load_link)
        form.addRow("Benchmark link", self.link)
        self.speed = QComboBox()
        self.speed.addItem("Fast (one attempt per line)", "fast")
        self.speed.addItem("Balanced (recommended)", "balanced")
        self.speed.addItem("Best quality (slowest, like your notebook)", "best")
        self.speed.setCurrentIndex(max(0, self.speed.findData(s.value("ct2/speed", "balanced"))))
        form.addRow("model.bin speed", self.speed)
        self.server_url = QLineEdit(s.value("server/url", DEFAULT_URL))
        self.server_model = QLineEdit(s.value("server/model", ""))
        self.server_model.setPlaceholderText("Leave empty to use the model file above. Example: qwen3:8b")
        form.addRow("Chat model (Ollama or online)", self.server_model)
        self.reviewer_model = QLineEdit(s.value("server/reviewer", ""))
        self.reviewer_model.setPlaceholderText("Optional second pass (More > AI review). Example: qwen3:8b")
        form.addRow("AI reviewer model", self.reviewer_model)
        form.addRow("Server address", self.server_url)
        self.key = QLineEdit(api_key())
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.key.setPlaceholderText("Only for online services such as DeepSeek or Gemini; leave empty for Ollama")
        form.addRow("API key", self.key)
        self.path.textChanged.connect(self.show_relevant)
        self.show_relevant()
        self.line = QLineEdit()
        self.line.setPlaceholderText("Type a Japanese line, then press Test line")
        layout.addWidget(self.line)
        buttons = QHBoxLayout()
        layout.addLayout(buttons)
        self.actions = []
        for label, slot in (("Test line", self.test), ("Run benchmark", self.benchmark),
                            ("Load benchmark file…", self.load_file), ("VNTL benchmark", self.vntl), ("★ Auto-Tune", self.auto_tune), ("Export CSV…", self.export),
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

    def show_relevant(self, *_):
        """Prompt settings only apply to ordinary (llama.cpp) GGUF models."""
        path = self.path.text().strip()
        try:
            plain = not path or (not model_folder(path) and engine_for(path) == "llama")
        except (RuntimeError, OSError):
            plain = False
        for widget in (self.style, self.ctx, self.temp):
            self.form.setRowVisible(widget, plain)

    def browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose model", "", "Models (*.gguf model.bin)")
        if path:
            self.path.setText(path)

    def save(self):
        s = settings()
        for key, value in (("path", self.path.text().strip()), ("style", self.style.currentData()),
                           ("ctx", self.ctx.value()), ("gpu", self.gpu.value()), ("temp", self.temp.value())):
            s.setValue(f"gguf/{key}", value)
        s.setValue("server/model", self.server_model.text().strip())
        s.setValue("server/url", self.server_url.text().strip())
        s.setValue("ct2/speed", self.speed.currentData())
        s.setValue("server/reviewer", self.reviewer_model.text().strip())
        try:
            import keyring

            if self.key.text().strip():
                keyring.set_password("KotoBridge", "server", self.key.text().strip())
            elif api_key():
                keyring.delete_password("KotoBridge", "server")
        except Exception as exc:
            if self.key.text().strip():
                QMessageBox.warning(self, "API key", f"Windows could not store the key: {exc}")

    def test(self):
        self.prefixes = []
        if self.line.text().strip():
            self.start([(self.line.text().strip(), "")])

    def benchmark(self):
        self.prefixes = []
        self.start(self.pairs)

    def load_link(self):
        link = self.link.text().strip()
        if not link:
            return
        if "lmg-anon/vntl" in link and not link.endswith((".tsv", ".jsonl", ".txt")):
            self.vntl()
            return
        try:
            pairs = load_link(link)
        except (OSError, ValueError, requests.RequestException) as exc:
            QMessageBox.warning(self, "Benchmark link", f"Could not use that link: {exc}")
            return
        self.pairs = pairs
        self.benchmark()

    def auto_tune(self):
        """Measure which settings work best for the chosen model, then keep them."""
        if self.job and self.job.isRunning():
            return
        try:
            self.save()
            translator = make_translator()
            check = []
            try:
                if not getattr(translator, "vn_format", False):
                    raise ValueError("this model does not use the VNTL input format")
                rows = download(Path.home() / ".kotobridge" / "vntl-lines.json")
                def sample(start):
                    picked = [(model_input(row["prompt"]), row["expected"]) for row in rows[start::4]]
                    return [(source, expected, prefix) for (source, prefix), expected in picked]

                lines, check = sample(0), sample(2)
            except (OSError, ValueError, RuntimeError, requests.RequestException):
                lines = [(source, reference, "") for source, reference in self.pairs if reference]
        except Exception as exc:
            QMessageBox.warning(self, "Auto-Tune", str(exc))
            return
        self.job = TuneJob(translator, lines, check)
        self.job.step.connect(lambda done, total, text: self.setWindowTitle(f"Auto-Tune {done}/{total} · {text}"))
        self.job.failed.connect(lambda message: QMessageBox.warning(self, "Auto-Tune", message))
        self.job.result.connect(lambda results, count=len(lines): self.tuned(results, count))
        for button in self.actions:
            button.setEnabled(button.text() == "Stop")
        self.job.finished.connect(lambda: [b.setEnabled(True) for b in self.actions])
        self.setWindowTitle("Auto-Tune: loading the model…")
        self.job.start()

    def tuned(self, results, count):
        if not results:
            return
        best = autotune.winner(results)
        settings().setValue(autotune.model_key(self.path.text().strip()), autotune.dumps(best["recipe"]))
        per_line = best["seconds"] / max(count, 1)
        table = "\n".join(f"{r['score']:5.1f}  {r['seconds']:6.1f}s  {autotune.label(r['recipe'])}{f"  [second set: {r['second']:.1f}]" if 'second' in r else ''}" for r in results)
        QMessageBox.information(
            self, "Auto-Tune",
            f"Saved for this model: {autotune.label(best['recipe'])}\n\n"
            f"About {per_line:.2f} s per sentence on this PC. The top three were also run on a second, different set.\n\n"
            f"score  time  settings ({count} lines, chrF)\n{table}")

    def vntl(self):
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            rows = download(Path.home() / ".kotobridge" / "vntl-lines.json")
            inputs = [model_input(row["prompt"]) for row in rows]
        except (OSError, ValueError, RuntimeError, requests.RequestException) as exc:
            QMessageBox.warning(self, "VNTL benchmark", f"Could not get the VNTL lines: {exc}")
            return
        finally:
            QApplication.restoreOverrideCursor()
        self.prefixes = [prefix for _, prefix in inputs]
        self.start([(source, row["expected"]) for (source, _), row in zip(inputs, rows)])

    def start(self, pairs):
        self.save()
        try:
            translator = make_translator()
        except (ValueError, RuntimeError) as exc:
            QMessageBox.warning(self, "Local model", str(exc))
            return
        self.stats = []
        self.table.setRowCount(len(pairs))
        for i, (ja, ref) in enumerate(pairs):
            for column, value in enumerate((ja, "", ref, "", "")):
                self.table.setItem(i, column, QTableWidgetItem(value))
        self.job = Job(translator, [ja for ja, _ in pairs], self)
        self.device_name = ""
        self.job.device.connect(lambda name: setattr(self, "device_name", name))
        self.job.row.connect(self.show_row)
        self.job.failed.connect(lambda message: QMessageBox.warning(self, "Model error", message))
        self.job.finished.connect(lambda: [b.setEnabled(True) for b in self.actions])
        for button in self.actions:
            button.setEnabled(button.text() == "Stop")
        self.setWindowTitle("Loading model and translating…")
        self.job.start()

    def show_row(self, i, output, seconds, tokens):
        if self.prefixes:
            output = self.prefixes[i] + output
        reference = self.table.item(i, 2).text()
        score = chrf(output, reference) if reference else None
        for column, value in ((1, output), (3, f"{seconds:.2f}"), (4, "" if score is None else f"{score:.1f}")):
            self.table.setItem(i, column, QTableWidgetItem(value))
        self.table.resizeRowsToContents()
        self.stats.append((seconds, tokens, score))
        total = sum(x[0] for x in self.stats)
        scores = [x[2] for x in self.stats if x[2] is not None]
        average = f" · avg score {sum(scores) / len(scores):.1f}" if scores else ""
        self.setWindowTitle(f"{self.device_name + ' · ' if self.device_name else ''}{len(self.stats)} lines · {total / len(self.stats):.2f} s/line · "
                            f"{sum(x[1] for x in self.stats) / max(total, 1e-9):.1f} tok/s{average}")

    def load_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Benchmark lines (Japanese and English)", "", "Benchmark files (*.tsv *.txt *.jsonl)")
        if not path:
            return
        try:
            pairs = load_pairs(path)
        except (OSError, UnicodeError, ValueError) as exc:
            QMessageBox.warning(self, "Benchmark file", str(exc))
            return
        if pairs:
            self.pairs = pairs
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
            if isinstance(self.job, TuneJob):
                self.job.cancel.set()

    def done(self, result):
        if self.job and self.job.isRunning():
            self.stop()
            QMessageBox.information(self, "Still working", "Wait for the current line to finish, then close.")
            return
        self.save()
        super().done(result)
