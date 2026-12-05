"""PhoneHands: Scrcpy-style iPhone mirroring & keyboard/mouse/AI control via AirPlay (UxPlay) + BLE HID dongle."""

from __future__ import annotations

__version__ = "0.2.1"

from .board import (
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

__all__ = [
    "__version__",
    "Board",
    "BoardError",
    "CALIB_PATH",
    "DEFAULT_CALIB",
    "VID",
    "WHO",
    "candidate_ports",
    "load_calib",
    "save_calib",
]
