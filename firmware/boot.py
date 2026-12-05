# phonehands -- boot.py
# USB is serial-only on purpose: console + data. HID is disabled so this board
# can never type into the host PC. HID is delivered over BLE to the phone.
import usb_cdc
import usb_hid

usb_hid.disable()
usb_cdc.enable(console=True, data=True)
