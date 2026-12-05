"""PyInstaller entry point for the `phonehands` CLI executable."""

from __future__ import annotations

import sys

from phonehands.cli import main

if __name__ == "__main__":
    sys.exit(main())
