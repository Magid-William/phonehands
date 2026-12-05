"""Are the press/release reports being coalesced on the BLE link?

Tap twice with generous pacing between the three reports of each tap. If the ink
becomes two separate dots (no connecting stroke), the firmware was simply
sending the release too fast to survive the connection interval.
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
    return {"px": int(xs.size), "bbox": [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())],
            "w": w, "h": h, "looks_like": "dot" if max(w, h) < 30 else "stroke"}


def paced_tap(b, x, y, press_delay=0.10, hold=0.12, release_delay=0.12):
    b.abs_move(x, y, buttons=0)
    time.sleep(press_delay)
    b.abs_move(x, y, buttons=1)
    time.sleep(hold)
    b.abs_move(x, y, buttons=0)
    time.sleep(release_delay)
    # a second release, in case the first was coalesced away
    b.abs_move(x, y, buttons=0)
    time.sleep(0.05)


def main() -> int:
    work = tempfile.mkdtemp(prefix="ph-pace-")
    out: dict = {"probes": []}
    try:
        with ph.Board() as b:
            b.arm(180)
            try:
                a = screen.grab(os.path.join(work, "0.png"))
                for i, (nx, ny) in enumerate([(2500, 4500), (7500, 4500)], start=1):
                    paced_tap(b, nx, ny)
                    time.sleep(1.9)
                    shot = screen.grab(os.path.join(work, f"{i}.png"))
                    out["probes"].append({"asked": [nx, ny], "ink": ink_stats(a, shot)})
                    a = shot
            finally:
                try:
                    b.disarm()
                except Exception:
                    pass
    finally:
        shutil.rmtree(work, ignore_errors=True)

    kinds = [p["ink"]["looks_like"] if p["ink"] else "none" for p in out["probes"]]
    out["verdict"] = (
        "spacing fixed: separate dots, no connecting stroke"
        if kinds == ["dot", "dot"]
        else f"still wrong: {kinds}"
    )
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
