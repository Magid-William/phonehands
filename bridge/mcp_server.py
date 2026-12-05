#!/usr/bin/env python
"""Backward-compatible shim forwarding to phonehands.mcp_server."""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from phonehands.mcp_server import *  # noqa: E402, F401, F403
from phonehands.mcp_server import main  # noqa: E402

if __name__ == "__main__":
    main()
