"""Build the VoxNexus engine into src/kotobridge/voxnexus/. Needs git, CMake 3.24+ and a C++ compiler."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TAG = "v0.1.3"
SOURCE, BUILD = ROOT / "build" / "voxnexus-src", ROOT / "build" / "voxnexus"
OUTPUT = ROOT / "src" / "kotobridge" / "engine_voxnexus"


def run(*command):
    subprocess.run([str(part) for part in command], check=True)


def main():
    if not SOURCE.exists():
        run("git", "clone", "--depth", "1", "--branch", TAG, "https://github.com/VoxNexusAI/voxnexus-mt.cpp", SOURCE)
    run("cmake", "-S", ROOT / "native" / "voxnexus", "-B", BUILD, "-DCMAKE_BUILD_TYPE=Release",
        f"-DVOXNEXUS_SOURCE={SOURCE.as_posix()}")
    run("cmake", "--build", BUILD, "--config", "Release", "--target", "kotovox", "--parallel")
    names = {"win32": "kotovox.dll", "darwin": "libkotovox.dylib"}
    name = names.get(sys.platform, "libkotovox.so")
    built = next((path for path in BUILD.rglob(name)), None)
    if built is None:
        raise SystemExit(f"Build finished but {name} was not found.")
    OUTPUT.mkdir(exist_ok=True)
    shutil.copy2(built, OUTPUT / name)
    shutil.copy2(SOURCE / "LICENSE", OUTPUT / "LICENSE-voxnexus-mt.txt")
    print(f"Installed {OUTPUT / name}")


if __name__ == "__main__":
    main()
