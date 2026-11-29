"""Preview the spectrum screen on this PC and check dBFS calibration.

    python firmware/esp32_spectrum/test_host/run_render.py [out.png]

Compiles render_view.cpp with the firmware's spectrum/FFT code and a fake
320x240 LCD, runs synthetic audio through it, and saves the screen as a PNG.
"""
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import zlib

HERE = Path(__file__).resolve().parent
MAIN = HERE.parent / "main"
W, H = 320, 240


def write_png(path, rgb):
    raw = b"".join(b"\x00" + rgb[y * W * 3:(y + 1) * W * 3] for y in range(H))

    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))
    path.write_bytes(b"\x89PNG\r\n\x1a\n"
                     + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "preview.png"
    with tempfile.TemporaryDirectory() as tmp:
        exe, rgb = Path(tmp) / "render_view", Path(tmp) / "screen.rgb"
        subprocess.run(["g++", "-std=c++17", "-O2", "-Wall", "-Wextra", f"-I{MAIN}",
                        str(HERE / "render_view.cpp"), str(MAIN / "spectrum.cpp"),
                        str(MAIN / "fft_ref.cpp"), "-o", str(exe)], check=True)
        rc = subprocess.run([str(exe), str(rgb)]).returncode
        write_png(out, rgb.read_bytes())
    print(f"wrote {out}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
