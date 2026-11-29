"""Check a Saleae capture of the wiring pattern (FT232H wiring check or the
ESP32 firmware's `wiring` command) and identify each channel.

    python tools/saleae_wiring_check.py path/to/digital.csv

Expected channels: 0 phi | 1 phi_bar | 2 data_in | 3 data_out |
4 load_chip | 5 load_chain | 6 rst_n | 7 slow_clk_o.
Pulse counts identify pins: phi 1, phi_bar 2, data_in 3, load_chip 5,
load_chain 6 (2 ms pulses, chip in reset).
"""
import csv
import statistics
import sys

NAMES = ["phi", "phi_bar", "data_in", "data_out", "load_chip", "load_chain", "rst_n", "slow_clk_o"]
EXPECT_2MS = {"phi": 1, "phi_bar": 2, "data_in": 3, "load_chip": 5, "load_chain": 6}

rows = list(csv.reader(open(sys.argv[1])))[1:]
t = [float(r[0]) for r in rows]
lv = [[int(x) for x in r[1:]] for r in rows]


def pulses(ch):
    out, rise = [], (t[0] if lv[0][ch] else None)
    for i in range(1, len(t)):
        if lv[i][ch] != lv[i - 1][ch]:
            if lv[i][ch]:
                rise = t[i]
            elif rise is not None:
                out.append((rise, t[i]))
                rise = None
    if rise is not None:
        out.append((rise, None))
    return out


P = {n: pulses(i) for i, n in enumerate(NAMES)}
ok = True
print(f"{'ch':<3}{'signal':<12}{'2 ms pulses':>12}{'expect':>8}  notes")
for i, n in enumerate(NAMES):
    ps = P[n]
    long_p = [(r, f) for r, f in ps if f and 0.5e-3 < f - r < 5e-3]
    note = ""
    if n in EXPECT_2MS:
        good = len(long_p) == EXPECT_2MS[n]
        ok &= good
        note = "OK" if good else "MISMATCH"
        exp = EXPECT_2MS[n]
    else:
        exp = "-"
        if n == "data_out":
            note = f"{len(ps)} high pulses (chain marker)"
            ok &= len(ps) > 0
        elif n == "rst_n":
            hi = [(r, f) for r, f in ps if f and f - r > 0.1]
            note = f"high windows >100 ms: {[round((f - r) * 1e3) for r, f in hi]} ms"
            ok &= len(hi) == 1
        elif n == "slow_clk_o":
            rises = [r for r, f in ps]
            if len(rises) > 2:
                per = statistics.median(rises[k + 1] - rises[k] for k in range(len(rises) - 1))
                note = f"{len(rises)} rising edges, {1 / per / 1e3:.2f} kHz (chip clock {1024 / per / 1e6:.1f} MHz)"
            else:
                note = "no toggling"
                ok = False
    print(f"{i:<3}{n:<12}{len(long_p):>12}{exp!s:>8}  {note}")

# fast-burst timing on phi / phi_bar
ph = [(r, f) for r, f in P["phi"] if f and f - r < 50e-6]
pb = [(r, f) for r, f in P["phi_bar"] if f and f - r < 50e-6]
if ph and pb:
    hi = statistics.median(f - r for r, f in ph)
    per = statistics.median(b[0] - a[0] for a, b in zip(ph, ph[1:]) if b[0] - a[0] < 20e-6)
    overl = sum(1 for r, f in ph for r2, f2 in pb if r2 < f and r < f2)
    print(f"\nshift timing: phi high {hi * 1e9:.0f} ns, bit period {per * 1e9:.0f} ns, "
          f"phi/phi_bar overlaps {overl}")
    ok &= overl == 0
print("\nPASS" if ok else "\nFAIL")
sys.exit(0 if ok else 1)
