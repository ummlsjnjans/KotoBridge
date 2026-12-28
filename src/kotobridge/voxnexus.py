"""VoxNexus-MT (T5Gemma 2 encoder-decoder) models through libvoxnexus-mt, in-process."""
from __future__ import annotations

import ctypes as C
import os
import queue
import re
import sys
import threading
from pathlib import Path

from kotobridge.placeholders import PROTECTED_RE

_lock = threading.Lock()
_libraries: dict = {}
_loaded: tuple | None = None  # (key, library, queue of contexts)
_INPUT_TOO_LONG, _LANGUAGE = 5, 4


class _Params(C.Structure):
    _fields_ = [("n_threads", C.c_int32), ("n_threads_batch", C.c_int32), ("n_gpu_layers", C.c_int32),
                ("max_input_tokens", C.c_int32), ("max_output_tokens", C.c_int32),
                ("repetition_penalty", C.c_float), ("use_mmap", C.c_bool), ("poll", C.c_int32)]


class _Result(C.Structure):
    _fields_ = [("text", C.c_void_p), ("n_input_tokens", C.c_int32), ("n_output_tokens", C.c_int32),
                ("truncated", C.c_bool), ("t_encode_ms", C.c_double), ("t_first_token_ms", C.c_double),
                ("t_decode_ms", C.c_double), ("t_total_ms", C.c_double)]


def library_path(vulkan: bool = False) -> Path | None:
    stem = "kotovox-vulkan" if vulkan else "kotovox"
    names = [{"win32": f"{stem}.dll", "darwin": f"lib{stem}.dylib"}.get(sys.platform, f"lib{stem}.so")]
    if not vulkan and sys.platform.startswith("linux"):
        names.append("libvoxnexus-mt.so")  # an unpacked upstream release
    folders = [os.environ.get("KOTOBRIDGE_VOXNEXUS_DIR"), Path(__file__).parent / "engine_voxnexus",
               Path(sys.executable).parent / "engine_voxnexus"]
    for folder in filter(None, folders):
        for name in names:
            for candidate in (Path(folder) / name, Path(folder) / "lib" / name):
                if candidate.is_file():
                    return candidate.resolve()
    return None


def _load_library(vulkan: bool):
    if vulkan not in _libraries:
        path = library_path(vulkan)
        if path is None:
            raise OSError("engine library not found")
        lib = C.CDLL(str(path))  # OSError when the PC has no Vulkan driver
        lib.voxnexus_mt_default_params.restype = _Params
        lib.voxnexus_mt_init.argtypes = [C.c_char_p, C.POINTER(_Params), C.POINTER(C.c_void_p)]
        lib.voxnexus_mt_translate.argtypes = [C.c_void_p, C.c_char_p, C.c_char_p, C.c_char_p, C.POINTER(_Result)]
        lib.voxnexus_mt_free.argtypes = [C.c_void_p]
        lib.voxnexus_mt_result_free.argtypes = [C.POINTER(_Result)]
        lib.voxnexus_mt_last_error.restype = C.c_char_p
        _libraries[vulkan] = lib
    return _libraries[vulkan]


def _error(lib) -> str:
    return lib.voxnexus_mt_last_error().decode("utf-8", "replace")


def language_code(code: str, text: str) -> str:
    code = code.split("-")[0].lower()
    if code != "auto":
        return code
    for language, pattern in (("ja", r"[\u3040-\u30ff]"), ("ko", r"[\uac00-\ud7a3]"), ("zh", r"[\u4e00-\u9fff]")):
        if re.search(pattern, text):
            return language
    return "en"


