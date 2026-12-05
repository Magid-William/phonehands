"""Six absolute taps in a clean column, with redundant releases.

If every mark is a dot, the recipe is reliable and can be baked into the bridge.
A line between two dots means a release was still lost.
"""

from __future__ import annotations

import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from phonehands import board as ph
from phonehands import screen

TMP = r"C:\Users\MW\AppData\Local\Temp\opencode"
OUT = os.path.join(TMP, "column_taps.png")

X = 1200                                   # normalized x, clear of existing ink
YS = [2500, 3500, 4500, 5500, 6500, 7500]


def robust_tap(b, nx, ny, releases=4):
    # make sure the button is up before moving: repeats survive a lost report
    for _ in range(releases):
        b.abs_move(nx, ny, buttons=0)
        time.sleep(0.05)
    time.sleep(0.06)
    b.abs_move(nx, ny, buttons=1)
    time.sleep(0.14)
    for _ in range(releases):
        b.abs_move(nx, ny, buttons=0)
        time.sleep(0.07)


def main() -> int:
    with ph.Board() as b:
        b.arm(300)
        try:
            for ny in YS:
                robust_tap(b, X, ny)
                time.sleep(1.2)
            time.sleep(1.6)
            path = screen.grab(OUT)
        finally:
            try:
                b.disarm()
            except Exception:
                pass
    print(json.dumps({"x_normalized": X, "y_normalized": YS, "screenshot": path}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
