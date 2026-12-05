"""Three paced absolute taps in a clear area, for visual inspection."""

from __future__ import annotations

import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from phonehands import board as ph
from phonehands import screen

# Fractions of the phone screen, chosen to sit in the empty left/bottom area and
# far from each other, so a stuck drag would be obvious as a line.
POINTS = [(1500, 6200), (3000, 7200), (3800, 6200)]

OUT = r"C:\Users\MW\AppData\Local\Temp\opencode\taps_clean.png"


def paced_tap(b, x, y):
    b.abs_move(x, y, buttons=0)
    time.sleep(0.10)
    b.abs_move(x, y, buttons=1)
    time.sleep(0.12)
    b.abs_move(x, y, buttons=0)
    time.sleep(0.12)
    b.abs_move(x, y, buttons=0)
    time.sleep(0.06)


def main() -> int:
    with ph.Board() as b:
        b.arm(180)
        try:
            for nx, ny in POINTS:
                paced_tap(b, nx, ny)
                time.sleep(1.4)
            time.sleep(1.2)
            path = screen.grab(OUT)
        finally:
            try:
                b.disarm()
            except Exception:
                pass
    print(json.dumps({"points_normalized": POINTS, "screenshot": path}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
