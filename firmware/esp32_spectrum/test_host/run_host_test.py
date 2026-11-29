"""Check the firmware's reference FFT against fft_golden.py on this PC.

    python firmware/esp32_spectrum/test_host/run_host_test.py

No ESP32 or chip needed: writes vectors from the Python model, compiles
test_fft_ref.cpp + ../main/fft_ref.cpp with g++, and compares bit for bit.
"""
from pathlib import Path
import random
import struct
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
MAIN = HERE.parent / "main"
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))

import fft_golden  # noqa: E402


def half_vectors(path):
    """float32 bit patterns -> fft_golden.bits() of that value."""
    rng = random.Random(1)
    patterns = set(rng.getrandbits(32) for _ in range(200_000))
    for base in (0x33000000, 0x38800000, 0x477FE000, 0x477FF000, 0x3F800000):
        patterns.update(base + d for d in range(-4096, 4097))   # rounding edges
    for e in range(0x60, 0x90):                                  # halfway points
        for m in range(0, 1 << 23, 1 << 12):
            patterns.add((e << 23) | m)
    lines = []
    for p in sorted(patterns):
        for sign in (0, 0x80000000):
            bits = (p & 0x7FFFFFFF) | sign
            value = struct.unpack("<f", struct.pack("<I", bits))[0]
            if value != value:
                continue                                         # NaN
            lines.append(f"{bits:08x} {fft_golden.bits(value):04x}")
    path.write_text("\n".join(lines) + "\n")
    return len(lines)


def fft_vectors(path):
    lines, cases = [], 0
    for points in (8, 16, 32, 64, 128, 256, 512, 1024):
        full = points.bit_length() - 1
        for stages in sorted({1, max(1, full // 2), full}):
            for seed in range(3):
                inputs, expected = fft_golden.generate_vectors(points, stages, seed)
                lines.append(f"{points} {stages}")
                lines.append(" ".join(f"{w:08x}" for w in inputs))
                lines.append(" ".join(f"{w:08x}" for w in expected))
                cases += 1
    # Large inputs push 1024-point sums past 65504: exercises inf handling.
    rng = random.Random(7)
    inputs = [fft_golden.pack((rng.uniform(-200, 200), rng.uniform(-200, 200)))
              for _ in range(1024)]
    lines.append("1024 10")
    lines.append(" ".join(f"{w:08x}" for w in inputs))
    lines.append(" ".join(f"{w:08x}" for w in fft_golden.expected_words(inputs, 10)))
    path.write_text("\n".join(lines) + "\n")
    return cases + 1


def main():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        n_half = half_vectors(tmp / "half.txt")
        n_fft = fft_vectors(tmp / "fft.txt")
        print(f"generated {n_half} binary16 cases and {n_fft} FFT cases from fft_golden.py")
        exe = tmp / "test_fft_ref"
        subprocess.run(["g++", "-std=c++17", "-O2", "-Wall", "-Wextra", "-Werror",
                        f"-I{MAIN}", str(HERE / "test_fft_ref.cpp"),
                        str(MAIN / "fft_ref.cpp"), "-o", str(exe)], check=True)
        return subprocess.run([str(exe), str(tmp / "half.txt"), str(tmp / "fft.txt")]).returncode


if __name__ == "__main__":
    sys.exit(main())
