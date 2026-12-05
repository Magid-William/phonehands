# phonehands -- code.py
# BLE HID keyboard + relative mouse + absolute pointer + consumer control to the phone,
# NDJSON command channel to the PC over USB CDC.
#
# Safety model, enforced here rather than in the bridge:
#   * nothing is sent until "arm" (TTL bounded), so a stray script cannot move the phone
#   * every op is rate limited to ~200/s
#   * silence from the bridge for HEARTBEAT seconds disarms and releases all keys
#   * "panic" releases everything and disarms
import json
import os
import struct
import time

import usb_cdc
from adafruit_ble import BLERadio
from adafruit_ble.advertising.standard import ProvideServicesAdvertisement
from adafruit_ble.services.standard.hid import DEFAULT_HID_DESCRIPTOR, HIDService
from adafruit_hid.consumer_control import ConsumerControl
from adafruit_hid.keyboard import Keyboard
from adafruit_hid.keycode import Keycode
from adafruit_hid.mouse import Mouse

FW = 2
DEVICE_NAME = "PhoneHands"

# HID personality, chosen with PH_MODE in settings.toml:
#   composite (default) = keyboard + relative mouse + consumer + absolute pointer (Report ID 4)
#   mouse               = relative mouse only
#   keyboard            = keyboard only
MODE = (os.getenv("PH_MODE") or "composite").strip().lower()

MOUSE_ONLY_DESCRIPTOR = (
    b"\x05\x01"        # Usage Page (Generic Desktop)
    b"\x09\x02"        # Usage (Mouse)
    b"\xa1\x01"        # Collection (Application)
    b"\x85\x01"        #   Report ID (1)
    b"\x09\x01"        #   Usage (Pointer)
    b"\xa1\x00"        #   Collection (Physical)
    b"\x05\x09"        #     Usage Page (Button)
    b"\x19\x01"        #     Usage Minimum (1)
    b"\x29\x05"        #     Usage Maximum (5)
    b"\x15\x00"        #     Logical Minimum (0)
    b"\x25\x01"        #     Logical Maximum (1)
    b"\x95\x05"        #     Report Count (5)
    b"\x75\x01"        #     Report Size (1)
    b"\x81\x02"        #     Input (Data,Var,Abs)
    b"\x95\x01"        #     Report Count (1)
    b"\x75\x03"        #     Report Size (3)
    b"\x81\x01"        #     Input (Const)
    b"\x05\x01"        #     Usage Page (Generic Desktop)
    b"\x09\x30"        #     Usage (X)
    b"\x09\x31"        #     Usage (Y)
    b"\x15\x81"        #     Logical Minimum (-127)
    b"\x25\x7f"        #     Logical Maximum (127)
    b"\x75\x08"        #     Report Size (8)
    b"\x95\x02"        #     Report Count (2)
    b"\x81\x06"        #     Input (Data,Var,Rel)
    b"\x09\x38"        #     Usage (Wheel)
    b"\x15\x81"        #     Logical Minimum (-127)
    b"\x25\x7f"        #     Logical Maximum (127)
    b"\x75\x08"        #     Report Size (8)
    b"\x95\x01"        #     Report Count (1)
    b"\x81\x06"        #     Input (Data,Var,Rel)
    b"\xc0"            #   End Collection
    b"\xc0"            # End Collection
)

# Absolute pointer (Report ID 4): 1 byte buttons + 16-bit X + 16-bit Y.
# Two flavours, chosen with PH_ABS in settings.toml:
#   off (default)  = no Report ID 4 at all. This matters more than it sounds:
#                    iOS binds pointer *motion* to a single mouse collection, so
#                    advertising an absolute one silently disables the relative
#                    mouse. Taps then still work, but dragging, scrolling and
#                    pointer movement stop. Keep this off unless you specifically
#                    need absolute taps.
#   mouse          = Generic Desktop / Mouse with absolute axes. Exact tap
#                    positioning, but no drag: iOS ignores motion while the
#                    absolute button is held.
#   digitizer      = Digitizer / Touch Screen with tip switch. Fallback shape if
#                    the mouse flavour is not honoured.
ABS_KIND = (os.getenv("PH_ABS") or "off").strip().lower()

