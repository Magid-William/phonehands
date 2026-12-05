"""Backward-compatible shim forwarding to phonehands.board."""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from phonehands.board import (  # noqa: E402, F401
    CALIB_PATH,
    DEFAULT_CALIB,
    VID,
    WHO,
    Board,
    BoardError,
    candidate_ports,
    load_calib,
    save_calib,
)

if __name__ == "__main__":
    b = Board()
    print(json.dumps({"port": b.port, "info": b.info}, indent=2))
    b.close()
