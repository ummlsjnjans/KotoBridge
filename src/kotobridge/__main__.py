import sys

from kotobridge.ui import launch


def selftest(path: str) -> int:
    """Used by the build to prove that the packaged app can load and run a model."""
    from kotobridge.gguf_info import engine_for
    from kotobridge.voxnexus import VoxNexusTranslator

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
