"""Clear the canvas with paced undo taps, then tap three safe points.

Both images are kept so the result can be judged by eye, not just by a metric.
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
UNDO = (6415, 815)          # the circular arrow, in normalized coordinates
TARGETS = [(1500, 3500), (3500, 5500), (6000, 3500)]


def paced_tap(b, nx, ny, pre=0.12, press=0.13, release=0.13, tail=0.06):
    b.abs_move(nx, ny, buttons=0)
    time.sleep(pre)
    b.abs_move(nx, ny, buttons=1)
    time.sleep(press)
    b.abs_move(nx, ny, buttons=0)
    time.sleep(release)
    b.abs_move(nx, ny, buttons=0)
    time.sleep(tail)


def main() -> int:
    with ph.Board() as b:
        b.arm(600)
        try:
            for _ in range(12):
                paced_tap(b, *UNDO)
                time.sleep(0.45)
            time.sleep(1.5)
            blank = screen.grab(os.path.join(TMP, "canvas_blank.png"))

            for nx, ny in TARGETS:
                paced_tap(b, nx, ny)
                time.sleep(1.6)
            time.sleep(1.5)
            result = screen.grab(os.path.join(TMP, "canvas_taps.png"))
        finally:
            try:
                b.disarm()
            except Exception:
                pass

    print(json.dumps({"blank": blank, "taps": result, "targets": TARGETS}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
