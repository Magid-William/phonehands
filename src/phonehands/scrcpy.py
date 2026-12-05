"""phonehands.scrcpy -- Scrcpy-style interactive mouse & keyboard controller for UxPlay.

Captures mouse and keyboard input while the UxPlay mirror window is focused and
forwards them over the PhoneHands BLE HID dongle to the iPhone.

Two mouse modes:
  1. Absolute mode (`--pointer-mode absolute` or toggle with F6):
     Maps (x, y) inside the UxPlay window client rect directly to 0..10000
     HID absolute coordinates (Report ID 4) or calibrated points.
     * Left click: tap at cursor
     * Left drag: swipe from start to end
     * Ctrl + Left drag (or Ctrl + Wheel): zoom in / out
     * Right click: iOS Home gesture (or AssistiveTouch secondary action)
     * Wheel: scroll up / down

  2. Relative capture mode (`--pointer-mode relative`, toggle with F6):
     Click inside the UxPlay window to lock the PC cursor to the window center.
     Every mouse movement sends smooth relative deltas (dx, dy) at ~60Hz directly
     to the iPhone AssistiveTouch pointer — zero drift because you see the live
     pointer on screen.
     * Press `Esc` (or Middle-click) to release the PC cursor back to Windows.
     * While locked: Left-click = tap/hold, drag = swipe, Ctrl + drag / Ctrl + wheel = zoom,
       Right-click = Home button, Wheel = scroll.

Keyboard passthrough (active whenever UxPlay window is in the foreground):
  * All typing, arrows, Enter, Backspace, Tab, Escape.
  * `Ctrl+C`, `Ctrl+V`, `Ctrl+X`, `Ctrl+A`, `Ctrl+Z` -> translated to iOS `Cmd+<key>`.
  * `Alt+Home` or `F1` -> iOS Home Screen.
  * `Ctrl+Space` or `F2` -> iOS Spotlight Search (`Cmd+Space`).
  * `F3` -> Volume Down, `F4` -> Volume Up, `F5` -> Screenshot to file.
  * `F6` -> Toggle Relative Capture vs Absolute 1:1 Pointer mode.
"""

from __future__ import annotations

import ctypes
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from typing import Callable

from . import board as ph_board
from . import screen as ph_screen

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

# Win32 hook & message constants
WH_KEYBOARD_LL = 13
WH_MOUSE_LL = 14
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105

WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_RBUTTONDOWN = 0x0204
WM_RBUTTONUP = 0x0205
WM_MBUTTONDOWN = 0x0207
WM_MBUTTONUP = 0x0208
WM_MOUSEWHEEL = 0x020A
WM_QUIT = 0x0012

HC_ACTION = 0
LLMHF_INJECTED = 0x00000001

VK_BACK = 0x08
VK_TAB = 0x09
VK_RETURN = 0x0D
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12      # Alt
VK_ESCAPE = 0x1B
VK_SPACE = 0x20
VK_PRIOR = 0x21     # Page Up
VK_NEXT = 0x22      # Page Down
VK_END = 0x23
VK_HOME = 0x24
VK_LEFT = 0x25
VK_UP = 0x26
VK_RIGHT = 0x27
VK_DOWN = 0x28
VK_DELETE = 0x2E
VK_LWIN = 0x5B
VK_RWIN = 0x5C
VK_F1 = 0x70
VK_F2 = 0x71
VK_F3 = 0x72
VK_F4 = 0x73
VK_F5 = 0x74
VK_F6 = 0x75
VK_LSHIFT = 0xA0
VK_RSHIFT = 0xA1
VK_LCONTROL = 0xA2
VK_RCONTROL = 0xA3
VK_LMENU = 0xA4
VK_RMENU = 0xA5

