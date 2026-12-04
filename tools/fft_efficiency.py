"""Energy per 1024-point FFT and throughput at each VCORE, from a voltage
sweep (tools/fft_voltage_power.py summary.json).

Energy per FFT = average VCORE power while computing x compute time, the
same as P x N / throughput (the formula behind the literature table's
"this work" column: 60.3 mW x 1024 / 800 MS/s = 77.2 nJ).

    .venv/bin/python tools/fft_efficiency.py docs/power/voltage [more dirs ...]
Prints a markdown table per sweep and the most efficient point.
"""
import json
import sys
from pathlib import Path


def rows(d):
    s = json.loads((Path(d) / "summary.json").read_text())["voltages"]
    out = []
    for k in sorted(s, key=float):
        r = s[k]
        t, p = r["compute_window_us"], r["avg_compute_mW"]
        out.append({"chip_V": r["chip_V"], "config": r["config"], "MHz": r["clock_MHz_at_chip_V"],
                    "P_mW": p, "T_us": t, "MSps": 1024 / t, "E_nJ": p * t,
                    "burst_nJ": r["burst_energy_nJ"], "passed": r["passed"]})
    return out


def markdown(rs):
    lines = ["| Chip V | Config | Clock (MHz) | Power while computing (mW) | Compute time (µs) | "
             "Throughput (MS/s) | Energy per FFT (nJ) | FFT share above the started level (nJ) |",
             "|---|---|---|---|---|---|---|---|"]
    for r in rs:
        lines.append(f"| {r['chip_V']:.3f} | {r['config']} | {r['MHz']:.0f} | {r['P_mW']:.1f} | {r['T_us']:.2f} | "
                     f"{r['MSps']:.1f} | **{r['E_nJ']:.0f}** | {r['burst_nJ']:.0f} |")
    return "\n".join(lines)


def best(rs):
    return min((r for r in rs if r["passed"]), key=lambda r: r["E_nJ"])


if __name__ == "__main__":
    for d in sys.argv[1:]:
        rs = rows(d)
        b = best(rs)
        print(f"## {d}\n\n{markdown(rs)}\n\nMost efficient: {b['chip_V']:.3f} V, {b['MHz']:.0f} MHz, "
              f"{b['P_mW']:.1f} mW, {b['E_nJ']:.0f} nJ per FFT, {b['MSps']:.1f} MS/s\n")
