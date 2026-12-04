"""1024-point FFT power vs VCORE, each at the fastest clock that always passed.

Bench as in tools/fft_power_sweep.py (0.5 ohm shunt, CH2 pre / CH1 post, EXT
trigger on D6 at the start commit), with the EDU36311A on USB: CH2 = VCORE,
CH3 = VDDIO 3.3 V (left alone; it must already be on).  The chip is held in
reset by the FT232H between runs, so VCORE is only changed in reset.

The shunt drops VCORE at the chip by 0.5 ohm x I, so each voltage starts
with a trim run: the supply is raised until the chip-side voltage (CH1)
averaged over the compute window is on target.  The supply is never set
above 1.40 V, the reviewed maximum: in reset the chip sees the full setting.

Clock per voltage: the fastest config with no bad run in the 2026-11-29
characterization (docs/chip_characterization.md); marginal ones are skipped.

    .venv/bin/python tools/fft_voltage_power.py [--reps 3] [--out docs/power/voltage]
"""
import argparse
import json
import statistics
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import edu36311a as supply  # noqa: E402
import fft_power_recon as recon  # noqa: E402
import fft_power_sweep as sweep  # noqa: E402

SHUNT = sweep.SHUNT_OHM
V_MAX = 1.40
POINTS = 1024
BUTTERFLIES = POINTS // 2 * 10

# VCORE -> (config, MHz from the characterization at that VCORE).  1.40 V is
# not in the plan: with the supply capped at 1.40 V the chip only reaches
# ~1.35 V while computing, the same as the 1.35 V point.
PLAN = {
    1.35: (0x05, 339.7), 1.30: (0x05, 319.0), 1.25: (0x05, 297.6),
    1.20: (0x05, 275.5), 1.15: (0x05, 253.0), 1.10: (0x05, 229.8), 1.05: (0x05, 206.0),
    1.00: (0x06, 144.1),  # 0x05: 1 bad run in 74 -> marginal
    0.95: (0x05, 157.9), 0.90: (0x05, 133.8), 0.875: (0x05, 121.8), 0.85: (0x05, 110.0),
}
# Clock vs VCORE for interpolating the clock at the measured chip voltage.
F_TABLE = {
    0x05: {1.4: 360.1, 1.35: 339.7, 1.3: 319.0, 1.25: 297.6, 1.2: 275.5, 1.15: 253.0, 1.1: 229.8,
           1.05: 206.0, 1.0: 182.0, 0.95: 157.9, 0.9: 133.8, 0.875: 121.8, 0.85: 110.0, 0.825: 98.5},
    0x06: {1.05: 163.0, 1.0: 144.1, 0.95: 125.0},
}


def plan_from_shmoo(shmoo_dir):
    """PLAN and F_TABLE from tools/chip_shmoo.py results: at each VCORE, the
    fastest config that passed with every slower tested config passing too
    (otherwise the voltage is at the chip's edge and is skipped)."""
    res = json.loads((Path(shmoo_dir) / "results.json").read_text())
    freq = {}
    for p in res["freq"]:
        if p["mhz"]:
            freq.setdefault(p["cfg"], {})[round(p["v"], 3)] = p["mhz"]
    by_v = {}
    for p in res["points"]:
        if p.get("mhz"):
            by_v.setdefault(round(p["v"], 3), []).append((p["mhz"], p["cfg"], p["verdict"]))
    plan = {}
    for v, pts in by_v.items():
        best = None
        for m, cfg, vd in sorted(pts):
            if vd != "PASS":
                break
            best = (cfg, freq.get(cfg, {}).get(v, m))
        if best:
            plan[v] = best
    return plan, freq


def mhz(cfg, v):
    tab = sorted(F_TABLE[cfg].items())
    return float(np.interp(v, [a for a, _ in tab], [b for _, b in tab]))


def set_vcore(v):
    if not 0.6 <= v <= V_MAX:
        raise ValueError(f"refusing VCORE {v}")
    supply.q(f"VOLT {v:.4f},(@2)")
    time.sleep(0.3)


