# Contributing

Thanks for helping. This project talks to a phone with a real keyboard, so a few conventions exist
for safety rather than taste.

## Before you start

```sh
git clone https://github.com/Magid-William/phonehands
cd phonehands
python -m venv .venv && .venv\Scripts\activate      # Windows
pip install -e ".[dev]"
python -m unittest discover -s tests -v
```

## Ground rules

1. **The firmware is the safety boundary.** Any new op that can move the phone must go through the
   existing `arm` / `_armed_ok()` / `_gate()` path. Never add a way to send HID reports while
   disarmed.
2. **Never send HID to the host.** `boot.py` disables USB HID on purpose. Do not re-enable it.
3. **Port discovery is by handshake, not by COM number.** COM numbers move between replugs, and
   this PC has a keyboard on another board.
4. **Keep `no_control` honest.** Every input path must be a no-op when `--no-control` is set.
5. **Order matters.** Board commands go through the single worker queue. Do not spawn a thread per
   event; that is how typed text arrives scrambled.

## What needs testing on real hardware

CI runs on Windows without a phone, so these are only ever verified by hand:

- any change to the HID descriptor (`firmware/code.py`)
- pointer gain, acceleration, and absolute-report behaviour
- iOS gesture timing (flicks need velocity; slow drags read as "hold")
- AirPlay window geometry

When you change any of these, please say which iPhone model and iOS build you tested on.

## Firmware changes

- Bump `FW` in `firmware/code.py` when the command protocol or descriptor changes.
- Update the protocol section of `README.md`.
- Mention in the PR that an already-paired phone must **Forget This Device** and re-pair, because
  iOS caches the HID report map per bond.

## Code style

- Python 3.10+, standard library first. `pyserial`, `Pillow`, `numpy` and `windows-capture` are the
  only runtime dependencies, and only where they are needed.
- Firmware targets CircuitPython 10 on nRF52840: no f-strings in tight loops, no allocation in
  `dispatch`.
- Keep comments about *why*, not *what*.

## Pull requests

- One logical change per PR.
- Tests for anything that can be tested without a phone.
- If you add a CLI flag, add it to the README table and to `tests/test_phonehands.py`.
