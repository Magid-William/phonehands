"""Split the question: is the canvas live, and specifically do drags work?

1. A paced absolute tap  -> if a dot appears, the app is accepting input.
2. A slow relative drag  -> if nothing appears, dragging is broken rather than
   the whole input path.
"""

from __future__ import annotations

import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

import numpy as np
from PIL import Image

from phonehands import board as ph
from phonehands import screen

TMP = r"C:\Users\MW\AppData\Local\Temp\opencode"


def new_ink(before, after, threshold=45):
    a = np.asarray(Image.open(before).convert("L")).astype(np.int16)
    c = np.asarray(Image.open(after).convert("L")).astype(np.int16)
    d = c - a
    d[:70, :] = 0
    ys, xs = np.nonzero(d > threshold)
    if xs.size < 10:
        return {"px": 0, "shape": "nothing"}
    w = int(xs.max() - xs.min()) + 1
    h = int(ys.max() - ys.min()) + 1
    return {"px": int(xs.size), "w": w, "h": h,
            "shape": "dot" if max(w, h) < 25 else "line"}


def main() -> int:
    out: dict = {}
    with ph.Board() as b:
        b.arm(400)
        try:
            time.sleep(1.2)
            s0 = screen.grab(os.path.join(TMP, "q0.png"))

            b.abs_tap(5000, 5200)
            time.sleep(2.0)
            s1 = screen.grab(os.path.join(TMP, "q1.png"))
            out["abs_tap"] = new_ink(s0, s1)

            # slow relative drag well inside the canvas
            b.home()
            for _ in range(8):
                b.move(35, 45)
                time.sleep(0.02)
            time.sleep(0.4)
            for _ in range(3):
                b.press("left")
                time.sleep(0.05)
            for _ in range(24):
                b.move(9, 0)
                time.sleep(0.07)
            for _ in range(3):
                b.release()
                time.sleep(0.05)
            time.sleep(2.2)
            s2 = screen.grab(os.path.join(TMP, "q2.png"))
            out["rel_drag"] = new_ink(s1, s2)

            out["shots"] = [s1, s2]
        finally:
            try:
                b.disarm()
            except Exception:
                pass
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
