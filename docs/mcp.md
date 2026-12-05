# Using phonehands from an AI agent

The MCP server is a plain stdio JSON-RPC server with no dependencies beyond this package, so any
MCP-capable client can drive a real iPhone.

## Wiring it up

### OpenCode

```sh
opencode mcp add phonehands --global -- python /path/to/phonehands/bridge/mcp_server.py
```

### Claude Desktop (`claude_desktop_config.json`)

```json
{
  "mcpServers": {
    "phonehands": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/Magid-William/phonehands", "phonehands-mcp"]
    }
  }
}
```

### Cursor / anything else that speaks MCP over stdio

Run `phonehands-mcp` (installed by `pip install phonehands`) or the prebuilt
`phonehands-mcp.exe` from a release, and point the client at it.

## What an agent can do

| Tool | Use |
|---|---|
| `phone_status` | Confirm the dongle and BLE link before acting |
| `phone_look` | Screenshot the mirror, then inspect the PNG |
| `phone_tap` / `phone_swipe` | Position and touch |
| `phone_zoom` | Zoom in/out |
| `phone_type` | Fill a field |
| `phone_key` | Single keys, with modifiers, for Full Keyboard Access navigation |
| `phone_consumer` | Home, volume, play/pause, lock, Spotlight |
| `phone_scroll` | Scroll the current view |
| `phone_panic` | Release everything, disarm |

## Recommended agent loop

Text input is exact; pointing is approximate. An agent that wants reliability should:

1. `phone_look` to see the screen.
2. Prefer `phone_key` + Full Keyboard Access (Tab / arrows / Space) for anything small.
3. Use `phone_tap` only for large, obvious targets, then `phone_look` again to verify.
4. Use `phone_type` for text — it is exact and fast.
5. Call `phone_panic` if anything looks stuck.

Do not assume a tap worked. Verify with `phone_look`; that is the difference between an agent that
drives a phone and one that types into the void.

## Safety

- Every mutating tool arms the board for that call only, then disarms.
- The board itself disarms after 8 s of silence and releases every key and button.
- TTL is capped at 900 s by the firmware, not by the caller.
- Nothing can type into the host PC: USB HID is disabled in `boot.py`.

## Coordinate systems

- `phone_tap` / `phone_swipe` take **iOS points**, origin top-left. An iPhone XS Max is 414 × 896;
  most modern iPhones are 390 × 844 or 393 × 852. Check with `phone_calibration` (it reports
  `screen_w`/`screen_h`) and set them if your device differs.
- The firmware's absolute reports use normalized 0..10000 internally; the point conversion happens
  in `board.py`.

## Failure messages

| Message | Meaning |
|---|---|
| `no phonehands board found` | No dongle, or another process holds the serial port |
| `not_armed` | The board's TTL or silence timeout expired — arm and retry |
| `no_ble` | The board is running but not paired with the phone |
| `no window matching 'AirPlay Video Stream'` | Mirroring is not running, so screenshots fail |
