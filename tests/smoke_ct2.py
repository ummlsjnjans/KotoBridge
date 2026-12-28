"""CI smoke test of the CTranslate2 engine. usage: smoke_ct2.py FOLDER"""
import sys

from kotobridge.ct2 import CT2Translator

translator = CT2Translator(sys.argv[1])
try:
    translator.translate(["hello"], "EN", "ZH")
except ValueError:
    pass  # random weights never stop before the output limit
assert translator.tokens > 0
print("CTranslate2 engine OK:", translator.tokens, "tokens on", translator.device)