ABS_MOUSE_EXTENSION = (
    b"\x05\x01"        # Usage Page (Generic Desktop)
    b"\x09\x02"        # Usage (Mouse)
    b"\xa1\x01"        # Collection (Application)
    b"\x09\x01"        #   Usage (Pointer)
    b"\xa1\x00"        #   Collection (Physical)
    b"\x85\x04"        #     Report ID (4)
    b"\x05\x09"        #     Usage Page (Button)
    b"\x19\x01"        #     Usage Minimum (1)
    b"\x29\x05"        #     Usage Maximum (5)
    b"\x15\x00"        #     Logical Minimum (0)
    b"\x25\x01"        #     Logical Maximum (1)
    b"\x95\x05"        #     Report Count (5)
    b"\x75\x01"        #     Report Size (1)
    b"\x81\x02"        #     Input (Data,Var,Abs)
    b"\x95\x01"        #     Report Count (1)
    b"\x75\x03"        #     Report Size (3)
    b"\x81\x01"        #     Input (Const)
    b"\x05\x01"        #     Usage Page (Generic Desktop)
    b"\x09\x30"        #     Usage (X)
    b"\x09\x31"        #     Usage (Y)
    b"\x15\x00"        #     Logical Minimum (0)
    b"\x26\x10\x27"    #     Logical Maximum (10000)
    b"\x75\x10"        #     Report Size (16)
    b"\x95\x02"        #     Report Count (2)
    b"\x81\x02"        #     Input (Data,Var,Abs)
    b"\xc0"            #   End Collection
    b"\xc0"            # End Collection
)

ABS_DIGITIZER_EXTENSION = (
    b"\x05\x0d"        # Usage Page (Digitizer)
    b"\x09\x04"        # Usage (Touch Screen)
    b"\xa1\x01"        # Collection (Application)
    b"\x85\x04"        #   Report ID (4)
    b"\x09\x22"        #   Usage (Finger)
    b"\xa1\x02"        #   Collection (Logical)
    b"\x09\x42"        #     Usage (Tip Switch)
    b"\x09\x32"        #     Usage (In Range)
    b"\x15\x00"        #     Logical Minimum (0)
    b"\x25\x01"        #     Logical Maximum (1)
    b"\x75\x01"        #     Report Size (1)
    b"\x95\x02"        #     Report Count (2)
    b"\x81\x02"        #     Input (Data,Var,Abs)
    b"\x95\x06"        #     Report Count (6)
    b"\x81\x01"        #     Input (Const)
    b"\x05\x01"        #     Usage Page (Generic Desktop)
    b"\x09\x30"        #     Usage (X)
    b"\x09\x31"        #     Usage (Y)
    b"\x15\x00"        #     Logical Minimum (0)
    b"\x26\x10\x27"    #     Logical Maximum (10000)
    b"\x75\x10"        #     Report Size (16)
    b"\x95\x02"        #     Report Count (2)
    b"\x81\x02"        #     Input (Data,Var,Abs)
    b"\xc0"            #   End Collection
    b"\xc0"            # End Collection
)

if ABS_KIND == "digitizer":
    ABS_EXTENSION = ABS_DIGITIZER_EXTENSION
elif ABS_KIND == "off":
    ABS_EXTENSION = b""
else:
    ABS_EXTENSION = ABS_MOUSE_EXTENSION

COMPOSITE_DESCRIPTOR = DEFAULT_HID_DESCRIPTOR + ABS_EXTENSION

MAX_ARM_TTL = 900
DEFAULT_ARM_TTL = 300
MAX_TEXT = 512
MIN_OP_GAP = 0.004
HEARTBEAT = 8.0
KEY_DELAY = 0.012

ble = BLERadio()
try:
    ble.name = DEVICE_NAME
except Exception:
    pass

if MODE == "mouse":
    hid = HIDService(MOUSE_ONLY_DESCRIPTOR)
elif MODE == "keyboard":
    hid = HIDService(DEFAULT_HID_DESCRIPTOR)
else:
    hid = HIDService(COMPOSITE_DESCRIPTOR)

advertisement = ProvideServicesAdvertisement(hid)
try:
    advertisement.complete_name = DEVICE_NAME
except Exception:
    pass
try:
    advertisement.appearance = 962 if MODE == "mouse" else 961
except Exception:
    pass

try:
    keyboard = Keyboard(hid.devices)
except Exception:
    keyboard = None
try:
    mouse = Mouse(hid.devices)
except Exception:
    mouse = None
try:
    consumer = ConsumerControl(hid.devices)
except Exception:
    consumer = None

_abs_report = bytearray(5)
_abs_buttons = 0
_abs_dev = None


