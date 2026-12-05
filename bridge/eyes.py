"""Backward-compatible shim forwarding to phonehands.eyes."""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from phonehands.eyes import *  # noqa: E402, F401, F403
from phonehands.eyes import DEFAULT_OUT, grab  # noqa: E402

if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_OUT
    path = grab(target)
    size = os.path.getsize(path)
    print(f"{path}  {size} bytes")
