"""Reconstruct the on-chip VCORE current from the shunt captures.

The 10.1 uF VCORE decoupling cap sits after the 0.5 ohm shunt, so the shunt
sees a low-passed copy of the chip current. Two independent ways to undo it,
both on the CSVs written by tools/fft_power_sweep.py:

  A. model:   fit a 2-pole step response to the 8 pt run (an almost pure
              25 -> 40 mA step), then invert it on (I_N - I_8):
              x = y + (tau1 + tau2) y' + tau1 tau2 y''
  B. cap:     I_chip = I_shunt - C dV_CH1/dt, with C = 10.1 uF on the CH1 node
              (no fitted model, one derivative).  Also run with the C that
              turns the 8 pt step into a flat step (B'), since the installed
              value over-corrects (ESR / probe-to-cap trace / derating).

Both are noisy (derivatives of 8-bit data), so each is smoothed by about 1 us;
features shorter than that are not resolved.

    .venv/bin/python tools/fft_power_recon.py [--dir docs/power] [--cap-uF 10.1]
"""
import argparse
import csv
import gzip
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SIZES = [8, 16, 32, 64, 128, 256, 512, 1024]
VCORE_V = 1.2   # supply setting only; powers use the measured chip voltage (CH1)


def load(d: Path, pts: int):
    with gzip.open(d / f"fft_{pts:04d}pt_current.csv.gz", "rt") as f:
        rows = list(csv.reader(f))
    a = np.array(rows[1:], float)
    return a[:, 0], a[:, 1], a[:, 3] * 1e-3          # time_us, CH1 V, current A