def _abs_device():
    """The HID device that owns Report ID 4, resolved once.

    In mouse flavour that is the same collection as the relative mouse; in
    digitizer flavour it is a separate Digitizer collection with its own Device.
    """
    global _abs_dev
    if _abs_dev is not None:
        return _abs_dev
    if ABS_KIND == "off":
        return None
    if ABS_KIND == "digitizer":
        try:
            for dev in hid.devices:
                if dev.usage_page == 0x0D and dev.usage == 0x04:
                    _abs_dev = dev
                    break
        except Exception:
            _abs_dev = None
    elif mouse is not None:
        _abs_dev = mouse._mouse_device
    return _abs_dev


def _abs_send(buttons, x, y):
    """Send a 5-byte absolute report: 1 state byte + 16-bit X + 16-bit Y.

    The state byte means "left button" for the mouse flavour and
    "tip switch + in range" for the digitizer flavour; both are normalized to
    a single "is touching" concept by the caller.
    """
    global _abs_buttons
    dev = _abs_device()
    if dev is None:
        return False
    pressed = 1 if int(buttons or 0) else 0
    _abs_buttons = pressed
    if ABS_KIND == "digitizer":
        state = 0b11 if pressed else 0b10      # touching vs merely in range
    else:
        state = pressed
    cx = max(0, min(10000, int(x)))
    cy = max(0, min(10000, int(y)))
    struct.pack_into("<BHH", _abs_report, 0, state, cx, cy)
    try:
        dev.send_report(_abs_report, report_id=4)
    except Exception:
        return False
    return True


data = usb_cdc.data
if data is not None:
    try:
        data.timeout = 0.02
    except Exception:
        pass

armed_until = 0.0
last_op = 0.0
last_command = time.monotonic()

STATE = "idle"  # idle | armed


# ---------------------------------------------------------------- leds (cosmetic)
_leds = {}


def _led(name, on):
    try:
        import board
        import digitalio
    except Exception:
        return
    key = "LED_" + name
    dev = _leds.get(key)
    if dev is None:
        pin = getattr(board, key, None)
        if pin is None:
            _leds[key] = False
            return
        try:
            dev = digitalio.DigitalInOut(pin)
            dev.direction = digitalio.Direction.OUTPUT
        except Exception:
            _leds[key] = False
            return
        _leds[key] = dev
    if dev is False:
        return
    try:
        dev.value = bool(on)
    except Exception:
        pass


def _show_state():
    _led("BLUE", STATE == "armed")
    _led("GREEN", STATE == "idle")


# ---------------------------------------------------------------- plumbing
def log(*args):
    try:
        print(*args)
    except Exception:
        pass


def reply(**kw):
    kw.setdefault("ok", True)
    kw["t"] = round(time.monotonic(), 3)
    try:
        if data is not None and data.out_waiting < 1024:
            data.write((json.dumps(kw) + "\n").encode())
    except Exception:
        pass


def _gate():
    global last_op
    t = time.monotonic()
    gap = t - last_op
    if gap < MIN_OP_GAP:
        time.sleep(MIN_OP_GAP - gap)
    last_op = time.monotonic()


def _link_ok():
    if not ble.connected:
        reply(ok=False, err="no_ble")
        return False
    return True


def _armed_ok():
    if STATE != "armed" or time.monotonic() > armed_until:
        reply(ok=False, err="not_armed")
        return False
    return True


def _release_all():
    global _abs_buttons
    if keyboard is not None:
        try:
            keyboard.release_all()
        except Exception:
            pass
    if mouse is not None:
        try:
            mouse.release_all()
        except Exception:
            pass
        if _abs_buttons:
            try:
                _abs_send(0, 0, 0)
            except Exception:
                pass
    if consumer is not None:
        try:
            consumer.release()
        except Exception:
            pass


def _disarm(reason):
    global STATE, armed_until
    was = STATE
    STATE = "idle"
    armed_until = 0.0
    _release_all()
    _show_state()
    if was == "armed":
        reply(ev="disarmed", reason=reason)


# ---------------------------------------------------------------- hid primitives
_SPECIAL = {
    " ": (0x2C, 0), "\n": (0x28, 0), "\t": (0x2B, 0),
    "-": (0x2D, 0), "=": (0x2E, 0), "[": (0x2F, 0), "]": (0x30, 0), "\\": (0x31, 0),
    ";": (0x33, 0), "'": (0x34, 0), "`": (0x35, 0), ",": (0x36, 0), ".": (0x37, 0),
    "/": (0x38, 0),
    "!": (0x1E, 1), "@": (0x1F, 1), "#": (0x20, 1), "$": (0x21, 1), "%": (0x22, 1),
    "^": (0x23, 1), "&": (0x24, 1), "*": (0x25, 1), "(": (0x26, 1), ")": (0x27, 1),
    "_": (0x2D, 1), "+": (0x2E, 1), "{": (0x2F, 1), "}": (0x30, 1), "|": (0x31, 1),
    ":": (0x33, 1), '"': (0x34, 1), "~": (0x35, 1), "<": (0x36, 1), ">": (0x37, 1),
    "?": (0x38, 1),
}

