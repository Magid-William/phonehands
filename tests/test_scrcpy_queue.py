"""Tests for the interactive controller's command ordering and backpressure."""

from __future__ import annotations

import sys
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from phonehands.scrcpy import ScrcpyController


class FakeBoard:
    """Records the order of actions instead of talking to real hardware."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.armed = 0

    def ensure_armed(self, ttl: int = 120) -> None:
        self.armed += 1

    def key(self, code=None, key=None, mods=None):
        self.calls.append(("key", code, key))

    def move(self, dx=0, dy=0):
        self.calls.append(("move", dx, dy))

    def consumer(self, code):
        self.calls.append(("consumer", code))


class TestCommandQueue(unittest.TestCase):
    def _start(self):
        board = FakeBoard()
        ctrl = ScrcpyController(board=board, no_control=False)
        ctrl.running = True
        worker = threading.Thread(target=ctrl._worker, daemon=True)
        worker.start()
        return ctrl, board, worker

    def _stop(self, ctrl, worker):
        ctrl.running = False
        ctrl._queue.put(None)
        worker.join(2.0)

    def test_actions_run_in_enqueue_order(self):
        ctrl, board, worker = self._start()
        try:
            for i in range(25):
                ctrl._enqueue(lambda b, i=i: b.calls.append(("seq", i)))
            deadline = time.time() + 3.0
            while len([c for c in board.calls if c[0] == "seq"]) < 25 and time.time() < deadline:
                time.sleep(0.02)
        finally:
            self._stop(ctrl, worker)

        seq = [c[1] for c in board.calls if c[0] == "seq"]
        self.assertEqual(seq, list(range(25)))

    def test_typed_keys_keep_their_order(self):
        """Thread-per-event would scramble fast typing; the queue must not."""
        ctrl, board, worker = self._start()
        try:
            for code in (0x0B, 0x08, 0x0F, 0x0F, 0x12):  # h e l l o
                ctrl._enqueue(lambda b, c=code: b.key(code=c))
            deadline = time.time() + 3.0
            while len([c for c in board.calls if c[0] == "key"]) < 5 and time.time() < deadline:
                time.sleep(0.02)
        finally:
            self._stop(ctrl, worker)

        self.assertEqual([c[1] for c in board.calls if c[0] == "key"], [0x0B, 0x08, 0x0F, 0x0F, 0x12])

    def test_droppable_motion_is_shed_under_backpressure(self):
        ctrl, board, worker = self._start()
        try:
            for _ in range(60):
                ctrl._queue.put((lambda b: None, True))
            before = ctrl._queue.qsize()
            ctrl._enqueue(lambda b: b.move(1, 1), droppable=True)
            self.assertEqual(ctrl._queue.qsize(), before)

            ctrl._enqueue(lambda b: b.key(code=0x28), droppable=False)
            self.assertEqual(ctrl._queue.qsize(), before + 1)
        finally:
            # drain so the worker exits promptly
            while ctrl._queue.qsize():
                try:
                    ctrl._queue.get_nowait()
                except Exception:
                    break
            self._stop(ctrl, worker)

    def test_no_control_never_touches_the_board(self):
        ctrl = ScrcpyController(board=FakeBoard(), no_control=True)
        ctrl._enqueue(lambda b: b.move(5, 5))
        self.assertEqual(ctrl._queue.qsize(), 0)


if __name__ == "__main__":
    unittest.main()
