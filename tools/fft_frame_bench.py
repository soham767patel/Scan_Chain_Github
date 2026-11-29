"""Measure the Group 9 FFT frame time through the FT232H, as a demo would run it.

    python tools/fft_frame_bench.py [--points 128 256] [--frames 20]

One connection (tests/test_joe_fft.connected: clock config, rst_n released),
then back-to-back frames:

    config   reset=0, start=0, point, stage, reset=1   (5 register writes)
    load     N SRAM writes      (ScanBus.write_many: streamed, no round trips)
    compute  start=1, poll done (scan reads) until bit 0 is set
    unload   N SRAM reads       (ScanBus.read_many: 5 reads per round trip)

--single uses one write()/read() call per access instead, for comparison.

No read-back of inputs or registers inside the timed frame (that is what
test_joe_fft.py is for), but every frame's output is compared with
fft_golden.py afterwards and any mismatch is reported.
"""
import argparse
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests"))

from fft_golden import generate_vectors          # noqa: E402
from test_joe_fft import REGISTERS, connected    # noqa: E402


def frame(bus, inputs, stages, single=False):
    n = len(inputs)
    t0 = time.perf_counter()
    bus.write(REGISTERS["reset"], 0)
    bus.write(REGISTERS["start"], 0)
    bus.write(REGISTERS["point"], n.bit_length() - 1 - 3)
    bus.write(REGISTERS["stage"], stages - 1)
    bus.write(REGISTERS["reset"], 1)
    t1 = time.perf_counter()
    if single:
        for addr, value in enumerate(inputs):
            bus.write(addr, value)
    else:
        bus.write_many(list(enumerate(inputs)))
    t2 = time.perf_counter()
    bus.write(REGISTERS["start"], 1)
    polls = 0
    while True:
        polls += 1
        value, ready = bus.read(REGISTERS["done"])
        if ready and value & 1:
            break
        if polls > 10000:
            raise RuntimeError("done never asserted")
    t3 = time.perf_counter()
    results = [bus.read(a) for a in range(n)] if single else bus.read_many(range(n))
    out = []
    for addr, (value, ready) in enumerate(results):
        if not ready:
            raise RuntimeError(f"read of SRAM 0x{addr:03X} returned ready=0")
        out.append(value)
    t4 = time.perf_counter()
    return out, (t1 - t0, t2 - t1, t3 - t2, t4 - t3, t4 - t0), polls


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--points", type=int, nargs="+", default=[128, 256])
    ap.add_argument("--frames", type=int, default=20)
    ap.add_argument("--single", action="store_true",
                    help="one USB transfer per access (no batching)")
    ap.add_argument("--serial", default=None)
    args = ap.parse_args()

    with connected(args.serial) as bus:
        for n in args.points:
            stages = n.bit_length() - 1
            vectors = [generate_vectors(n, stages, seed) for seed in range(4)]
            times, polls, bad = [], [], 0
            for k in range(args.frames):
                inputs, expected = vectors[k % len(vectors)]
                out, t, p = frame(bus, inputs, stages, args.single)
                bad += out != expected
                times.append(t)
                polls.append(p)
            med = [statistics.median(col) * 1e3 for col in zip(*times)]
            accesses = 5 + n + 1 + statistics.median(polls) + n
            print(f"{n:5d} points, {args.frames} frames, {bad} with wrong output | "
                  f"frame {med[4]:7.2f} ms ({1e3 / med[4]:5.1f} fps) = config {med[0]:.2f} + "
                  f"load {med[1]:.2f} + compute {med[2]:.2f} ({statistics.median(polls):.0f} polls) + "
                  f"unload {med[3]:.2f} ms | {med[4] * 1e3 / accesses:.0f} us/access", flush=True)


if __name__ == "__main__":
    main()
