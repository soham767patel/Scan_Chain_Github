# Chip 2: power (2026-12-03)

Same tools, bench and conditions as chip 1 (`../../power/`). VCORE goes through a 0.5 Ω shunt. Every run was checked against the golden model, and every run reported here passed. The chip 1 comparison is in [`../README.md`](../README.md).

## Size sweep at 1.2 V (supply 1.200 V; the chip at about 1.165 V while computing)

`tools/fft_power_sweep.py`, `fft_power_recon.py`, `fft_power_peaks.py`. The on-chip current is reconstructed by undoing the board decoupling (method A; see `../../power/README.md`).

![overlay](fft_current_overlay.png)

| Points | Raw peak at shunt (mA) | On-chip peak, B′ (mA) | Avg while computing (mA / mW) | Burst energy (nJ) | pJ / butterfly |
|---|---|---|---|---|---|
| 16 | 41.0 | 43.0 | below resolution | 10 | 322 |
| 32 | 40.6 | 45.2 | below resolution | 7 | 85 |
| 64 | 40.9 | 50.8 | below resolution | 19 | 97 |
| 128 | 41.4 | 65.8 | below resolution | 36 | 80 |
| 256 | 43.4 | 80.5 | 68.6 / 81.2 | 74 | 72 |
| 512 | 53.5 | 90.1 | 78.3 / 92.1 | 165 | 71 |
| 1024 | 74.4 | 91.9 | 84.2 / 98.1 | 350 | 68 |

- **1024 points: 84.2 mA, 98.1 mW while computing,** for 6.31 µs, at 1.165 V. Chip 1: 83.8 mA and 97.7 mW. The two chips agree within 1%.
- **Energy per butterfly: about 69–70 pJ at 256–1024 points, the same as chip 1.** Below 128 points the burst is too small to resolve.

## 512-point patterns (supply 1.200 V)

![patterns](patterns/pattern_power.png)

| Pattern | Chip 2 energy (nJ) | Chip 1 energy (nJ) | Chip 2 avg power (mW) | Chip 2 on-chip peak, B′ (mA) | Golden check |
|---|---|---|---|---|---|
| `flat_rand_phase` | 154 | 163 | 91.3 | 87.0 | pass |
| `random` | 154 | 165 | 91.9 | 87.9 | pass |
| `random_large` | 151 | 164 | 90.9 | 87.9 | pass |
| `random_bits` | 149 | 158 | 91.0 | 86.9 | pass |
| `tone_37` | 81 | 88 | 72.8 | 68.4 | pass |
| `tone_1` | 69 | 77 | 70.3 | 67.0 | pass |
| `zeros` | 63 | 63 | 66.6 | 62.5 | pass |
| `alt_pm1` | 61 | 67 | 66.9 | 63.2 | pass |
| `impulse` | 59 | 66 | 66.7 | 63.8 | pass |
| `ones` | 58 | 68 | 66.7 | 64.0 | pass |
| `alt_bits` | 57 | 68 | 67.0 | 64.0 | pass |

**Same ranking as chip 1:** random-like data costs about 2.5× as much as all-zero data. Patterns that repeat every 256 samples, and the impulse, cost the same as zeros, and tones sit in between.

## Power vs VCORE, at the fastest always-passing clock

`tools/fft_voltage_power.py --shmoo-dir ../shmoo`. VCORE is held at the chip, and the supply is never set above 1.40 V.

**The plan was changed at 1.30 V and 1.35 V.** The shmoo passed 0x03 there, so the plan used it first. But the voltage sweep's fixed input (random seed 1, 1024 points) **failed every time at 1.30 V with 0x03 (400 MHz): the same 16 output words wrong in all six runs**, even with the chip trimmed to 1.300 V. At 1.35 V, 0x03 passed that input once, and then its SRAM input readbacks went wrong. So 0x03 has data-dependent failures the 16-run shmoo didn't hit, and it isn't always-pass. Both voltages were measured with 0x05 instead, the same config as chip 1. The 0x03 runs are in `voltage/` only as those log results; their CSVs were overwritten by the 0x05 runs.

![voltage](voltage/voltage_power.png)

| Chip V | Config | Clock (MHz) | Power while computing (mW) | Compute time (µs) | Throughput (MS/s) | Energy per FFT (nJ) | FFT share above the started level (nJ) |
|---|---|---|---|---|---|---|---|
| 0.849 | 0x05 | 109 | 24.7 | 14.32 | 71.5 | **353** | 205 |
| 0.874 | 0x05 | 121 | 28.4 | 13.24 | 77.3 | **376** | 214 |
| 0.902 | 0x06 | 106 | 27.1 | 14.82 | 69.1 | **402** | 235 |
| 0.949 | 0x05 | 157 | 41.9 | 10.38 | 98.7 | **435** | 240 |
| 0.999 | 0x06 | 143 | 43.5 | 11.24 | 91.1 | **488** | 274 |
| 1.051 | 0x05 | 207 | 66.2 | 8.14 | 125.7 | **539** | 284 |
| 1.104 | 0x05 | 232 | 81.2 | 7.14 | 143.3 | **580** | 312 |
| 1.152 | 0x05 | 254 | 92.0 | 6.79 | 150.8 | **625** | 332 |
| 1.203 | 0x05 | 277 | 107.8 | 5.98 | 171.1 | **645** | 368 |
| 1.252 | 0x06 | 234 | 103.8 | 6.94 | 147.5 | **721** | 408 |
| 1.302 | 0x05 | 320 | 142.2 | 5.37 | 190.8 | **764** | 415 |
| 1.354 | 0x05 | 341 | 163.1 | 5.05 | 202.9 | **823** | 442 |

**Most efficient: 0.849 V at 109 MHz: 24.7 mW, 353 nJ per 1024-point FFT, 71.5 MS/s.** Chip 1: 0.849 V, 110 MHz, 24.2 mW, 351 nJ, 70.7 MS/s. The dips at 0.90, 1.00 and 1.25 V use 0x06, because 0x05 had one or two bad runs there in the shmoo.

## Static current, chip held in reset

`tools/static_power.py`: rst_n low with the clock stopped. Each point averages 30 readbacks of the supply current, minus the readback at 0 V (-31 µA), swept up and then back down.

![static](static/static_power.png)

| VCORE (V) | Static current (µA) | Static power (µW) |
|---|---|---|
| 0.70 | 15 | 10 |
| 0.75 | 24 | 18 |
| 0.80 | 26 | 21 |
| 0.85 | 28 | 24 |
| 0.90 | 30 | 27 |
| 0.95 | 28 | 27 |
| 1.00 | 28 | 28 |
| 1.05 | 27 | 29 |
| 1.10 | 27 | 29 |
| 1.15 | 49 | 56 |
| 1.20 | 53 | 64 |
| 1.25 | 53 | 67 |
| 1.30 | 52 | 68 |
| 1.35 | 59 | 80 |
| 1.40 | 81 | 114 |

**This is at the supply readback's resolution limit.** Readings come in steps of about 25 µA, so the jump between 1.10 and 1.15 V is one step, not a feature of the chip. What it does show is that leakage in reset is **tens of µA, about 20–110 µW** over 0.70–1.40 V. That's roughly 1,000× below the 25 mA (30 mW) the chip draws once out of reset at 1.2 V. Resolving the curve would need a µA-range meter in series with VCORE. The shunt can't do it: 50 µA × 0.5 Ω is only 25 µV.