_MOD_NAMES = {
    "ctrl": Keycode.LEFT_CONTROL,
    "control": Keycode.LEFT_CONTROL,
    "shift": Keycode.LEFT_SHIFT,
    "alt": Keycode.LEFT_ALT,
    "option": Keycode.LEFT_ALT,
    "gui": Keycode.LEFT_GUI,
    "cmd": Keycode.LEFT_GUI,
    "command": Keycode.LEFT_GUI,
    "win": Keycode.LEFT_GUI,
    "meta": Keycode.LEFT_GUI,
}


def _char_key(c):
    if "a" <= c <= "z":
        return (0x04 + ord(c) - 97, 0)
    if "A" <= c <= "Z":
        return (0x04 + ord(c) - 65, 1)
    if "1" <= c <= "9":
        return (0x1E + ord(c) - 49, 0)
    if c == "0":
        return (0x27, 0)
    return _SPECIAL.get(c)


def _type_text(text):
    for ch in text:
        k = _char_key(ch)
        if k is None:
            reply(ok=False, err="unmappable", at=ch)
            return False
        code, shift = k
        if shift:
            keyboard.press(Keycode.SHIFT, code)
        else:
            keyboard.press(code)
        time.sleep(KEY_DELAY)
        if shift:
            keyboard.release(Keycode.SHIFT, code)
        else:
            keyboard.release(code)
        time.sleep(KEY_DELAY)
    return True


def _gesture(dx, dy, ms, hold_ms=0):
    """Press, travel dx/dy over ms, optionally hold, release.

    The caller picks the speed: a short ms is a flick (iOS system gestures such
    as Home need velocity), a longer ms is a slow drag.
    """
    steps = max(6, int(ms / 16))
    mouse.press(Mouse.LEFT_BUTTON)
    ax = ay = 0.0
    sx = dx / steps
    sy = dy / steps
    step_ms = ms / 1000.0 / steps
    for _ in range(steps):
        ax += sx
        ay += sy
        ix = int(ax)
        iy = int(ay)
        if ix or iy:
            mouse.move(ix, iy)
            ax -= ix
            ay -= iy
        time.sleep(step_ms)
    if hold_ms:
        time.sleep(hold_ms / 1000.0)
    mouse.release(Mouse.LEFT_BUTTON)


def _abs_gesture(x0, y0, x1, y1, ms, hold_ms=0):
    """Absolute drag from (x0,y0) to (x1,y1) in 0..10000 normalized units.

    Same pacing rules as abs_tap: settle with the button up, pause, then press.
    Without the pause the press can coalesce with the position report and iOS
    starts the drag at the previous location.
    """
    steps = max(6, int(ms / 16))
    for _ in range(2):
        _abs_send(0, x0, y0)
        time.sleep(0.05)
    time.sleep(0.06)
    _abs_send(Mouse.LEFT_BUTTON, x0, y0)
    time.sleep(0.09)
    step_ms = ms / 1000.0 / steps
    for i in range(1, steps + 1):
        t = i / steps
        cx = int(x0 + (x1 - x0) * t)
        cy = int(y0 + (y1 - y0) * t)
        _abs_send(Mouse.LEFT_BUTTON, cx, cy)
        time.sleep(step_ms)
    if hold_ms:
        time.sleep(hold_ms / 1000.0)
    for _ in range(3):
        _abs_send(0, x1, y1)
        time.sleep(0.06)


def _zoom_gesture(dy, ms=300):
    """Double-tap and drag vertically (native iOS one-finger zoom in Maps/Safari/Photos)."""
    mouse.click(Mouse.LEFT_BUTTON)
    time.sleep(0.06)
    _gesture(0, dy, ms)


