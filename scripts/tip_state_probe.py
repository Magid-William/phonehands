"""Does iOS honour the button/tip state on the absolute report?

Move the absolute pointer between two points with `buttons = 0` and see whether
ink appears. Ink means the pointer is held down regardless of the state byte.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

import numpy as np
from PIL import Image

from phonehands import board as ph
from phonehands import screen

TITLE_BAR = 25


def new_ink(before: str, after: str, threshold: int = 45):
    a = np.asarray(Image.open(before).convert("L")).astype(np.int16)
    c = np.asarray(Image.open(after).convert("L")).astype(np.int16)
    d = c - a
    d[:70, :] = 0
    ys, xs = np.nonzero(d > threshold)
    if xs.size < 15:
        return None
    return {"px": int(xs.size), "x": [int(xs.min()), int(xs.max())], "y": [int(ys.min()), int(ys.max())]}


def main() -> int:
    work = tempfile.mkdtemp(prefix="ph-tips-")
    out: dict = {}
    try:
        with ph.Board() as b:
            b.arm(120)
            try:
                b.abs_move(0, 0)
                time.sleep(1.2)
                a = screen.grab(os.path.join(work, "a.png"))

                # Two moves, explicitly no buttons pressed, 300 ms apart.
                b.abs_move(3000, 5000, buttons=0)
                time.sleep(0.30)
                b.abs_move(7000, 5000, buttons=0)
                time.sleep(2.0)
                c = screen.grab(os.path.join(work, "c.png"))

                out["moved_while_released"] = new_ink(a, c)
                out["interpretation"] = (
                    "INK appeared: iOS ignores the button state and treats the absolute "
                    "pointer as an always-down touch"
                    if out["moved_while_released"]
                    else "no ink: the button state is honoured, moves stay moves"
                )
            finally:
                try:
                    b.disarm()
                except Exception:
                    pass
    finally:
        shutil.rmtree(work, ignore_errors=True)

    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
