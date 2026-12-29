import os
import sys

from kotobridge.ui import launch


def selftest(path: str) -> int:
    """Used by the build to prove that the packaged app can load and run a model."""
    import multiprocessing  # noqa: F401
    import socket  # noqa: F401

    import llama_cpp  # noqa: F401
    from PySide6.QtWidgets import QApplication

    from kotobridge.ct2 import CT2Translator
    from kotobridge.engines.native_engine import _host_executable
    from kotobridge.gguf_info import engine_for
    from kotobridge.ui import MainWindow
    from kotobridge.voxnexus import VoxNexusTranslator

    app = QApplication.instance() or QApplication([])
    MainWindow().close()
    app.processEvents()
    _host_executable()  # raises if the game-format engine was not bundled
    ct2 = CT2Translator(os.path.join(os.path.dirname(path), "tiny_ct2"))
    try:
        ct2.translate(["hello"], "EN", "ZH")
    except ValueError:
        pass
    if not ct2.tokens:
        return 1
    assert engine_for(path) == "voxnexus"
    translator = VoxNexusTranslator(path, -1)
    try:
        translator.translate(["hello"], "EN", "ZH")
    except ValueError:
        pass  # the test model has random weights and never stops early
    return 0 if translator.tokens else 1


def main() -> None:
    if len(sys.argv) == 3 and sys.argv[1] == "--selftest":
        sys.exit(selftest(sys.argv[2]))
    launch()


if __name__ == "__main__":
    main()
