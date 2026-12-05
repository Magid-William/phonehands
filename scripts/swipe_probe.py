"""Does the absolute swipe primitive actually drag? Draw, then look.

Compares a paced absolute drag with a relative drag on the same canvas.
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
        return None
    return {
        "px": int(xs.size),
        "bbox": [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())],
        "w": int(xs.max() - xs.min()) + 1,
        "h": int(ys.max() - ys.min()) + 1,
    }


def main() -> int:
    out = {}
    with ph.Board() as b:
        b.arm(300)
        try:
            time.sleep(1.2)
            a = screen.grab(os.path.join(TMP, "sw0.png"))

            t0 = time.time()
            b.abs_swipe(3000, 6600, 7000, 6600, ms=400)
            out["abs_swipe_seconds"] = round(time.time() - t0, 2)
            time.sleep(1.8)
            s1 = screen.grab(os.path.join(TMP, "sw1.png"))
            out["abs_swipe_ink"] = new_ink(a, s1)

            t0 = time.time()
            # relative drag: press, move, release via the firmware gesture
            b.home()
            b.move_stepped(150, 120)
            b.swipe(300, 0, ms=400)
            out["rel_swipe_seconds"] = round(time.time() - t0, 2)
            time.sleep(1.8)
            s2 = screen.grab(os.path.join(TMP, "sw2.png"))
            out["rel_swipe_ink"] = new_ink(s1, s2)

            out["shots"] = [os.path.join(TMP, "sw0.png"), s1, s2]
        finally:
            try:
                b.disarm()
            except Exception:
                pass
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
