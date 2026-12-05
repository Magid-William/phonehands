"""Focused test: absolute position, then a paced relative drag.

Start at the exact centre of the canvas, drag right by a known number of HID
units, and check that the new ink is a horizontal line beginning at that point.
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
START = (5000, 4800)          # normalized, centre-ish
DX, DY = 400, 0               # relative HID units for the drag


def new_ink(before, after, threshold=45):
    a = np.asarray(Image.open(before).convert("L")).astype(np.int16)
    c = np.asarray(Image.open(after).convert("L")).astype(np.int16)
    d = c - a
    d[:70, :] = 0
    ys, xs = np.nonzero(d > threshold)
    if xs.size < 10:
        return {"px": 0, "shape": "nothing"}
    return {
        "px": int(xs.size),
        "bbox": [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())],
        "w": int(xs.max() - xs.min()) + 1,
        "h": int(ys.max() - ys.min()) + 1,
        "shape": "dot" if max(xs.max() - xs.min(), ys.max() - ys.min()) < 25 else "line",
    }


def main() -> int:
    out: dict = {}
    with ph.Board() as b:
        b.arm(300)
        try:
            time.sleep(1.2)
            before = screen.grab(os.path.join(TMP, "r0.png"))

            b.abs_move(*START, buttons=0)
            time.sleep(0.20)
            b.press("left")
            time.sleep(0.12)
            steps = 10
            for _ in range(steps):
                b.move(int(DX / steps), int(DY / steps))
                time.sleep(0.045)
            b.release()
            time.sleep(0.08)
            b.release()

            time.sleep(2.0)
            after = screen.grab(os.path.join(TMP, "r1.png"))
            out["drag"] = new_ink(before, after)
            out["expected_start_px"] = [round(START[0] / 10000 * 414 * 1.2126, 1),
                                        round(START[1] / 10000 * 896 * 1.192 + 25, 1)]
        finally:
            try:
                b.disarm()
            except Exception:
                pass
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
