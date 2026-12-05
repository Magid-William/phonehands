"""Numeric verification of absolute taps using *new* ink only.

The canvas already carries older marks, so everything is measured as a diff
against a settled "before" frame. New ink must appear near each requested point
and nowhere along the straight paths between them.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

import numpy as np
from PIL import Image

from phonehands import board as ph
from phonehands import screen

TITLE_BAR = 25
OUT = r"C:\Users\MW\AppData\Local\Temp\opencode\abs_verify.png"

# Three points down a clear column on the right-hand side, expressed as
# fractions of the phone screen. Collinear on purpose: a latched drag would draw
# an unmistakable vertical line through them.
#
# Jittered per run: tapping the exact same spot twice leaves no *new* ink, which
# would silently invalidate the measurement.
_J = (int(time.time()) % 7) * 0.012
POINTS = [(0.85, 0.28 + _J), (0.85, 0.44 + _J), (0.85, 0.60 + _J)]


def main() -> int:
    calib = ph.load_calib()
    sw, sh = float(calib["screen_w"]), float(calib["screen_h"])
    work = tempfile.mkdtemp(prefix="ph-verify-")

    with ph.Board() as b:
        b.arm(180)
        try:
            time.sleep(1.5)
            before = screen.grab(os.path.join(work, "before.png"))
            for fx, fy in POINTS:
                b.abs_tap(int(fx * 10000), int(fy * 10000))
                time.sleep(1.5)
            time.sleep(2.0)
            after = screen.grab(OUT)
        finally:
            try:
                b.disarm()
            except Exception:
                pass

    a = np.asarray(Image.open(before).convert("L")).astype(np.int16)
    c = np.asarray(Image.open(after).convert("L")).astype(np.int16)
    d = c - a
    d[:70, :] = 0
    new_ink = d > 45
    h, w = new_ink.shape
    sx = w / sw
    sy = (h - TITLE_BAR) / sh

    ys, xs = np.mgrid[0:h, 0:w]
    expected = [(fx * sw * sx, fy * sh * sy + TITLE_BAR) for fx, fy in POINTS]

    targets = []
    for (fx, fy), (ex, ey) in zip(POINTS, expected):
        disc = np.hypot(xs - ex, ys - ey) <= 14
        targets.append(
            {
                "asked_points": [round(fx * sw, 1), round(fy * sh, 1)],
                "expected_px": [round(ex, 1), round(ey, 1)],
                "new_ink_near_target": int((new_ink & disc).sum()),
            }
        )

    # anything new outside the three discs is an unwanted stroke
    anywhere = new_ink.copy()
    for ex, ey in expected:
        anywhere &= np.hypot(xs - ex, ys - ey) > 16
    stray = int(anywhere.sum())

    verdict = (
        "exact: a dot at every requested point, no stray ink"
        if all(t["new_ink_near_target"] >= 8 for t in targets) and stray < 60
        else f"needs work: stray ink pixels = {stray}"
    )
    print(
        json.dumps(
            {
                "abs": b.info.get("abs"),
                "targets": targets,
                "stray_ink_px": stray,
                "verdict": verdict,
                "screenshot": OUT,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
