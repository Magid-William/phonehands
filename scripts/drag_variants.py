"""Compare three ways to drag, at automatically chosen empty spots.

A: absolute press, absolute moves with the button HELD, absolute release
B: absolute position, then a paced RELATIVE drag
C: absolute press, absolute moves with the button UP, absolute release

Each is measured against a fresh screenshot, and the target areas are chosen to
be empty so "no new ink" cannot be an artefact of drawing on top of old marks.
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
TITLE_BAR = 25


def grab(name):
    return screen.grab(os.path.join(TMP, name))


def ink(path, threshold=180):
    return np.asarray(Image.open(path).convert("L")) > threshold


def choose_empty(img_path, n, radius=45):
    """Pick `n` well-separated points with no ink within `radius` pixels."""
    m = ink(img_path)
    h, w = m.shape
    ys, xs = np.mgrid[0:h, 0:w]
    candidates = []
    for y in range(120, h - 140, 30):
        for x in range(40, w - 40, 30):
            disc = np.hypot(xs - x, ys - y) <= radius
            if not (m & disc).any():
                candidates.append((x, y))
    chosen: list[tuple[int, int]] = []
    for c in candidates:
        if all((c[0] - o[0]) ** 2 + (c[1] - o[1]) ** 2 > (radius * 2.2) ** 2 for o in chosen):
            chosen.append(c)
            if len(chosen) == n:
                break
    return chosen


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
    return {"px": int(xs.size), "w": w, "h": h, "shape": "dot" if max(w, h) < 25 else "line"}


def to_norm(px, py, w, h, sw=414.0, sh=896.0):
    sx = w / sw
    sy = (h - TITLE_BAR) / sh
    return int(round(px / sx / sw * 10000)), int(round(((py - TITLE_BAR) / sy) / sh * 10000))


def main() -> int:
    out: dict = {"variants": {}}
    with ph.Board() as b:
        b.arm(600)
        try:
            time.sleep(1.2)
            base = grab("d0.png")
            w, h = Image.open(base).size
            spots = choose_empty(base, 3)
            out["spots_px"] = spots
            if len(spots) < 3:
                print(json.dumps({"error": "not enough empty space on the canvas"}))
                return 2

            prev = base
            for label, spot in zip(("A", "B", "C"), spots):
                x, y = spot
                nx, ny = to_norm(x, y, w, h)

                if label == "A":                       # abs press, moves held, release
                    for _ in range(2):
                        b.abs_move(nx, ny, 0)
                        time.sleep(0.05)
                    time.sleep(0.06)
                    b.abs_move(nx, ny, 1)
                    time.sleep(0.10)
                    for i in range(1, 9):
                        b.abs_move(nx + i * 220, ny, 1)
                        time.sleep(0.05)
                    for _ in range(3):
                        b.abs_move(nx + 8 * 220, ny, 0)
                        time.sleep(0.06)

                elif label == "B":                     # abs position + paced relative drag
                    b.abs_move(nx, ny, 0)
                    time.sleep(0.20)
                    b.press("left")
                    time.sleep(0.10)
                    for _ in range(9):
                        b.move(28, 0)
                        time.sleep(0.05)
                    b.release()
                    time.sleep(0.08)
                    b.release()

                else:                                  # abs press, moves with button UP
                    for _ in range(2):
                        b.abs_move(nx, ny, 0)
                        time.sleep(0.05)
                    time.sleep(0.06)
                    b.abs_move(nx, ny, 1)
                    time.sleep(0.10)
                    for i in range(1, 9):
                        b.abs_move(nx + i * 220, ny, 0)
                        time.sleep(0.05)
                    b.abs_move(nx + 8 * 220, ny, 0)
                    time.sleep(0.08)

                time.sleep(1.8)
                shot = grab(f"d{label}.png")
                out["variants"][label] = {
                    "start_px": spot,
                    "start_norm": [nx, ny],
                    "ink": new_ink(prev, shot),
                }
                prev = shot
        finally:
            try:
                b.disarm()
            except Exception:
                pass
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
