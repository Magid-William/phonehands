# Changelog

## 0.3.0

### Found on real hardware, and fixed

**iOS binds pointer motion to a single mouse collection.** Advertising an absolute
mouse collection (Report ID 4) alongside the relative one makes iOS ignore
relative motion entirely: taps still work, but the pointer stops moving, scroll
stops, and dragging dies. That was the "I can't drag" bug.

So the two pointer styles are mutually exclusive, and `PH_ABS` now defaults to
`off` — the plain relative mouse, which is the configuration where dragging,
scrolling and the visible pointer all behave normally. `--abs mouse` remains
available for exact tapping when you do not need to drag.

The controller now reads the firmware's advertised flavour and says so on start
instead of pretending absolute mode will drag.

The absolute pointer was producing strokes instead of taps. Two separate causes,
both measured on an iPhone XS Max / iOS 18.7:

- **A press that coalesces with the position report starts the touch at the old
  location.** The BLE connection interval (15–30 ms) merges reports sent closer
  together than that, so iOS began the touch at the previous pointer position and
  then dragged to the new one.
- **A lost release latches the touch down.** One dropped release and every later
  move becomes a drag, which is why tapping sometimes worked and sometimes drew.

The fix is pacing, and it is now the same everywhere: settle on the target with
the button up, pause, press once, then release redundantly. Taps land within
~1 px of the requested point with no stray ink between them.

### Verified

- Absolute taps are **exact**: three requested points landed within 0–2 px, with
  0 stray ink pixels along the paths between them.
- Relative dragging works with the default firmware (`PH_ABS=off`): a paced
  press/move/release draws, and a drag that starts at the pointer's edge clamps
  rather than corrupting the canvas.
- No digitizer descriptor is needed for absolute taps: iOS honours absolute X/Y
  on the ordinary Generic Desktop mouse collection. `PH_ABS=digitizer` remains
  available as a fallback shape.

### Added

- `scripts/` probes used to establish this: `verify_abs_taps.py` (dots vs
  strokes, numerically), `pacing_probe.py`, `tip_state_probe.py`,
  `hybrid_tap_probe.py`, `abs_calibrate.py`, `column_taps.py`.
- `tests/test_abs_sequence.py` pins the report sequence so the pause and the
  redundant releases cannot be "simplified" away.

## 0.2.1

### Fixed

- **One calibration file for everything.** The CLI and the MCP server could read different
  `calib.json` files (`~/.config/phonehands/` vs the repository's `bridge/`), so a calibration
  measured through MCP was invisible to `phonehands tap`. There is now a single canonical path;
  an existing in-repo calibration is adopted once, automatically.
- **Serial port leak in `phone_calibrate`.** The tool opened the dongle and only disarmed it,
  leaving the handle open and locking every CLI command out until the server exited.
- Calibration probe frames are written to a temp directory and deleted, instead of accumulating
  PNGs next to the config.

### Added

- **`PH_ABS` firmware setting**: `mouse` (absolute mouse axes, default), `digitizer` (Touch Screen
  with tip switch), or `off`. `phonehands flash --abs digitizer` switches flavour, which is the
  fallback if iOS ignores absolute mouse reports.
- Firmware reports its absolute-pointer flavour (`abs`) in `ping`/`status`, so scripts can tell
  which descriptor the board is advertising.
- **`phonehands abs-probe`**: taps three known points and measures where the ink actually landed,
  so "does iOS honour absolute taps, and how far off?" has a numeric answer instead of a guess.
  Requires the mirror and a canvas that marks taps (the Keep drawing surface works).

## 0.2.0

First public release.

### Added

- **scrcpy-style controller**: Win32 low-level hooks forward your mouse and keyboard to the iPhone
  while the AirPlay window is focused.
  - Relative capture mode (cursor lock) and absolute 1:1 mode, toggled live with `F6`.
  - `Ctrl + wheel` / `Ctrl + drag` zoom via native iOS double-tap-drag.
  - `Ctrl + C/V/X/A/Z` translated to iOS `Cmd` shortcuts.
  - `F1` Home, `F2` Spotlight, `F3`/`F4` volume, `F5` screenshot.
  - Windows shortcuts (`Win+*`, `Alt+Tab`) are never swallowed.
- **CLI** with scrcpy-shaped flags: `--no-audio`, `-m/--max-size`, `--max-fps`, `-f/--fullscreen`,
  `--always-on-top`, `--pin`, `--pointer-mode`, `--sensitivity`, `--attach`, `--no-control`.
- **Subcommands**: `status`, `doctor`, `flash`, `bundle-firmware`, `screenshot`, `mcp`, and
  one-shot `tap`, `swipe`, `type`, `key`, `press`, `zoom`, `scroll`.
- **Firmware 2**:
  - Absolute pointer collection (Report ID 4, 16-bit normalized X/Y).
  - Consumer control collection (Report ID 3) — Home is now a single HID report instead of a
    fragile bottom-edge swipe.
  - Modifier-aware `key`, plus `keydown`/`keyup` for held keys.
  - `zoom` op (double-tap-and-drag).
  - Click repeat count.
- **MCP server**: 17 tools including `phone_zoom` and `phone_consumer`, absolute-mode taps, and
  point-based swipes.
- **Packaging**: `pyproject.toml` with `phonehands` and `phonehands-mcp` entry points; firmware
  embedded in wheels so `pip install phonehands && phonehands flash` works from anywhere.
- **CI/release**: Windows workflow that runs tests, builds a wheel, sdist, standalone `.exe`s and
  the CircuitPython firmware zip, and publishes a GitHub Release on `v*` tags.
- **Docs**: setup guide, architecture (including why percentage-based pointer precision is
  impossible on stock iOS), hardware compatibility.

### Fixed

- Long relative moves no longer depend on pointer acceleration being linear: motion is stepped and
  paced, and absolute positioning is only used where calibration supports it.
- Calibration no longer begins a drag at the top screen edge (which opened Notification Center and
  locked the phone).
- Board commands run through one ordered queue, so fast typing cannot arrive out of order and
  clicks cannot overtake the moves that position them.
- Serial writes to long drags no longer time out at 3 s.
