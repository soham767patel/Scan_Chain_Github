# VCORE current during the FFT (2026-12-03)

Measured with `tools/fft_power_sweep.py` and reconstructed with `tools/fft_power_recon.py`. Clock config 0x05, 3 runs per size, seed 1. Every run passed against the golden model.

**VCORE conditions:** the supply was set to 1.200 V. The 0.5 Ω shunt then drops the voltage at the chip to about 1.188 V idle, and to **1.166 V during the 1024-point compute** (1.177 V at 512 points). Powers and energies here use the measured chip voltage (CH1), not 1.2 V. The FFT clock (ring oscillator) also runs slower at the lower voltage, at about 260 MHz, not the 275 MHz it reaches at 1.20 V. For numbers with the chip held at exactly 1.200 V, see the corrected point in [`voltage/`](voltage/README.md): 92 mA and 111 mW for 5.9 µs. The relative results here (scaling with size, ranking of patterns) aren't affected.

**Setup:** a 0.5 Ω shunt in VCORE, with 10.1 µF of decoupling after it on the chip side. On the scope, CH2 is the supply side (before the shunt) and CH1 is the chip side (after it). Both use 1× probes grounded to chip GND, and the math trace is CH2 − CH1, so 1 mV = 2 mA. The EXT trigger is FT232H D6. `test_joe_fft.py --wait` raises D6 in the same USB transfer as the `start` write, just before the edge that commits it, so t = 0 is the moment the FFT starts. The scope is armed only after the FFT test prints READY, once the FT232H is open. Opening the FT232H floats its pins, which glitches D6 and lets rst_n float high.

**Efficiency:** [most efficient V/f point and literature column](efficiency.md)**.** **Also:** [1024-point power vs VCORE at the fastest always-passing clock](voltage/README.md)**.** **Next:** [512-point power vs input data](patterns/README.md). Random data costs about 2.6× as much energy as all-zero data.

## Result

![reconstructed](fft_current_reconstructed.png)

- **Chip current while computing:** about **86 mA, or 100 mW in total** at the chip's 1.166 V. That's 46 mA above the 40 mA level the chip sits at after `start`, and about 61 mA (71 mW) above the 25 mA idle level. PrimeTime PX predicts 82.9 mW. Which of these figures to compare it with depends on what the PTPX report covers.
- **Same level at every size:** every FFT size reaches about the same plateau, and the burst simply lasts longer for larger sizes. Duration scales with N/2 · log2 N: about 1.4, 3.0 and 6.6 µs for 256, 512 and 1024 points. At the chip's 1.166 V, config 0x05 runs at about 262 MHz (characterization table, interpolated), so 6.6 µs is about 1,700 cycles for 5,120 butterflies. The corrected voltage sweep gives the same count.6 µs is about 1,800 cycles for 5,120 butterflies.
- **Energy:** about **69 pJ per butterfly**, or 356 nJ for a 1024-point FFT, at the chip's measured voltage. This comes from the area under the burst, which the board filtering doesn't change.
- **Current levels:** about 0.4 mA in reset, 25 mA out of reset and idle, and a steady 40 mA after `start` for as long as `start` stays 1. That level doesn't depend on FFT size.

### Average over the computation

The compute window runs from the first to the last time the burst is above half the 1024-point plateau. The table averages the total chip current over that window. Energy is the burst charge × the measured chip voltage, from method A.

| Points | Window, A / B′ (µs) | Chip V | Avg current, A / B′ (mA) | Avg power, A / B′ (mW) | Above the 40 mA level (mA) | Energy (nJ) |
|---|---|---|---|---|---|---|
| 16 | below resolution | 1.187 | — | — | — | 7.1 |
| 32 | below resolution | 1.186 | — | — | — | 5.9 |
| 64 | below resolution | 1.186 | — | — | — | 20.8 |
| 128 * | 0.17 / 0.26 | 1.188 | 63.9 / 64.0 | 75.9 / 75.9 | 24.1 / 24.1 | 30.3 |
| 256 * | 1.30 / 1.38 | 1.185 | 71.3 / 73.4 | 84.5 / 86.7 | 31.4 / 33.5 | 79.1 |
| 512 | 3.08 / 3.06 | 1.177 | 77.2 / 79.8 | 90.9 / 93.7 | 37.3 / 39.9 | 163.9 |
| 1024 | 6.53 / 6.50 | 1.166 | 83.8 / 83.6 | 97.7 / 97.3 | 43.9 / 43.7 | 355.8 |

\* The window is shorter than the 1 µs smoothing, so the rising and falling edges, which the smoothing softens, are a large part of it and pull the average down. Read these rows as lower bounds. The 1024-point row is the best estimate of the steady compute power: **about 84 mA, or 98 mW at 1.166 V**. Sizes below 128 points finish in under about 0.2 µs and can't be resolved here.

