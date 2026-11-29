"""Chip clock per rst_n-release window from a Saleae CSV export.

    python tools/saleae_clock_windows.py digital.csv [pcnt_log.txt]

Expects two exported channels: rst_n first, slow_clk_o second (e.g. CH6,
CH7). For each window where rst_n is high for > 20 ms, prints the chip clock
(slow_clk_o x 1024) from the mean period over the window. With a log of the
firmware's "CLKFREQ ..." lines (same order), prints them side by side.
"""
import csv
import re
import sys

with open(sys.argv[1]) as fh:
    rd = csv.reader(fh)
    next(rd)
    t, rst, clk = [], [], []
    for r in rd:
        t.append(float(r[0]))
        rst.append(int(r[1]))
        clk.append(int(r[2]))

windows, rise = [], None
for i in range(1, len(t)):
    if rst[i] and not rst[i - 1]:
        rise = t[i]
    elif not rst[i] and rst[i - 1] and rise is not None:
        if t[i] - rise > 0.02:
            windows.append((rise, t[i]))
        rise = None

pcnt = []
if len(sys.argv) > 2:
    for line in open(sys.argv[2]):
        m = re.search(r"cfg (0x[0-9A-F]+).*?([\d.]+) MHz", line)
        if m:
            pcnt.append((m[1], float(m[2])))

print(f"{len(windows)} release windows")
for k, (a, b) in enumerate(windows):
    rises = [t[i] for i in range(1, len(t)) if a + 0.003 < t[i] < b - 0.001 and clk[i] and not clk[i - 1]]
    mhz = (len(rises) - 1) / (rises[-1] - rises[0]) * 1024 / 1e6 if len(rises) > 2 else float("nan")
    extra = ""
    if k < len(pcnt):
        cfg, p = pcnt[k]
        extra = f" | firmware {cfg}: {p:8.2f} MHz ({(p - mhz) / mhz * 100:+.2f} %)"
    print(f"window {k:2d}: {(b - a) * 1e3:6.1f} ms  Saleae {mhz:8.2f} MHz{extra}")