def scope_for(v_set, expect_ma):
    """Both channels on one scale, centred below the setting so the burst's
    IR drop stays on screen."""
    drop = expect_ma * 1e-3 * SHUNT * 1.6
    scale = 0.010 if drop < 0.045 else 0.020
    centre = v_set - min(drop / 2, 2 * scale)
    for ch in (1, 2):
        sweep.scope.q(f":CHANnel{ch}:SCALe {scale}")
        sweep.scope.q(f":CHANnel{ch}:OFFSet {centre:.4f}")
    sweep.scope.q(f":FUNCtion:SCALe {scale}")
    sweep.scope.q(f":FUNCtion:OFFSet {min(drop / 2, 3 * scale):.4f}")
    return centre, scale


def clipped(c, centre, scale):
    lo, hi = centre - 4 * scale, centre + 4 * scale
    return bool(min(c) <= lo + scale / 50 or max(c) >= hi - scale / 50)


def resample(t, x, n_ns=10):
    t = np.asarray(t) * 1e6
    n = max(1, round(n_ns * 1e-3 / (t[1] - t[0])))
    m = len(t) // n * n
    return t[:m].reshape(-1, n)[:, 0], np.asarray(x)[:m].reshape(-1, n).mean(1)


def capture(points, cfg, step_a, centre, scale, stem=None, shot=True):
    """One checked capture.  stem: save the CSV as STEM_current.csv.gz, and
    with shot also the screenshot as STEM.png."""
    got = sweep.capture_checked(points, 1, ("--clock", f"0x{cfg:02X}"), step_a=step_a,
                                shot=stem.parent / (stem.name + ".png") if stem is not None and shot else None)
    if got is None:
        return None
    ok, t, c1, c2, i, _ = got
    clip = clipped(c1, centre, scale) or clipped(c2, centre, scale)
    if stem is not None:
        sweep.save_csv(stem.parent / (stem.name + "_current.csv.gz"), t, c1, c2)
    tt, ii = resample(t, i)
    _, v1 = resample(t, c1)
    return {"ok": ok, "clip": clip, "t": tt, "i": ii, "v1": v1}


def burst_window(t, burst):
    """Compute window: around the burst's peak, where the burst (smoothed a
    further 0.5 us) is above half its height, bridging dips up to 1 us.  At
    low VCORE the burst is only ~15 mA, and noise dips split a plain
    contiguous run; first-to-last crossing let a later noise bump stretch it."""
    dt_us = t[1] - t[0]
    n = max(1, round(0.5 / dt_us))
    sm = np.convolve(burst, np.ones(n) / n, mode="same")
    idx = np.flatnonzero((t > -1) & (t < 40))
    thr = np.percentile(sm[idx], 95) / 2
    k = idx[np.argmax(sm[idx])]
    gap = round(1.0 / dt_us)

    def walk(step):
        j = last = k
        while idx[0] <= j + step <= idx[-1]:
            j += step
            if sm[j] > thr:
                last = j
            elif abs(j - last) > gap:
                break
        return last
    return walk(-1), walk(1) + 1


