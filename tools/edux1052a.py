"""Minimal SCPI over USBTMC for the Keysight EDUX1052A oscilloscope.

    python tools/edux1052a.py "*IDN?" ":MEASure:VMAX? CHANnel1"
    python tools/edux1052a.py --png shot.png        # save a screenshot

The device node is found by *IDN? (the bench supply is also a USBTMC device).
"""
import glob
import os
import sys


def _idn(path: str) -> str:
    fd = os.open(path, os.O_RDWR)
    try:
        os.write(fd, b"*IDN?\n")
        return os.read(fd, 4096).decode(errors="replace")
    finally:
        os.close(fd)


def find() -> str:
    for path in sorted(glob.glob("/dev/usbtmc*")):
        try:
            if "EDUX1052A" in _idn(path):
                return path
        except OSError:
            pass
    raise SystemExit("EDUX1052A not found on any /dev/usbtmc*")


DEV = None


def q(cmd: str) -> str | None:
    """Send one command; return the reply for queries, else None."""
    global DEV
    DEV = DEV or find()
    fd = os.open(DEV, os.O_RDWR)
    try:
        os.write(fd, (cmd + "\n").encode())
        if "?" not in cmd.split()[0]:
            return None
        return os.read(fd, 65536).decode(errors="replace").strip()
    finally:
        os.close(fd)


def screenshot(path: str) -> None:
    """Save the scope screen as PNG (IEEE 488.2 definite-length block)."""
    global DEV
    DEV = DEV or find()
    fd = os.open(DEV, os.O_RDWR)
    try:
        os.write(fd, b":DISPlay:DATA? PNG, COLor\n")
        buf = b""
        while len(buf) < 2:
            buf += os.read(fd, 1 << 20)
        ndig = int(buf[1:2])
        while len(buf) < 2 + ndig:
            buf += os.read(fd, 1 << 20)
        size = int(buf[2:2 + ndig])
        start = 2 + ndig
        while len(buf) < start + size:
            buf += os.read(fd, 1 << 20)
        with open(path, "wb") as f:
            f.write(buf[start:start + size])
    finally:
        os.close(fd)


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["--png"]:
        screenshot(args[1])
        print(f"saved {args[1]}")
    else:
        for c in args:
            print(f"{c:36s} -> {q(c)}")