### Peak current

The peak of each run, from the first saved run at each size (`tools/fft_power_peaks.py`, which writes `peaks.json`). These are peaks of the 1 µs-smoothed reconstruction, so short bursts (128 points and below) read low, and A carries about ±5 mA of noise. Where A and B′ disagree, trust B′. The chip was at about 1.188 V idle and dipped to 1.15–1.17 V during the burst: the supply was at 1.2 V, before the shunt.

| Points | Raw peak at shunt (mA) | On-chip peak, A (mA) | On-chip peak, B′ (mA) |
|---|---|---|---|
| 8 | 40.1 | 39.7 | 41.3 |
| 16 | 40.2 | 51.1 | 41.6 |
| 32 | 40.2 | 49.4 | 43.7 |
| 64 | 40.3 | 54.5 | 50.7 |
| 128 | 40.6 | 64.4 | 63.7 |
| 256 | 42.8 | 78.7 | 78.6 |
| 512 | 53.1 | 84.5 | 86.9 |
| 1024 | 74.0 | 94.8 | 90.4 |

## Why the raw trace understates the peak, and the two corrections

The decoupling capacitor supplies fast current changes itself, so the shunt sees a low-passed version of the chip's current. Shorter bursts are cut down more, so the raw 512-point peak (53 mA) looks lower than the raw 1024-point peak (74 mA), even though the chip draws the same current in both.

- **A. Model inverse:** the 8-point run is almost a pure 25 → 40 mA step, so it serves as the board's step response. It fits a critically damped two-pole response with τ = 2.30 / 2.20 µs (RMS error 0.22 mA). With C = 10.1 µF, that implies R ≈ 0.45 Ω and L ≈ 0.50 µH, a reasonable value for bench leads. The script inverts this response on (I_N − I_8).
- **B. Capacitor current:** chip current = I_shunt − C · dV_CH1/dt. With the installed **10.1 µF** this **over-corrects**: the 8-point step overshoots, and every burst is followed by a dip. The capacitance that makes the 8-point step flat is **6.0 µF**. Possible reasons for the difference are capacitor ESR, trace resistance between the CH1 probe point and the capacitor, or ceramic derating. **B′** uses that fitted value.
- **A and B′ agree:** plateaus of 46.3 and 46.7 mA, and 1024-point durations of 6.59 and 6.66 µs, even though they use different inputs (A uses the current only; B′ also uses the CH1 voltage).
- **Time resolution:** both are smoothed by about 1 µs, so features shorter than that aren't resolved. Sizes below 128 points finish in under about 0.5 µs and only show up as small bumps.

## Raw sweep

![overlay](fft_current_overlay.png)

| Points | Butterflies | Raw peak at shunt (mA) | Burst energy (nJ) | pJ / butterfly | Duration, A / B′ (µs) |
|---|---|---|---|---|---|
| 8 | 12 | 41.2 | 0.0 | zero reference | — |
| 16 | 32 | 41.3 | 2.6 | 80 | 0.13 / 0.18 |
| 32 | 80 | 41.1 | 6.7 | 84 | 0.11 / 0.20 |
| 64 | 192 | 41.4 | 14.4 | 75 | 0.38 / 0.43 |
| 128 | 448 | 41.2 | 33.5 | 74 | 0.55 / 0.56 |
| 256 | 1024 | 42.8 | 72.0 | 70 | 1.44 / 1.51 |
| 512 | 2304 | 53.2 | 161.4 | 70 | 3.01 / 3.08 |
| 1024 | 5120 | 73.9 | 348.4 | 68 | 6.59 / 6.66 |

- **Burst energy:** the integral of (I − settled level) from t = 0, minus the same integral for 8 points. Each size uses the median of 3 runs, because one 64-point record in an earlier sweep was corrupted. Below 64 points the burst is only a few nC, so those values are noisy.
- **Interference:** narrow spikes at about 0.7–1.4 MHz appear on both probes, the math trace and the screenshots. They're pickup, not chip current. The analysis removes them with a 400 ns rolling median.

## Files

- `fft_NNNNpt_scope.png`: the scope screen for the first run at each size (orange CH1, green CH2, pink math, 10 µs/div).
- `fft_NNNNpt_current.csv.gz`: the first run at each size in 10 ns steps, with columns `time_us, ch1_post_shunt_V, ch2_pre_shunt_V, current_mA`.
- `summary.json`: every run's numbers plus the derived burst energy.
- `reconstruction.json`: the fit parameters and the A / B / B′ results for each size.
- `first_capture_1024pt_scope.png`: the first successful capture, taken before the sweep.

Reproduce with:

    .venv/bin/python tools/fft_power_sweep.py --reps 3     # needs the bench; overwrites this folder
    .venv/bin/python tools/fft_power_recon.py              # offline, from the CSVs
