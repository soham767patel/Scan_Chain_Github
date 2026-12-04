"""Shmoo plots (VCORE vs chip clock: pass / marginal / fail), two versions.

    .venv/bin/python tools/plot_shmoo.py

Writes docs/shmoo_log.png (log clock axis, every point) and
docs/shmoo_above1v.png (linear clock axis, VCORE >= 1.0 V).  Inputs, copied
from the 2026-11-29 characterization runs into docs/shmoo_data/:
  sweep_full.json       16-run clktest per point + clkfreq of all configs
  sweep_edges.json      33-run re-tests at the edges (override the sweep)
  overvolt_300mA.json   33-run re-tests >1.2 V with a 300 mA limit (override)
"""
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "docs/shmoo_data"

GOOD, WARN, CRIT = "#2fb34a", "#f2a81d", "#e03a3a"
TEXT, TEXT2 = "#191919", "#555555"


def load_points():
    full = json.load(open(DATA / "sweep_full.json"))["results"]
    points = {}                                   # (v, cfg) -> (mhz, verdict)
    for r in full:
        for c, t in r["tests"].items():
            if "mhz" not in t:
                continue
            bad = t["golden"] + t["b256"] + t["b1024"]
            runs = 3 + t["n256"] + t["n1024"]
            clean_fail = t["sram"] == 0 and t["nr"] == 0 and t["to256"] == 0 and t["to1024"] == 0
            verdict = ("PASS" if t["result"] == "PASS"
                       else "MARGINAL" if bad <= runs // 3 and clean_fail else "FAIL")
            points[(r["vset"], c)] = (t["mhz"], verdict)
    for name in ("sweep_edges.json", "overvolt_300mA.json"):          # later files win
        p = DATA / name
        if p.exists():
            for e in json.load(open(p)):
                points[(e["v"], e["cfg"])] = (e["mhz"], e["verdict"])
    return points


def plot(points, out, log, vmin):
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11})
    fig, ax = plt.subplots(figsize=(8, 5.5), dpi=150)
    style = {"PASS": (GOOD, "success"), "MARGINAL": (WARN, "marginal (occasional bad runs)"), "FAIL": (CRIT, "fail")}
    for verdict, (color, label) in style.items():
        pts = [(v, m) for (v, c), (m, vd) in points.items() if vd == verdict and v >= vmin - 1e-9]
        ax.scatter([p[0] for p in pts], [p[1] for p in pts], s=55 if log else 70, color=color,
                   edgecolors="#333333", linewidths=0.6, label=label, zorder=3)
    if log:
        ax.set_yscale("log")
        ticks = [5, 10, 20, 50, 100, 200, 500]
        ax.set_yticks(ticks)
        ax.set_yticklabels([str(t) for t in ticks])
    vs = sorted({v for v, _ in points if v >= vmin - 1e-9})
    step = 2 if len(vs) > 10 else 1
    ax.set_xticks(vs[::step] if log else vs)
    ax.set_xticklabels([f"{v:.3f}".rstrip("0") if round(v * 100) != v * 100 else f"{v:.2f}"
                        for v in (vs[::step] if log else vs)], fontsize=9)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.set_xlabel("VDD$_{core}$ (V)")
    ax.set_ylabel("Observed F$_{clk}$ (MHz)" + (", log scale" if log else ""))
    ax.grid(True, color="#ececec", lw=0.8, zorder=0)
    ax.set_axisbelow(True)
    ax.legend(loc="lower right", frameon=True, framealpha=1, edgecolor="#cccccc", fontsize=9)
    fig.tight_layout()
    fig.savefig(out, facecolor="white")
    plt.close(fig)
    n = sum(1 for (v, _) in points if v >= vmin - 1e-9)
    print(f"wrote {out} ({n} points)")


def main():
    points = load_points()
    plot(points, ROOT / "docs/shmoo_log.png", log=True, vmin=0)
    plot(points, ROOT / "docs/shmoo_above1v.png", log=False, vmin=1.0)


if __name__ == "__main__":
    main()
