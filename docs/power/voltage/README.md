# 1024-point FFT power vs VCORE, at the fastest clock that always passes (2026-12-03)

Measured with `tools/fft_voltage_power.py`. Every run used random ±1 data (seed 1) and was checked word by word against the golden model. Every run passed. A deliberately corrupted expected file does report FAIL (`1/512 output words mismatched`), so the check is live.

- **Clock at each voltage:** the fastest config with no bad run in the [2026-11-29 characterization](../../chip_characterization.md). That's 0x05 everywhere except **1.00 V, which uses 0x06**, because 0x05 had 1 bad run in 74 there. 0.825 V is left out: 0x05 passed there, but the slower 0x08 and 0x06 failed, so the chip is at its edge.
- **VCORE is held at the chip, not at the supply.** The 0.5 Ω shunt drops 20–60 mV during the compute. A trim run at each point adjusts the supply until the chip-side voltage (CH1), averaged over the compute window, is on target. The supply is never set above 1.40 V, because in reset the chip sees the full setting. So the top point is the chip at 1.354 V with the supply at 1.40 V, and a 1.40 V point at the chip isn't possible without raising that cap.
- **Clock values** come from the characterization table for that config, interpolated at the measured chip voltage. The cycle count (compute window × clock) comes out at about 1,700 at every voltage, which cross-checks both numbers.
- **Average power** is the reconstructed chip current (method A, see `../README.md`) averaged over the compute window, times the chip voltage. **Burst energy** is the charge above the "started" level × the chip voltage. The board filtering doesn't affect it.

![voltage](voltage_power.png)

| Chip V | Supply V | Config | Clock (MHz) | Avg current (mA) | Avg power (mW) | Compute time (µs) | Cycles | Burst energy (nJ) | pJ / butterfly | Idle, out of reset (mW) | Started level (mW) | Golden check |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1.354 | 1.400 | 0x05 | 341 | 118.2 | **160.0** | 5.15 | 1759 | 450 | 88 | 52.2 | 83.1 | pass (3+ref) |
| 1.302 | 1.346 | 0x05 | 320 | 108.9 | **141.8** | 5.38 | 1720 | 423 | 83 | 45.7 | 72.4 | pass (3+ref) |
| 1.251 | 1.293 | 0x05 | 298 | 97.8 | **122.4** | 5.82 | 1736 | 392 | 76 | 39.3 | 62.4 | pass (3+ref) |
| 1.203 | 1.240 | 0x05 | 277 | 90.2 | **108.5** | 6.14 | 1701 | 364 | 71 | 33.9 | 54.0 | pass (3+ref) |
| 1.152 | 1.186 | 0x05 | 254 | 81.0 | **93.4** | 6.78 | 1723 | 334 | 65 | 28.8 | 46.0 | pass (3+ref) |
| 1.102 | 1.133 | 0x05 | 231 | 72.0 | **79.3** | 7.30 | 1686 | 310 | 60 | 23.9 | 38.3 | pass (3+ref) |
| 1.050 | 1.077 | 0x05 | 206 | 62.3 | **65.4** | 7.87 | 1621 | 285 | 56 | 19.7 | 31.4 | pass (3+ref) |
| 1.001 | 1.022 | 0x06 | 145 | 44.0 | **44.1** | 11.10 | 1605 | 283 | 55 | 11.9 | 19.6 | pass (3+ref) |
| 0.950 | 0.970 | 0x05 | 158 | 43.8 | **41.6** | 10.78 | 1700 | 245 | 48 | 11.8 | 19.2 | pass (3+ref) |
| 0.899 | 0.916 | 0x05 | 133 | 36.1 | **32.4** | 12.42 | 1657 | 231 | 45 | 8.8 | 14.5 | pass (3+ref) |
| 0.874 | 0.890 | 0x05 | 121 | 32.1 | **28.0** | 13.63 | 1656 | 217 | 42 | 7.6 | 12.5 | pass (3+ref) |
| 0.849 | 0.863 | 0x05 | 110 | 28.5 | **24.2** | 14.48 | 1586 | 207 | 40 | 6.6 | 10.7 | pass (3+ref) |

## What it shows

- **Power at the top clock goes from 24 mW at 0.85 V (110 MHz) to 160 mW at 1.35 V (341 MHz).** At 1.20 V the chip averages 108 mW while computing. PrimeTime PX predicts 82.9 mW, so compare with whatever that report covers (total, or above idle: the idle level is 34 mW at 1.2 V).
- **Energy per FFT scales about as V²** from 1.1 to 1.35 V: 1.354 V costs 450 nJ against 364 nJ at 1.203 V, a ratio of 1.24, where V² predicts 1.27. Below 1.1 V it falls more slowly than V². The compute takes longer there, so leakage and the always-on parts make up a bigger share. At 1.00 V the slower 0x06 clock (145 MHz) adds about 11 µs of baseline per FFT.
- **Lowest energy per FFT is at 0.85 V (110 MHz): 351 nJ for the whole chip** (24.2 mW × 14.5 µs, 70.7 MS/s), against 667 nJ at 1.2 V. The FFT's own share, the burst above the started level, is 207 nJ, which is 40 pJ per butterfly (71 pJ at 1.2 V). The comparison with the literature is in [`../efficiency.md`](../efficiency.md).

## Files

- `fft1024_<V>_r<n>_current.csv.gz`: every run, with columns `time_us, ch1_post_shunt_V, ch2_pre_shunt_V, current_mA`.
- `ref8_<V>_current.csv.gz`: the 8-point step reference at each voltage. The screenshots `*.png` come from the first run at each voltage.
- `summary.json`: all the numbers, including every run.

Reproduce: `.venv/bin/python tools/fft_voltage_power.py --reps 3` needs the bench with both rails on. `--reanalyze` redoes the analysis from the saved CSVs without the bench.
