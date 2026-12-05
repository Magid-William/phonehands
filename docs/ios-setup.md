# iOS setup, step by step

Everything here is a one-time setting on the phone.

## 1. AirPlay receiver name

The PC advertises itself as **PhoneHands** by default. Change it with `-n`:

```sh
phonehands -n "Desk PC"
```

Whatever you choose is what appears in Control Center.

## 2. Bluetooth pairing

1. Run `phonehands` on the PC first (or just plug the dongle in — it advertises immediately).
2. **Settings → Bluetooth**.
3. Tap **PhoneHands** under *Other Devices*.
4. Accept the pairing prompt.

The dongle remembers the bond. Re-pairing is only needed if you erase network settings or flash the
board.

> If **PhoneHands** never appears, the board is either not running `code.py` or already connected
> to another device. Open the `CIRCUITPY` drive, check `boot_out.txt`, and press the reset button.

## 3. AssistiveTouch — the one setting that matters

**Settings → Accessibility → Touch → AssistiveTouch → on**

Without this, the phone accepts the mouse HID reports but never draws a pointer. This single
toggle is the difference between "the dongle doesn't work" and "the dongle works perfectly".

Recommended sub-settings:

| Setting | Value | Why |
|---|---|---|
| *Pointer size* | small | Large pointers hide UI targets |
| *Pointer speed* | mid | Very high speed amplifies acceleration; slow is more linear |
| *Perform Touch Gestures* | on | Enables drag-as-swipe |
| *Idle Opacity* | low | Less visual clutter while mirroring |

## 4. Full Keyboard Access (recommended)

**Settings → Accessibility → Keyboards → Full Keyboard Access → on**

This adds a focus ring you can Tab around and activate with Space. It is the exact-input path: no
coordinates, no calibration, no drift. If a task must succeed, do it this way.

Useful defaults inside it:

| Setting | Value |
|---|---|
| *Tab Bar / Toolbars* | on |
| *Colour* | high contrast |

## 5. Screen Mirroring

**Control Center → Screen Mirroring → PhoneHands**

Notes:

- Mirroring **stops when the phone locks or sleeps.** Re-enable it after waking. Set
  *Settings → Display & Brightness → Auto-Lock → Never* while working.
- **Do Not Disturb on.** Any notification that appears on screen ends up in screenshots taken by
  the agent or by `F5`. Turning it on keeps private content out of your files.
- Audio can be disabled with `--no-audio` if you do not want the PC playing phone sound.

## 6. Hardware keyboard layout

If typed characters are wrong, the phone is interpreting HID scancodes with a non-US layout:

**Settings → General → Keyboard → Hardware Keyboard → English (US)**

The firmware emits US-layout HID usages, so this must match.

## 7. Optional: Developer Mode

Only needed if you want the exact-touch path (`pymobiledevice3`, USB screenshots, accessibility
tree). It requires **Settings → Privacy & Security → Developer Mode → on** and a reboot, plus a
trust prompt over USB.

phonehands works without it. See [architecture.md](architecture.md) for the trade-off.

## Checklist

- [ ] Dongle flashed and showing `CIRCUITPY` with `code.py`
- [ ] `phonehands status` reports `ble: true`
- [ ] PhoneHands paired in Bluetooth
- [ ] AssistiveTouch **on**
- [ ] Full Keyboard Access **on**
- [ ] Hardware keyboard layout = US
- [ ] Do Not Disturb **on**
- [ ] Auto-Lock **Never**
- [ ] Screen Mirroring started
- [ ] `phonehands doctor` says `all good`
- [ ] `phonehands abs-probe` run against a canvas (optional, decides pointer mode)

## Verifying the pointer, with a number

`phonehands abs-probe` taps three known points and measures where the ink landed:

```
phonehands abs-probe
{
  "abs_flavour": "mouse",
  "probes": [
    {"asked_points": [103.5, 268.8], "landed_points": [104.1, 270.2],
     "error_points": [0.6, 1.4], "within_20pt": true},
    ...
  ],
  "honoured": 3,
  "verdict": "absolute pointer works"
}
```

- `honoured: 3` → absolute clicks are trustworthy; `pointer_mode = absolute` is the right default.
- `honoured: 0` → iOS is ignoring or reinterpreting the report. Try
  `phonehands flash --abs digitizer`, re-pair, and run it again. If that fails too, stay on
  `relative` and rely on Full Keyboard Access for anything exact.
- `mixed`, or large errors only on long distances → the pointer is accelerated, not absolute;
  treat it as relative.

It needs a surface that leaves a mark where you touch, because the AssistiveTouch pointer fades
before AirPlay can deliver it. A Google Keep drawing note is ideal.
