# Architecture

Why each piece exists, and which constraints forced it.

## The problem

iOS provides no supported way for a desktop to inject touches. Everything that claims to
(other than a jailbreak) falls into one of four buckets:

| Approach | Needs | Reality |
|---|---|---|
| CoreDevice / `hid` service over USB | **Developer Mode** + developer disk image | Absolute taps, real touch, accessibility tree — the best option if you can enable Developer Mode |
| WebDriverAgent / Appium | Xcode, signing, an app on the phone | Full control, but installs software on the device |
| AirPlay input channel | — | **Does not exist.** AirPlay Mirroring is one-way video/audio |
| **A Bluetooth keyboard/mouse** | Nothing special | Works on stock iOS. Coarse but real. **← this project** |

phonehands takes the fourth path because it is the only one that requires nothing from the phone:
no jailbreak, no developer account, no Developer Mode, no companion app, no network service.

## Two independent channels

```
                    ┌──────────── iPhone ────────────┐
   AirPlay video    │                                │   BLE HID
   (one way)        │  Screen Mirroring receiver     │   (keyboard, mouse,
                    │  → app renders the frame       │    consumer control)
                    │                                │
   ┌───────────┐    └────────────────────────────────┘   ┌──────────────┐
   │  UxPlay   │ ◀──────────────────────────────────────  │  nRF52840    │
   │  window   │                                          │  dongle      │
   └─────┬─────┘                                          └──────▲───────┘
         │ Windows Graphics Capture                             │ USB CDC NDJSON
   ┌─────▼──────────────────────────────────────────────────────┴─────┐
   │                        phonehands (PC)                           │
   │  screen.py    window discovery + frame capture                   │
   │  scrcpy.py    Win32 LL hooks → HID commands                      │
   │  board.py     discovery, protocol, arming                        │
   │  mcp_server.py  same board, as MCP tools                         │
   └──────────────────────────────────────────────────────────────────┘
```

Neither half knows about the other. That is deliberate:

- **Video failures are cosmetic.** Lose the mirror and you still have input; lose input and you
  still have video.
- **`--no-control`** runs the video half alone, which is the safe default in a shared environment.
- **The MCP server does not need the mirror at all** unless you call `phone_look`.

## Why a hardware dongle instead of the PC's own Bluetooth

A PC *can* pair a BLE HID device to iOS — but then the PC's Bluetooth stack owns the connection,
and every command has to go through OS-level pairing, which is fragile, requires the adapter to
support peripheral mode (most desktop adapters do not), and conflicts with normal Bluetooth use.

The dongle is a dedicated peripheral. It pairs once, remembers the bond, and presents a stable
identity to the phone. It is also *isolated*: a runaway script can only reach the phone, never the
PC, because `boot.py` disables USB HID.

## Input model

The phone sees three HID top-level collections:

| Report ID | Collection | Used for |
|---|---|---|
| 1 | Keyboard | typing, shortcuts, Full Keyboard Access navigation |
| 2 | Mouse (relative) | pointer movement, clicks, wheel |
| 3 | Consumer control | Home button, volume, play/pause, Spotlight |
| 4 | Mouse (absolute) | normalized 1:1 positioning where iOS accepts it |

Consumer control is the unsung hero: `0x0040` is the *Menu* usage, which iOS treats as **Home**.
That is a single HID report instead of a fragile bottom-edge swipe.

### Why relative movement is quantized

A boot-protocol mouse report carries one signed byte per axis: ±127 units per report. Anything
larger must be split by the sender. `adafruit_hid.Mouse.move()` already loops, and the bridge adds
pacing.

iOS then applies pointer acceleration to sustained motion. The practical consequence, measured on
an iPhone XS Max / iOS 18.7:

- 20 evenly paced reports → ~0.60 screen points per HID unit
- 52 reports at the same cadence → ~0.78 screen points per HID unit

So a single global "gain" number is never right for long moves. This is why
relative control is **closed-loop**: you watch the pointer and correct, which is
what the scrcpy controller does and why it feels fine with a human in the loop.
For anything that must be exact, **use the keyboard** — Full Keyboard Access
navigation has no geometry at all.

### Absolute taps, and the two timing bugs that hid it

Absolute positioning is a different story: iOS honours absolute X/Y on the
ordinary Generic Desktop mouse collection, with no digitizer descriptor needed.
Measured on iOS 18, requests land within one or two pixels of the target.

**But an absolute collection and a relative one cannot coexist on iOS.** Adding
Report ID 4 makes iOS bind pointer motion to the absolute collection and ignore
the relative mouse: taps keep working, while pointer movement, scrolling and
dragging stop. Since dragging is the more useful half for a human at a mouse,
`PH_ABS` defaults to `off` — a plain relative mouse. Absolute taps are opt-in for
when exact positioning matters more than dragging.

Two *timing* mistakes made the absolute path look broken even when it was
enabled:

1. **A press sent too soon after the position report starts the touch at the old
   location.** The BLE connection interval is 15–30 ms and merges reports sent
   closer together, so the press applies while the pointer is still on its
   previous spot; the following position update then turns the tap into a drag.
2. **A lost release latches the touch down.** Notifications are not guaranteed, so
   one dropped button-up leaves the touch pressed and every later move draws.

The recipe that works, now used host side and in firmware alike:

```
settle on target with the button up, ×2   (also clears a previously latched press)
pause                                      ~60 ms
press                                      once
hold                                       ~130 ms
release                                    ×3, ~60 ms apart
```

Because geometry is exact, the interactive absolute mapping needs no gain
calibration — only the window→screen fit, which `_video_rect()` handles including
letterbox bars.

The general lesson: on stock iOS, geometry is trustworthy and *timing* is what
breaks. `tests/test_abs_sequence.py` pins the sequence so the pauses cannot be
"simplified" away again.

## Safety model, and why it lives in firmware

A PC-side guard is only as good as the PC-side program. The firmware is the last thing between a
script and a phone that is sitting on someone's desk.

| Guard | Where | Behaviour |
|---|---|---|
| Arming | firmware | Every mutating op is refused unless armed; TTL ≤ 900 s |
| Silence timeout | firmware | 8 s without a command releases all keys/buttons and disarms |
| Rate limit | firmware | ≥ 5 ms between ops |
| Panic | firmware | Releases everything immediately |
| Scoped arming | bridge | Arm → act → disarm per tool call |
| No host HID | `boot.py` | The board cannot type into the PC |
| Port identity | bridge | Only USB vendor `0x2886`, only if the port answers `who: phonehands` |

The last row matters more than it looks. Serial port names are unstable across replugs, and this
PC also has a keyboard on a different XIAO. Discovery is by handshake, never by COM number, so a
mis-detected port fails loudly instead of typing into the wrong device.

## Screenshots

Two paths:

1. **AirPlay mirror capture** (default). Windows Graphics Capture reads the D3D-rendered UxPlay
   window. BitBlt returns black for such windows, which is why the plain GDI path is unusable.
2. **USB `screenshotr`** (`eyes.py`). Direct from the device, no mirror needed — but gated behind
   Developer Mode on modern iOS, so it is the optional path, not the default.

The mirror path costs ~1 s of latency. Every measurement helper that uses it waits for the frame to
settle rather than trusting the first grab.
