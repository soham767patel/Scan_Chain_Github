"""Minimal SCPI over USBTMC for the Keysight EDU36311A bench supply.

    python tools/edu36311a.py "MEAS:VOLT? (@2:3)" "MEAS:CURR? (@2:3)"
    python tools/edu36311a.py status

Bench wiring (2026-11-29): CH2 = VCORE 1.2 V, CH3 = VDDIO 3.3 V.
Power-up: VDDIO (CH3) before VCORE (CH2); power-down in reverse.
Never change the CH3 current limit.
"""
import fcntl
import glob
import os
import sys

DEV = None


def find() -> str:
    """The supply's /dev/usbtmc* node, by *IDN? (the scope is USBTMC too, and
    the numbering follows plug order).  A device clear first, so a node left
    with an unread reply does not time out."""
    for path in sorted(glob.glob("/dev/usbtmc*")):
        try:
            fd = os.open(path, os.O_RDWR)
            try:
                fcntl.ioctl(fd, 0x5B02)            # USBTMC_IOCTL_CLEAR
                os.write(fd, b"*IDN?\n")
                if "EDU36311A" in os.read(fd, 4096).decode(errors="replace"):
                    return path
            finally:
                os.close(fd)
        except OSError:
            pass
    raise SystemExit("EDU36311A not found on any /dev/usbtmc*")


def q(cmd: str) -> str | None:
    """Send one SCPI command; return the reply for queries, else None."""
    global DEV
    DEV = DEV or find()
    fd = os.open(DEV, os.O_RDWR)
    try:
        os.write(fd, (cmd + "\n").encode())
        if "?" not in cmd.split()[0]:
            return None
        return os.read(fd, 4096).decode().strip()
    finally:
        os.close(fd)


def status() -> str:
    out = q("OUTP? (@2:3)").split(",")
    v = [float(x) for x in q("MEAS:VOLT? (@2:3)").split(",")]
    i = [float(x) * 1e3 for x in q("MEAS:CURR? (@2:3)").split(",")]
    lim = [float(x) * 1e3 for x in q("CURR? (@2:3)").split(",")]
    return (f"VCORE(CH2) out={out[0]} {v[0]:.4f} V {i[0]:7.3f} mA (limit {lim[0]:.0f} mA) | "
            f"VDDIO(CH3) out={out[1]} {v[1]:.4f} V {i[1]:7.3f} mA (limit {lim[1]:.0f} mA)")


if __name__ == "__main__":
    for c in sys.argv[1:]:
        print(status() if c == "status" else f"{c:28s} -> {q(c)}")
