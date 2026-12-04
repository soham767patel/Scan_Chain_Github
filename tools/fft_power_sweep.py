"""VCORE current of one FFT start, swept over point counts.

Bench (2026-12-03): 0.5 ohm shunt in VCORE; scope CH2 = supply side
(pre-shunt), CH1 = chip side (post-shunt), both 1x, grounds on chip GND;
EXT trigger on FT232H D6.  test_joe_fft.py --wait raises D6 inside the start
write's own USB transfer, right at the commit edge; the scope is armed only
after the FT232H is open (opening it glitches D6).

    .venv/bin/python tools/fft_power_sweep.py [--reps 3] [--out docs/power]

Per point count: a scope screenshot, the first run's waveform (CSV, 10 ns
steps), and per-run numbers in summary.json; plus an overlay plot.
"""
import argparse
import csv
import gzip
import json
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import edux1052a as scope  # noqa: E402

SHUNT_OHM = 0.5
VCORE_V = 1.2


def setup_scope(tscale: float) -> None:
    for c in [":TIMebase:MODE MAIN", f":TIMebase:SCALe {tscale}", ":TIMebase:REFerence LEFT",
              ":TIMebase:POSition 0", ":TRIGger:MODE EDGE", ":TRIGger:EDGE:SOURce EXTernal",
              ":TRIGger:EDGE:SLOPe POSitive", ":TRIGger:EDGE:LEVel 2.5", ":TRIGger:SWEep NORMal",
              ":ACQuire:TYPE HRESolution", ":FUNCtion:OPERation SUBTract",
              ":CHANnel1:COUPling DC", ":CHANnel2:COUPling DC",          # a live view may have left AC
              ":FUNCtion:SOURce1 CHANnel2", ":FUNCtion:SOURce2 CHANnel1",
              ":FUNCtion:DISPlay 1", ":FUNCtion:SCALe 10E-3", ":FUNCtion:OFFSet 30E-3"]:
        scope.q(c)


