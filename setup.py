"""Build hook: ship the CircuitPython firmware inside the wheel.

The firmware must live at the repository root (so `phonehands flash` works from a
clone and the bundle is easy to find), but an installed package needs its own
copy or `phonehands flash` cannot work from `pip install`. Copying into the build
tree keeps the source layout clean and makes wheels self-contained.
"""

from __future__ import annotations

import pathlib
import shutil

from setuptools import setup
from setuptools.command.build_py import build_py as _build_py

ROOT = pathlib.Path(__file__).parent


class build_py(_build_py):  # noqa: N801 - setuptools naming
    def run(self) -> None:
        super().run()
        src = ROOT / "firmware"
        if not src.is_dir():
            return
        dst = pathlib.Path(self.build_lib) / "phonehands" / "_firmware"
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(
            src,
            dst,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.mpy", "settings.toml"),
        )
        # settings.example.toml is documentation; settings.toml would be a stale default
        print(f"phonehands: embedded firmware from {src} -> {dst}")


setup(cmdclass={"build_py": build_py})
