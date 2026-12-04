"""VCORE power of one 512-point FFT versus input data.

Same bench as tools/fft_power_sweep.py (0.5 ohm shunt, CH2 pre / CH1 post,
EXT trigger on D6 at the start commit).  Each pattern is written to the chip
with its golden-model expected output, so every run is also checked.  An
8 pt run in the same session is the board's step reference: burst energy is
(area above the settled level) minus the 8 pt's, and the burst is
reconstructed with the 2-pole model fitted to that step (see
tools/fft_power_recon.py).  Every pattern takes the same number of cycles,
so the compute window comes from the `random` pattern and is applied to all.

    .venv/bin/python tools/fft_pattern_power.py [--reps 3] [--out docs/power/patterns]
"""
import argparse
import cmath
import json
import math
import random
import statistics
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import fft_power_recon as recon  # noqa: E402
import fft_power_sweep as sweep  # noqa: E402
import fft_golden  # noqa: E402
from fft_golden import expected_words, generate_vectors, pack  # noqa: E402

fft_golden.FLUSH_SUBNORMALS = False   # the chip keeps subnormals (tone inputs hit them)

N = 512
STAGES = 9


def ifft(spectrum):
    n = len(spectrum)
    return [sum(spectrum[k] * cmath.exp(2j * math.pi * k * m / n) for k in range(n)) / n for m in range(n)]


def words_from_complex(xs):
    return [pack((z.real, z.imag)) for z in xs]


def random_bits_word(rng):
    def h():
        while True:
            raw = rng.getrandbits(16)
            exp = (raw >> 10) & 0x1F
            if 1 <= exp <= 15 + 6:              # normal, |x| < 128: no overflow in 9 stages
                return raw
    return (h() << 16) | h()


def patterns():
    rng = random.Random(7)
    pats = {
        "zeros": ("all inputs 0", [0] * N),
        "ones": ("x = 1 + 0j: DC only (bin 0 = 512)", words_from_complex([1] * N)),
        "alt_pm1": ("x = +1, -1, ...: Nyquist bin only", words_from_complex([(-1) ** n for n in range(N)])),
        "alt_bits": ("words alternate 0xAAAAAAAA / 0x55555555 (-0.0548 / 85.3)",
                     [0xAAAAAAAA if n % 2 else 0x55555555 for n in range(N)]),
        "random": ("uniform +-1 real and imag (seed 1, as in the size sweep)", generate_vectors(N, STAGES, 1)[0]),
        "random_large": ("uniform +-100 real and imag",
                         words_from_complex([complex(rng.uniform(-100, 100), rng.uniform(-100, 100)) for _ in range(N)])),
        "random_bits": ("random sign, mantissa and exponent, |x| < 128", [random_bits_word(rng) for _ in range(N)]),
        "impulse": ("x = delta[0]: all ones after the FFT (flat spectrum)", words_from_complex([1] + [0] * (N - 1))),
        "tone_1": ("x = exp(j 2 pi n / 512): bin 1 only", words_from_complex(
            [cmath.exp(2j * math.pi * n / N) for n in range(N)])),
        "tone_37": ("x = exp(j 2 pi 37 n / 512): bin 37 only", words_from_complex(
            [cmath.exp(2j * math.pi * 37 * n / N) for n in range(N)])),
    }
    spec = [cmath.exp(1j * rng.uniform(0, 2 * math.pi)) for _ in range(N)]
    x = ifft(spec)
    peak = max(max(abs(z.real), abs(z.imag)) for z in x)
    pats["flat_rand_phase"] = ("IFFT of unit-magnitude random-phase spectrum, scaled to max 1: "
                               "every output bin the same size", words_from_complex([z / peak for z in x]))
    return pats


def write_words(path: Path, words):
    path.write_text("\n".join(f"{w:08X}" for w in words) + "\n")


