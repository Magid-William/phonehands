"""Window discovery must find the mirror, never this program's own console.

The controller runs in a console window whose title is the executable path. When
the mirror pattern was loose enough to match it, the controller believed the
mirror was not in the foreground and passed every click through to Windows.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import phonehands.screen as screen


class TestWindowMatching(unittest.TestCase):
    def test_console_windows_are_never_the_mirror(self):
        self.assertIsNotNone(screen._CONSOLE_RE.search("C:\\Python312\\Scripts\\phonehands.exe"))
        self.assertIsNotNone(screen._CONSOLE_RE.search("C:\\WINDOWS\\system32\\cmd.exe"))
        self.assertIsNone(screen._CONSOLE_RE.search("AirPlay Video Stream"))

    def test_default_pattern_matches_the_mirror(self):
        rx = screen.re.compile(screen.DEFAULT_TITLE_RE, screen.re.I)
        self.assertTrue(rx.search("AirPlay Video Stream"))
        self.assertTrue(rx.search("uxplay"))
        self.assertFalse(rx.search("C:\\Python312\\Scripts\\phonehands.exe"),
                         "the controller's own console must not match the default pattern")
        self.assertFalse(rx.search("Google Chrome"))

    def test_console_filter_rejects_a_loose_pattern(self):
        """Even a custom pattern cannot make a console window look like the mirror."""
        rx = screen.re.compile("phonehands", screen.re.I)
        title = "C:\\Users\\MW\\AppData\\Local\\Programs\\Python\\phonehands.exe"
        self.assertTrue(rx.search(title))
        self.assertTrue(screen._CONSOLE_RE.search(title), "filter must catch it")


if __name__ == "__main__":
    unittest.main()