def analyze_voltage(v, cfg, v_set, ref, runs, fit12):
    """Numbers for one voltage from its 8 pt reference and 1024 pt runs
    (dicts with t [us], i [A], v1 [V], ok, clip).  Returns (result, fit12)."""
    t = ref["t"]
    dt = (t[1] - t[0]) * 1e-6
    c8 = recon.clean(ref["i"])
    fit = recon.fit_two_pole(t, c8)
    step = fit["to_mA"] - fit["from_mA"]
    if fit12 is None and abs(v - 1.2) < 1e-6:
        fit12 = fit
    use = fit if step >= 8 or fit12 is None else fit12
    tau1, tau2 = use["tau1_us"] * 1e-6, use["tau2_us"] * 1e-6
    idle = float(c8[t < -1].mean())
    settled = float(c8[(t > 30) & (t < 80)].mean())
    w = max(1, round(1e-6 / dt))
    win = (t > -2) & (t < 40)
    per = []
    for r in runs:
        ci = recon.clean(r["i"])
        burst = recon.recon_model(ci - c8, dt, tau1, tau2, w)
        a_, b_ = burst_window(t, burst)
        v_chip = float(r["v1"][a_:b_].mean())
        q = float(np.sum((ci - c8)[win]) * dt)                  # C above the started level
        i_avg = settled + float(burst[a_:b_].mean())
        dur = (b_ - a_) * dt
        per.append({"ok": r["ok"], "clip": r["clip"], "v_chip": v_chip, "window_us": dur * 1e6,
                    "i_avg_mA": i_avg * 1e3, "p_avg_mW": i_avg * v_chip * 1e3,
                    "burst_nC": q * 1e9, "burst_nJ": q * v_chip * 1e9,
                    "total_nJ": i_avg * v_chip * dur * 1e9, "burst": burst})
    med = lambda key: statistics.median(p[key] for p in per)  # noqa: E731
    v_chip = med("v_chip")
    f_chip = mhz(cfg, v_chip)
    res = {"target_V": v, "config": f"0x{cfg:02X}", "supply_set_V": v_set, "chip_V": v_chip,
           "clock_MHz_at_chip_V": f_chip, "passed": all(p["ok"] for p in per) and ref["ok"],
           "clipped": any(p["clip"] for p in per) or ref["clip"],
           "idle_mA": idle * 1e3, "started_mA": settled * 1e3,
           "idle_mW": idle * v_chip * 1e3, "started_mW": settled * v_chip * 1e3,
           "compute_window_us": med("window_us"), "compute_cycles": med("window_us") * f_chip,
           "avg_compute_mA": med("i_avg_mA"), "avg_compute_mW": med("p_avg_mW"),
           "burst_energy_nJ": med("burst_nJ"), "total_energy_nJ": med("total_nJ"),
           "pJ_per_butterfly": med("burst_nJ") * 1e3 / BUTTERFLIES,
           "fit_used": use, "step_mA": step,
           "runs": [{k2: v2 for k2, v2 in p.items() if k2 != "burst"} for p in per]}
    res["_curve"] = (t, settled + np.mean([p["burst"] for p in per], axis=0))
    print(f"  chip {v_chip:.3f} V @ {f_chip:.0f} MHz: compute {res['avg_compute_mA']:.1f} mA "
          f"= {res['avg_compute_mW']:.1f} mW for {res['compute_window_us']:.2f} us "
          f"(~{res['compute_cycles']:.0f} cycles); burst {res['burst_energy_nJ']:.0f} nJ "
          f"({res['pJ_per_butterfly']:.0f} pJ/bfly); idle {res['idle_mA']:.1f} mA, "
          f"started {res['started_mA']:.1f} mA; "
          f"{'PASS' if res['passed'] else 'FAIL'}{' CLIPPED' if res['clipped'] else ''}", flush=True)
    return res, fit12


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--out", type=Path, default=ROOT / "docs/power/voltage")
    ap.add_argument("--volts", type=float, nargs="*", help="subset of the plan")
    ap.add_argument("--shmoo-dir", type=Path,
                    help="take the plan and clock table from this chip's tools/chip_shmoo.py results")
    ap.add_argument("--max-volt", type=float, default=1.35,
                    help="highest target (the supply cap leaves ~1.35 V at the chip)")
    ap.add_argument("--config", nargs="*", default=[], metavar="V=CFG",
                    help="override the plan, e.g. 1.30=0x05 (clock from the chip's table)")
    ap.add_argument("--merge", action="store_true",
                    help="keep the other voltages already in OUT/summary.json")
    ap.add_argument("--reanalyze", action="store_true",
                    help="no bench: redo the analysis from the CSVs and summary.json in --out")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    global PLAN, F_TABLE
    if args.shmoo_dir:
        PLAN, F_TABLE = plan_from_shmoo(args.shmoo_dir)
        PLAN = {v: c for v, c in PLAN.items() if v <= args.max_volt + 1e-9}
        for item in args.config:
            vv, cc = item.split("=")
            vv, cc = round(float(vv), 3), int(cc, 16)
            PLAN[vv] = (cc, F_TABLE[cc][vv])
        print("plan from", args.shmoo_dir, {f"{v:.3f}": f"0x{c:02X} {m:.0f} MHz" for v, (c, m) in sorted(PLAN.items())})
    if args.reanalyze:
        return reanalyze(args.out)

    st = supply.status()
    print("supply:", st)
    if "VDDIO(CH3) out=1" not in st or "VCORE(CH2) out=1" not in st:
        raise SystemExit("power VDDIO (CH3) then VCORE (CH2) first")
    v_start = float(supply.q("VOLT? (@2)"))

    order = [1.20] + sorted([v for v in PLAN if v > 1.2]) + sorted([v for v in PLAN if v < 1.2], reverse=True)
    if args.volts:
        order = [v for v in order if any(abs(v - x) < 1e-6 for x in args.volts)]
    sweep.scope.clear()
    sweep.setup_scope(10e-6)

    fit12 = None
    results = {}
    try:
        for v in order:
            cfg, f_tab = PLAN[v]
            # expected currents scale with V * f, from 1.2 V / 275.5 MHz
            k = v / 1.2 * f_tab / 275.5
            expect_ma, step_a = 90 * k, max(0.8e-3, 0.3 * 15e-3 * k)
            v_set = v
            print(f"\n=== VCORE {v:.3f} V, config 0x{cfg:02X} ({f_tab:.0f} MHz at {v} V)", flush=True)
            for trim in range(3):
                set_vcore(v_set)
                centre, scale = scope_for(v_set, expect_ma)
                c = capture(POINTS, cfg, step_a, centre, scale)
                if c is None:
                    raise RuntimeError("no good capture for the trim run")
                b = recon.clean(c["i"])
                a_, b_ = burst_window(c["t"], b - b[c["t"] < -1].mean())
                v_chip = float(c["v1"][a_:b_].mean())
                print(f"  trim {trim}: set {v_set:.4f} V -> chip {v_chip:.4f} V during compute "
                      f"({'PASS' if c['ok'] else 'FAIL'})", flush=True)
                if abs(v_chip - v) < 0.002 or v_set >= V_MAX - 1e-9:
                    break
                v_set = min(V_MAX, round(v_set + (v - v_chip), 4))
            centre, scale = scope_for(v_set, expect_ma)
            tag = f"{v:.3f}V".replace(".", "p")
            ref = capture(8, cfg, step_a, centre, scale, args.out / f"ref8_{tag}")
            runs = [capture(POINTS, cfg, step_a, centre, scale, args.out / f"fft1024_{tag}_r{r}", shot=r == 0)
                    for r in range(args.reps)]
            if ref is None or any(r is None for r in runs):
                print("  missing captures, skipping this voltage")
                continue
            res, fit12 = analyze_voltage(v, cfg, v_set, ref, runs, fit12)
            results[f"{v:.3f}"] = res
    finally:
        set_vcore(v_start)
        print(f"\nVCORE back to {v_start:.4f} V; chip left in reset")

    if args.merge and (args.out / "summary.json").exists():
        summary = json.loads((args.out / "summary.json").read_text())
        for r in results.values():
            r.pop("_curve", None)
        summary["voltages"] = {**summary["voltages"], **results}
        (args.out / "summary.json").write_text(json.dumps(summary, indent=2))
        return reanalyze(args.out)                     # rebuild every voltage (and the plot) from the CSVs
    save(args.out, results)
    return 0