def capture(out: Path, name: str, points: int, extra: tuple, shot: bool):
    got = sweep.capture_checked(points, 1, extra)
    if got is None:
        return False, None
    ok, t, c1, c2, i, _ = got
    if shot:
        sweep.scope.q("*CLS")
        sweep.scope.screenshot(str(out / f"{name}_scope.png"))
    i = np.array(i)
    t = np.array(t) * 1e6                                   # us
    if shot:
        sweep.save_csv(out / f"{name}_current.csv.gz", list(t * 1e-6), c1, c2)
    # resample to 10 ns like the CSVs, so recon's filters (sized in samples) match
    n = max(1, round(10e-3 / (t[1] - t[0])))
    m = len(t) // n * n
    v1 = np.asarray(c1)[:m].reshape(-1, n).mean(1)
    return ok, (t[:m].reshape(-1, n)[:, 0], i[:m].reshape(-1, n).mean(1), v1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--out", type=Path, default=ROOT / "docs/power/patterns")
    ap.add_argument("--only", nargs="*", help="run only these patterns")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    vec = args.out / "vectors"
    vec.mkdir(exist_ok=True)

    pats = patterns()
    if args.only:
        pats = {k: v for k, v in pats.items() if k in args.only or k == "random"}
    for name, (_, words) in pats.items():
        if len(words) != N:
            raise ValueError(name)
        write_words(vec / f"{name}_input.hex", words)
        write_words(vec / f"{name}_expected.hex", expected_words(words, STAGES))

    sweep.scope.clear()
    sweep.setup_scope(10e-6)
    caps = {}
    print("8 pt step reference ...", flush=True)
    caps["ref8"] = [capture(args.out, "ref_8pt", 8, (), True)]
    for name in pats:
        caps[name] = []
        for rep in range(args.reps):
            ok, cap = capture(args.out, name, N, ("--input", vec / f"{name}_input.hex",
                                                   "--expected", vec / f"{name}_expected.hex"), rep == 0)
            caps[name].append((ok, cap))
            print(f"{name:16s} rep {rep}: " + ("no good capture" if cap is None else "PASS" if ok else "FAIL"),
                  flush=True)

    # ---- analysis -------------------------------------------------------
    t, i8, _ = caps["ref8"][0][1]
    dt = (t[1] - t[0]) * 1e-6
    w = max(1, round(1e-6 / dt))
    c8 = recon.clean(i8)
    fit = recon.fit_two_pole(t, c8)
    tau1, tau2 = fit["tau1_us"] * 1e-6, fit["tau2_us"] * 1e-6
    settled = float(c8[(t > 30) & (t < 80)].mean())
    win = (t > -2) & (t < 40)

    def burst(i):
        return recon.recon_model(recon.clean(i) - c8, dt, tau1, tau2, w)

    rnd = np.mean([burst(c[1]) for ok, c in caps["random"] if c is not None], axis=0)
    plat = float(rnd[(t > 0.8) & (t < 2.5)].mean())
    above = np.flatnonzero(win & (rnd > plat / 2))
    wa, wb = above[0], above[-1] + 1
    print(f"compute window from `random`: {t[wa]:.2f} .. {t[wb-1]:.2f} us ({(wb-wa)*dt*1e6:.2f} us)")

    results, curves = {}, {}
    for name, runs in caps.items():
        if name == "ref8":
            continue
        good = [c for ok, c in runs if c is not None]
        bs = [burst(c[1]) for c in good]
        charges = [float(np.sum((recon.clean(c[1]) - c8)[win]) * dt * 1e9) for c in good]
        avgs = [settled + float(b[wa:wb].mean()) for b in bs]
        v_chip = statistics.median(float(c[2][wa:wb].mean()) for c in good)   # CH1 during compute
        q = statistics.median(charges)
        results[name] = {"description": pats[name][0], "passed": all(ok for ok, _ in runs), "runs": len(good),
                         "chip_V": v_chip, "burst_charge_nC": q, "burst_energy_nJ": q * v_chip,
                         "charge_runs_nC": charges,
                         "avg_current_mA": statistics.median(avgs) * 1e3,
                         "avg_power_mW": statistics.median(avgs) * v_chip * 1e3,
                         "avg_runs_mA": [a * 1e3 for a in avgs]}
        curves[name] = settled + np.mean(bs, axis=0)
    base = results["random"]["burst_energy_nJ"]
    print(f"\n{'pattern':16s} {'energy nJ':>9s} {'vs random':>9s} {'avg mA':>7s} {'avg mW':>7s}  runs (nC)")
    for name, r in sorted(results.items(), key=lambda kv: -kv[1]["burst_energy_nJ"]):
        r["energy_vs_random_pct"] = (r["burst_energy_nJ"] / base - 1) * 100
        print(f"{name:16s} {r['burst_energy_nJ']:9.1f} {r['energy_vs_random_pct']:+8.1f}% "
              f"{r['avg_current_mA']:7.1f} {r['avg_power_mW']:7.1f}  "
              + " ".join(f"{x:.0f}" for x in r["charge_runs_nC"]) + ("" if r["passed"] else "  FAIL"))

    meta = {"date": time.strftime("%Y-%m-%d %H:%M"), "points": N, "clock_config": "0x05",
            "settled_mA": settled * 1e3, "two_pole_fit": fit,
            "window_us": [float(t[wa]), float(t[wb - 1])],
            "note": "energy = median over runs of area(I - settled) minus the same-session 8 pt step; "
                    "avg = settled level + mean reconstructed burst over the random pattern's compute window"}
    (args.out / "summary.json").write_text(json.dumps({"meta": meta, "patterns": results}, indent=2))

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, (ax, ax2) = plt.subplots(1, 2, figsize=(15, 5.5), gridspec_kw={"width_ratios": [1.4, 1]})
    order = sorted(results, key=lambda k: -results[k]["burst_energy_nJ"])
    cmap = plt.get_cmap("tab20")
    for k, name in enumerate(order):
        ax.plot(t, curves[name] * 1e3, color=cmap(k), lw=1.3, label=name)
    ax.axvspan(t[wa], t[wb - 1], color="gray", alpha=0.12, label="compute window")
    ax.set_xlim(-2, 8)
    ax.set_xlabel("time from start commit (µs)")
    ax.set_ylabel("reconstructed VCORE current (mA)")
    ax.set_title("512 pt FFT: reconstructed chip current by input pattern (mean of runs)", fontsize=10)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8, ncol=2)
    e = [results[n]["burst_energy_nJ"] for n in order]
    lo = [results[n]["burst_energy_nJ"] - min(results[n]["charge_runs_nC"]) * results[n]["chip_V"] for n in order]
    hi = [max(results[n]["charge_runs_nC"]) * results[n]["chip_V"] - results[n]["burst_energy_nJ"] for n in order]
    ax2.barh(order, e, xerr=[lo, hi], color=[cmap(k) for k in range(len(order))])
    ax2.invert_yaxis()
    ax2.axvline(base, color="k", ls="--", lw=1)
    ax2.set_xlabel("burst energy per 512 pt FFT (nJ), bar = min..max of runs")
    ax2.set_title("Energy by input pattern (dashed: random)", fontsize=10)
    ax2.grid(alpha=0.3, axis="x")
    fig.tight_layout()
    fig.savefig(args.out / "pattern_power.png", dpi=140)
    print(f"saved to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
