"""Read a GGUF header (no model load) to pick an engine and explain broken files."""
from __future__ import annotations

import mmap
import struct
from dataclasses import dataclass

_SCALARS = {0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i", 6: "<f", 7: "<?", 10: "<Q", 11: "<q", 12: "<d"}
# decoder-only architectures that cannot load without a final norm tensor
_NEEDS_OUTPUT_NORM = {"llama", "gemma", "gemma2", "gemma3", "qwen2", "qwen3"}


@dataclass
class GGUFInfo:
    architecture: str
    tensors: frozenset[str]
    has_language_tags: bool


def read_gguf(path: str) -> GGUFInfo:
    try:
        with open(path, "rb") as handle, mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ) as data:
            return _parse(data)
    except OSError as exc:
        raise RuntimeError(f"Cannot open the model file: {exc}") from exc
    except (struct.error, ValueError, IndexError, KeyError) as exc:
        raise RuntimeError("This is not a complete GGUF file. Download or convert it again.") from exc


def _parse(data) -> GGUFInfo:
    if data[:4] != b"GGUF":
        raise ValueError("bad magic")
    pos = 4

    def take(fmt):
        nonlocal pos
        value = struct.unpack_from(fmt, data, pos)[0]
        pos += struct.calcsize(fmt)
        return value

    def string():
        nonlocal pos
        size = take("<Q")
        raw = data[pos:pos + size]
        if len(raw) != size:
            raise ValueError("truncated")
        pos += size
        return raw

    def value(kind):
        nonlocal pos, tags
        if kind == 8:
            return string()
        if kind == 9:
            item, count = take("<I"), take("<Q")
            if item == 8:
                for _ in range(count):
                    if string().startswith(b"<src="):
                        tags = True
            elif item in _SCALARS:
                pos += struct.calcsize(_SCALARS[item]) * count
            else:
                for _ in range(count):
                    value(item)
            return None
        return take(_SCALARS[kind])

    tags, architecture, names = False, "", []
    take("<I")  # version
    n_tensors, n_kv = take("<Q"), take("<Q")
    for _ in range(n_kv):
        key = string()
        found = value(take("<I"))
        if key == b"general.architecture":
            architecture = found.decode("utf-8", "replace")
    for _ in range(n_tensors):
        names.append(string().decode("utf-8", "replace"))
        dims = take("<I")
        pos += 8 * dims + 4 + 8  # shape, type, offset
        if pos > len(data):
            raise ValueError("truncated")
    return GGUFInfo(architecture, frozenset(names), tags)


def engine_for(path: str) -> str:
    """Return "voxnexus" or "llama", or raise a message that says why the file cannot run."""
    info = read_gguf(path)
    if info.architecture == "t5gemma2":
        return "voxnexus"
    if info.architecture in _NEEDS_OUTPUT_NORM and "output_norm.weight" not in info.tensors:
        hint = (
            " It has translation language tags, so it was probably made from a VoxNexus-MT / T5Gemma 2 "
            "encoder-decoder model. Get VoxNexus-MT-0.6B-Q4_0.gguf from Hugging Face "
            "(voxnexusai/VoxNexus-MT-0.6B-GGUF), or re-convert your checkpoint with "
            "convert_hf_to_gguf.py from VoxNexusAI/voxnexus-mt.cpp."
        ) if info.has_language_tags else " Convert the original model again."
        raise RuntimeError(
            f"This GGUF is broken: it says it is a '{info.architecture}' model but required weights are missing "
            f"(no output_norm.weight, {len(info.tensors)} tensors). No program can run it." + hint
        )
    return "llama"