def medfilt(x, w):
    pad = np.pad(x, w // 2, mode="edge")
    return np.median(np.lib.stride_tricks.sliding_window_view(pad, w), axis=1)[:len(x)]


def smooth(x, w):
    return np.convolve(np.pad(x, w // 2, mode="edge"), np.ones(w) / w, mode="valid")[:len(x)]


def clean(x):
    """400 ns median (drops the ~1 MHz pickup spikes), then 200 ns mean."""
    return smooth(medfilt(x, 41), 21)


def fit_two_pole(t, i):
    a, b = i[t < -0.5].mean(), i[t > 60].mean()

    def step(tau1, tau2, t0):
        x = np.clip(t - t0, 0, None)
        return a + (b - a) * (1 - (tau1 * np.exp(-x / tau1) - tau2 * np.exp(-x / tau2)) / (tau1 - tau2))

    m = (t > -2) & (t < 60)
    best = min((np.mean((i[m] - step(t1, t2, t0)[m]) ** 2), t1, t2, t0)
               for t1 in np.arange(0.5, 8, 0.05) for t2 in np.arange(0.05, 4, 0.05)
               for t0 in np.arange(-0.3, 0.6, 0.05) if t2 < t1 - 1e-6)
    return {"tau1_us": best[1], "tau2_us": best[2], "t0_us": best[3], "rms_mA": best[0] ** 0.5 * 1e3,
            "from_mA": a * 1e3, "to_mA": b * 1e3}


def recon_model(y, dt, tau1, tau2, w):
    y = smooth(y, w)
    d1 = np.gradient(y, dt)
    d2 = np.gradient(smooth(d1, w), dt)
    return y + (tau1 + tau2) * d1 + tau1 * tau2 * d2


def recon_cap(i, v1, dt, cap, w):
    return smooth(i, w) - cap * np.gradient(smooth(v1, w), dt)


def burst_stats(t, x_burst, dt, plateau, v_chip):
    """v_chip: measured chip-side VCORE (CH1) during the compute."""
    win = (t > -2) & (t < 40)
    q = float(np.sum(x_burst[win]) * dt)               # C
    return {"charge_nC": q * 1e9, "energy_nJ": q * v_chip * 1e9, "chip_V": v_chip,
            "duration_us": q / plateau * 1e6 if plateau > 0 else float("nan")}


def window_average(t, burst, settled, plateau, dt, v1):
    """Average total chip current over the compute window: the first to last
    time the burst is above half the 1024 pt plateau (within -1..40 us)."""
    m = (t > -1) & (t < 40)
    above = np.flatnonzero(m & (burst > plateau / 2))
    if len(above) == 0:
        return None
    a, b = above[0], above[-1] + 1
    avg = settled + float(burst[a:b].mean())
    v_chip = float(v1[a:b].mean())
    return {"start_us": float(t[a]), "end_us": float(t[b - 1]), "window_us": float((b - a) * dt * 1e6),
            "avg_mA": avg * 1e3, "chip_V": v_chip, "avg_mW": avg * v_chip * 1e3,
            "avg_above_settled_mA": float(burst[a:b].mean()) * 1e3}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", type=Path, default=ROOT / "docs/power")
    ap.add_argument("--cap-uF", type=float, default=10.1)
    ap.add_argument("--smooth-us", type=float, default=1.0)
    args = ap.parse_args()

    data = {p: load(args.dir, p) for p in SIZES}
    t = data[8][0]
    dt = (t[1] - t[0]) * 1e-6
    w = max(1, round(args.smooth_us * 1e-6 / dt))
    cap = args.cap_uF * 1e-6
    ci = {p: clean(data[p][2]) for p in SIZES}
    cv = {p: clean(data[p][1]) for p in SIZES}

    fit = fit_two_pole(t, ci[8])
    tau1, tau2 = fit["tau1_us"] * 1e-6, fit["tau2_us"] * 1e-6
    implied = {"R_total_ohm_if_C": (tau1 + tau2) / cap, "L_uH_if_C": tau1 * tau2 / cap * 1e6}

    # Which C makes method B turn the 8 pt step into a flat step?  Score: spread of
    # the reconstruction over 1..40 us, where the chip current should be constant.
    m = (t > 1) & (t < 40)
    scan = [(float(np.std(recon_cap(ci[8], cv[8], dt, c * 1e-6, w)[m])), c)
            for c in np.arange(2.0, 20.01, 0.1)]
    best_c = min(scan)[1]

    A, B, B2 = {}, {}, {}
    for p in SIZES:
        A[p] = recon_model(ci[p] - ci[8], dt, tau1, tau2, w)            # burst only
        B[p] = recon_cap(ci[p], cv[p], dt, cap, w)                      # full chip current
        B2[p] = recon_cap(ci[p], cv[p], dt, best_c * 1e-6, w)
    settled = float(np.mean([B[p][(t > 30) & (t < 80)].mean() for p in SIZES]))
    plat = (t > 1) & (t < 5.5)                                          # inside the 1024 pt burst
    methods = {"model": A, "cap_installed": {p: B[p] - B[8] for p in SIZES},
               "cap_fitted": {p: B2[p] - B2[8] for p in SIZES}}        # burst only
    plateaus = {k: float(v[1024][plat].mean()) for k, v in methods.items()}
    plateau_A, plateau_B = plateaus["model"], plateaus["cap_installed"]

    rows = {}
    print("burst charge nC / duration us  (model | cap installed | cap fitted)")
    for p in SIZES[1:]:
        bf = p // 2 * (p.bit_length() - 1)
        wa = window_average(t, methods["model"][p], settled, plateaus["model"], dt, cv[p])
        v_chip = wa["chip_V"] if wa else float(cv[p][(t > 0) & (t < 1)].mean())
        rows[p] = {"butterflies": bf} | {k: burst_stats(t, v[p], dt, plateaus[k], v_chip)
                                         for k, v in methods.items()}
        for k in ("model", "cap_fitted"):
            rows[p][k]["window"] = window_average(t, methods[k][p], settled, plateaus["model"], dt, cv[p])
        print(f"{p:5d} pt: " + " | ".join(f"{rows[p][k]['charge_nC']:6.1f} nC {rows[p][k]['duration_us']:5.2f} us"
                                          for k in methods))
    print(f"2-pole fit of the 8 pt step: tau {fit['tau1_us']:.2f} / {fit['tau2_us']:.2f} us, "
          f"rms {fit['rms_mA']:.2f} mA; with C = {args.cap_uF} uF: R = {implied['R_total_ohm_if_C']:.2f} ohm, "
          f"L = {implied['L_uH_if_C']:.2f} uH")
    print(f"C that flattens the 8 pt step (method B): {best_c:.1f} uF (installed {args.cap_uF} uF)")
    v1024 = rows[1024]["model"]["chip_V"]
    print(f"settled level after start {settled*1e3:.1f} mA; chip at {v1024:.4f} V during the 1024 pt compute")
    for name, pl in plateaus.items():
        tot = settled + pl
        print(f"  {name:13s}: plateau {pl*1e3:5.1f} mA above it -> chip total during compute "
              f"{tot*1e3:.0f} mA = {tot*v1024*1e3:.0f} mW")

    print("average over the compute window (burst > half the 1024 pt plateau), model | cap fitted")
    for p in SIZES[1:]:
        cells = []
        for k in ("model", "cap_fitted"):
            wv = rows[p][k]["window"]
            cells.append("   (no burst above threshold)  " if wv is None else
                         f"{wv['window_us']:5.2f} us  {wv['avg_mA']:5.1f} mA  {wv['avg_mW']:5.1f} mW")
        print(f"{p:5d} pt: " + " | ".join(cells))
    out = {"cap_uF": args.cap_uF, "smooth_us": args.smooth_us, "two_pole_fit": fit, "implied_by_fit": implied,
           "cap_that_flattens_8pt_uF": best_c, "settled_mA": settled * 1e3,
           "plateau_above_settled_mA": {k: v * 1e3 for k, v in plateaus.items()},
           "chip_V_1024pt_compute": v1024,
           "chip_total_during_compute_mW": {k: (settled + v) * v1024 * 1e3 for k, v in plateaus.items()},
           "per_size": rows}
    (args.dir / "reconstruction.json").write_text(json.dumps(out, indent=2))

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axs = plt.subplots(2, 2, figsize=(15, 9.5), sharey=True)
    axs = axs.ravel()
    cmap = plt.get_cmap("viridis")
    ptpx = 82.9 / v1024
    for k, p in enumerate(SIZES):
        c = cmap(k / (len(SIZES) - 1))
        axs[0].plot(t, smooth(ci[p], w) * 1e3, color=c, lw=1.3, label=f"{p} pt")
        if p != 8:
            axs[1].plot(t, (settled + A[p]) * 1e3, color=c, lw=1.3, label=f"{p} pt")
        axs[2].plot(t, B[p] * 1e3, color=c, lw=1.3, label=f"{p} pt")
        axs[3].plot(t, B2[p] * 1e3, color=c, lw=1.3, label=f"{p} pt")
    axs[0].set_title("measured at the shunt (low-passed by the 10.1 µF cap)", fontsize=10)
    axs[1].set_title(f"A: model inverse, 8 pt step fit τ = {fit['tau1_us']:.1f}/{fit['tau2_us']:.1f} µs\n"
                     f"(burst vs 8 pt, drawn on the {settled*1e3:.0f} mA level)", fontsize=10)
    axs[2].set_title(f"B: I_shunt − C·dV_CH1/dt, C = {args.cap_uF} µF (installed)\n"
                     "over-corrects: the 8 pt step overshoots, bursts undershoot after", fontsize=10)
    axs[3].set_title(f"B': same with C = {best_c:.1f} µF (fitted so the 8 pt step is flat)", fontsize=10)
    for ax in axs:
        ax.axhline(ptpx, color="r", ls="--", lw=1, label="PTPX 82.9 mW")
        ax.set_xlim(-4, 25)
        ax.grid(alpha=0.3)
        ax.set_xlabel("time from start commit (µs)")
    for k in (0, 2):
        axs[k].set_ylabel("VCORE current (mA)")
    for k in (1, 3):
        sec = axs[k].secondary_yaxis("right", functions=(lambda ma: ma * v1024, lambda mw: mw / v1024))
        sec.set_ylabel(f"power at {v1024:.3f} V, the chip during the 1024 pt compute (mW)")
    axs[3].legend(ncol=2, fontsize=8)
    fig.suptitle(f"On-chip VCORE current during the FFT, two reconstructions ({args.smooth_us:g} µs smoothing)")
    fig.tight_layout()
    fig.savefig(args.dir / "fft_current_reconstructed.png", dpi=140)
    print(f"saved {args.dir / 'fft_current_reconstructed.png'} and reconstruction.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
