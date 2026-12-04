# VCORE current during the FFT (2026-12-03)

Measured with `tools/fft_power_sweep.py` and reconstructed with `tools/fft_power_recon.py`. Clock config 0x05, VCORE 1.2 V, 3 runs per size, seed 1. Every run passed against the golden model.

**Setup:** a 0.5 Ω shunt in VCORE, with 10.1 µF of decoupling after it on the chip side. On the scope, CH2 is the supply side (before the shunt) and CH1 is the chip side (after it). Both use 1× probes grounded to chip GND, and the math trace is CH2 − CH1, so 1 mV = 2 mA. The EXT trigger is FT232H D6. `test_joe_fft.py --wait` raises D6 in the same USB transfer as the `start` write, just before the edge that commits it, so t = 0 is the moment the FFT starts. The scope is armed only after the FFT test prints READY, once the FT232H is open. Opening the FT232H floats its pins, which glitches D6 and lets rst_n float high.

**Next:** [512-point power vs input data](patterns/README.md). Random data costs about 2.6× as much energy as all-zero data.

## Result

![reconstructed](fft_current_reconstructed.png)

- **Chip current while computing:** about **86 mA, or 103 mW in total** at 1.2 V. That's 46 mA above the 40 mA level the chip sits at after `start`, and about 61 mA (73 mW) above the 25 mA idle level. PrimeTime PX predicts 82.9 mW. Which of these figures to compare it with depends on what the PTPX report covers.
- **Same level at every size:** every FFT size reaches about the same plateau, and the burst simply lasts longer for larger sizes. Duration scales with N/2 · log2 N: about 1.4, 3.0 and 6.6 µs for 256, 512 and 1024 points. If 0x05 is about 276 MHz, 6.6 µs is about 1,800 cycles for 5,120 butterflies.
- **Energy:** about **71 pJ per butterfly**, or 360 nJ for a 1024-point FFT. This comes from the area under the burst, which the board filtering doesn't change.
- **Current levels:** about 0.4 mA in reset, 25 mA out of reset and idle, and a steady 40 mA after `start` for as long as `start` stays 1. That level doesn't depend on FFT size.

### Average over the computation

The compute window runs from the first to the last time the burst is above half the 1024-point plateau. The table averages the total chip current over that window. Energy is the burst charge × 1.2 V from method A.

| Points | Window, A / B′ (µs) | Avg current, A / B′ (mA) | Avg power, A / B′ (mW) | Above the 40 mA level (mA) | Energy (nJ) |
|---|---|---|---|---|---|
| 16 | below resolution | — | — | — | 7.2 |
| 32 | below resolution | — | — | — | 6.0 |
| 64 | below resolution | — | — | — | 21.0 |
| 128 * | 0.17 / 0.26 | 63.9 / 64.0 | 76.7 / 76.8 | 24.1 / 24.1 | 30.7 |
| 256 * | 1.30 / 1.38 | 71.3 / 73.4 | 85.6 / 88.1 | 31.4 / 33.5 | 80.1 |
| 512 | 3.08 / 3.06 | 77.2 / 79.8 | 92.6 / 95.7 | 37.3 / 39.9 | 167.1 |
| 1024 | 6.53 / 6.50 | 83.8 / 83.6 | 100.5 / 100.3 | 43.9 / 43.7 | 366.1 |

\* The window is shorter than the 1 µs smoothing, so the rising and falling edges, which the smoothing softens, are a large part of it and pull the average down. Read these rows as lower bounds. The 1024-point row is the best estimate of the steady compute power: **about 84 mA, or 100 mW**. Sizes below 128 points finish in under about 0.2 µs and can't be resolved here.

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
| 16 | 32 | 41.3 | 2.6 | 81 | 0.13 / 0.18 |
| 32 | 80 | 41.1 | 6.8 | 85 | 0.11 / 0.20 |
| 64 | 192 | 41.4 | 14.6 | 76 | 0.38 / 0.43 |
| 128 | 448 | 41.2 | 33.8 | 75 | 0.55 / 0.56 |
| 256 | 1024 | 42.8 | 72.9 | 71 | 1.44 / 1.51 |
| 512 | 2304 | 53.2 | 164.5 | 71 | 3.01 / 3.08 |
| 1024 | 5120 | 73.9 | 358.5 | 70 | 6.59 / 6.66 |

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
