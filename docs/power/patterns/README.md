# 512-point FFT power vs input data (2026-12-03)

Measured with `tools/fft_pattern_power.py` on the same bench as the size sweep (see `../README.md`): clock config 0x05, 3 runs per pattern. The supply was at 1.200 V, so the chip sat at about 1.188 V idle and 1.177–1.181 V during the compute (CH1, after the shunt). Energies and powers use that measured voltage, and all 33 runs matched the golden model.

- **Energy** is the median over runs of the area of (I − settled level), minus that of an 8-point run captured in the same session. The board filtering doesn't change it.
- **Average** is the reconstructed chip current, averaged over the compute window measured from `random` (-0.11 to 3.00 µs). Every pattern takes the same number of cycles, so the same window applies to all of them.

![patterns](pattern_power.png)

| Pattern | Input | Chip V during compute | Energy (nJ) | vs random | Avg current (mA) | Avg power (mW) | Golden check |
|---|---|---|---|---|---|---|---|
| `random` | uniform +-1 real and imag (seed 1, as in the size sweep) | 1.177 | 165 | +0% | 76.8 | 90.4 | pass |
| `random_large` | uniform +-100 real and imag | 1.177 | 164 | -0% | 76.6 | 90.2 | pass |
| `flat_rand_phase` | IFFT of unit-magnitude random-phase spectrum, scaled to max 1: every output bin the same size | 1.177 | 163 | -1% | 76.6 | 90.2 | pass |
| `random_bits` | random sign, mantissa and exponent, |x| < 128 | 1.177 | 158 | -4% | 76.4 | 89.9 | pass |
| `tone_37` | x = exp(j 2 pi 37 n / 512): bin 37 only | 1.180 | 88 | -46% | 60.2 | 71.0 | pass |
| `tone_1` | x = exp(j 2 pi n / 512): bin 1 only | 1.180 | 77 | -53% | 58.6 | 69.1 | pass |
| `ones` | x = 1 + 0j: DC only (bin 0 = 512) | 1.181 | 68 | -59% | 55.7 | 65.8 | pass |
| `alt_bits` | words alternate 0xAAAAAAAA / 0x55555555 (-0.0548 / 85.3) | 1.181 | 68 | -59% | 56.0 | 66.1 | pass |
| `alt_pm1` | x = +1, -1, ...: Nyquist bin only | 1.181 | 67 | -59% | 55.7 | 65.8 | pass |
| `impulse` | x = delta[0]: all ones after the FFT (flat spectrum) | 1.181 | 66 | -60% | 55.8 | 65.9 | pass |
| `zeros` | all inputs 0 | 1.181 | 63 | -62% | 55.7 | 65.7 | pass |

## Peak current

The peak of each pattern, from the first saved run (`tools/fft_power_peaks.py`). These are peaks of the 1 µs-smoothed reconstruction, with the same caveats as in `../README.md`.

| Pattern | Raw peak at shunt (mA) | On-chip peak, A (mA) | On-chip peak, B′ (mA) |
|---|---|---|---|
| `random` | 53.5 | 86.4 | 87.2 |
| `random_bits` | 53.0 | 81.1 | 86.9 |
| `flat_rand_phase` | 53.5 | 86.8 | 86.5 |
| `random_large` | 53.0 | 87.8 | 85.9 |
| `tone_37` | 45.3 | 68.3 | 68.6 |
| `tone_1` | 44.2 | 65.6 | 66.1 |
| `ones` | 43.4 | 62.3 | 63.5 |
| `alt_pm1` | 43.0 | 62.5 | 63.0 |
| `alt_bits` | 43.0 | 61.4 | 63.0 |
| `impulse` | 43.1 | 63.5 | 63.0 |
| `zeros` | 43.0 | 63.7 | 62.7 |

## What it shows

- **Most of the energy depends on the data.** All-zero data costs 63 nJ (66 mW). That's the floor from clock, control, SRAM and twiddle-ROM activity. Random data costs 165 nJ (90 mW). So about 62% of a typical FFT's energy comes from data activity.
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