def save(out, results):
    curves = {k: r.pop("_curve") for k, r in results.items()}
    meta = {"date": time.strftime("%Y-%m-%d %H:%M"), "points": POINTS, "seed": 1, "shunt_ohm": SHUNT,
            "supply_max_V": V_MAX,
            "note": "chip_V = CH1 (post-shunt) averaged over the compute window; supply trimmed so it is "
                    "on target (never above 1.40 V). avg_compute = started level + reconstructed burst "
                    "over the window. burst_energy = charge above the 8 pt step x chip_V. "
                    "Clock = the characterization's value for that config interpolated at chip_V."}
    (out / "summary.json").write_text(json.dumps({"meta": meta, "voltages": results}, indent=2))
    plot(out, results, curves)
    print(f"saved to {out}")




def load_csv(path):
    import csv
    import gzip
    with gzip.open(path, "rt") as f:
        a = np.array(list(csv.reader(f))[1:], float)
    return {"t": a[:, 0], "v1": a[:, 1], "i": a[:, 3] * 1e-3}


def reanalyze(out):
    old = json.loads((out / "summary.json").read_text())["voltages"]
    results, fit12 = {}, None
    for key in sorted(old, key=lambda k: (abs(float(k) - 1.2) > 1e-6, float(k))):   # 1.2 V first
        o = old[key]
        v, cfg = o["target_V"], int(o["config"], 16)
        tag = f"{v:.3f}V".replace(".", "p")
        ref = load_csv(out / f"ref8_{tag}_current.csv.gz") | {"ok": o["passed"], "clip": False}
        runs = []
        for r, ro in enumerate(o["runs"]):
            runs.append(load_csv(out / f"fft1024_{tag}_r{r}_current.csv.gz") | {"ok": ro["ok"], "clip": ro["clip"]})
        res, fit12 = analyze_voltage(v, cfg, o["supply_set_V"], ref, runs, fit12)
        results[key] = res
    save(out, results)
    return 0


