# AGENTS.md

Guidance for anyone (human or agent) changing this repository.

## Premise

iOS gives a desktop no supported way to inject touches. Every alternative costs
something: Developer Mode, a signed companion app, a jailbreak, or a network
service on the phone.

This project takes the one path that costs the phone nothing: **a Bluetooth
keyboard and mouse**. iOS already accepts those. With AssistiveTouch enabled, a
mouse click becomes a tap and a button-held move becomes a drag. A small
nRF52840 board running CircuitPython impersonates that keyboard and mouse, while
the PC talks to it over a serial command channel. Screen video comes back
separately as AirPlay, received by UxPlay.

Nothing is installed on the phone. Nothing is jailbroken. No developer account is
involved. The phone believes it is talking to a keyboard, because it is.

```
iPhone ──AirPlay video──▶ UxPlay window ──▶ phonehands (PC)
   ▲                                            │
   └──────── BLE HID (keys, pointer) ◀── nRF52840 dongle ◀── USB serial JSON
```

The two halves are independent on purpose: losing video still leaves input, losing
input still leaves video, and `--no-control` runs video alone.

## Layout

| Path | Role |
|---|---|
| `firmware/code.py` | CircuitPython HID + serial protocol, the safety boundary |
| `firmware/boot.py` | Disables USB HID so the board can never type into the PC |
| `src/phonehands/board.py` | Port discovery, protocol, arming, absolute/relative primitives |
| `src/phonehands/scrcpy.py` | Win32 hooks, mouse/keyboard translation, command queue |
| `src/phonehands/screen.py` | Window discovery and frame capture (Windows Graphics Capture) |
| `src/phonehands/cli.py` | `phonehands` command |
| `src/phonehands/mcp_server.py` | stdio MCP server for agents |
| `src/phonehands/flash.py` | CIRCUITPY detection and firmware install |
| `bridge/` | Thin shims preserving the pre-packaging import paths |
| `scripts/` | Hardware probes used to establish the facts below. Not shipped |
| `tests/` | Unit tests, runnable without a phone |

## Features, and whether they are proven

**Verified on a real iPhone XS Max, iOS 18.7, and asserted by tests where a test
can reach:**

- Typing text and pressing keys with modifiers into any focused field.
- Consumer-control Home, volume, play/pause, lock, Spotlight.
- Relative mouse: pointer movement, click, drag, wheel scroll.
- Interactive controller: relative cursor capture, `F6` mode toggle, `Ctrl+wheel`
  and `Ctrl+drag` zoom, `Ctrl+C/V/X/A/Z` mapped to iOS `Cmd`, `F1` Home, `F2`
  Spotlight, `F3`/`F4` volume, `F5` screenshot, Windows shortcuts never swallowed.
- Board discovery by handshake, never by COM number.
- Arming: bounded TTL, silence timeout, re-arm and retry after the board disarms.
- Command ordering: one worker queue, so typed characters cannot arrive swapped
  and clicks cannot overtake the moves that position them.
- Absolute taps land within 0–2 px of the requested point, with no stray ink.
- Firmware covers `composite`, `mouse`, `keyboard` personalities.

**Built but only partly proven:**

- Absolute *dragging*. iOS accepts absolute positioning but ignores motion while
  the absolute button is held, so an absolute drag collapses to a tap. Use
  relative for drags.
- The `digitizer` pointer flavour. It parses and sends without error; whether iOS
  treats it better than the mouse flavour is untested.
- Screenshots over USB (`eyes.py`), which need Developer Mode and are therefore
  not part of the default path.

**Not built:** touch injection without a dongle, audio routing beyond UxPlay,
multi-device control, Android support.

## Hardware laws learned the hard way

These are measured behaviour, not preferences. Changing the code without respecting
them reintroduces bugs that are expensive to diagnose.

1. **iOS binds pointer motion to exactly one mouse collection.** Advertising an
   absolute pointer alongside the relative mouse makes iOS ignore the relative
   one: taps still work, dragging and scrolling silently stop. Hence `PH_ABS`
   defaults to `off`. The two styles are mutually exclusive on one device.
2. **BLE merges reports sent closer than the connection interval (15–30 ms).**
   A press that coalesces with a position report starts the touch at the *old*
   location, which then drags. Always pause before pressing.
3. **A lost release latches the touch down.** Notifications are not guaranteed, so
   release repeatedly. One dropped button-up turns every later move into a stroke.
4. **The firmware disarms after ~8 s of silence.** Never arm for minutes on the
   host and trust your own timestamp; refresh every few seconds and retry once on
   `not_armed`.
5. **Window matching must never be loose.** Console windows are titled with the
   executable path, so a pattern containing the project name matches the
   controller's own terminal and every click is passed through to Windows.
6. **Never begin a gesture at `y = 0`.** A downward drag there opens Notification
   Center and locks the phone.

## Commands

```sh
pip install -e ".[dev]"
python -m unittest discover -s tests -v     # 26 tests, no hardware needed

phonehands status        # dongle state as JSON
phonehands doctor        # deps, dongle, BLE, UxPlay, mirror window, calibration
phonehands selftest      # exercises the firmware protocol, presses nothing
phonehands abs-probe     # measures whether absolute taps are honoured
phonehands flash         # install firmware onto the CIRCUITPY drive
phonehands               # mirror + interactive control
phonehands mcp           # MCP server on stdio
```

Running `phonehands status` while the controller is running fails by design: the
controller holds the serial port. That is expected, not a fault.

## Conventions

- Safety lives in firmware. Any new op that can move the phone must go through
  `arm` / `_armed_ok()` / `_gate()`. Never add a way to send HID while disarmed.
- Never re-enable USB HID in `boot.py`. The board must not be able to type into
  the host.
- All board commands go through the single worker queue in `scrcpy.py`. Do not
  spawn a thread per event; that reorders typing.
- Keep `--no-control` a true no-op: no hooks, no board writes.
- Bump `FW` in `firmware/code.py` when the protocol or HID descriptor changes, and
  note that an already-paired phone may need Forget This Device + re-pair.
- Comments explain *why*. The pacing constants and the redundant releases look
  redundant and are not.
- Tests must run without a phone. Hardware behaviour gets a probe in `scripts/`
  and a note here.

## Where to look first when something breaks

| Symptom | Likely cause |
|---|---|
| Nothing responds, mirror is live | Controller watching the wrong window, or board disarmed |
| Clicks land but drags do not | Firmware advertising an absolute pointer (`PH_ABS` not `off`) |
| Taps draw lines instead of dots | Press/release sent too fast, or release lost |
| `no phonehands board found` | Another process holds the port, usually the controller |
| Works, then stops after a pause | Arming refresh, not connectivity |
| No pointer on the phone at all | AssistiveTouch is off on the device |
