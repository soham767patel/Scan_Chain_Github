"""Static (leakage) VCORE current with the chip held in reset.

rst_n low (the ring oscillator is stopped in reset), clk_i and bypass_i low,
then VCORE stepped through the list; at each step N readbacks of the supply
current are averaged.  The supply readback has an offset of tens of uA, so
the same is read at VCORE = 0 V (output on: the normal intermediate state of
the power-up order, VDDIO up and VCORE not yet) and subtracted.  The shunt
drop at these currents is ~10 uV, so the chip sees the supply setting.
VCORE never goes above 1.40 V.

    .venv/bin/python tools/static_power.py --out docs/chip2/power/static
"""
import argparse
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import edu36311a as supply  # noqa: E402
from ece598_board import Board  # noqa: E402

VOLTS = [0.70, 0.75, 0.80, 0.85, 0.90, 0.95, 1.00, 1.05, 1.10, 1.15, 1.20, 1.25, 1.30, 1.35, 1.40]


def read_current(n, settle):
    time.sleep(settle)
    vals = [float(supply.q("MEAS:CURR? (@2)")) for _ in range(n)]
    v = float(supply.q("MEAS:VOLT? (@2)"))
    return v, statistics.mean(vals), statistics.pstdev(vals)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--settle", type=float, default=1.0)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    st = supply.status()
    print("supply:", st, flush=True)
    if "VDDIO(CH3) out=1" not in st or "VCORE(CH2) out=1" not in st:
        raise SystemExit("power VDDIO (CH3) then VCORE (CH2) first")
    v_start = float(supply.q("VOLT? (@2)"))
    rows = []
    try:
        with Board.open() as b:
            b.set(rst_n=0)
            b.set(clk_i=0, bypass_i=0)
            # zero reference at 0 V, then up, then back down (checks drift / hysteresis)
            seq = [0.0] + VOLTS + VOLTS[::-1][1:] + [0.0]
            for v in seq:
                if not 0 <= v <= 1.40:
                    raise ValueError(v)
                supply.q(f"VOLT {v:.4f},(@2)")
                vm, i, sd = read_current(args.n, args.settle)
                rows.append({"v_set": v, "v_meas": vm, "i_A": i, "i_sd_A": sd})
                print(f"  {v:.3f} V (meas {vm:.4f}): {i * 1e6:8.2f} uA  sd {sd * 1e6:6.2f} uA", flush=True)
    finally:
        supply.q(f"VOLT {v_start:.4f},(@2)")
        print(f"VCORE back to {v_start:.4f} V; chip in reset", flush=True)
    zero = statistics.mean(r["i_A"] for r in rows if r["v_set"] == 0.0)
    by_v = {}
    for r in rows:
        if r["v_set"] > 0:
            by_v.setdefault(r["v_set"], []).append(r["i_A"] - zero)
    table = [{"v": v, "leak_uA": statistics.mean(x) * 1e6, "up_down_diff_uA": (max(x) - min(x)) * 1e6,
              "leak_uW": statistics.mean(x) * v * 1e6} for v, x in sorted(by_v.items())]
    (args.out / "static_power.json").write_text(json.dumps(
        {"date": time.strftime("%Y-%m-%d %H:%M"), "zero_offset_uA": zero * 1e6, "n_per_point": args.n,
         "raw": rows, "leakage": table}, indent=1))
    print(f"\nzero offset {zero * 1e6:.2f} uA (subtracted)")
    for t in table:
        print(f"  {t['v']:.2f} V: {t['leak_uA']:7.2f} uA  ({t['leak_uW']:7.2f} uW)  up/down diff {t['up_down_diff_uA']:.2f} uA")

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(7, 4.5), dpi=140)
    ax.plot([t["v"] for t in table], [t["leak_uA"] for t in table], "o-", label="current")
    ax.set_xlabel("VCORE (V), chip in reset")
    ax.set_ylabel("static VCORE current (µA)")
    ax2 = ax.twinx()
    ax2.plot([t["v"] for t in table], [t["leak_uW"] for t in table], "s--", color="C1", label="power")
    ax2.set_ylabel("static power (µW)", color="C1")
    ax.grid(alpha=0.3)
    ax.set_title("Static VCORE current, chip held in reset", fontsize=10)
    fig.tight_layout()
    fig.savefig(args.out / "static_power.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
