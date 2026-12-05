"""Hybrid test: position with the absolute report, click with the relative mouse.

iOS appears to honour absolute X/Y for the cursor but latch the absolute button.
If positioning with Report ID 4 and clicking with Report ID 2 produces two clean
dots at exact positions, that is the correct absolute-tap primitive.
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
TARGETS = [(2500, 2500), (7500, 2500), (5000, 6000)]


def ink_stats(before: str, after: str, threshold: int = 45):
    a = np.asarray(Image.open(before).convert("L")).astype(np.int16)
    c = np.asarray(Image.open(after).convert("L")).astype(np.int16)
    d = c - a
    d[:70, :] = 0
    ys, xs = np.nonzero(d > threshold)
    if xs.size < 10:
        return None
    w = int(xs.max() - xs.min()) + 1
    h = int(ys.max() - ys.min()) + 1
    return {
        "px": int(xs.size),
        "bbox": [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())],
        "w": w,
        "h": h,
        "looks_like": "dot" if max(w, h) < 30 else "stroke",
    }


def main() -> int:
    calib = ph.load_calib()
    sw, sh = float(calib["screen_w"]), float(calib["screen_h"])
    work = tempfile.mkdtemp(prefix="ph-hybrid-")
    out: dict = {"probes": []}
    try:
        with ph.Board() as b:
            b.arm(180)
            try:
                prev = screen.grab(os.path.join(work, "0.png"))
                w, h = Image.open(prev).size
                sx = w / sw
                sy = (h - TITLE_BAR) / sh
                for i, (nx, ny) in enumerate(TARGETS, start=1):
                    # position absolutely, then click with the relative mouse
                    b.abs_move(nx, ny, buttons=0)
                    time.sleep(0.12)
                    b.click("left")
                    time.sleep(1.9)
                    shot = screen.grab(os.path.join(work, f"{i}.png"))
                    stats = ink_stats(prev, shot)
                    prev = shot

                    want = (nx / 10000 * sw, ny / 10000 * sh)
                    entry = {"asked_points": [round(want[0], 1), round(want[1], 1)], "ink": stats}
                    if stats and stats["px"] < 400:
                        cx = (stats["bbox"][0] + stats["bbox"][2]) / 2
                        cy = (stats["bbox"][1] + stats["bbox"][3]) / 2
                        got = (cx / sx, (cy - TITLE_BAR) / sy)
                        entry["landed_points"] = [round(got[0], 1), round(got[1], 1)]
                        entry["error_points"] = [
                            round(got[0] - want[0], 1),
                            round(got[1] - want[1], 1),
                        ]
                    out["probes"].append(entry)
            finally:
                try:
                    b.disarm()
                except Exception:
                    pass
    finally:
        shutil.rmtree(work, ignore_errors=True)

    kinds = [p["ink"]["looks_like"] if p["ink"] else "none" for p in out["probes"]]
    errs = [p.get("error_points") for p in out["probes"]]
    out["kinds"] = kinds
    out["verdict"] = (
        "hybrid works: exact dots, no drag"
        if kinds and all(k == "dot" for k in kinds)
        else f"not clean: {kinds}"
    )
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
