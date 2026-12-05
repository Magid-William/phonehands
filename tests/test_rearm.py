"""The board disarms itself when idle; the host must not pretend otherwise.

The firmware drops to disarmed after ~8 s of silence. If the host caches "armed"
for minutes, the first action after a pause is rejected with `not_armed` and does
nothing at all — which is exactly the "it worked, then it stopped working"
symptom. `command()` must re-arm and retry once.
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from phonehands.board import Board


class FakeSerial:
    def __init__(self, lines):
        self.lines = list(lines)
        self.written: list[bytes] = []

    def write(self, data):
        self.written.append(data)

    def flush(self):
        pass

    def readline(self):
        if not self.lines:
            return b""
        item = self.lines.pop(0)
        return (json.dumps(item) + "\n").encode()


def make_board(lines):
    b = Board.__new__(Board)          # bypass port discovery
    b.ser = FakeSerial(lines)
    b._armed_until = 0.0
    b.port = "FAKE"
    b.info = {}
    return b


class TestRearm(unittest.TestCase):
    def test_mutating_op_is_retried_after_becoming_disarmed(self):
        b = make_board([
            {"ok": False, "err": "not_armed"},      # the action that was refused
            {"ok": True, "state": "armed"},         # the re-arm
            {"ok": True, "moved": [1, 2]},          # the retry that worked
        ])
        result = b.move(1, 2)
        self.assertTrue(result.get("ok"))
        self.assertEqual(result["moved"], [1, 2])
        self.assertEqual(len(b.ser.written), 3, "one failed attempt, an arm, then a retry")

        sent = [json.loads(w) for w in b.ser.written]
        self.assertEqual(sent[0]["op"], "move")
        self.assertEqual(sent[1]["op"], "arm")
        self.assertEqual(sent[2]["op"], "move")

    def test_status_is_never_retried_or_armed(self):
        b = make_board([{"ok": False, "err": "not_armed"}])
        result = b.status()
        self.assertEqual(result["err"], "not_armed")
        self.assertEqual(len(b.ser.written), 1)

    def test_successful_op_is_not_retried(self):
        b = make_board([{"ok": True, "moved": [3, 4]}])
        b.move(3, 4)
        self.assertEqual([json.loads(w)["op"] for w in b.ser.written], ["move"])

    def test_ensure_armed_refreshes_well_inside_the_firmware_timeout(self):
        b = make_board([{"ok": True, "state": "armed"}])
        b.ensure_armed()
        sent = json.loads(b.ser.written[0])
        self.assertEqual(sent["op"], "arm")
        self.assertLessEqual(sent["ttl"], 8,
                             "arming for minutes only looks armed: the firmware drops it after ~8s")


if __name__ == "__main__":
    unittest.main()
