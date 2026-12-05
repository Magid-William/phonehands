"""phonehands.screen -- one-frame capture and window utilities for the AirPlay mirror window.

Ordinary screenshot APIs (BitBlt) return black for Direct3D-rendered windows, so
this uses Windows Graphics Capture, which is what modern screen recorders use.
"""

from __future__ import annotations

import ctypes
import os
import re
import sys
import time
from ctypes import wintypes

DEFAULT_TITLE_RE = r"AirPlay Video Stream|^uxplay$"

# Console windows are titled with the executable path, which is how this project's
# own command window ended up matching the mirror pattern and stealing the
# controller's attention. Never treat a console as the mirror.
_CONSOLE_RE = re.compile(r"\.exe\b", re.I)

user32 = ctypes.windll.user32

WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

HWND_TOPMOST = -1
HWND_NOTOPMOST = -2
SWP_NOMOVE = 0x0002
SWP_NOSIZE = 0x0001
SWP_SHOWWINDOW = 0x0040


def visible_windows() -> list[tuple[int, str, tuple[int, int, int, int]]]:
    out: list[tuple[int, str, tuple[int, int, int, int]]] = []

    def cb(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if n <= 0:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        w = rect.right - rect.left
        h = rect.bottom - rect.top
        if w > 80 and h > 80:
            out.append((hwnd, buf.value, (rect.left, rect.top, w, h)))
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    return out


def find_window(pattern: str = DEFAULT_TITLE_RE) -> tuple[int, str, tuple[int, int, int, int]] | None:
    rx = re.compile(pattern, re.I)
    best = None
    best_area = 0
    for hwnd, title, rect in visible_windows():
        if not rx.search(title):
            continue
        if _CONSOLE_RE.search(title):
            continue
        area = rect[2] * rect[3]
        if area > best_area:
            best_area = area
            best = (hwnd, title, rect)
    return best


def client_rect_screen(hwnd: int) -> tuple[int, int, int, int] | None:
    """Return (left, top, width, height) of the window's inner client area in screen pixels."""
    if not user32.IsWindow(hwnd):
        return None
    cr = wintypes.RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(cr)):
        return None
    pt = wintypes.POINT(0, 0)
    if not user32.ClientToScreen(hwnd, ctypes.byref(pt)):
        return None
    return (pt.x, pt.y, cr.right - cr.left, cr.bottom - cr.top)


def set_always_on_top(hwnd: int, enabled: bool = True) -> bool:
    """Toggle Always-On-Top for a window."""
    if not user32.IsWindow(hwnd):
        return False
    flag = HWND_TOPMOST if enabled else HWND_NOTOPMOST
    return bool(
        user32.SetWindowPos(
            hwnd,
            flag,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW,
        )
    )


def set_window_title(hwnd: int, title: str) -> bool:
    if not user32.IsWindow(hwnd):
        return False
    return bool(user32.SetWindowTextW(hwnd, title))


def grab_window(title: str, out: str, timeout: float = 8.0) -> str:
    """Capture the first frame of a window to a PNG and return the path."""
    from PIL import Image
    from windows_capture import Frame, InternalCaptureControl, WindowsCapture  # noqa: F401

    state: dict = {}

    capture = WindowsCapture(cursor_capture=False, window_name=title)

    @capture.event
    def on_frame_arrived(frame, control: InternalCaptureControl):
        if "rgb" not in state:
            buf = frame.frame_buffer  # BGRA
            state["rgb"] = buf[:, :, [2, 1, 0]].copy()
        control.stop()

    @capture.event
    def on_closed():
        state["closed"] = True

    try:
        capture.start()
    except Exception as exc:
        raise RuntimeError(f"capture failed for {title!r}: {exc}") from exc

    if "rgb" not in state:
        if state.get("closed"):
            raise RuntimeError(f"window {title!r} closed before a frame arrived")
        raise RuntimeError(f"no frame from {title!r} within {timeout:.0f}s")

    img = Image.fromarray(state["rgb"])
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    img.save(out)
    return out


def grab(out: str, pattern: str = DEFAULT_TITLE_RE) -> str:
    win = find_window(pattern)
    if win is None:
        titles = ", ".join(sorted({t for _, t, _ in visible_windows()}))[:400]
        raise RuntimeError(f"no window matching {pattern!r}. Visible: {titles}")
    return grab_window(win[1], out)


if __name__ == "__main__":
    if "--grab" in sys.argv:
        target = sys.argv[sys.argv.index("--grab") + 1]
        path = grab(target)
        print(f"{path}  {os.path.getsize(path)} bytes  {find_window()}")
    else:
        for hwnd, title, rect in sorted(visible_windows(), key=lambda x: -x[2][2] * x[2][3]):
            print(f"{hwnd:>8}  {rect[2]:>5}x{rect[3]:<5}  {title[:70]}")
