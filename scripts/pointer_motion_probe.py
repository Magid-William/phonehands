"""While the button is held, does the iOS pointer actually move?

Press, move a long distance, and screenshot WITHOUT releasing. The AssistiveTouch
pointer is faint but visible. If the pointer moved and no ink appeared, iOS is
ignoring the gesture (a phone setting). If the pointer did not move, the HID
move reports themselves are being dropped while a button is down.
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


def bright_spot(path, exclude_ink=True):
    """Locate the soft grey pointer: mid-grey blobs, not the white ink."""
    img = np.asarray(Image.open(path).convert("L")).astype(np.int16)
    h, w = img.shape
    band = (img > 90) & (img < 200)
    band[:70, :] = False
    band[:, :12] = False
    band[:, -12:] = False
    ys, xs = np.nonzero(band)
    if xs.size < 8:
        return None
    # densest 24x24 neighbourhood
    from collections import Counter

    buckets = Counter(((int(x) // 24, int(y) // 24) for x, y in zip(xs, ys)))
    (bx, by), count = buckets.most_common(1)[0]
    if count < 10:
        return None
    sel = [(x, y) for x, y in zip(xs, ys) if x // 24 == bx and y // 24 == by]
    return [round(sum(p[0] for p in sel) / len(sel), 1),
            round(sum(p[1] for p in sel) / len(sel), 1), count]


def main() -> int:
    out: dict = {}
    with ph.Board() as b:
        b.arm(400)
        try:
            b.home()
            for _ in range(8):
                b.move(35, 45)
                time.sleep(0.02)
            time.sleep(1.2)
            p_before = screen.grab(os.path.join(TMP, "m0.png"))
            out["pointer_before"] = bright_spot(p_before)

            for _ in range(3):
                b.press("left")
                time.sleep(0.05)
            for _ in range(20):
                b.move(12, 0)
                time.sleep(0.06)
            time.sleep(1.6)
            p_held = screen.grab(os.path.join(TMP, "m1.png"))
            out["pointer_while_held"] = bright_spot(p_held)

            for _ in range(3):
                b.release()
                time.sleep(0.05)
            time.sleep(1.4)
            p_after = screen.grab(os.path.join(TMP, "m2.png"))
            out["pointer_after"] = bright_spot(p_after)
            out["shots"] = [p_before, p_held, p_after]
        finally:
            try:
                b.disarm()
            except Exception:
                pass
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