def plot(out, results, curves):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    ks = sorted(results, key=float)
    V = [results[k]["chip_V"] for k in ks]
    fig, axs = plt.subplots(2, 2, figsize=(14, 9.5))
    ax = axs[0, 0]
    ax.plot(V, [results[k]["avg_compute_mW"] for k in ks], "o-", label="during the FFT")
    ax.plot(V, [results[k]["started_mW"] for k in ks], "s--", label="started, idle (start = 1)")
    ax.plot(V, [results[k]["idle_mW"] for k in ks], "^--", label="out of reset, idle")
    for k, v in zip(ks, V):
        ax.annotate(f"{results[k]['clock_MHz_at_chip_V']:.0f} MHz\n{results[k]['config']}",
                    (v, results[k]["avg_compute_mW"]), textcoords="offset points", xytext=(-14, 8), fontsize=7)
    ax.set_xlabel("VCORE at the chip (V)")
    ax.set_ylabel("VCORE power (mW)")
    ax.set_title("Power at the fastest always-passing clock", fontsize=10)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8)
    ax = axs[0, 1]
    e = [results[k]["burst_energy_nJ"] for k in ks]
    ax.plot(V, e, "o-", label="burst (above the started level)")
    ax.plot(V, [results[k]["total_energy_nJ"] for k in ks], "s--", label="total over the compute window")
    v0 = results.get("1.200")
    if v0:
        vv = np.linspace(min(V), max(V), 50)
        ax.plot(vv, v0["burst_energy_nJ"] * (vv / v0["chip_V"]) ** 2, ":", color="gray", label="∝ V² from 1.2 V")
    ax.set_xlabel("VCORE at the chip (V)")
    ax.set_ylabel("energy per 1024 pt FFT (nJ)")
    ax.set_title("Energy per FFT", fontsize=10)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8)
    ax = axs[1, 0]
    ax.plot(V, [results[k]["compute_window_us"] for k in ks], "o-", label="measured compute window")
    ax2 = ax.twinx()
    ax2.plot(V, [results[k]["compute_cycles"] for k in ks], "s--", color="C1", label="× clock = cycles")
    ax.set_xlabel("VCORE at the chip (V)")
    ax.set_ylabel("compute time (µs)")
    ax2.set_ylabel("cycles", color="C1")
    ax2.set_ylim(0, max(results[k]["compute_cycles"] for k in ks) * 1.3)
    ax.set_title("FFT time (cycles should be constant)", fontsize=10)
    ax.grid(alpha=0.3)
    ax = axs[1, 1]
    cmap = plt.get_cmap("plasma")
    for n, k in enumerate(ks):
        t, c = curves[k]
        ax.plot(t, c * 1e3, color=cmap(n / max(1, len(ks) - 1)), lw=1.1, label=f"{results[k]['chip_V']:.3f} V")
    ax.set_xlim(-2, 18)
    ax.set_xlabel("time from start commit (µs)")
    ax.set_ylabel("reconstructed VCORE current (mA)")
    ax.set_title("Reconstructed current (mean of runs)", fontsize=10)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=7, ncol=2)
    fig.tight_layout()
    fig.savefig(out / "voltage_power.png", dpi=140)


if __name__ == "__main__":
    raise SystemExit(main())
