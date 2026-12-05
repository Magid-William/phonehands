"""Can we drag by positioning absolutely and moving relatively?

Hypothesis from the evidence: iOS draws with *relative* motion while a button is
held, and treats the absolute collection as click-at-position only. If so, a
paced relative drag starting from an absolutely-positioned pointer should draw.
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
        "shape": "dot" if max(xs.max() - xs.min(), ys.max() - ys.min()) < 25 else "line",
    }


def paced_click(b):
    b.press("left")
    time.sleep(0.12)
    b.release()
    time.sleep(0.06)
    b.release()


def paced_rel_drag(b, dx, dy, steps=10, step_delay=0.04):
    b.press("left")
    time.sleep(0.10)
    sx = dx / steps
    sy = dy / steps
    for i in range(steps):
        b.move(int(round(sx)), int(round(sy)))
        time.sleep(step_delay)
    b.release()
    time.sleep(0.06)
    b.release()


def main() -> int:
    out: dict = {}
    with ph.Board() as b:
        b.arm(300)
        try:
            time.sleep(1.2)
            a = screen.grab(os.path.join(TMP, "h0.png"))

            # 1) absolute position + paced relative click
            b.abs_move(2500, 4000, 0)
            time.sleep(0.20)
            paced_click(b)
            time.sleep(1.6)
            s1 = screen.grab(os.path.join(TMP, "h1.png"))
            out["abs_then_rel_click"] = new_ink(a, s1)

            # 2) absolute position + paced relative drag
            b.abs_move(2500, 6000, 0)
            time.sleep(0.20)
            paced_rel_drag(b, 260, 0)
            time.sleep(1.8)
            s2 = screen.grab(os.path.join(TMP, "h2.png"))
            out["abs_then_rel_drag"] = new_ink(s1, s2)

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