def parallel_workers(cpus: int) -> int:
    """How many lines to translate at once: a small model gains little from more than about 4 threads."""
    return max(1, min(4, cpus // 4))


class VoxNexusTranslator:
    max_batch_size = 1
    skip_bad_lines = True
    line_based = True
    segment_placeholders = True  # a small MT model cannot copy mask tokens reliably

    def __init__(self, path: str, gpu_layers: int = 0, workers: int = 0, use_context: bool = False):
        self.path, self.gpu_layers, self.uses_context = path, gpu_layers, use_context
        self.requested_workers = workers
        self.workers = workers or parallel_workers(os.cpu_count() or 1)
        self.device = "CPU"
        self.tokens = 0
        self._count_lock = threading.Lock()

    @property
    def cache_id(self) -> str:
        stat = os.stat(self.path)
        return f"voxnexus:{self.path}:{stat.st_size}:{stat.st_mtime_ns}:{'context' if self.uses_context else 'line'}"

    def _open(self, lib, gpu_layers: int, workers: int):
        threads = 0 if workers == 1 else max(1, (os.cpu_count() or 2) // 2 // workers)
        contexts = queue.Queue()
        for _ in range(workers):
            params = lib.voxnexus_mt_default_params()
            params.n_gpu_layers = gpu_layers
            params.n_threads = params.n_threads_batch = threads
            context = C.c_void_p()
            if lib.voxnexus_mt_init(self.path.encode("utf-8"), C.byref(params), C.byref(context)):
                message = _error(lib)
                while not contexts.empty():
                    lib.voxnexus_mt_free(contexts.get())
                raise RuntimeError(f"VoxNexus could not load the model: {message}")
            contexts.put(context)
        return contexts

    def load(self):
        """Load once per setting. A GPU that cannot be used falls back to the CPU."""
        global _loaded
        key = (self.path, self.gpu_layers, self.requested_workers)
        with _lock:
            if _loaded is None or _loaded[0] != key:
                if _loaded is not None:
                    _, old, contexts, _ = _loaded
                    while not contexts.empty():
                        old.voxnexus_mt_free(contexts.get())
                    _loaded = None
                if self.gpu_layers and library_path(vulkan=True):
                    try:
                        lib = _load_library(True)
                        if not lib.kotovox_gpu_count():
                            raise OSError("no usable GPU")
                        _loaded = (key, lib, self._open(lib, self.gpu_layers, 1), "GPU (Vulkan)")
                    except (OSError, RuntimeError):
                        _loaded = None
                if _loaded is None:
                    try:
                        lib = _load_library(False)
                    except OSError as exc:
                        raise RuntimeError(
                            "The VoxNexus engine is not installed. Use the KotoBridge Windows build, or run "
                            "scripts/build_voxnexus.py, or set KOTOBRIDGE_VOXNEXUS_DIR to an unpacked release."
                        ) from exc
                    _loaded = (key, lib, self._open(lib, 0, self.workers), "CPU")
            _, lib, contexts, self.device = _loaded
            if self.device != "CPU":
                self.workers = 1
            return lib, contexts

    def _one(self, text: str, source: str, target: str) -> str:
        lib, contexts = self.load()
        result = _Result()
        context = contexts.get()
        try:
            status = lib.voxnexus_mt_translate(
                context, text.encode("utf-8"), language_code(source, text).encode(),
                language_code(target, text).encode(), C.byref(result))
            if status:
                message = _error(lib)
                if status == _INPUT_TOO_LONG:
                    raise ValueError(message)
                if status == _LANGUAGE:
                    raise RuntimeError(message)
                raise RuntimeError(f"VoxNexus translation failed: {message}")
            try:
                output = C.string_at(result.text).decode("utf-8", "replace").strip()
                truncated = result.truncated
                with self._count_lock:
                    self.tokens += result.n_output_tokens
            finally:
                lib.voxnexus_mt_result_free(C.byref(result))
        finally:
            contexts.put(context)
        if truncated or not output:
            raise ValueError("The model returned an empty or cut-off translation.")
        return output

    def translate(self, texts, source_language, target_language):
        return [self._one(text, source_language, target_language) for text in texts]

    def _with_previous(self, previous: str, text: str, source: str, target: str) -> str:
        """Translate two lines together and keep the second; fall back to the line alone."""
        if previous and "\n" not in text:
            try:
                lines = [line.strip() for line in self._one(f"{previous}\n{text}", source, target).split("\n")]
                lines = [line for line in lines if line]
                if len(lines) == 2:
                    return lines[1]
            except ValueError:
                pass
        return self._one(text, source, target)

    def translate_with_context(self, texts, contexts, source_language, target_language, glossary=None, style_notes=""):
        # This is a sentence-level MT model: it takes no instructions, so glossary names are substituted in the source.
        terms = sorted((glossary or {}).items(), key=lambda item: -len(item[0]))

        def substitute(value):
            for term, replacement in terms:
                value = value.replace(term, replacement)
            return value

        output = []
        for text, context in zip(texts, contexts):
            before = [line[8:] for line in context.split("\n") if line.startswith("Before: ")]
            previous = substitute(PROTECTED_RE.sub("", before[-1]).strip()) if self.uses_context and before else ""
            output.append(self._with_previous(previous, substitute(text), source_language, target_language))
        return output
