"""VoxNexus-MT (T5Gemma 2 encoder-decoder) models through libvoxnexus-mt, in-process."""
from __future__ import annotations

import ctypes as C
import os
import re
import sys
import threading
from pathlib import Path

_lock = threading.Lock()
_library = None
_loaded: tuple | None = None  # (key, context pointer)
_INPUT_TOO_LONG, _LANGUAGE = 5, 4


class _Params(C.Structure):
    _fields_ = [("n_threads", C.c_int32), ("n_threads_batch", C.c_int32), ("n_gpu_layers", C.c_int32),
                ("max_input_tokens", C.c_int32), ("max_output_tokens", C.c_int32),
                ("repetition_penalty", C.c_float), ("use_mmap", C.c_bool), ("poll", C.c_int32)]


class _Result(C.Structure):
    _fields_ = [("text", C.c_void_p), ("n_input_tokens", C.c_int32), ("n_output_tokens", C.c_int32),
                ("truncated", C.c_bool), ("t_encode_ms", C.c_double), ("t_first_token_ms", C.c_double),
                ("t_decode_ms", C.c_double), ("t_total_ms", C.c_double)]


def library_path() -> Path | None:
    name = {"win32": "kotovox.dll", "darwin": "libkotovox.dylib"}.get(sys.platform, "libvoxnexus-mt.so")
    folders = [os.environ.get("KOTOBRIDGE_VOXNEXUS_DIR"), Path(__file__).parent / "engine_voxnexus",
               Path(sys.executable).parent / "engine_voxnexus"]
    for folder in filter(None, folders):
        for candidate in (Path(folder) / name, Path(folder) / "libkotovox.so", Path(folder) / "lib" / name):
            if candidate.is_file():
                return candidate.resolve()
    return None


def _load_library():
    global _library
    if _library is None:
        path = library_path()
        if path is None:
            raise RuntimeError(
                "The VoxNexus engine is not installed. Use the KotoBridge Windows build, or run "
                "scripts/build_voxnexus.py, or set KOTOBRIDGE_VOXNEXUS_DIR to an unpacked voxnexus-mt.cpp release."
            )
        lib = C.CDLL(str(path))
        lib.voxnexus_mt_default_params.restype = _Params
        lib.voxnexus_mt_init.argtypes = [C.c_char_p, C.POINTER(_Params), C.POINTER(C.c_void_p)]
        lib.voxnexus_mt_translate.argtypes = [C.c_void_p, C.c_char_p, C.c_char_p, C.c_char_p, C.POINTER(_Result)]
        lib.voxnexus_mt_free.argtypes = [C.c_void_p]
        lib.voxnexus_mt_result_free.argtypes = [C.POINTER(_Result)]
        lib.voxnexus_mt_last_error.restype = C.c_char_p
        _library = lib
    return _library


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


class VoxNexusTranslator:
    max_batch_size = 1
    skip_bad_lines = True
    line_based = True
    segment_placeholders = True  # a small MT model cannot copy mask tokens reliably

    def __init__(self, path: str, gpu_layers: int = 0, threads: int = 0):
        self.path, self.gpu_layers, self.threads = path, gpu_layers, threads
        self.tokens = 0

    @property
    def cache_id(self) -> str:
        stat = os.stat(self.path)
        return f"voxnexus:{self.path}:{stat.st_size}:{stat.st_mtime_ns}"

    def load(self):
        global _loaded
        key = (self.path, self.gpu_layers, self.threads)
        with _lock:
            if _loaded is None or _loaded[0] != key:
                lib = _load_library()
                if _loaded is not None:
                    lib.voxnexus_mt_free(_loaded[1])
                    _loaded = None
                params = lib.voxnexus_mt_default_params()
                params.n_gpu_layers = self.gpu_layers
                params.n_threads = params.n_threads_batch = self.threads
                context = C.c_void_p()
                if lib.voxnexus_mt_init(self.path.encode("utf-8"), C.byref(params), C.byref(context)):
                    raise RuntimeError(f"VoxNexus could not load the model: {_error(lib)}")
                _loaded = (key, context)
            return _library, _loaded[1]

    def _one(self, text: str, source: str, target: str) -> str:
        lib, context = self.load()
        result = _Result()
        with _lock:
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
                truncated, self.tokens = result.truncated, self.tokens + result.n_output_tokens
            finally:
                lib.voxnexus_mt_result_free(C.byref(result))
        if truncated or not output:
            raise ValueError("The model returned an empty or cut-off translation.")
        return output

    def translate(self, texts, source_language, target_language):
        return [self._one(text, source_language, target_language) for text in texts]

    def translate_with_context(self, texts, contexts, source_language, target_language, glossary=None, style_notes=""):
        # This is a sentence-level MT model: it takes no instructions, so glossary names are substituted in the source.
        output = []
        for text in texts:
            for term, replacement in sorted((glossary or {}).items(), key=lambda item: -len(item[0])):
                text = text.replace(term, replacement)
            output.append(self._one(text, source_language, target_language))
        return output
