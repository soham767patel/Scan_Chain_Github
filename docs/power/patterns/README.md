# 512-point FFT power vs input data (2026-12-03)

Measured with `tools/fft_pattern_power.py` on the same bench as the size sweep (see `../README.md`): clock config 0x05, VCORE 1.2 V, 3 runs per pattern, and all 33 runs matched the golden model.

- **Energy** is the median over runs of the area of (I − settled level), minus that of an 8-point run captured in the same session. The board filtering doesn't change it.
- **Average** is the reconstructed chip current, averaged over the compute window measured from `random` (-0.11 to 3.00 µs). Every pattern takes the same number of cycles, so the same window applies to all of them.

![patterns](pattern_power.png)

| Pattern | Input | Energy (nJ) | vs random | Avg current (mA) | Avg power (mW) | Golden check |
|---|---|---|---|---|---|---|
| `random` | uniform +-1 real and imag (seed 1, as in the size sweep) | 168 | +0% | 76.8 | 92.1 | pass |
| `random_large` | uniform +-100 real and imag | 167 | -0% | 76.6 | 91.9 | pass |
| `flat_rand_phase` | IFFT of unit-magnitude random-phase spectrum, scaled to max 1: every output bin the same size | 166 | -1% | 76.6 | 91.9 | pass |
| `random_bits` | random sign, mantissa and exponent, |x| < 128 | 161 | -4% | 76.4 | 91.7 | pass |
| `tone_37` | x = exp(j 2 pi 37 n / 512): bin 37 only | 90 | -46% | 60.2 | 72.3 | pass |
| `tone_1` | x = exp(j 2 pi n / 512): bin 1 only | 79 | -53% | 58.6 | 70.3 | pass |
| `ones` | x = 1 + 0j: DC only (bin 0 = 512) | 69 | -59% | 55.7 | 66.8 | pass |
| `alt_bits` | words alternate 0xAAAAAAAA / 0x55555555 (-0.0548 / 85.3) | 69 | -59% | 56.0 | 67.2 | pass |
| `alt_pm1` | x = +1, -1, ...: Nyquist bin only | 68 | -60% | 55.7 | 66.8 | pass |
| `impulse` | x = delta[0]: all ones after the FFT (flat spectrum) | 67 | -60% | 55.8 | 66.9 | pass |
| `zeros` | all inputs 0 | 64 | -62% | 55.7 | 66.8 | pass |

## What it shows

- **Most of the energy depends on the data.** All-zero data costs 64 nJ (67 mW). That's the floor from clock, control, SRAM and twiddle-ROM activity. Random data costs 168 nJ (92 mW). So about 62% of a typical FFT's energy comes from data activity.
- **Random data is the most expensive pattern here, and its size doesn't matter.** Uniform ±1, uniform ±100, random bit fields and a flat-magnitude random-phase spectrum all land within 4% of each other. What drives power is how much the datapath toggles, not how big the numbers are.
- **Data that looks busy can still be cheap.** In a DIF FFT, the first stage pairs x[n] with x[n+256]. `alt_bits` (0xAAAAAAAA / 0x55555555), `alt_pm1` and `ones` all have equal (or opposite) samples 256 apart, so half the first stage's outputs are exactly zero and the rest are equal to each other. All of them cost about the same as zeros.
- **"All ones after the FFT" is cheap too.** Its input is an impulse: a single nonzero sample that fans out across later stages, so most butterflies work on zeros. The output being busy doesn't make the computation busy.
- **Tones sit in between:** about 79–90 nJ. The values are structured and repeat with the twiddle pattern. A higher bin (37) costs more than bin 1.

## Two findings from this run

- **The chip keeps subnormals and the golden model flushes them.** `fft_golden.py` flushes subnormals to zero to match the AMD FPGA IP. The chip implements IEEE gradual underflow. The `tone_1` input produced 10 subnormals in the golden run and 46 mismatched output words. Those mismatches were identical at 23.5 MHz and 276 MHz, so it isn't timing, and with subnormals kept the model matches the chip exactly (0 of 512). `fft_golden.FLUSH_SUBNORMALS` is a new switch (default unchanged), and this tool sets it to False.
- **False EXT triggers:** with the EXT level at 1.6 V, about 1 in 20 captures triggered 8–60 µs early, during the `start` write's scan shifting. That looks like ground bounce on the trigger cable. The level is now 2.5 V, and every capture must show the start step at t = 0 or it's retried (`fft_power_sweep.capture_checked`). This run had no false triggers.

## Files

- `PATTERN_scope.png` and `PATTERN_current.csv.gz`: the first run of each pattern (CSV columns `time_us, ch1_post_shunt_V, ch2_pre_shunt_V, current_mA`). `ref_8pt_*` is the step reference.
- `vectors/PATTERN_input.hex` and `vectors/PATTERN_expected.hex`: the exact vectors. Expected outputs are computed with subnormals kept.
- `summary.json`: every run's charge and average, plus the fit and the window.

Reproduce (needs the bench):

    .venv/bin/python tools/fft_pattern_power.py --reps 3
