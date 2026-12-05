"""Measure the absolute-pointer mapping end to end.

Taps known normalized coordinates on a canvas that leaves ink, then finds where
the ink actually landed. No Windows pointer involved: this is the firmware's
Report ID 4 path only, so the numbers describe what iOS does with it.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

import numpy as np
from PIL import Image

from phonehands import board as ph
from phonehands import screen

TITLE_BAR = 25
SETTLE = 1.9


def centroid_of_new_ink(before: str, after: str, threshold: int = 45):
    a = np.asarray(Image.open(before).convert("L")).astype(np.int16)
    c = np.asarray(Image.open(after).convert("L")).astype(np.int16)
    if a.shape != c.shape:
        raise RuntimeError(f"frame size changed: {a.shape} vs {c.shape}")
    d = c - a
    d[:70, :] = 0
    ys, xs = np.nonzero(d > threshold)
    if xs.size < 15:
        return None
    return float(xs.mean()), float(ys.mean()), int(xs.size)


def main() -> int:
    targets = [(0.20, 0.40), (0.80, 0.40), (0.50, 0.30), (0.50, 0.70)]
    calib = ph.load_calib()
    sw, sh = float(calib["screen_w"]), float(calib["screen_h"])
    work = tempfile.mkdtemp(prefix="ph-abs-cal-")
    rows = []
    abs_kind = None

    try:
        with ph.Board() as b:
            abs_kind = b.info.get("abs")
            b.arm(300)
            try:
                prev = screen.grab(os.path.join(work, "s0.png"))
                w, h = Image.open(prev).size
                sx = w / sw
                sy = (h - TITLE_BAR) / sh
                print(
                    json.dumps(
                        {
                            "abs": abs_kind,
                            "frame": [w, h],
                            "scale_px_per_point": [round(sx, 4), round(sy, 4)],
                            "screen_points": [sw, sh],
                        }
                    ),
                    flush=True,
                )

                for i, (fx, fy) in enumerate(targets, start=1):
                    nx, ny = int(round(fx * 10000)), int(round(fy * 10000))
                    b.abs_tap(nx, ny)
                    time.sleep(SETTLE)
                    shot = screen.grab(os.path.join(work, f"s{i}.png"))
                    found = centroid_of_new_ink(prev, shot)
                    prev = shot

                    want = (fx * sw, fy * sh)
                    if found is None:
                        rows.append(
                            {
                                "asked": [round(want[0], 1), round(want[1], 1)],
                                "landed": None,
                                "error": None,
                                "note": "no ink",
                            }
                        )
                    else:
                        cx, cy, px = found
                        got = (cx / sx, (cy - TITLE_BAR) / sy)
                        rows.append(
                            {
                                "asked": [round(want[0], 1), round(want[1], 1)],
                                "landed": [round(got[0], 1), round(got[1], 1)],
                                "error": [round(got[0] - want[0], 1), round(got[1] - want[1], 1)],
                                "ink_px": px,
                            }
                        )
                    print(json.dumps(rows[-1]), flush=True)
            finally:
                try:
                    b.disarm()
                except Exception:
                    pass
    finally:
        shutil.rmtree(work, ignore_errors=True)

    good = [r for r in rows if r["error"] is not None]
    out = {"abs": abs_kind, "probes": rows}
    if len(good) >= 2:
        ex = [abs(r["error"][0]) for r in good]
        ey = [abs(r["error"][1]) for r in good]
        out["max_abs_error"] = [round(max(ex), 1), round(max(ey), 1)]
        out["mean_abs_error"] = [round(sum(ex) / len(ex), 1), round(sum(ey) / len(ey), 1)]
        out["verdict"] = (
            "honoured"
            if max(ex) < 25 and max(ey) < 25
            else "ignored or non-linear"
        )
    else:
        out["verdict"] = "inconclusive"
    print("RESULT " + json.dumps(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
