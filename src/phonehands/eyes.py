"""phonehands.eyes -- screenshots of the iPhone over USB (optional Developer Mode path).

Uses Apple's `screenshotr` / CoreDevice service through pymobiledevice3.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_OUT = os.path.join(HERE, "last_shot.png")


def _pymobiledevice3() -> str:
    import shutil
    import sysconfig

    scripts = sysconfig.get_path("scripts")
    for name in ("pymobiledevice3.exe", "pymobiledevice3"):
        path = os.path.join(scripts, name)
        if os.path.exists(path):
            return path
    found = shutil.which("pymobiledevice3")
    if found:
        return found
    raise RuntimeError("pymobiledevice3 not found")


def screenshot(out: str | None = None, timeout: float = 30.0) -> str:
    """Grab one PNG of the phone screen. Returns the file path."""
    out = out or DEFAULT_OUT
    if os.path.exists(out):
        try:
            os.remove(out)
        except OSError:
            pass
    cmd = [_pymobiledevice3(), "developer", "screenshot", out]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0 or not os.path.exists(out):
        raise RuntimeError(
            "screenshot failed\n"
            f"  cmd: {' '.join(cmd)}\n"
            f"  rc: {proc.returncode}\n"
            f"  out: {proc.stdout.strip()[:400]}\n"
            f"  err: {proc.stderr.strip()[:400]}"
        )
    return out


def grab(out: str | None = None) -> str:
    """Screenshot with one retry, for the occasional empty read."""
    last = None
    for _ in range(2):
        try:
            return screenshot(out)
        except Exception as exc:
            last = exc
            time.sleep(0.4)
    raise last  # type: ignore[misc]


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_OUT
    path = grab(target)
    size = os.path.getsize(path)
    print(f"{path}  {size} bytes")