def run_once(points: int, seed: int, extra: tuple = ()) -> bool:
    """Run the FFT test; arm the scope at READY. True if the test passed.
    extra: more test_joe_fft.py arguments, e.g. ("--input", f, "--expected", g)."""
    p = subprocess.Popen([sys.executable, "-u", str(ROOT / "tests/test_joe_fft.py"), "--wait",
                          "--points", str(points), "--seed", str(seed), *map(str, extra)],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    passed = False
    for line in p.stdout:
        if line.startswith("READY"):
            scope.q("*CLS")
            scope.q(":TER?")
            scope.q(":SINGle")
            time.sleep(0.3)
            p.stdin.write("\n")
            p.stdin.flush()
        passed |= line.startswith("PASS")
    p.wait()
    time.sleep(0.3)
    return passed and p.returncode == 0


def channels() -> tuple[list[float], list[float], list[float]]:
    """(time_s, CH1 post-shunt V, CH2 pre-shunt V)."""
    t1, c1 = scope.waveform("CHANnel1")
    t2, c2 = scope.waveform("CHANnel2")
    if len(t1) != len(t2):
        raise RuntimeError("CH1/CH2 record lengths differ")
    return t1, c1, c2


def screenshot_problems(path) -> list[str]:
    """Check a saved scope screenshot (800x503 PNG): each trace colour present
    in the graticule, and no "Query INTERRUPTED" banner.  Empty = fine."""
    import numpy as np
    from PIL import Image
    a = np.asarray(Image.open(path).convert("RGB")).astype(int)
    g = a[45:445, 18:655]
    r_, g_, b_ = g[..., 0], g[..., 1], g[..., 2]
    found = {"CH1 (orange)": ((r_ > 150) & (g_ > 80) & (g_ < 170) & (b_ < 80)).sum(),
             "CH2 (green)": ((g_ > 120) & (r_ < 100) & (b_ < 100)).sum(),
             "math (pink)": ((r_ > 200) & (b_ > 150) & (g_ < 170)).sum()}
    out = [f"{k} trace missing ({n} px)" for k, n in found.items() if n < 300]
    if a[80:96, 280:395].mean() < 225:
        out.append("'Query INTERRUPTED' banner")
    return out


def onset_us(t, i, step_a: float = 2e-3) -> float | None:
    """When the start step (25 -> 40 mA) begins, in us from the trigger.

    The start commit always steps the current up, so a capture whose step is
    not at t = 0 triggered on something else (ground bounce on the EXT input
    during the scan write was seen 8-60 us early with a 1.6 V level).  The
    board decap's ~2.2 us two-pole low-pass delays the visible rise, so the
    threshold is small (+2 mA) and the onset is allowed up to +2.5 us."""
    dt = t[1] - t[0]
    n = max(1, round(1e-6 / dt))
    pre = statistics.mean(x for tt, x in zip(t, i) if tt < -1e-6)
    for k in range(0, len(i) - n, max(1, n // 10)):
        if statistics.mean(i[k:k + n]) > pre + step_a:
            return t[k] * 1e6
    return None


def capture_checked(points: int, seed: int, extra: tuple = (), tries: int = 3, step_a: float = 2e-3,
                    shot=None):
    """run_once + channels, retried until the step starts at the trigger.
    shot: save the scope screen there first; any waveform query before the
    screenshot leaves a "Query INTERRUPTED" banner on it.
    Returns (passed, t, c1, c2, i, attempts) or None if every try failed."""
    for attempt in range(1, tries + 1):
        ok = run_once(points, seed, extra)
        if scope.q(":TER?") != "+1":
            print(f"    no trigger (attempt {attempt})", flush=True)
            continue
        if shot is not None:
            scope.q("*CLS")
            scope.screenshot(str(shot))
            for problem in screenshot_problems(shot):
                print(f"    WARNING {shot}: {problem}", flush=True)
        t, c1, c2 = channels()
        i = [(b - a) / SHUNT_OHM for a, b in zip(c1, c2)]
        on = onset_us(t, i, step_a)
        if on is not None and -1.0 <= on <= 2.5:
            return ok, t, c1, c2, i, attempt
        print(f"    false trigger: step at {on} us, retrying (attempt {attempt})", flush=True)
    return None


def analyze(t, i) -> dict:
    dt = t[1] - t[0]
    before = statistics.mean(x for tt, x in zip(t, i) if tt < -0.5e-6)
    after = statistics.mean(x for tt, x in zip(t, i) if tt > t[-1] - 10e-6)
    w = max(1, round(200e-9 / dt))                    # 200 ns moving average
    sm = [statistics.mean(i[k:k + w]) for k in range(0, len(i) - w, w)]
    ts = [t[k] for k in range(0, len(i) - w, w)]
    k_pk = max(range(len(sm)), key=sm.__getitem__)
    peak, t_peak = sm[k_pk], ts[k_pk]
    # Width above halfway between the settled level and the peak (only
    # meaningful when there is a burst above the settled level).
    half = after + (peak - after) / 2
    above = [tt for tt, x in zip(ts, sm) if x > half and tt >= 0]
    width = (above[-1] - above[0]) if peak - after > 2e-3 and above else 0.0
    excess = sum((x - after) * dt for tt, x in zip(t, i) if tt >= 0)
    return {"before_mA": before * 1e3, "after_mA": after * 1e3, "peak_mA": peak * 1e3,
            "peak_mW": peak * VCORE_V * 1e3, "t_peak_us": t_peak * 1e6,
            "fwhm_us": width * 1e6, "excess_charge_nC": excess * 1e9}


def save_csv(path: Path, t, c1, c2, step_s: float = 10e-9) -> None:
    """10 ns averages of both channels plus the shunt current."""
    dt = t[1] - t[0]
    n = max(1, round(step_s / dt))
    with gzip.open(path, "wt", newline="") as f:
        w = csv.writer(f)
        w.writerow(["time_us", "ch1_post_shunt_V", "ch2_pre_shunt_V", "current_mA"])
        for k in range(0, len(t) - n + 1, n):
            v1, v2 = statistics.mean(c1[k:k + n]), statistics.mean(c2[k:k + n])
            w.writerow([f"{t[k] * 1e6:.3f}", f"{v1:.6f}", f"{v2:.6f}",
                        f"{(v2 - v1) / SHUNT_OHM * 1e3:.3f}"])


def compute_charge(summary: dict) -> dict:
    """Charge of the compute burst: excess above the settled level, minus the
    smallest FFT's (whose excess is only the step's filter lag, no burst)."""
    base = statistics.median(r["excess_charge_nC"] for r in summary[min(summary)])
    out = {}
    for pts, runs in summary.items():
        q = statistics.median(r["excess_charge_nC"] for r in runs) - base   # median: one bad record cannot skew it
        bfly = pts // 2 * (pts.bit_length() - 1)
        out[pts] = {"compute_charge_nC": q, "compute_energy_nJ": q * VCORE_V,
                    "butterflies": bfly, "pJ_per_butterfly": q * VCORE_V * 1e3 / bfly}
    return out


def plot(out: Path, curves: dict, derived: dict) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, (ax, ax2) = plt.subplots(1, 2, figsize=(14, 5), gridspec_kw={"width_ratios": [2, 1]})
    cmap = plt.get_cmap("viridis")
    for k, (pts, (t, i)) in enumerate(sorted(curves.items())):
        # 400 ns rolling median every 50 ns: removes the ~690 kHz pickup spikes
        dt = t[1] - t[0]
        n, w = max(1, round(50e-9 / dt)), max(1, round(400e-9 / dt))
        idx = range(0, len(t) - w, n)
        tt = [t[j + w // 2] * 1e6 for j in idx]
        ii = [statistics.median(i[j:j + w]) * 1e3 for j in idx]
        ax.plot(tt, ii, color=cmap(k / max(1, len(curves) - 1)), lw=1.4, label=f"{pts} pt")
    ax.set_xlabel("time from start commit (µs)")
    ax.set_ylabel("VCORE current (mA)  [0.5 Ω shunt]")
    ax.set_title("FFT start: VCORE current vs point count (clock config 0x05)")
    sec = ax.secondary_yaxis("right", functions=(lambda ma: ma * VCORE_V, lambda mw: mw / VCORE_V))
    sec.set_ylabel(f"power at {VCORE_V} V (mW)")
    ax.grid(alpha=0.3)
    ax.legend(ncol=2)
    pts = sorted(derived)[1:]        # the smallest size is the zero reference
    x = [derived[p]["butterflies"] for p in pts]
    y = [derived[p]["compute_energy_nJ"] for p in pts]
    ax2.loglog(x, y, "o", color=cmap(0.35), label="measured")
    pj = statistics.median(derived[p]["pJ_per_butterfly"] for p in pts)
    ax2.loglog([x[0], x[-1]], [x[0] * pj / 1e3, x[-1] * pj / 1e3], "--", color="gray",
               label=f"{pj:.0f} pJ / butterfly")
    for p, xx, yy in zip(pts, x, y):
        ax2.annotate(f"{p} pt", (xx, yy), textcoords="offset points", xytext=(5, -10), fontsize=8)
    ax2.set_xlabel("butterflies  (N/2 · log2 N)")
    ax2.set_ylabel(f"burst energy above the 40 mA level (nJ)\n(minus the {sorted(derived)[0]} pt run)")
    ax2.set_title("Burst energy vs FFT size")
    ax2.legend()
    ax2.grid(alpha=0.3, which="both")
    fig.tight_layout()
    fig.savefig(out, dpi=150)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--points", type=int, nargs="+", default=[8, 16, 32, 64, 128, 256, 512, 1024])
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--tscale", type=float, default=10e-6, help="scope s/div")
    ap.add_argument("--out", type=Path, default=ROOT / "docs/power")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    scope.clear()
    setup_scope(args.tscale)
    summary, curves = {}, {}
    for pts in args.points:
        runs = []
        for rep in range(args.reps):
            got = capture_checked(pts, args.seed,
                                  shot=args.out / f"fft_{pts:04d}pt_scope.png" if rep == 0 else None)
            if got is None:
                print(f"{pts:5d} pt rep {rep}: no good capture")
                continue
            ok, t, c1, c2, i, _ = got
            r = analyze(t, i) | {"passed": ok}
            runs.append(r)
            if rep == 0:
                curves[pts] = (t, i)
                save_csv(args.out / f"fft_{pts:04d}pt_current.csv.gz", t, c1, c2)
            print(f"{pts:5d} pt rep {rep}: {'PASS' if ok else 'FAIL'}  "
                  f"before {r['before_mA']:5.1f}  peak {r['peak_mA']:5.1f}  after {r['after_mA']:5.1f} mA  "
                  f"fwhm {r['fwhm_us']:5.2f} us  excess {r['excess_charge_nC']:7.1f} nC", flush=True)
        summary[pts] = runs
    meta = {"date": time.strftime("%Y-%m-%d %H:%M"), "shunt_ohm": SHUNT_OHM, "vcore_v": VCORE_V,
            "clock_config": "0x05", "seed": args.seed, "scope_s_per_div": args.tscale,
            "note": "current = (CH2 pre-shunt - CH1 post-shunt) / R; t=0 is the start-write commit "
                    "(D6 rises in the same MPSSE transfer). Board decoupling sits between shunt and "
                    "chip, so peaks are low-passed: true on-die peak is higher and shorter."}
    derived = compute_charge(summary)
    for pts, d in derived.items():
        print(f"{pts:5d} pt: compute {d['compute_charge_nC']:6.1f} nC = {d['compute_energy_nJ']:6.1f} nJ, "
              f"{d['butterflies']:5d} butterflies, {d['pJ_per_butterfly']:5.1f} pJ/butterfly")
    (args.out / "summary.json").write_text(json.dumps(
        {"meta": meta, "derived": derived, "runs": summary}, indent=2))
    plot(args.out / "fft_current_overlay.png", curves, derived)
    print(f"saved to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
