"""Peak VCORE current of each saved 1.2 V capture (size sweep and patterns).

Offline, from the CSVs in docs/power and docs/power/patterns.  For each
capture: the raw peak at the shunt (low-passed by the board decap) and the
reconstructed on-chip peak, by A (2-pole model from the same session's 8 pt
step) and B' (I - C dV/dt with the C that flattens that step); see
tools/fft_power_recon.py.  Both are smoothed over 1 us, so they are peaks of
1 us averages: bursts shorter than that (<= 128 pt) read low.

    .venv/bin/python tools/fft_power_peaks.py [--dir docs/power]   # writes DIR/peaks.json
"""
import csv
import gzip
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import fft_power_recon as R  # noqa: E402

DOCS = ROOT / "docs/power"


def load(path):
    with gzip.open(path, "rt") as f:
        a = np.array(list(csv.reader(f))[1:], float)
    return a[:, 0], a[:, 1], a[:, 3] * 1e-3            # time_us, CH1 V, current A


def peaks(ref_path, items):
    t, v8, i8 = load(ref_path)
    dt = (t[1] - t[0]) * 1e-6
    w = round(1e-6 / dt)
    c8, cv8 = R.clean(i8), R.clean(v8)
    fit = R.fit_two_pole(t, c8)
    m = (t > 1) & (t < 40)
    cfit = min((float(np.std(R.recon_cap(c8, cv8, dt, c * 1e-6, w)[m])), c)
               for c in np.arange(2, 20.01, 0.1))[1]
    settled = float(c8[(t > 30) & (t < 80)].mean())
    win = (t > -1) & (t < 40)
    out = {}
    for name, path in items:
        _, v1, i = load(path)
        ci, cv = R.clean(i), R.clean(v1)
        a = settled + R.recon_model(ci - c8, dt, fit["tau1_us"] * 1e-6, fit["tau2_us"] * 1e-6, w)
        b = R.recon_cap(ci, cv, dt, cfit * 1e-6, w)
        out[name] = {"raw_peak_mA": float(ci[win].max()) * 1e3, "peak_A_mA": float(a[win].max()) * 1e3,
                     "peak_Bfit_mA": float(b[win].max()) * 1e3, "chip_V_idle": float(cv[t < -1].mean()),
                     "chip_V_min": float(cv[win].min())}
    return {"fit": fit, "cap_fitted_uF": cfit, "captures": out}


def main() -> int:
    import argparse
    global DOCS
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", type=Path, default=DOCS)
    DOCS = ap.parse_args().dir
    sizes = [8, 16, 32, 64, 128, 256, 512, 1024]
    res = {"sizes": peaks(DOCS / "fft_0008pt_current.csv.gz",
                          [(str(p), DOCS / f"fft_{p:04d}pt_current.csv.gz") for p in sizes])}
    pats = json.loads((DOCS / "patterns/summary.json").read_text())["patterns"]
    res["patterns_512pt"] = peaks(DOCS / "patterns/ref_8pt_current.csv.gz",
                                  [(k, DOCS / f"patterns/{k}_current.csv.gz") for k in pats])
    (DOCS / "peaks.json").write_text(json.dumps(res, indent=2))
    for group, r in res.items():
        print(f"\n{group}: raw / A / B' peak (mA)")
        for k, v in r["captures"].items():
            print(f"  {k:16s} {v['raw_peak_mA']:6.1f} {v['peak_A_mA']:6.1f} {v['peak_Bfit_mA']:6.1f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
