"""Minimal SCPI over USBTMC for the Keysight EDUX1052A oscilloscope.

    python tools/edux1052a.py "*IDN?" ":MEASure:VMAX? CHANnel1"
    python tools/edux1052a.py --png shot.png        # save a screenshot

The device node is found by *IDN? (the bench supply is also a USBTMC device).
"""
import glob
import os
import sys


def _idn(path: str) -> str:
    import fcntl
    fd = os.open(path, os.O_RDWR)
    try:
        fcntl.ioctl(fd, 0x5B02)        # device clear: drop any unread reply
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


def clear() -> None:
    """USBTMC device clear: recovers the link after a timed-out read."""
    import fcntl
    global DEV
    DEV = DEV or find()
    fd = os.open(DEV, os.O_RDWR)
    try:
        fcntl.ioctl(fd, 0x5B02)        # USBTMC_IOCTL_CLEAR
    finally:
        os.close(fd)


def _block(cmd: str) -> bytes:
    """Send a query that answers with an IEEE 488.2 definite-length block."""
    global DEV
    DEV = DEV or find()
    fd = os.open(DEV, os.O_RDWR)
    try:
        os.write(fd, (cmd + "\n").encode())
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
        return buf[start:start + size]
    finally:
        os.close(fd)


def waveform(source: str) -> tuple[list[float], list[float]]:
    """(time_s, volts) of the stopped acquisition for CHANnel1/2 or FUNCtion.

    Each source has its own record length (math is shorter than the
    channels), so always use the time axis returned with that source.
    """
    q(f":WAVeform:SOURce {source}")
    q(":WAVeform:FORMat BYTE")
    q(":WAVeform:POINts:MODE RAW")
    q(":WAVeform:POINts MAX")
    pre = [float(x) for x in q(":WAVeform:PREamble?").split(",")]
    xinc, xorg, xref, yinc, yorg, yref = pre[4:10]
    data = _block(":WAVeform:DATA?")
    t = [xorg + (i - xref) * xinc for i in range(len(data))]
    v = [(b - yref) * yinc + yorg for b in data]
    return t, v


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["--png"]:
        screenshot(args[1])
        print(f"saved {args[1]}")
    else:
        for c in args:
            print(f"{c:36s} -> {q(c)}")