# Windows Virtual-Key to USB HID Keycode table
VK_TO_HID: dict[int, int] = {
    **{0x41 + i: 0x04 + i for i in range(26)},  # A-Z
    **{0x31 + i: 0x1E + i for i in range(9)},   # 1-9
    0x30: 0x27,                                  # 0
    VK_RETURN: 0x28,
    VK_ESCAPE: 0x29,
    VK_BACK: 0x2A,
    VK_TAB: 0x2B,
    VK_SPACE: 0x2C,
    0xBD: 0x2D,  # - _
    0xBB: 0x2E,  # = +
    0xDB: 0x2F,  # [ {
    0xDD: 0x30,  # ] }
    0xDC: 0x31,  # \ |
    0xBA: 0x33,  # ; :
    0xDE: 0x34,  # ' "
    0xC0: 0x35,  # ` ~
    0xBC: 0x36,  # , <
    0xBE: 0x37,  # . >
    0xBF: 0x38,  # / ?
    VK_HOME: 0x4A,
    VK_PRIOR: 0x4B,
    VK_DELETE: 0x4C,
    VK_END: 0x4D,
    VK_NEXT: 0x4E,
    VK_RIGHT: 0x4F,
    VK_LEFT: 0x50,
    VK_DOWN: 0x51,
    VK_UP: 0x52,
}


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("pt", wintypes.POINT),
        ("mouseData", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


HOOKPROC = ctypes.WINFUNCTYPE(
    ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM
)

user32.SetWindowsHookExW.argtypes = [
    ctypes.c_int,
    HOOKPROC,
    wintypes.HINSTANCE,
    wintypes.DWORD,
]
user32.SetWindowsHookExW.restype = wintypes.HANDLE
user32.CallNextHookEx.argtypes = [
    wintypes.HANDLE,
    ctypes.c_int,
    wintypes.WPARAM,
    wintypes.LPARAM,
]
user32.CallNextHookEx.restype = ctypes.c_ssize_t
user32.UnhookWindowsHookEx.argtypes = [wintypes.HANDLE]
user32.UnhookWindowsHookEx.restype = wintypes.BOOL


DEFAULT_UXPLAY_PATHS = [
    r"C:\Program Files\uxplay-windows\uxplay-windows.exe",
    r"C:\Program Files\uxplay\uxplay.exe",
]


def find_uxplay_binary(custom_path: str | None = None) -> str:
    if custom_path and os.path.isfile(custom_path):
        return custom_path
    for name in ("uxplay-windows", "uxplay"):
        found = shutil.which(name)
        if found:
            return found
    for candidate in DEFAULT_UXPLAY_PATHS:
        if os.path.isfile(candidate):
            return candidate
    raise FileNotFoundError(
        "UxPlay binary not found. Install via `winget install leapbtw.uxplay` "
        "or pass `--uxplay-path`."
    )


def build_uxplay_args(
    uxplay_bin: str,
    *,
    server_name: str = "PhoneHands",
    max_size: str | int | None = None,
    max_fps: int | None = None,
    no_audio: bool = False,
    fullscreen: bool = False,
    pin: int | None = None,
    extra_args: list[str] | None = None,
) -> list[str]:
    """Translate scrcpy-style CLI flags into UxPlay command-line arguments."""
    cmd = [uxplay_bin, "-n", server_name]
    if no_audio:
        cmd.extend(["-a", "off"])
    if max_fps is not None:
        cmd.extend(["-fps", str(int(max_fps))])
    if max_size is not None:
        s = str(max_size)
        if "x" in s.lower():
            parts = s.lower().split("x", 1)
            w, h = int(parts[0]), int(parts[1])
        else:
            # Portrait iPhone default aspect ratio (~16:9 or 19.5:9 handled by uxplay -s WxH)
            h = int(s)
            w = max(320, int(round(h * 9 / 16)))
        cmd.extend(["-s", f"{w}x{h}"])
    if fullscreen:
        cmd.append("-fs")
    if pin is not None:
        cmd.extend(["-pin", str(int(pin))])
    if extra_args:
        cmd.extend(extra_args)
    return cmd


def _vk_pressed(vk: int) -> bool:
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)


