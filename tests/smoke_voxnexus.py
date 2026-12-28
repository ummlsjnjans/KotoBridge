"""CI smoke test: load a tiny random model through the app's binding. usage: smoke_voxnexus.py tiny.gguf"""
import sys

from kotobridge.gguf_info import engine_for
from kotobridge.voxnexus import VoxNexusTranslator

assert engine_for(sys.argv[1]) == "voxnexus"
translator = VoxNexusTranslator(sys.argv[1])
try:
    translator.translate(["hello"], "EN", "ZH")
except ValueError:
    pass  # random weights never stop before the output limit
assert translator.tokens > 0
print("VoxNexus engine OK:", translator.tokens, "tokens")
