# Hardware

## Recommended board

**Seeed XIAO nRF52840** (Sense or plain). Roughly $12–$15.

Why it works:

| Requirement | Why it matters |
|---|---|
| BLE **peripheral** support | The board must advertise as a keyboard/mouse, not scan for one. Most desktop Bluetooth adapters cannot do this. |
| CircuitPython with `adafruit_ble` + `adafruit_hid` | Gives a working HID-over-BLE stack plus a USB serial channel to the PC. |
| USB CDC | Commands travel as newline-delimited JSON over a second serial port, independent of the BLE link. |
| Small and cheap | It lives permanently in a USB port. |

## Alternatives

Any board that satisfies all of the following has a good chance of working:

- CircuitPython ≥ 9 with `_bleio` (i.e. a real BLE radio, not a Blinka shim)
- Enough RAM for `adafruit_ble` + `adafruit_hid` (~16 KB free is tight, 256 KB is comfortable)
- A second CDC channel for commands

Known-good candidates: **Seeed XIAO nRF52840 / Sense**, **Adafruit Feather nRF52840 Express**,
**Adafruit ItsyBitsy nRF52840**, **Nordic nRF52840 Dongle** (needs a UF2 bootloader first).

Not suitable: ESP32/ESP8266 (no `_bleio` HID peripheral), RP2040 (no BLE), anything needing a
BLE-to-serial bridge.

## If you only have one nRF52840 board

`boot.py` disables USB HID on the board, so it cannot type into your PC while it is being a phone
accessory. It is safe to use as both the phone dongle and your normal keyboard receiver only if
your keyboard connects to the board over BLE — which this firmware does not implement. In practice,
use a second board (or a separate keyboard connection) so the two do not fight over the same
peripheral role.

## USB notes

- Use a **data** cable. Charge-only cables produce a `CIRCUITPY` drive that never appears.
- The board exposes exactly one serial port when `usb_cdc.enable(console=True, data=True)`: the
  console. `phonehands` finds the data channel by asking `{"op":"ping"}` and requiring
  `who: phonehands`, never by COM number.
- On Windows, if the port is stuck, close any serial monitor and re-plug.

## Range and reliability

BLE HID is good for about 10 m line of sight. Mouse motion is sent in small paced reports, so a
weak link degrades into slower pointer movement rather than dropped clicks — clicks and keys are
never shed.
