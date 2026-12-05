# phonehands

**Control a real iPhone from your PC — with your own keyboard and mouse — over a $15 dongle.**
No jailbreak. No Developer Mode. No developer account. Nothing installed on the phone.

Think **scrcpy, but for iPhone**: the phone screen mirrored to your desktop, your mouse moving
the iOS pointer, your keyboard typing into apps, and an MCP server so AI agents can drive the
same phone.

---

## How it works

Two independent halves, each using a protocol iOS already supports:

| Direction | Path |
|---|---|
| **Screen → PC** | AirPlay Mirroring, received by [UxPlay](https://github.com/FDH2/UxPlay) (open source, GPLv3) |
| **Input → phone** | A Bluetooth keyboard + mouse + consumer-control device, emulated by a small nRF52840 board running this project's CircuitPython firmware |

iOS has no input channel in AirPlay, and no touch injection without a jailbreak. But iOS *does*
let you pair a Bluetooth mouse and keyboard. With **AssistiveTouch** on, a mouse click becomes a
tap and a drag becomes a swipe. That is the entire trick — and it is why this works on a stock
phone.

The board is a real HID device: the phone believes a keyboard and mouse are connected. It never
learns that a PC is on the other end.

```
┌──────────────┐   AirPlay (video)     ┌───────────────┐
│   iPhone     │ ────────────────────▶ │  UxPlay       │
│              │                       │  window       │
│              │   BLE HID (input)     └───────┬───────┘
│              │ ◀───────────────────          │ mouse + keyboard hooks
└──────────────┘                       ┌───────▼───────┐
        ▲                              │  phonehands   │
        │  USB CDC (NDJSON commands)   │  controller   │
        └──────────────────────────────┤               │
                                       └───────────────┘
                    ┌──────────────────────────┐
                    │ nRF52840 BLE HID dongle  │
                    └──────────────────────────┘
```

---

## What you need

| Part | Notes |
|---|---|
| **Seeed XIAO nRF52840 (Sense)** or any CircuitPython-capable nRF52840 board | ~$15. The plain (non-Sense) XIAO nRF52840 works identically. |
| **iPhone** | iOS 15+ tested on iOS 18. No jailbreak. |
| **Windows PC** | Windows 10 2004+ / Windows 11 (needs Windows Graphics Capture for screenshots). |
| **USB cable** | Data cable for the dongle. |

Optional for AI control: Python 3.10+ and any MCP client (OpenCode, Claude Desktop, Cursor, …).

---

## Quick start

### 1. Flash the dongle (once, ~60 seconds)

Install [CircuitPython for the XIAO nRF52840](https://circuitpython.org/board/seeed_xiao_nrf52840_sense/)
— double-tap the reset button, drag the `.uf2` onto the `XIAO-SENSE` drive. Then:

```sh
pip install phonehands
phonehands flash            # relative mouse: pointer, drag, scroll all work
```

`phonehands flash` finds the `CIRCUITPY` drive, verifies it is CircuitPython, and copies
`boot.py`, `code.py`, `settings.toml`, and the `lib/` dependencies. It refuses to touch any drive
that is not CircuitPython.

**Drag first, exact taps second.** iOS binds pointer motion to a single mouse collection, so the two
styles are mutually exclusive on one device:

```sh
phonehands flash --abs off          # default: normal mouse — move pointer, click, drag, scroll
phonehands flash --abs mouse        # exact tap positioning, but dragging stops working
phonehands flash --abs digitizer    # alternative absolute shape, same trade-off
```

Use `--abs off` unless you specifically need pixel-exact taps (for an agent driving the phone, for
example). See [docs/architecture.md](docs/architecture.md#absolute-taps-and-the-two-timing-bugs-that-hid-it).

Prefer to do it by hand? Download `phonehands-circuitpython-bundle.zip` from
[Releases](https://github.com/Magid-William/phonehands/releases) and unzip it straight onto the
`CIRCUITPY` drive.

> **Safety:** `boot.py` disables USB HID on the board entirely. This dongle can never type into
> your PC. HID exists only over Bluetooth, to the phone.

### 2. Pair the phone (once)

1. **Settings → Bluetooth →** pair **PhoneHands**.
2. **Settings → Accessibility → Touch → AssistiveTouch → on.**
   This is what turns a mouse click into a tap. Without it the pointer never appears.
3. Optional but recommended: **Settings → Accessibility → Keyboards → Full Keyboard Access → on**
   for keyboard-only navigation of app UI.

### 3. Install UxPlay (once)

```sh
winget install leapbtw.uxplay
```

Or build [UxPlay](https://github.com/FDH2/UxPlay) yourself.

### 4. Run it

```sh
phonehands
```

Then on the iPhone: **Control Center → Screen Mirroring → PhoneHands**.

Click inside the mirror window and you are driving the phone.

---

## Using it

### Mouse

Two modes, toggle live with **F6**:

| Mode | Feel | Best for |
|---|---|---|
| **Relative** (default) | Click the window to lock your cursor; your mouse moves the iOS pointer like a normal mouse. `Esc` or middle-click releases. | Precise pointing, dragging, anything you'd do with a mouse. |
| **Absolute** | Your cursor position in the window maps 1:1 to the phone screen. Click = tap there. | Quick taps when the phone is idle. |

| Action | Effect |
|---|---|
| Left click | Tap |
| Left drag | Swipe / drag |
| Right click | iOS Home screen |
| Wheel | Scroll |
| **Ctrl + Wheel** | **Zoom in / out** |
| **Ctrl + Drag** | **Zoom in / out** |
| Middle click | Release captured cursor |

Zoom has two mechanisms, tried in order: a native iOS double-tap-and-drag (works in Maps, Safari,
Photos, and most Apple apps), and — where the firmware's absolute pointer is accepted — a real
normalized two-point drag.

### Keyboard

Typing goes straight into the phone whenever the mirror window is focused.

| Key | Effect |
|---|---|
| Any letter/number/symbol | Typed into the phone |
| Arrows, Tab, Enter, Backspace, Escape | Sent as-is (works with Full Keyboard Access) |
| **Ctrl+C / V / X / A / Z** | Translated to iOS **Cmd**+key — copy, paste, cut, select all, undo |
| **F1** or **Alt+Home** | iOS Home screen |
| **F2** or **Ctrl+Space** | iOS Spotlight search |
| **F3 / F4** | Volume down / up |
| **F5** | Save a PNG screenshot of the mirror |
| **F6** | Toggle relative ↔ absolute pointer |
| **Esc** | Release captured mouse |

---

## CLI reference

Scrcpy-shaped flags, so muscle memory carries over.

```
phonehands [options]                 Launch mirror + interactive control
phonehands status                    Print dongle & BLE status as JSON
phonehands doctor                    Check dongle, BLE, UxPlay, mirror, calibration
phonehands selftest                  Exercise the firmware protocol, pressing nothing
phonehands abs-probe                 Measure whether iOS honours absolute taps, and by how much
phonehands flash                     Install firmware onto the CIRCUITPY drive
phonehands bundle-firmware           Build a distributable firmware zip
phonehands screenshot -o shot.png    Grab one frame of the mirror
phonehands mcp                       Run the MCP stdio server for AI agents
```

### Scriptable one-shot input

For shells and scripts — no window, no hooks, just the dongle:

```sh
phonehands tap 207 448                  # tap the middle of the screen
phonehands swipe 207 700 207 300 --ms 200
phonehands type "hallo world"
phonehands key enter
phonehands key h --mods cmd             # Cmd+H = Home
phonehands key space --mods cmd         # Spotlight
phonehands press home                   # consumer control Home
phonehands press volume_up
phonehands zoom --in                    # double-tap-drag zoom in
phonehands zoom --out
phonehands scroll -5                    # scroll down (content up)
```

Each command arms the dongle, performs exactly one action, then disarms.

| Flag | Meaning |
|---|---|
| `--no-audio` | Do not forward audio (`-a off`) |
| `-m, --max-size N` | Limit resolution: `1024` or `540x1170` (`-s`) |
| `--max-fps N` | Limit frame rate (`-fps`) |
| `-f, --fullscreen` | Start fullscreen (`-fs`) |
| `--always-on-top` | Keep the mirror window on top |
| `--window-title TITLE` | Rename the mirror window |
| `-n, --server-name NAME` | AirPlay receiver name shown on the iPhone |
| `--pin [CODE]` | Require an AirPlay PIN |
| `--pointer-mode relative\|absolute` | Starting mouse mode |
| `--sensitivity X` | Relative mouse multiplier |
| `--no-control` | Mirror only, never touch the dongle |
| `--attach` | Hook an already-running UxPlay window |
| `--port COMx` | Pin the serial port instead of auto-discovery |
| `--uxplay-path PATH` | Explicit UxPlay binary |

---

## AI agents (MCP)

`phonehands` ships a dependency-free stdio MCP server. Any MCP-capable agent can install it and
take control of a real phone.

**Zero-install with uv** (runs straight from the repository):

```json
{
  "mcpServers": {
    "phonehands": {
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/Magid-William/phonehands",
        "phonehands-mcp"
      ]
    }
  }
}
```

**From a clone or `pip install phonehands`:**

```sh
opencode mcp add phonehands --global -- python /path/to/phonehands/bridge/mcp_server.py
# or, once installed:
opencode mcp add phonehands --global -- phonehands-mcp
```

A prebuilt `phonehands-mcp.exe` is also attached to every
[release](https://github.com/Magid-William/phonehands/releases) if you would rather not have
Python installed at all.

### Tools

| Tool | Purpose |
|---|---|
| `phone_status` | Dongle/BLE state |
| `phone_tap` | Tap a point (iOS points) |
| `phone_swipe` | Drag between two points |
| `phone_zoom` | Zoom in/out |
| `phone_type` | Type text |
| `phone_key` | Press a key, with modifiers |
| `phone_consumer` | Home, volume, play/pause, lock, Spotlight |
| `phone_home_gesture` | Go Home (three methods) |
| `phone_scroll` | Scroll the current view |
| `phone_look` | Screenshot the mirror to a file |
| `phone_calibrate` | Measure pointer gain from the mirror |
| `phone_panic` | Release everything, disarm |

Every mutating call **arms the board for that one call and disarms on the way out.** Between tool
calls the phone is not controllable, by design.

---

## Safety model

This device can type on a phone, so the firmware — not the PC — is the guardian:

- **Armed only on request.** Nothing moves until `{"op":"arm","ttl":N}`. TTL is capped at 900 s.
- **Silence disarms.** 8 s without a command releases every key and button.
- **Rate limited.** ~200 ops/s ceiling, so a runaway script cannot spam the phone.
- **Panic.** `{"op":"panic"}` releases everything immediately.
- **Scoped arming.** The bridge arms per operation and disarms on exit.
- **No host HID.** USB HID is disabled in `boot.py`; the board cannot type into your PC.
- **Port identity is verified.** The bridge probes only USB vendor `0x2886` and requires the port
  to answer `who: phonehands`. It cannot grab some other device's serial port.

---

## Firmware protocol

Newline-delimited JSON over the USB CDC data port; one reply per command.

```json
{"op":"ping"}
{"op":"arm","ttl":120}
{"op":"move","dx":10,"dy":-4}
{"op":"home"}
{"op":"click","button":"left","count":1}
{"op":"press","button":"left"}
{"op":"release"}
{"op":"scroll","dy":-3}
{"op":"swipe","dx":0,"dy":-400,"ms":220}
{"op":"tap","x":30,"y":40}
{"op":"zoom","dy":-200,"ms":300}
{"op":"abs_move","x":5000,"y":5000}
{"op":"abs_tap","x":2500,"y":7500}
{"op":"abs_swipe","x0":2000,"y0":8000,"x1":8000,"y1":2000,"ms":300}
{"op":"key","key":"h","mods":["gui"]}
{"op":"keydown","code":44}
{"op":"keyup","code":44}
{"op":"type","text":"hallo world"}
{"op":"consumer","code":64}
{"op":"disarm"}
{"op":"panic"}
```

`x`/`y` on `abs_*` ops are normalized 0..10000 (HID absolute pointer, Report ID 4).

---

## Hardware notes

- **Report IDs:** 1 = keyboard, 2 = relative mouse, 3 = consumer control, 4 = absolute pointer.
  The vendor descriptor is `DEFAULT_HID_DESCRIPTOR` plus one appended collection, so existing
  keyboards/mice semantics are unchanged.
- **Mouse movement is quantized.** The relative mouse report carries one signed byte per axis,
  so any single report moves at most ±127. The bridge splits long moves into many small reports;
  iOS applies pointer acceleration on sustained motion, so slow, evenly paced reports give the
  most linear and repeatable mapping.
- **`home`** slams the pointer into the top-left corner, the only absolutely known position for a
  relative pointer.
- **Never start a gesture at y=0** — a downward drag from the top edge opens Notification Center.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| `no phonehands board found` | Is the board plugged in? Another program may hold the port — close serial monitors. |
| No pointer on the phone | **AssistiveTouch is off.** Settings → Accessibility → Touch. |
| Pointer moves but ignores absolute clicks | iOS cached the old HID descriptor. **Forget the device** in Settings → Bluetooth, then re-pair. Firmware updates that change the descriptor need this once. |
| Absolute taps land in the wrong place | Try `phonehands flash --abs digitizer`, then re-pair. iOS accepts some absolute pointer shapes and not others. |
| `abs_disabled` error | `settings.toml` has `PH_ABS = "off"`; either set `mouse`/`digitizer` or use relative mode. |
| Mirror window missing | The phone went to sleep. Screen Mirroring must be re-enabled after sleep. |
| Mirror shows but input does nothing | UxPlay window not focused, or the board isn't armed. Run `phonehands status`. |
| Typed text is wrong | Firmware sends US-layout HID; set the phone's hardware keyboard layout to US. |
| `no window matching 'AirPlay Video Stream'` | UxPlay not running, or it's minimized. |
| Screenshot is black | Windows Graphics Capture unavailable — Windows 10 build 1903+ required. |
| Cursor feels too slow/fast | `--sensitivity 1.5`, or tune *Pointer speed* in AssistiveTouch. |

Run `phonehands doctor` first — it checks every link and prints what is missing.

---

## Restoring a board

`phonehands flash` overwrites `code.py`/`boot.py`/`lib/`. Original firmware is not touched
otherwise. To return a board to stock CircuitPython, re-flash the official `.uf2`. To return it to
another project (ZMK, etc.), flash that project's `.uf2` as usual.

---

## Development

```sh
git clone https://github.com/Magid-William/phonehands
cd phonehands
pip install -e ".[dev]"
python -m unittest discover -s tests -v
python -m phonehands --help
```

Layout:

```
firmware/           CircuitPython: boot.py, code.py, lib/
src/phonehands/     board, scrcpy controller, screen, flash, cli, mcp_server
bridge/             thin shims so existing clones keep working
tests/              unit tests (stdlib unittest)
.github/workflows/  CI + release automation
```

---

## Documentation

- [docs/ios-setup.md](docs/ios-setup.md) — every phone-side toggle, step by step
- [docs/mcp.md](docs/mcp.md) — wiring the phone into AI agents
- [docs/architecture.md](docs/architecture.md) — why it works this way, and the limits of stock iOS
- [docs/hardware.md](docs/hardware.md) — board requirements and alternatives
- [firmware/settings.example.toml](firmware/settings.example.toml) — firmware modes and safety values
- [CHANGELOG.md](CHANGELOG.md)

## Credits

- [UxPlay](https://github.com/FDH2/UxPlay) — AirPlay mirroring receiver (GPLv3). phonehands invokes
  it as a separate program; it is not linked or bundled.
- [Adafruit CircuitPython BLE / HID](https://github.com/adafruit/Adafruit_CircuitPython_BLE) — MIT.
- [scrcpy](https://github.com/Genymobile/scrcpy) — the design this imitates. iPhone support is
  not scrcpy's; the interaction model is borrowed with respect.

## License

MIT — see [LICENSE](LICENSE).