# ---------------------------------------------------------------- dispatch
def dispatch(msg):
    global STATE, armed_until
    op = msg.get("op")

    if op in ("ping", "ident"):
        reply(who="phonehands", fw=FW, name=DEVICE_NAME, state=STATE,
              mode=MODE, abs=ABS_KIND, ble=ble.connected, advertising=ble.advertising,
              armed_for=max(0.0, round(armed_until - time.monotonic(), 1)))
        return

    if op == "arm":
        ttl = float(msg.get("ttl", DEFAULT_ARM_TTL))
        if ttl <= 0 or ttl > MAX_ARM_TTL:
            reply(ok=False, err="bad_ttl", max=MAX_ARM_TTL)
            return
        STATE = "armed"
        armed_until = time.monotonic() + ttl
        _show_state()
        reply(state=STATE, ttl=ttl, ble=ble.connected)
        return

    if op == "disarm":
        _disarm("requested")
        reply(state=STATE)
        return

    if op == "panic":
        _disarm("panic")
        reply(state=STATE, panic=True)
        return

    if op in ("status",):
        reply(who="phonehands", fw=FW, state=STATE, mode=MODE, abs=ABS_KIND,
              ble=ble.connected, advertising=ble.advertising,
              armed_for=max(0.0, round(armed_until - time.monotonic(), 1)))
        return

    # everything below moves the phone
    MOUSE_OPS = (
        "move", "home", "click", "press", "release", "scroll",
        "swipe", "tap", "zoom", "abs_move", "abs_tap", "abs_swipe",
    )
    if op in MOUSE_OPS and mouse is None:
        reply(ok=False, err="no_mouse", mode=MODE)
        return
    if op in ("key", "keydown", "keyup", "type") and keyboard is None:
        reply(ok=False, err="no_keyboard", mode=MODE)
        return
    if op == "consumer" and consumer is None:
        reply(ok=False, err="no_consumer", mode=MODE)
        return
    if not _armed_ok():
        return
    if not _link_ok():
        return

    _gate()

    if op == "move":
        dx = int(msg.get("dx", 0))
        dy = int(msg.get("dy", 0))
        if dx or dy:
            mouse.move(dx, dy)
        reply(moved=[dx, dy])
        return

    if op == "home":
        # slam into the top-left corner to re-zero the relative pointer
        mouse.move(-6000, -6000)
        reply(home=True)
        return

    if op == "click":
        button = msg.get("button", "left")
        b = {"left": Mouse.LEFT_BUTTON, "right": Mouse.RIGHT_BUTTON,
             "middle": Mouse.MIDDLE_BUTTON}.get(button, Mouse.LEFT_BUTTON)
        count = max(1, min(3, int(msg.get("count", 1))))
        for i in range(count):
            mouse.click(b)
            if i + 1 < count:
                time.sleep(0.06)
        reply(click=button, count=count)
        return

    if op == "press":
        button = msg.get("button", "left")
        b = {"left": Mouse.LEFT_BUTTON, "right": Mouse.RIGHT_BUTTON,
             "middle": Mouse.MIDDLE_BUTTON}.get(button, Mouse.LEFT_BUTTON)
        mouse.press(b)
        reply(pressed=button)
        return

    if op == "release":
        mouse.release_all()
        reply(released=True)
        return

    if op == "scroll":
        dy = int(msg.get("dy", 0))
        dx = int(msg.get("dx", 0))
        mouse.move(dx, 0, dy) if dx else mouse.move(wheel=dy)
        reply(scrolled=dy)
        return

    if op == "swipe":
        dx = int(msg.get("dx", 0))
        dy = int(msg.get("dy", 0))
        ms = max(60, min(2000, int(msg.get("ms", 250))))
        hold = max(0, min(5000, int(msg.get("hold_ms", 0))))
        _gesture(dx, dy, ms, hold)
        reply(swiped=[dx, dy], ms=ms)
        return

    if op == "tap":
        x = int(msg.get("x", 0))
        y = int(msg.get("y", 0))
        if x or y:
            mouse.move(x, y)
        mouse.click(Mouse.LEFT_BUTTON)
        reply(tapped=[x, y])
        return

    if op == "zoom":
        dy = int(msg.get("dy", -200))
        ms = max(80, min(1500, int(msg.get("ms", 300))))
        _zoom_gesture(dy, ms)
        reply(zoomed=dy, ms=ms)
        return

    if op in ("abs_move", "abs_tap", "abs_swipe"):
        if ABS_KIND == "off":
            reply(ok=False, err="abs_disabled", abs=ABS_KIND)
            return
        if _abs_device() is None:
            reply(ok=False, err="abs_unavailable", abs=ABS_KIND)
            return

    if op == "abs_move":
        x = int(msg.get("x", 5000))
        y = int(msg.get("y", 5000))
        buttons = int(msg.get("buttons", _abs_buttons))
        if not _abs_send(buttons, x, y):
            reply(ok=False, err="abs_send_failed")
            return
        reply(abs_moved=[x, y], buttons=buttons, abs=ABS_KIND)
        return

    if op == "abs_tap":
        x = int(msg.get("x", 5000))
        y = int(msg.get("y", 5000))
        # Paced deliberately: see _abs_gesture. A press that coalesces with the
        # position report starts the touch at the old spot and drags.
        for _ in range(2):
            _abs_send(0, x, y)
            time.sleep(0.05)
        time.sleep(0.06)
        _abs_send(Mouse.LEFT_BUTTON, x, y)
        time.sleep(0.13)
        for _ in range(3):
            _abs_send(0, x, y)
            time.sleep(0.06)
        reply(abs_tapped=[x, y], abs=ABS_KIND)
        return

    if op == "abs_swipe":
        x0 = int(msg.get("x0", 5000))
        y0 = int(msg.get("y0", 5000))
        x1 = int(msg.get("x1", 5000))
        y1 = int(msg.get("y1", 5000))
        ms = max(60, min(2000, int(msg.get("ms", 250))))
        hold = max(0, min(5000, int(msg.get("hold_ms", 0))))
        _abs_gesture(x0, y0, x1, y1, ms, hold)
        reply(abs_swiped=[[x0, y0], [x1, y1]], ms=ms, abs=ABS_KIND)
        return

    if op == "consumer":
        code = int(msg.get("code", 0))
        if code <= 0:
            reply(ok=False, err="bad_consumer_code")
            return
        consumer.send(code)
        reply(consumer=code)
        return

    if op in ("key", "keydown", "keyup"):
        code = msg.get("code")
        text = msg.get("key")
        mods_in = msg.get("mods") or []
        mapped = _char_key(text) if text else None
        if code is None and mapped:
            code = mapped[0]
        if code is None and text:
            code = _MOD_NAMES.get(str(text).lower())
        if code is None:
            reply(ok=False, err="no_key")
            return

        mod_codes = []
        for m in mods_in:
            if isinstance(m, int):
                mod_codes.append(m)
            else:
                mc = _MOD_NAMES.get(str(m).lower())
                if mc is not None:
                    mod_codes.append(mc)
        if mapped and mapped[1] and Keycode.LEFT_SHIFT not in mod_codes:
            mod_codes.append(Keycode.LEFT_SHIFT)

        all_codes = mod_codes + [int(code)]
        if op == "keydown":
            keyboard.press(*all_codes)
            reply(keydown=code, mods=mod_codes)
        elif op == "keyup":
            keyboard.release(*all_codes)
            reply(keyup=code, mods=mod_codes)
        else:
            keyboard.press(*all_codes)
            time.sleep(KEY_DELAY)
            keyboard.release(*all_codes)
            reply(key=code, mods=mod_codes)
        return

    if op == "type":
        text = msg.get("text", "")
        if len(text) > MAX_TEXT:
            reply(ok=False, err="too_long", max=MAX_TEXT)
            return
        if _type_text(text):
            reply(typed=len(text))
        return

    reply(ok=False, err="unknown_op", op=op)


