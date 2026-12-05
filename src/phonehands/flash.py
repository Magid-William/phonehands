"""phonehands.flash -- safely detect CIRCUITPY drive and install/bundle PhoneHands firmware."""

from __future__ import annotations

import os
import shutil
import string
import sys
import zipfile
from pathlib import Path

from . import board as ph_board

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_FW_DIR = REPO_ROOT / "firmware"


def find_firmware_source() -> Path:
    """Locate the firmware directory in either a repo clone or installed environment."""
    env = os.environ.get("PHONEHANDS_FIRMWARE")
    if env and (Path(env) / "code.py").is_file():
        return Path(env)
    if DEFAULT_FW_DIR.is_dir() and (DEFAULT_FW_DIR / "code.py").is_file():
        return DEFAULT_FW_DIR
    pkg_fw = Path(__file__).resolve().parent / "_firmware"
    if pkg_fw.is_dir() and (pkg_fw / "code.py").is_file():
        return pkg_fw
    share = Path(sys.prefix) / "share" / "phonehands" / "firmware"
    if share.is_dir() and (share / "code.py").is_file():
        return share
    raise FileNotFoundError(
        "Could not locate firmware directory containing boot.py and code.py. "
        "Set PHONEHANDS_FIRMWARE to the firmware/ path of a phonehands checkout."
    )


def find_circuitpy_drives() -> list[Path]:
    """Find mounted drives containing boot_out.txt with CircuitPython."""
    found: list[Path] = []
    if os.name == "nt":
        for letter in string.ascii_uppercase:
            root = Path(f"{letter}:\\")
            try:
                boot_out = root / "boot_out.txt"
                if boot_out.is_file():
                    text = boot_out.read_text(encoding="utf-8", errors="replace")
                    if "CircuitPython" in text:
                        found.append(root)
            except Exception:
                continue
    else:
        for base in (Path("/Volumes"), Path("/media"), Path("/mnt"), Path("/run/media")):
            if not base.is_dir():
                continue
            for p in base.rglob("boot_out.txt"):
                try:
                    if "CircuitPython" in p.read_text(encoding="utf-8", errors="replace"):
                        found.append(p.parent)
                except Exception:
                    continue
    return found


def flash_board(
    drive: str | Path | None = None,
    mode: str = "composite",
    include_lib: bool = True,
    abs_kind: str = "mouse",
) -> dict:
    """Copy boot.py, code.py, settings.toml, and lib/ onto the target CIRCUITPY drive."""
    fw_src = find_firmware_source()

    if drive is None:
        # Ensure we see a Seeed/CircuitPython USB VID if serial ports are present
        drives = find_circuitpy_drives()
        if not drives:
            raise RuntimeError(
                "No CIRCUITPY drive found. Make sure the nRF52840 board is plugged in "
                "and flashed with CircuitPython."
            )
        target = drives[0]
    else:
        target = Path(drive)
        if not target.exists():
            raise RuntimeError(f"Target drive {target} does not exist.")

    boot_out = target / "boot_out.txt"
    board_id = ""
    if boot_out.is_file():
        board_id = boot_out.read_text(encoding="utf-8", errors="replace").strip()

    copied: list[str] = []
    for fname in ("boot.py", "code.py"):
        src = fw_src / fname
        dst = target / fname
        shutil.copy2(src, dst)
        copied.append(fname)

    # Write settings.toml: mode selects the HID personality, abs selects how the
    # absolute pointer is described (mouse axes vs a Digitizer touch surface).
    settings_path = target / "settings.toml"
    settings_content = f'PH_MODE = "{mode}"\nPH_ABS = "{abs_kind}"\n'
    settings_path.write_text(settings_content, encoding="utf-8")
    copied.append("settings.toml")

    lib_src = fw_src / "lib"
    if include_lib and lib_src.is_dir():
        lib_dst = target / "lib"
        lib_dst.mkdir(parents=True, exist_ok=True)
        for item in lib_src.rglob("*"):
            rel = item.relative_to(lib_src)
            dest_item = lib_dst / rel
            if item.is_dir():
                dest_item.mkdir(parents=True, exist_ok=True)
            else:
                dest_item.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(item, dest_item)
        copied.append("lib/")

    return {
        "drive": str(target),
        "board": board_id,
        "mode": mode,
        "abs": abs_kind,
        "copied": copied,
        "candidate_serial_ports": ph_board.candidate_ports(),
    }


def build_firmware_bundle(out_zip: str | Path) -> Path:
    """Create a drag-and-drop zip bundle of boot.py, code.py, settings.toml, and lib/."""
    fw_src = find_firmware_source()
    out_path = Path(out_zip).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fname in ("boot.py", "code.py"):
            zf.write(fw_src / fname, arcname=fname)
        zf.writestr("settings.toml", 'PH_MODE = "composite"\n')
        lib_src = fw_src / "lib"
        if lib_src.is_dir():
            for item in sorted(lib_src.rglob("*")):
                if item.is_file():
                    rel = item.relative_to(fw_src).as_posix()
                    zf.write(item, arcname=rel)
    return out_path
