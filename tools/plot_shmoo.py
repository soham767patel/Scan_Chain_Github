"""Shmoo plot (VCORE vs chip clock, pass / marginal / fail) from the sweep data.

    python tools/plot_shmoo.py [out.png]

Needs matplotlib (installed in .venv). Inputs (written by the characterization runs, in firmware/esp32_spectrum/build/lab):
  sweep_full.json       16-run clktest per point + clkfreq of all configs
  sweep_edges.json      33-run re-tests at the edges (override the sweep)
  overvolt_300mA.json   33-run re-tests >1.2 V with a 300 mA limit (override)
"""
import json
import math
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

LAB = Path(__file__).resolve().parents[1] / "firmware/esp32_spectrum/build/lab"
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "docs/shmoo.png"

# Tokens: status palette (reserved, always paired with a marker shape + label).
GOOD, WARN, CRIT = "#0aac23", "#fbb315", "#dc3c3d"
TEXT, TEXT2, GRID, AXIS, TRACK = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#d4d4d4"

full = json.load(open(LAB / "sweep_full.json"))["results"]
points = {}            # (v, cfg) -> (mhz, verdict, bad, runs)
for r in full:
    for c, t in r["tests"].items():
        if "mhz" not in t:
            continue
        bad = t["golden"] + t["b256"] + t["b1024"]
        runs = 3 + t["n256"] + t["n1024"]
        clean_fail = t["sram"] == 0 and t["nr"] == 0 and t["to256"] == 0 and t["to1024"] == 0
        verdict = ("PASS" if t["result"] == "PASS"
                   else "MARGINAL" if bad <= runs // 3 and clean_fail else "FAIL")
        points[(r["vset"], c)] = (t["mhz"], verdict, bad, runs)
for name in ("sweep_edges.json", "overvolt_300mA.json"):          # later files win
    p = LAB / name
    if p.exists():
        for e in json.load(open(p)):
            points[(e["v"], e["cfg"])] = (e["mhz"], e["verdict"], e["bad"], 33)

dead_v = min((r["vset"] for r in full if r["scan"] == "dead"), default=None)
configs = sorted({c for _, c in points}, key=lambda c: -max(m for (v, cc), (m, *_ ) in points.items() if cc == c))

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.edgecolor": AXIS,
                     "axes.labelcolor": TEXT2, "xtick.color": TEXT2, "ytick.color": TEXT2})
fig, ax = plt.subplots(figsize=(11, 7), dpi=150)
fig.patch.set_facecolor("white")

# Ring-oscillator tracks: one faint line per tested config, labelled at the right.
# Labels are spread apart (in log space) where the lines end close together.
ends = []
for c in configs:
    pts = sorted((v, m) for (v, cc), (m, *_ ) in points.items() if cc == c)
    ax.plot([p[0] for p in pts], [p[1] for p in pts], color=TRACK, lw=1, zorder=1)
    ends.append([math.log10(pts[-1][1]), pts[-1][0], pts[-1][1], c])
ends.sort()
MIN_SEP = 0.05                                   # decades between label baselines
for i in range(1, len(ends)):
    if ends[i][1] == ends[i - 1][1] and ends[i][0] - ends[i - 1][0] < MIN_SEP:
        ends[i][0] = ends[i - 1][0] + MIN_SEP
for y_log, v_end, m_end, c in ends:
    ax.annotate(f"0x{c}", (v_end, m_end), xytext=(v_end + 0.014, 10 ** y_log), textcoords="data",
                va="center", fontsize=8.5, color=TEXT2,
                arrowprops=dict(arrowstyle="-", color=TRACK, lw=0.6, shrinkA=0, shrinkB=4))

style = {"PASS": dict(marker="o", s=70, color=GOOD, edgecolors="white", linewidths=1.5, label="Pass (every FFT/SRAM word correct)"),
         "MARGINAL": dict(marker="^", s=95, color=WARN, edgecolors=TEXT, linewidths=0.8, label="Marginal (occasional bad runs)"),
         "FAIL": dict(marker="X", s=80, color=CRIT, edgecolors="white", linewidths=1.0, label="Fail")}
for verdict, st in style.items():
    xs = [v for (v, c), (m, vd, *_ ) in points.items() if vd == verdict]
    ys = [m for (v, c), (m, vd, *_ ) in points.items() if vd == verdict]
    ax.scatter(xs, ys, zorder=3, **st)

# Bad-run counts on the marginal points only (selective labels).
for (v, c), (m, vd, bad, runs) in points.items():
    if vd == "MARGINAL":
        crowded = v >= 1.3                       # failing configs sit just above
        ax.annotate(f"{bad}/{runs} bad", (v, m), xytext=(0, -15) if crowded else (0, 10),
                    textcoords="offset points", ha="center", fontsize=8, color=TEXT)

# References: signoff frequency, nominal VCORE, dead-scan region.
ax.axhline(200, color=TEXT2, lw=1, ls=(0, (4, 3)), zorder=0)
ax.annotate("200 MHz signoff (SS corner)", (0.665, 200), xytext=(0, 4), textcoords="offset points",
            fontsize=8.5, color=TEXT2)
ax.axvline(1.20, color=TEXT2, lw=1, ls=(0, (1, 3)), zorder=0)
ax.annotate("nominal 1.20 V", (1.20, 4.2), xytext=(4, 0), textcoords="offset points",
            fontsize=8.5, color=TEXT2)
if dead_v is not None:
    ax.axvspan(0.62, dead_v + 0.012, color="#f2f2f2", zorder=0)
    ax.annotate("scan chain\ndead", (dead_v, 12), ha="center", fontsize=8.5, color=TEXT2)

ax.set_yscale("log")
ticks = [5, 10, 20, 50, 100, 200, 500]
ax.set_yticks(ticks)
ax.set_yticklabels([str(t) for t in ticks])
ax.set_ylim(3.5, 650)
ax.set_xlim(0.62, 1.47)
ax.set_xticks([0.65, 0.70, 0.75, 0.80, 0.85, 0.90, 0.95, 1.00, 1.05, 1.10, 1.15, 1.20, 1.25, 1.30, 1.35, 1.40])
ax.tick_params(axis="x", labelsize=8.5)
ax.grid(True, which="major", color=GRID, lw=0.8)
ax.set_axisbelow(True)
for side in ("top", "right"):
    ax.spines[side].set_visible(False)
ax.set_xlabel("VCORE (V)")
ax.set_ylabel("Chip clock (MHz, ring oscillator; log scale)")
fig.suptitle("ECE598 Group 9 FFT shmoo — one chip, room temperature, VDDIO 3.3 V",
             x=0.07, ha="left", fontsize=13, color=TEXT, fontweight="bold")
ax.set_title("Each point: 3 golden + 10×256-pt + 3 or 20×1024-pt FFTs vs the bit-exact reference, "
             "and 1024 SRAM words. Lines link one clock config across VCORE.",
             loc="left", fontsize=9, color=TEXT2)
leg = ax.legend(loc="upper left", frameon=False, fontsize=9, labelcolor=TEXT)
fig.tight_layout()
fig.savefig(OUT, facecolor="white")
print(f"wrote {OUT} ({len(points)} points)")
