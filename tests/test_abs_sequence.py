"""The absolute-tap report sequence is load-bearing, so pin it down.

Hardware behaviour cannot be exercised in CI, but the *shape* of the sequence can:
settle with the button up, pause, press once, then release redundantly. A future
"simplification" that drops the pause or the repeated releases reintroduces the
latching drag bug found on iOS 18.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from phonehands.board import Board


class RecordingBoard(Board):
    """Board that records reports instead of opening a serial port."""

    def __init__(self) -> None:
        self.calls: list[tuple[int, int, int]] = []

    def abs_move(self, x_norm: int, y_norm: int, buttons: int = 0) -> dict:
        self.calls.append((int(x_norm), int(y_norm), int(buttons)))
        return {}

    def buttons(self) -> list[int]:
        return [b for _x, _y, b in self.calls]


class TestAbsoluteSequences(unittest.TestCase):
    def test_tap_settles_presses_then_releases_repeatedly(self):
        b = RecordingBoard()
        b.abs_tap(2500, 7500)
        seq = b.buttons()

        self.assertEqual(set((x, y) for x, y, _ in b.calls), {(2500, 7500)},
                         "a tap must not move anywhere else")
        self.assertGreaterEqual(seq[:2], [0, 0], "must settle with the button up first")
        self.assertEqual(seq.count(1), 1, "exactly one press")
        self.assertGreaterEqual(seq.count(0), 3, "redundant releases guard against loss")
        # the press happens after the settling releases, never before
        self.assertEqual(seq.index(1), 2)

    def test_swipe_presses_before_moving_and_releases_at_the_end(self):
        b = RecordingBoard()
        b.abs_swipe(2000, 8000, 8000, 3000, ms=200)
        seq = b.buttons()
        self.assertEqual(seq[0], 0)
        self.assertEqual(seq[2], 1, "press follows the settling releases")
        self.assertEqual(b.calls[2][:2], (2000, 8000), "press happens at the start point")
        self.assertEqual(b.calls[-1][:2], (8000, 3000), "final release is at the end point")
        self.assertGreaterEqual(seq.count(1), 6, "the drag moves while held")
        self.assertEqual(b.calls[-1][2], 0)

    def test_swipe_ends_with_several_releases(self):
        b = RecordingBoard()
        b.abs_swipe(1000, 1000, 9000, 9000, ms=120)
        tail = b.buttons()[-3:]
        self.assertEqual(tail, [0, 0, 0])


if __name__ == "__main__":
    unittest.main()
