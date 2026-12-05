"""Are relative press/release also being dropped?

Send the button-down report three times (with gaps), drag, then release three
times. If a line appears where a single press produced nothing, then every HID
state transition needs redundancy, not just the absolute ones.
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
    return {
        "px": int(xs.size),
        "bbox": [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())],
        "w": w,
        "h": h,
        "shape": "dot" if max(w, h) < 25 else "line",
    }


def main() -> int:
    out: dict = {}
    with ph.Board() as b:
        b.arm(400)
        try:
            time.sleep(1.2)
            before = screen.grab(os.path.join(TMP, "p0.png"))

            # start from a known corner, walk in with relative moves
            b.home()
            for _ in range(6):
                b.move(40, 40)
                time.sleep(0.02)
            time.sleep(0.3)

            # redundant press
            for _ in range(3):
                b.press("left")
                time.sleep(0.06)
            time.sleep(0.05)

            for _ in range(10):
                b.move(35, 0)
                time.sleep(0.045)

            for _ in range(3):
                b.release()
                time.sleep(0.06)

            time.sleep(2.0)
            after = screen.grab(os.path.join(TMP, "p1.png"))
            out["redundant_press_drag"] = new_ink(before, after)
        finally:
            try:
                b.disarm()
            except Exception:
                pass
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
