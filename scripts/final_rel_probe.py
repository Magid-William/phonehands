"""One clean relative-drag test with the original single-mouse descriptor.

Small absolute anchor first, then a slow horizontal drag, so the pointer cannot be
pinned against a screen edge and confuse the result.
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
            "bbox": [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())],
            "shape": "dot" if max(w, h) < 25 else "line"}


def main() -> int:
    out: dict = {}
    with ph.Board() as b:
        out["abs"] = b.info.get("abs")
        b.arm(300)
        try:
            time.sleep(1.0)
            s0 = screen.grab(os.path.join(TMP, "z0.png"))

            b.home()
            time.sleep(0.2)
            for _ in range(4):
                b.move(40, 55)
                time.sleep(0.03)
            time.sleep(0.4)
            s1 = screen.grab(os.path.join(TMP, "z1.png"))
            out["after_home_and_walk"] = new_ink(s0, s1)

            for _ in range(2):
                b.press("left")
                time.sleep(0.06)
            for _ in range(18):
                b.move(14, 0)
                time.sleep(0.06)
            for _ in range(2):
                b.release()
                time.sleep(0.06)

            time.sleep(2.0)
            s2 = screen.grab(os.path.join(TMP, "z2.png"))
            out["drag_ink"] = new_ink(s1, s2)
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