class ScrcpyController:
    """Interactive mouse & keyboard controller over the UxPlay mirror window."""

    def __init__(
        self,
        board: ph_board.Board | None = None,
        *,
        window_pattern: str = ph_screen.DEFAULT_TITLE_RE,
        pointer_mode: str = "relative",  # "relative" | "absolute"
        always_on_top: bool = False,
        window_title: str | None = None,
        sensitivity: float = 1.0,
        no_control: bool = False,
    ) -> None:
        self.board = board
        self.window_pattern = window_pattern
        self.pointer_mode = pointer_mode
        self.always_on_top = always_on_top
        self.window_title = window_title
        self.sensitivity = sensitivity
        self.no_control = no_control

        self.hwnd: int | None = None
        self.captured = False
        self.running = False
        self._lock = threading.Lock()
        self._accum_dx = 0.0
        self._accum_dy = 0.0
        self._drag_start_norm: tuple[int, int] | None = None
        self._drag_start_time = 0.0
        self._lbutton_down = False
        self._hook_thread_id: int | None = None
        self._last_scan = 0.0
        self._queue: "queue.Queue" = queue.Queue()

    def _is_target_foreground(self) -> bool:
        # EnumWindows is far too slow to run on every mouse-move event, so the
        # window lookup is cached and only retried a couple of times a second.
        if not self.hwnd or not user32.IsWindow(self.hwnd):
            now = time.monotonic()
            if now - self._last_scan < 0.5:
                return False
            self._last_scan = now
            self.hwnd = None
            win = ph_screen.find_window(self.window_pattern)
            if win:
                self.hwnd = win[0]
                if self.always_on_top and not getattr(self, "_topped", False):
                    ph_screen.set_always_on_top(self.hwnd, True)
                    self._topped = True
                if self.window_title:
                    ph_screen.set_window_title(self.hwnd, self.window_title)
            else:
                return False
        fg = user32.GetForegroundWindow()
        return bool(fg and fg == self.hwnd)

    def _point_in_client(self, sx: int, sy: int) -> tuple[bool, int, int, int, int]:
        """Check if screen pixel (sx, sy) is inside the UxPlay window client rect."""
        if not self.hwnd:
            return (False, 0, 0, 1, 1)
        rect = ph_screen.client_rect_screen(self.hwnd)
        if not rect:
            return (False, 0, 0, 1, 1)
        left, top, w, h = rect
        inside = (left <= sx < left + w) and (top <= sy < top + h)
        return (inside, sx - left, sy - top, max(1, w), max(1, h))

    def _center_cursor_in_client(self) -> tuple[int, int] | None:
        if not self.hwnd:
            return None
        rect = ph_screen.client_rect_screen(self.hwnd)
        if not rect:
            return None
        left, top, w, h = rect
        cx = left + w // 2
        cy = top + h // 2
        user32.SetCursorPos(cx, cy)
        return (cx, cy)

    def _video_rect(self) -> tuple[int, int, int, int] | None:
        """Content rect of the mirrored video, in client pixels, minus letterbox bars.

        UxPlay preserves the phone's aspect ratio, so unless the window is exactly
        that shape there are bars. Mapping the window instead of the video would
        make absolute taps drift proportionally to the bar size.

        Cached briefly: this runs on every mouse event, and re-reading the
        calibration file per event is enough to make the pointer stutter.
        """
        rect = ph_screen.client_rect_screen(self.hwnd) if self.hwnd else None
        if not rect:
            return None

        cached = getattr(self, "_video_cache", None)
        if cached and cached[0] == rect and time.monotonic() - cached[2] < 2.0:
            return cached[1]

        _left, _top, cw, ch = rect
        calib = ph_board.load_calib()
        want = float(calib["screen_w"]) / float(calib["screen_h"] or 1)
        have = float(cw) / float(ch or 1)
        if abs(have - want) < 0.01:
            video = (0, 0, cw, ch)
        elif have > want:                     # window too wide: bars left/right
            w = int(round(ch * want))
            video = ((cw - w) // 2, 0, w, ch)
        else:                                 # window too tall: bars top/bottom
            h = int(round(cw / want))
            video = (0, (ch - h) // 2, cw, h)

        self._video_cache = (rect, video, time.monotonic())
        return video

    def _auto_gain(self) -> float:
        """HID units per window pixel, so one window pixel moves one phone point.

        Calibration measures points-per-HID-unit; the window shows the phone's
        point space at a different scale, so this bridges the two.
        """
        rect = ph_screen.client_rect_screen(self.hwnd) if self.hwnd else None
        if not rect:
            return 1.0
        _left, _top, cw, _ch = rect
        video = self._video_rect() or (0, 0, cw, 1)
        vw = max(1, video[2])
        calib = ph_board.load_calib()
        scale = calib.get("x_scale") or 0.38      # points per HID unit
        points_per_px = float(calib["screen_w"]) / float(vw)
        return max(0.05, points_per_px / max(0.01, float(scale)))

    def _set_capture(self, enable: bool) -> None:
        if enable == self.captured:
            return
        self.captured = enable
        if enable:
            self._gain = self._auto_gain()
            user32.ShowCursor(False)
            self._center_cursor_in_client()
            print(
                f"[phonehands] Mouse captured (Relative mode, gain {self._gain:.2f}). "
                "Press ESC or Middle-Click to release."
            )
        else:
            user32.ShowCursor(True)
            print("[phonehands] Mouse released.")

    def _worker(self) -> None:
        """Single serial worker: keeps every command in the exact order it happened.

        One thread per event would be simpler, but threads acquire the board in a
        nondeterministic order — which reorders characters while typing and lands
        clicks before the moves that position them.
        """
        while self.running:
            try:
                item = self._queue.get(timeout=0.1)
            except queue.Empty:
                continue
            if item is None:
                break
            fn, _droppable = item
            self._send_async(fn)

    def _enqueue(self, fn: Callable[[ph_board.Board], None], droppable: bool = False) -> None:
        """Queue one board action, in order.

        `droppable` actions (raw mouse motion) are discarded rather than queued
        without bound if the BLE link falls behind; clicks and keys never are.
        """
        if self.no_control or self.board is None:
            return
        if droppable and self._queue.qsize() > 48:
            return
        self._queue.put((fn, droppable))

    def _send_async(self, fn: Callable[[ph_board.Board], None]) -> None:
        """Run a board action on the worker thread. Never call from a hook."""
        if self.no_control or self.board is None:
            return
        b = self.board
        with self._lock:
            try:
                b.ensure_armed(300)
                fn(b)
            except Exception as exc:
                print(f"[phonehands] board error: {exc}", file=sys.stderr)

    def _flush_worker(self) -> None:
        """60Hz worker that flushes accumulated relative mouse deltas to the board."""
        while self.running:
            time.sleep(0.014)
            if self.no_control or self.board is None:
                continue
            dx = int(round(self._accum_dx))
            dy = int(round(self._accum_dy))
            if dx == 0 and dy == 0:
                continue
            self._accum_dx -= dx
            self._accum_dy -= dy
            # Clamp per-tick step to keep the BLE queue healthy
            dx = max(-127, min(127, dx))
            dy = max(-127, min(127, dy))
            self._enqueue(lambda b, x=dx, y=dy: b.move(x, y), droppable=True)

    def _on_key(self, n_code: int, w_param: int, l_param: int) -> int:
        if n_code == HC_ACTION and not self.no_control and self._is_target_foreground():
            kb = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
            vk = kb.vkCode
            is_down = w_param in (WM_KEYDOWN, WM_SYSKEYDOWN)

            # ESC releases relative mouse capture first
            if vk == VK_ESCAPE and is_down and self.captured:
                self._set_capture(False)
                return 1

            # Function key hotkeys
            if is_down:
                if vk == VK_F1 or (vk == VK_HOME and _vk_pressed(VK_MENU)):
                    # iOS Home button (Consumer Control 0x0040 Menu)
                    self._enqueue(lambda b: b.consumer(0x0040),)
                    return 1
                if vk == VK_F2 or (vk == VK_SPACE and _vk_pressed(VK_CONTROL)):
                    # Spotlight Search (Cmd + Space)
                    self._enqueue(lambda b: b.key(code=0x2C, mods=["gui"]),)
                    return 1
                if vk == VK_F3:
                    # Volume Down (0x00EA)
                    self._enqueue(lambda b: b.consumer(0x00EA),)
                    return 1
                if vk == VK_F4:
                    # Volume Up (0x00E9)
                    self._enqueue(lambda b: b.consumer(0x00E9),)
                    return 1
                if vk == VK_F5:
                    out = f"phonehands_{int(time.time())}.png"
                    threading.Thread(
                        target=lambda: print(f"[phonehands] Saved screenshot: {ph_screen.grab(out)}"),
                        daemon=True,
                    ).start()
                    return 1
                if vk == VK_F6:
                    if self.captured:
                        self._set_capture(False)
                    self.pointer_mode = (
                        "absolute" if self.pointer_mode == "relative" else "relative"
                    )
                    print(f"[phonehands] Switched pointer mode to: {self.pointer_mode}")
                    return 1

            # Leave Windows-level shortcuts with Windows. Swallowing these would
            # trap the user inside the mirror window.
            if _vk_pressed(VK_LWIN) or _vk_pressed(VK_RWIN):
                return user32.CallNextHookEx(None, n_code, w_param, l_param)
            if _vk_pressed(VK_MENU) and vk in (VK_TAB, VK_ESCAPE, 0x73):  # Alt+Tab/Esc/F4
                return user32.CallNextHookEx(None, n_code, w_param, l_param)

            # Ignore standalone modifier presses
            if vk in (
                VK_SHIFT, VK_LSHIFT, VK_RSHIFT,
                VK_CONTROL, VK_LCONTROL, VK_RCONTROL,
                VK_MENU, VK_LMENU, VK_RMENU,
                VK_LWIN, VK_RWIN,
            ):
                return user32.CallNextHookEx(None, n_code, w_param, l_param)

            hid_code = VK_TO_HID.get(vk)
            if hid_code is not None and is_down:
                mods: list[str] = []
                if _vk_pressed(VK_SHIFT):
                    mods.append("shift")
                if _vk_pressed(VK_MENU):
                    mods.append("alt")
                # Map Windows Ctrl+<shortcut> to iOS Cmd+<shortcut> for natural copy/paste/undo/select-all
                if _vk_pressed(VK_CONTROL) or _vk_pressed(VK_LWIN) or _vk_pressed(VK_RWIN):
                    mods.append("gui")
                self._enqueue(lambda b, c=hid_code, m=mods: b.key(code=c, mods=m),)
                return 1

        return user32.CallNextHookEx(None, n_code, w_param, l_param)

    def _on_mouse(self, n_code: int, w_param: int, l_param: int) -> int:
        if n_code == HC_ACTION and not self.no_control:
            ms = ctypes.cast(l_param, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
            if ms.flags & LLMHF_INJECTED:
                return user32.CallNextHookEx(None, n_code, w_param, l_param)

            fg = self._is_target_foreground()
            if not fg and self.captured:
                self._set_capture(False)

            if not fg:
                return user32.CallNextHookEx(None, n_code, w_param, l_param)

            sx, sy = ms.pt.x, ms.pt.y
            inside, cx, cy, cw, ch = self._point_in_client(sx, sy)

            # Relative pointer capture mode
            if self.pointer_mode == "relative":
                if not self.captured:
                    if w_param == WM_LBUTTONDOWN and inside:
                        self._set_capture(True)
                        return 1
                    return user32.CallNextHookEx(None, n_code, w_param, l_param)

                # While captured:
                if w_param == WM_MBUTTONDOWN:
                    self._set_capture(False)
                    return 1

                if w_param == WM_MOUSEMOVE:
                    rect = ph_screen.client_rect_screen(self.hwnd) if self.hwnd else None
                    if rect:
                        left, top, w, h = rect
                        center_x = left + w // 2
                        center_y = top + h // 2
                        gain = self.sensitivity * getattr(self, "_gain", 1.0)
                        dx = (sx - center_x) * gain
                        dy = (sy - center_y) * gain
                        if abs(dx) >= 1 or abs(dy) >= 1:
                            self._accum_dx += dx
                            self._accum_dy += dy
                            user32.SetCursorPos(center_x, center_y)
                    return 1

                if w_param == WM_LBUTTONDOWN:
                    self._lbutton_down = True
                    self._enqueue(lambda b: b.press("left"),)
                    return 1

                if w_param == WM_LBUTTONUP:
                    self._lbutton_down = False
                    self._enqueue(lambda b: b.release(),)
                    return 1

                if w_param == WM_RBUTTONDOWN:
                    # Right-click = iOS Home Screen
                    self._enqueue(lambda b: b.consumer(0x0040),)
                    return 1

                if w_param == WM_MOUSEWHEEL:
                    delta = ctypes.c_short((ms.mouseData >> 16) & 0xFFFF).value
                    steps = max(-10, min(10, int(delta / 40)))
                    if _vk_pressed(VK_CONTROL):
                        # Scrcpy-style Ctrl + Wheel = Zoom in/out
                        z_dy = -160 if delta > 0 else 160
                        self._enqueue(lambda b, d=z_dy: b.zoom(dy=d, ms=260),)
                    elif steps:
                        self._enqueue(lambda b, s=steps: b.scroll(dy=s),)
                    return 1

            # Absolute 1:1 pointer mode (scrcpy direct click/drag inside the video area)
            else:
                video = self._video_rect()
                if not inside or video is None:
                    return user32.CallNextHookEx(None, n_code, w_param, l_param)
                vx = cx - video[0]
                vy = cy - video[1]
                vw, vh = max(1, video[2]), max(1, video[3])
                if not (0 <= vx < vw and 0 <= vy < vh):
                    return user32.CallNextHookEx(None, n_code, w_param, l_param)

                nx = max(0, min(10000, int(round((vx / vw) * 10000))))
                ny = max(0, min(10000, int(round((vy / vh) * 10000))))

                if w_param == WM_LBUTTONDOWN:
                    self._drag_start_norm = (nx, ny)
                    self._drag_start_time = time.time()
                    return 1

                if w_param == WM_LBUTTONUP and self._drag_start_norm is not None:
                    sx0, sy0 = self._drag_start_norm
                    self._drag_start_norm = None
                    dt_ms = max(80, min(1200, int((time.time() - self._drag_start_time) * 1000)))
                    dist = abs(nx - sx0) + abs(ny - sy0)
                    if _vk_pressed(VK_CONTROL):
                        # Ctrl + Click/Drag = Zoom
                        z_dy = int((ny - sy0) * 0.08) if dist > 150 else -180
                        self._enqueue(lambda b, d=z_dy: b.zoom(dy=d, ms=280),)
                    elif dist < 120:
                        self._enqueue(lambda b, x=nx, y=ny: b.abs_tap(x, y),)
                    else:
                        self._enqueue(
                            lambda b, x0=sx0, y0=sy0, x1=nx, y1=ny, m=dt_ms: b.abs_swipe(
                                x0, y0, x1, y1, ms=m
                            ),
                        )
                    return 1

                if w_param == WM_RBUTTONDOWN:
                    self._enqueue(lambda b: b.consumer(0x0040),)
                    return 1

                if w_param == WM_MOUSEWHEEL:
                    delta = ctypes.c_short((ms.mouseData >> 16) & 0xFFFF).value
                    steps = max(-10, min(10, int(delta / 40)))
                    if _vk_pressed(VK_CONTROL):
                        z_dy = -160 if delta > 0 else 160
                        self._enqueue(lambda b, d=z_dy: b.zoom(dy=d, ms=260),)
                    elif steps:
                        self._enqueue(lambda b, s=steps: b.scroll(dy=s),)
                    return 1

        return user32.CallNextHookEx(None, n_code, w_param, l_param)

    def run(self, uxplay_proc: subprocess.Popen | None = None) -> None:
        """Install Win32 low-level hooks and pump messages until Ctrl+C or UxPlay exits."""
        self.running = True
        self._hook_thread_id = kernel32.GetCurrentThreadId()

        # iOS binds pointer motion to one mouse collection. If the firmware
        # advertises an absolute pointer, the relative one is ignored: taps work,
        # dragging does not. Say so instead of failing silently.
        abs_kind = (self.board.info or {}).get("abs") if self.board is not None else None
        if abs_kind in ("mouse", "digitizer"):
            print(
                f"[phonehands] Firmware advertises an absolute pointer (PH_ABS={abs_kind}).\n"
                "  iOS then ignores relative motion, so dragging and smooth pointer movement\n"
                "  will not work. Run `phonehands flash --abs off` for mouse-style control."
            )
            if self.pointer_mode == "absolute":
                print("  Absolute taps will still land exactly; drag will not.")
        elif self.pointer_mode == "absolute":
            print(
                "[phonehands] Absolute pointer requested, but this firmware has none "
                "(PH_ABS=off). Using relative mode."
            )
            self.pointer_mode = "relative"

        kb_hook = None
        ms_hook = None
        if self.no_control:
            # Mirror-only runs must not install global hooks at all: no filtering,
            # no swallowed input, no cursor games.
            print("[phonehands] Mirror-only mode: input control is disabled.")
        else:
            kb_cb = HOOKPROC(self._on_key)
            ms_cb = HOOKPROC(self._on_mouse)
            kb_hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, kb_cb, None, 0)
            ms_hook = user32.SetWindowsHookExW(WH_MOUSE_LL, ms_cb, None, 0)
            if not kb_hook or not ms_hook:
                raise RuntimeError(
                    "could not install low-level input hooks; close other input-hooking tools "
                    "and try again"
                )

        flush_t = threading.Thread(target=self._flush_worker, daemon=True)
        flush_t.start()
        worker_t = threading.Thread(target=self._worker, daemon=True)
        worker_t.start()

        if uxplay_proc is not None:
            def _watch_proc():
                uxplay_proc.wait()
                self.stop()

            threading.Thread(target=_watch_proc, daemon=True).start()

        if not self.no_control:
            print(
                f"[phonehands] Controller active (pointer_mode={self.pointer_mode}).\n"
                "  Shortcuts while UxPlay window is focused:\n"
                "    Click in window : Capture mouse (relative mode) or Tap (absolute mode)\n"
                "    ESC / MiddleBtn : Release captured mouse\n"
                "    Right-Click / F1: iOS Home Screen\n"
                "    Ctrl+Space / F2 : iOS Spotlight Search\n"
                "    Ctrl+Wheel/Drag : Zoom in / out\n"
                "    F3 / F4         : Volume Down / Up\n"
                "    F5              : Save screenshot PNG\n"
                "    F6              : Toggle Relative Capture <-> Absolute 1:1 Pointer mode"
            )

        msg = wintypes.MSG()
        try:
            while self.running:
                res = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if res <= 0:
                    break
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        except KeyboardInterrupt:
            pass
        finally:
            self.running = False
            if self.captured:
                self._set_capture(False)
            if kb_hook:
                user32.UnhookWindowsHookEx(kb_hook)
            if ms_hook:
                user32.UnhookWindowsHookEx(ms_hook)
            if self.board is not None:
                try:
                    self.board.disarm()
                except Exception:
                    pass

    def stop(self) -> None:
        self.running = False
        if self._hook_thread_id:
            user32.PostThreadMessageW(self._hook_thread_id, WM_QUIT, 0, 0)