# ---------------------------------------------------------------- main
def main():
    global last_command, armed_until
    last_command = time.monotonic()
    _show_state()
    log("phonehands up fw=", FW)
    while True:
        try:
            if not ble.connected:
                if not ble.advertising:
                    try:
                        ble.start_advertising(advertisement)
                    except Exception:
                        pass
            else:
                if ble.advertising:
                    try:
                        ble.stop_advertising()
                    except Exception:
                        pass

            if STATE == "armed" and time.monotonic() > armed_until:
                _disarm("ttl")

            if STATE == "armed" and time.monotonic() - last_command > HEARTBEAT:
                _disarm("heartbeat")

            line = None
            if data is not None:
                try:
                    line = data.readline()
                except Exception:
                    line = None

            if not line:
                time.sleep(0.004)
                continue

            last_command = time.monotonic()
            try:
                msg = json.loads(line)
            except Exception:
                reply(ok=False, err="bad_json")
                continue
            if not isinstance(msg, dict):
                reply(ok=False, err="not_object")
                continue

            try:
                dispatch(msg)
            except Exception as exc:  # keep the board alive whatever happens
                _release_all()
                reply(ok=False, err="exception", detail=repr(exc)[:160])

        except Exception as exc:
            log("loop error:", repr(exc))
            time.sleep(0.25)


try:
    main()
finally:
    _release_all()
