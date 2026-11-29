"""Send one console command to the ESP32 spectrum firmware and print the reply.

    python tools/esp_cmd.py wiring [--port /dev/ttyUSB0] [--timeout 30]

Opens the port without resetting the board, sends the command, and
prints everything until the firmware's next "READY" line (or the timeout).
Needs pyserial (the ESP-IDF Python environment has it).
"""
import argparse
import sys
import time

import serial


def run(port: str, command: str, timeout: float) -> int:
    s = serial.Serial()
    s.port, s.baudrate, s.timeout = port, 115200, 0.1
    # Keep DTR and RTS both asserted, the state the OS sets on open: the
    # DevKitC auto-reset circuit pulls EN low only when RTS and DTR differ.
    s.dtr = True
    s.rts = True
    s.open()
    try:
        s.reset_input_buffer()
        s.write((command + "\n").encode())
        end, buf = time.time() + timeout, b""
        while time.time() < end:
            buf += s.read(4096)
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                text = line.decode(errors="replace").rstrip()
                print(text, flush=True)
                if text == "READY" or text.startswith("READY "):
                    return 0
        print(f"(timeout after {timeout:g} s)")
        return 1
    finally:
        s.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("command")
    ap.add_argument("--port", default="/dev/ttyUSB0")
    ap.add_argument("--timeout", type=float, default=30.0)
    a = ap.parse_args()
    sys.exit(run(a.port, a.command, a.timeout))
