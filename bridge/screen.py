"""Backward-compatible shim forwarding to phonehands.screen."""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from phonehands.screen import *  # noqa: E402, F401, F403
from phonehands.screen import find_window, grab, visible_windows  # noqa: E402

if __name__ == "__main__":
    if "--grab" in sys.argv:
        target = sys.argv[sys.argv.index("--grab") + 1]
        path = grab(target)
        print(f"{path}  {os.path.getsize(path)} bytes  {find_window()}")
    else:
        for hwnd, title, rect in sorted(visible_windows(), key=lambda x: -x[2][2] * x[2][3]):
            print(f"{hwnd:>8}  {rect[2]:>5}x{rect[3]:<5}  {title[:70]}")
