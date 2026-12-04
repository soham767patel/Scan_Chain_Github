# ECE598 chip: clock and voltage characterization (2026-11-29)

These are bench results for **one chip**: Group 9 FFT, TSMC 65LP, signed off
at 200 MHz in the SS corner with +0.238 ns setup slack (an SS limit of about
210 MHz). Conditions:

- **Supplies:** VDDIO 3.3 V; VCORE 0.65–1.40 V (EDU36311A CH2; 1.40 V is the
  reviewed maximum). CH2 current limit 140 mA, raised to 300 mA for the
  re-check in section 4. Room temperature.
- **Driver:** the ESP32-S3 scan driver (`firmware/esp32_spectrum`): full-speed
  scan (161 ns/bit), pad drive 0, 5 µs settle.
- **Clock:** the chip's own ring oscillator, set by `static_config_clk`
  (`osc_sel` [1:0], `div_sel` [4:2]).

## Method

- **Frequency:** `clkfreq <cfg>` asserts `rst_n`, writes the config, reads it
  back, releases `rst_n` for 100 ms, and counts `slow_clk_o` (chip clock /
  1024) with the ESP32's hardware pulse counter. All 20 configs were checked
  against the Saleae at 1.20 V and 1.40 V (23–943 MHz); the largest
  difference was **0.03 %**. (Earlier software polling read low above about
  420 MHz; it is no longer used.)
- **Function:** `clktest <cfg> <n256> <n1024>` configures the clock in reset,
  releases it, then runs:
  1. **golden FFTs:** 3 × the `fft_golden.py` 256-point vector, compared bit for bit;
  2. **random FFTs:** n256 × 256-point and n1024 × 1024-point random binary16
     inputs, compared word for word with the ESP32's bit-exact reference;
  3. **SRAM:** 1024 Group 9 SRAM words, random data written and read back.

  The sweep used `clktest <cfg> 10 3` (16 FFT runs per point). The edge
  re-tests used `clktest <cfg> 10 20` (33 runs).
- **Sequence at each voltage:** assert `rst_n`, set VCORE, `bringup` (chain
  length + 199 worst-case scan patterns; if that fails, retry with slower
  scan holds), `clkfreq` for all 20 configs, then `clktest`.
- **Not tested:** 0x00 and 0x01, to keep the current down (0x00 drew 118 mA
  at 1.20 V in an earlier run, once its logic had failed).
- **Current:** the core current was read from the supply right after each
  test, with the chip running and the FFT block idle.

## Shmoo plot

Each point is one clock config at one VCORE: green = every FFT and SRAM word correct, amber = marginal (occasional bad runs), red = fail. Where a 33-run re-test exists, its verdict replaces the 16-run sweep result. The overvoltage points use the 300 mA re-test (section 4).

**All points (log clock axis):**

![Shmoo, log scale, all points](shmoo_log.png)

**VCORE ≥ 1.0 V (linear clock axis):**

![Shmoo above 1.0 V, linear scale](shmoo_above1v.png)

At 1.00 V, 0x05 (182 MHz) is green: the 33-run re-test passed, after 1 bad run in the 16-run sweep. The 2026-12-03 power sweep (`power/voltage/`) treated it as marginal and used 0x06 there.

**Shmoo table** (the same data as the plots; also in `shmoo_table.md` and `shmoo_points.csv`):

🟢 pass · 🟠 marginal (occasional bad runs) · 🔴 fail. Each cell is the measured chip clock in MHz. Blank: not tested. 0x00 and 0x01 were never run.

| VCORE (V) | 0x13 | 0x10 | 0x0C | 0x08 | 0x06 | 0x05 | 0x03 | 0x04 | 0x02 | fastest pass (MHz) |
|---|---|---|---|---|---|---|---|---|---|---|
| 1.400 |  |  |  | 🟢 254 | 🟢 284 | 🟢 360 | 🟠 454 | 🔴 485 | 🔴 540 | 360 |
| 1.350 |  |  |  | 🟢 239 | 🟢 268 | 🟢 339 | 🟠 430 | 🔴 458 | 🔴 511 | 339 |
| 1.300 |  |  |  | 🟢 224 | 🟢 252 | 🟢 319 | 🔴 404 | 🔴 430 | 🔴 480 | 319 |
| 1.250 |  |  |  | 🟢 209 | 🟢 235 | 🟢 297 | 🔴 377 | 🔴 402 | 🔴 449 | 297 |
| 1.200 |  |  |  | 🟢 194 | 🟢 218 | 🟢 275 | 🔴 350 | 🔴 372 | 🔴 416 | 275 |
| 1.150 |  |  |  | 🟢 178 | 🟢 200 | 🟢 253 | 🔴 321 | 🔴 341 | 🔴 383 | 253 |
| 1.100 |  |  |  | 🟢 161 | 🟢 182 | 🟢 230 | 🔴 292 | 🔴 310 | 🔴 348 | 230 |
| 1.050 |  |  |  | 🟢 144 | 🟢 163 | 🟢 206 | 🔴 263 | 🔴 278 | 🔴 313 | 206 |
| 1.000 |  |  |  | 🟢 127 | 🟢 144 | 🟢 182 | 🔴 233 | 🔴 246 | 🔴 277 | 182 |
| 0.950 |  |  |  | 🟢 110 | 🟢 125 | 🟢 158 | 🔴 202 | 🔴 213 | 🔴 242 | 158 |
| 0.900 |  |  |  | 🟢 93 | 🟢 106 | 🟢 134 | 🔴 172 | 🔴 181 | 🔴 206 | 134 |
| 0.875 | 🟢 10 | 🟢 22 | 🟢 43 | 🟢 85 | 🟢 96 | 🟢 122 | 🔴 156 | 🔴 165 | 🔴 188 | 122 |
| 0.850 | 🟢 9 | 🟢 20 | 🟢 39 | 🟢 77 | 🟢 87 | 🟢 110 | 🔴 142 | 🔴 149 | 🔴 171 | 110 |
| 0.825 | 🔴 8 | 🟠 18 | 🟠 35 | 🔴 68 | 🔴 78 | 🟢 98 | 🔴 127 | 🔴 134 | 🔴 153 | 98 |
| 0.800 | 🔴 7 | 🔴 16 | 🔴 31 | 🔴 61 | 🔴 69 | 🔴 87 | 🔴 113 | 🔴 119 | 🔴 136 | none |
| 0.775 | 🔴 6 | 🔴 14 | 🔴 27 | 🔴 53 | 🔴 60 | 🔴 76 | 🔴 99 | 🔴 105 | 🔴 119 | none |
| 0.750 | 🔴 6 | 🔴 12 | 🔴 23 | 🔴 46 | 🔴 52 | 🔴 66 | 🔴 86 | 🔴 91 | 🔴 103 | none |
| 0.700 | 🔴 4 | 🔴 8 | 🔴 16 | 🔴 32 | 🔴 37 | 🔴 47 | 🔴 61 | 🔴 64 | 🔴 73 | none |

At 0.825 V, 0x05 passed but the slower 0x08 and 0x06 failed, and 0x10 and 0x0C were marginal. That voltage is at the chip's edge, so its "fastest pass" isn't a reliable operating point. The lowest voltage where everything tested below the top config passes is 0.850 V.

Regenerate with `.venv/bin/python tools/plot_shmoo.py`. Its inputs are copied into `docs/shmoo_data/`.

## 1. Chip clock (MHz) vs VCORE, all configs

| cfg | osc | div | 1.4 V | 1.35 V | 1.3 V | 1.25 V | 1.2 V | 1.15 V | 1.1 V | 1.05 V |
|---|---|---|---|---|---|---|---|---|---|---|
| 0x13 | 3 | /16 | 30.6 | 28.8 | 27.1 | 25.3 | 23.4 | 21.5 | 19.5 | 17.5 |
| 0x12 | 2 | /16 | 37.0 | 34.9 | 32.8 | 30.6 | 28.3 | 26.0 | 23.6 | 21.1 |
| 0x11 | 1 | /16 | 47.5 | 44.8 | 42.0 | 39.2 | 36.2 | 33.2 | 30.2 | 27.0 |
| 0x10 | 0 | /16 | 65.5 | 61.8 | 57.9 | 54.0 | 49.9 | 45.8 | 41.5 | 37.1 |
| 0x0F | 3 | /8 | 60.9 | 57.4 | 54.0 | 50.4 | 46.6 | 42.8 | 38.9 | 34.9 |
| 0x0E | 2 | /8 | 73.6 | 69.4 | 65.2 | 60.8 | 56.3 | 51.7 | 46.9 | 42.1 |
| 0x0D | 1 | /8 | 94.2 | 88.9 | 83.4 | 77.8 | 72.0 | 66.0 | 59.9 | 53.7 |
| 0x0C | 0 | /8 | 129.7 | 122.2 | 114.7 | 106.8 | 98.8 | 90.6 | 82.2 | 73.5 |
| 0x0B | 3 | /4 | 120.5 | 113.8 | 106.9 | 99.7 | 92.4 | 84.9 | 77.1 | 69.2 |
| 0x0A | 2 | /4 | 145.3 | 137.2 | 128.8 | 120.2 | 111.3 | 102.2 | 92.8 | 83.2 |
| 0x09 | 1 | /4 | 185.5 | 175.0 | 164.2 | 153.2 | 141.8 | 130.1 | 118.1 | 105.8 |
| 0x08 | 0 | /4 | 253.8 | 239.3 | 224.5 | 209.3 | 193.6 | 177.5 | 161.1 | 144.3 |
| 0x07 | 3 | /2 | 236.4 | 223.1 | 209.6 | 195.7 | 181.3 | 166.6 | 151.4 | 135.9 |
| 0x06 | 2 | /2 | 284.0 | 268.0 | 251.7 | 234.9 | 217.7 | 199.9 | 181.6 | 163.0 |
| 0x05 | 1 | /2 | 360.1 | 339.7 | 319.0 | 297.6 | 275.5 | 253.0 | 229.8 | 206.0 |
| 0x04 | 0 | /2 | 487.3 | 459.6 | 431.3 | 402.2 | 372.3 | 341.7 | 310.4 | 278.2 |
| 0x03 | 3 | /1 | 455.4 | 430.0 | 404.1 | 377.4 | 349.8 | 321.5 | 292.5 | 262.8 |
| 0x02 | 2 | /1 | 543.3 | 512.8 | 481.8 | 449.8 | 417.0 | 383.2 | 348.5 | 313.0 |
| 0x01 | 1 | /1 | 685.1 | 646.9 | 608.2 | 568.1 | 526.9 | 484.8 | 441.6 | 398.4 |
| 0x00 | 0 | /1 | 942.5 | 888.9 | 834.8 | 779.2 | 722.7 | 663.5 | 603.1 | 541.5 |

| cfg | osc | div | 1 V | 0.95 V | 0.9 V | 0.875 V | 0.85 V | 0.825 V | 0.8 V | 0.775 V | 0.75 V | 0.7 V |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0x13 | 3 | /16 | 15.5 | 13.4 | 11.3 | 10.3 | 9.3 | 8.3 | 7.4 | 6.4 | 5.5 | 3.9 |
| 0x12 | 2 | /16 | 18.7 | 16.2 | 13.7 | 12.4 | 11.2 | 10.0 | 8.8 | 7.7 | 6.7 | 4.7 |
| 0x11 | 1 | /16 | 23.8 | 20.6 | 17.4 | 15.8 | 14.3 | 12.8 | 11.3 | 9.8 | 8.5 | 6.0 |
| 0x10 | 0 | /16 | 32.7 | 28.3 | 23.9 | 21.7 | 19.6 | 17.5 | 15.5 | 13.5 | 11.6 | 8.2 |
| 0x0F | 3 | /8 | 30.8 | 26.7 | 22.6 | 20.6 | 18.6 | 16.6 | 14.7 | 12.8 | 11.0 | 7.8 |
| 0x0E | 2 | /8 | 37.1 | 32.2 | 27.2 | 24.8 | 22.3 | 20.0 | 17.6 | 15.4 | 13.3 | 9.3 |
| 0x0D | 1 | /8 | 47.3 | 41.0 | 34.6 | 31.5 | 28.4 | 25.4 | 22.4 | 19.6 | 16.8 | 11.8 |
| 0x0C | 0 | /8 | 64.8 | 56.1 | 47.4 | 43.1 | 38.9 | 34.8 | 30.7 | 26.8 | 23.1 | 16.3 |
| 0x0B | 3 | /4 | 61.1 | 53.0 | 44.9 | 40.9 | 36.9 | 33.0 | 29.2 | 25.5 | 22.0 | 15.5 |
| 0x0A | 2 | /4 | 73.5 | 63.7 | 53.9 | 49.1 | 44.3 | 39.6 | 35.0 | 30.6 | 26.4 | 18.6 |
| 0x09 | 1 | /4 | 93.4 | 80.9 | 68.4 | 62.3 | 56.2 | 50.2 | 44.4 | 38.8 | 33.4 | 23.6 |
| 0x08 | 0 | /4 | 127.3 | 110.3 | 93.3 | 84.9 | 76.7 | 68.5 | 60.6 | 53.0 | 45.7 | 32.3 |
| 0x07 | 3 | /2 | 120.2 | 104.3 | 88.4 | 80.5 | 72.7 | 65.1 | 57.6 | 50.4 | 43.4 | 30.7 |
| 0x06 | 2 | /2 | 144.1 | 125.0 | 105.9 | 96.4 | 87.1 | 78.0 | 69.0 | 60.3 | 52.0 | 36.7 |
| 0x05 | 1 | /2 | 182.0 | 157.9 | 133.8 | 121.8 | 110.0 | 98.5 | 87.1 | 76.2 | 65.7 | 46.6 |
| 0x04 | 0 | /2 | 245.9 | 213.3 | 180.9 | 165.2 | 149.5 | 134.1 | 119.1 | 104.6 | 90.5 | 64.2 |
| 0x03 | 3 | /1 | 232.6 | 202.2 | 171.7 | 156.5 | 141.6 | 127.1 | 112.9 | 99.2 | 85.9 | 60.9 |
| 0x02 | 2 | /1 | 277.4 | 241.7 | 205.8 | 188.0 | 170.6 | 153.4 | 136.2 | 119.2 | 102.9 | 72.8 |
| 0x01 | 1 | /1 | 354.6 | 309.3 | 262.6 | 239.2 | 216.4 | 193.8 | 171.7 | 150.2 | 129.9 | 92.3 |
| 0x00 | 0 | /1 | 478.9 | 416.2 | 354.3 | 323.2 | 292.7 | 262.7 | 233.5 | 205.4 | 177.9 | 126.2 |

At 0.65 V the scan chain no longer works, even with slow holds, so nothing
could be measured. Every config scales almost the same way with voltage:
from 0.70 V to 1.40 V the clock rises 7.42–8.00×, and from 1.20 V
to 1.40 V it rises 1.300–1.313×.

## 2. Pass/fail vs VCORE

Each cell gives the chip clock in MHz, then **P** (all 16 FFT runs and 1024
SRAM words correct) or F with the number of bad runs, then the VCORE
current. +SRAM means SRAM errors as well; (timeouts) means the FFT never
signalled done.

| VCORE | scan | 0x08 | 0x06 | 0x05 | 0x03 | 0x04 | 0x02 | 0x13 | 0x10 | 0x0C |
|---|---|---|---|---|---|---|---|---|---|---|
| 1.4 V | full | 254 **P** · 45 mA | 284 **P** · 50 mA | 360 **P** · 62 mA | 454 F 1/16 · 75 mA | 486 F 16/16 +SRAM (timeouts) · 81 mA | 541 F 16/16 +SRAM (timeouts) · 55 mA | — | — | — |
| 1.35 V | full | 239 **P** · 41 mA | 268 **P** · 45 mA | 339 **P** · 56 mA | 429 F 2/16 · 69 mA | 459 F 16/16 +SRAM (timeouts) · 74 mA | 511 F 16/16 +SRAM (timeouts) · 50 mA | — | — | — |
| 1.3 V | full | 224 **P** · 37 mA | 252 **P** · 41 mA | 319 **P** · 51 mA | 404 F 3/16 · 62 mA | 430 F 16/16 +SRAM · 67 mA | 481 F 16/16 +SRAM (timeouts) · 46 mA | — | — | — |
| 1.25 V | full | 209 **P** · 33 mA | 235 **P** · 37 mA | 297 **P** · 46 mA | 377 F 16/16 · 56 mA | 402 F 16/16 +SRAM · 61 mA | 449 F 16/16 +SRAM (timeouts) · 41 mA | — | — | — |
| 1.2 V | full | 194 **P** · 30 mA | 218 **P** · 33 mA | 275 **P** · 41 mA | 350 F 16/16 · 50 mA | 372 F 16/16 +SRAM · 54 mA | 416 F 16/16 +SRAM (timeouts) · 37 mA | — | — | — |
| 1.15 V | full | 178 **P** · 26 mA | 200 **P** · 29 mA | 253 **P** · 36 mA | 321 F 16/16 · 44 mA | 341 F 16/16 +SRAM · 48 mA | 383 F 16/16 +SRAM (timeouts) · 32 mA | — | — | — |
| 1.1 V | full | 161 **P** · 23 mA | 182 **P** · 25 mA | 230 **P** · 31 mA | 292 F 16/16 · 39 mA | 310 F 16/16 +SRAM · 42 mA | 348 F 16/16 +SRAM (timeouts) · 28 mA | — | — | — |
| 1.05 V | full | 144 **P** · 19 mA | 163 **P** · 22 mA | 206 **P** · 27 mA | 263 F 16/16 · 33 mA | 278 F 16/16 +SRAM · 35 mA | 313 F 16/16 +SRAM (timeouts) · 24 mA | — | — | — |
| 1 V | full | 127 **P** · 16 mA | 144 **P** · 18 mA | 182 F 1/16 · 23 mA | 233 F 16/16 · 28 mA | 246 F 16/16 +SRAM · 30 mA | 277 F 16/16 +SRAM (timeouts) · 20 mA | — | — | — |
| 0.95 V | full | 110 **P** · 13 mA | 125 **P** · 15 mA | 158 **P** · 19 mA | 202 F 16/16 · 24 mA | 213 F 16/16 +SRAM · 25 mA | 242 F 16/16 +SRAM · 16 mA | — | — | — |
| 0.9 V | full | 93 **P** · 11 mA | 106 **P** · 12 mA | 134 **P** · 15 mA | 172 F 16/16 · 19 mA | 181 F 16/16 +SRAM · 20 mA | 206 F 16/16 +SRAM (timeouts) · 13 mA | — | — | — |
| 0.875 V | full | 85 **P** · 10 mA | 96 **P** · 11 mA | 122 **P** · 13 mA | 156 F 16/16 +SRAM · 17 mA | 165 F 16/16 +SRAM · 17 mA | 188 F 16/16 +SRAM · 11 mA | 10 **P** · 1 mA | 22 **P** · 3 mA | 43 **P** · 5 mA |
| 0.85 V | full | 77 **P** · 8 mA | 87 **P** · 9 mA | 110 **P** · 12 mA | 142 F 16/16 +SRAM · 15 mA | 149 F 16/16 +SRAM · 15 mA | 171 F 16/16 +SRAM · 9 mA | 9 **P** · 1 mA | 20 **P** · 2 mA | 39 **P** · 4 mA |
| 0.825 V | full | 69 F 1/16 · 7 mA | 78 **P** · 8 mA | 98 **P** · 10 mA | 127 F 16/16 +SRAM · 13 mA | 134 F 16/16 +SRAM · 13 mA | 153 F 16/16 +SRAM · 7 mA | 8 F 7/16 · 1 mA | 18 F 4/16 · 2 mA | 35 F 4/16 · 4 mA |
| 0.8 V | full | 61 F 14/16 · 6 mA | 69 F 15/16 · 7 mA | 87 F 14/16 · 9 mA | 113 F 16/16 +SRAM · 11 mA | 119 F 16/16 +SRAM · 11 mA | 136 F 16/16 +SRAM (timeouts) · 6 mA | 7 F 16/16 · 1 mA | 16 F 15/16 · 2 mA | 31 F 15/16 · 3 mA |
| 0.775 V | full | 53 F 16/16 · 5 mA | 60 F 16/16 · 6 mA | 76 F 16/16 · 7 mA | 99 F 16/16 +SRAM · 9 mA | 105 F 16/16 +SRAM · 9 mA | 119 F 16/16 +SRAM (timeouts) · 5 mA | 6 F 16/16 · 1 mA | 14 F 16/16 · 1 mA | 27 F 15/16 · 3 mA |
| 0.75 V | full | 46 F 16/16 · 4 mA | 52 F 16/16 · 5 mA | 66 F 16/16 · 6 mA | 86 F 16/16 +SRAM · 7 mA | 91 F 16/16 +SRAM · 7 mA | 103 F 16/16 +SRAM (timeouts) · 4 mA | 6 F 16/16 · 1 mA | 12 F 16/16 · 1 mA | 23 F 16/16 · 2 mA |
| 0.7 V | slow | 32 F 16/16 +SRAM · 3 mA | 37 F 16/16 · 4 mA | 47 F 16/16 · 4 mA | 61 F 16/16 +SRAM · 5 mA | 64 F 16/16 +SRAM · 5 mA | 73 F 16/16 +SRAM (timeouts) · 3 mA | 4 F 16/16 +SRAM · 0 mA | 8 F 16/16 · 1 mA | 16 F 16/16 +SRAM · 2 mA |
| 0.65 V | **dead** | — | — | — | — | — | — | — | — | — |

## 3. Edge re-tests (33 FFT runs per point)

| VCORE | cfg | clock | bad FFT runs (of 33) | 256-pt words | 1024-pt words | SRAM | verdict | VCORE current |
|---|---|---|---|---|---|---|---|---|
| 1.4 V | 0x03 | 455.2 MHz | 1 (golden 0/3, 256-pt 0/10, 1024-pt 1/20) | 0 | 88 | 0 | **MARGINAL** | 75.4 mA |
| 1.35 V | 0x03 | 429.7 MHz | 6 (golden 0/3, 256-pt 0/10, 1024-pt 6/20) | 0 | 87 | 0 | **MARGINAL** | 68.8 mA |
| 1.3 V | 0x03 | 403.7 MHz | 21 (golden 0/3, 256-pt 1/10, 1024-pt 20/20) | 64 | 6373 | 0 | **FAIL** | 62.5 mA |
| 1.05 V | 0x05 | 205.9 MHz | 0 (golden 0/3, 256-pt 0/10, 1024-pt 0/20) | 0 | 0 | 0 | **PASS** | 26.8 mA |
| 1 V | 0x05 | 182.0 MHz | 0 (golden 0/3, 256-pt 0/10, 1024-pt 0/20) | 0 | 0 | 0 | **PASS** | 22.7 mA |
| 0.95 V | 0x05 | 157.8 MHz | 0 (golden 0/3, 256-pt 0/10, 1024-pt 0/20) | 0 | 0 | 0 | **PASS** | 18.8 mA |
| 0.85 V | 0x08 | 76.7 MHz | 0 (golden 0/3, 256-pt 0/10, 1024-pt 0/20) | 0 | 0 | 0 | **PASS** | 8.4 mA |
| 0.85 V | 0x06 | 87.1 MHz | 0 (golden 0/3, 256-pt 0/10, 1024-pt 0/20) | 0 | 0 | 0 | **PASS** | 9.4 mA |
| 0.825 V | 0x08 | 68.5 MHz | 12 (golden 2/3, 256-pt 3/10, 1024-pt 7/20) | 12 | 38 | 0 | **FAIL** | 7.3 mA |
| 0.825 V | 0x06 | 77.9 MHz | 16 (golden 3/3, 256-pt 5/10, 1024-pt 8/20) | 16 | 40 | 0 | **FAIL** | 8.2 mA |

MARGINAL means bad in up to a third of the runs. At 1.00 V, 0x05 gave one
bad 1024-point run (113 words) in the sweep and 0 in 33 here: 1 bad run in
74 across all of today's runs at that point. That might be a real margin
edge or a wiring upset; the two can't be told apart from these data.

## 4. Current-limit check (overvoltage, 300 mA)

The supply reports current averaged over tens of milliseconds, while the
FFT's current spikes last microseconds. To rule out the 140 mA limit, the
failing and marginal overvoltage points were re-tested with the CH2 limit
raised to 300 mA (33 runs each):

| VCORE | cfg | clock | 140 mA limit | 300 mA limit (33 runs) | SRAM | avg VCORE current |
|---|---|---|---|---|---|---|
| 1.25 V | 0x03 | 377.4 MHz | 16/16 bad | **33/33 FAIL** | OK | 56.3 mA |
| 1.25 V | 0x04 | 401.6 MHz | 16/16 bad | **33/33 FAIL** | 974 bad | 60.6 mA |
| 1.25 V | 0x02 | 449.0 MHz | 16/16 bad | **33/33 FAIL** (timeouts) | 1024 not ready | 41.1 mA |
| 1.30 V | 0x03 | 403.8 MHz | 21/33 bad (FAIL) | **21/33 FAIL** | OK | 62.4 mA |
| 1.30 V | 0x04 | 430.3 MHz | 16/16 bad | **33/33 FAIL** | 992 bad | 67.3 mA |
| 1.30 V | 0x02 | 480.5 MHz | 16/16 bad | **33/33 FAIL** (timeouts) | 1024 not ready | 45.6 mA |
| 1.35 V | 0x03 | 429.5 MHz | 6/33 bad (MARGINAL) | **1/33 MARGINAL** | OK | 68.7 mA |
| 1.35 V | 0x04 | 458.2 MHz | 16/16 bad | **33/33 FAIL** (timeouts) | 1024 bad | 72.8 mA |
| 1.35 V | 0x02 | 511.1 MHz | 16/16 bad | **33/33 FAIL** (timeouts) | 1024 not ready | 50.4 mA |
| 1.40 V | 0x03 | 454.3 MHz | 1/33 bad (MARGINAL) | **2/33 MARGINAL** | OK | 75.3 mA |
| 1.40 V | 0x04 | 485.2 MHz | 16/16 bad | **33/33 FAIL** (timeouts) | 1024 bad | 79.6 mA |
| 1.40 V | 0x02 | 540.5 MHz | 16/16 bad | **33/33 FAIL** (timeouts) | 1024 not ready | 55.1 mA |

The failure modes are the same at both limits. 0x03 at 1.30 V is 21/33 bad
both times, and 0x04 and 0x02 fail identically. The 1.35 V and 1.40 V
changes (6 → 1 and 1 → 2 of 33) are within the run-to-run spread of
marginal points. The averaged current never exceeded 80 mA. Microsecond
spikes are supplied by on-board decoupling, below the supply's
current-limit response time. **The overvoltage failures are timing
limits, not supply current.**

## Findings

- **f_max vs VCORE.** The highest config that passes, and the next one up:

  | VCORE | passes | next step up |
  |---|---|---|
  | 1.20–1.25 V | 0x05: 275 / 297 MHz | 0x03 fails |
  | 1.30 V | 0x05: 319 MHz | 0x03 fails: 404 MHz, 21/33 bad |
  | 1.35 V | 0x05: 339 MHz | 0x03 marginal: 430 MHz, 6/33 bad |
  | 1.40 V | 0x05: 360 MHz | 0x03 marginal: 455 MHz, 1/33 bad, 75 mA ≈ 105 mW |

  The logic speeds up with VCORE faster than the ring oscillator does, so
  0x03 moves from failing toward passing above 1.30 V. At 1.20 V,
  275 MHz ≤ f_max < 350 MHz. Against the ~210 MHz SS limit, that is a
  TT/SS speed ratio between 1.31 and 1.67.
- **Around 216 MHz:** confirmed down to about **1.08 V** (0x05: 230 MHz PASS
  at 1.10 V, 206 MHz PASS at 1.05 V). The true minimum voltage for a fixed
  216 MHz is between about 0.97 V and 1.08 V; settling it needs an external
  clock on `clk_i`.
- **What breaks first** above f_max: FFT arithmetic (SRAM still correct),
  then SRAM (0x04), then the access control logic (0x02: the FFT never
  signals done at any voltage).
- **Minimum voltage:**
  - **FFT:** 0.85 V and 0.875 V are clean at every tested clock (9–110 MHz;
    0/33 in the re-tests at 77 and 87 MHz). 0.825 V is the edge and varies
    from run to run. In the sweep, 78–98 MHz passed while the slow configs
    failed (8–35 MHz, 4–7 of 16 runs bad), as in an earlier run. In the
    re-test minutes later, 69 and 78 MHz failed in 12–16 of 33 runs.
    Errors are a few words per bad run. At ≤ 0.80 V it fails at every clock.
  - **Slow clocks fail first:** near the minimum voltage the slowest clocks
    fail before the faster ones, which fits a storage node losing its value
    between slow clock edges (a dynamic or weakly held circuit). The same
    slow configs pass at 1.20 V, so this is not the test. The cause is not
    identified.
  - **SRAM:** works down to 0.75 V (one bad word at 0.70 V).
  - **Scan chain:** works at full speed down to 0.75 V, with slow holds at
    0.70 V, and is dead at 0.65 V.
- **Power at passing points:** about 1 mW at 0.85 V and 9 MHz, about 8 mW at
  0.85 V and 87 MHz, 49 mW at 1.20 V and 275 MHz, 87 mW at 1.40 V and 360 MHz
  (plus 105 mW at 1.40 V and 455 MHz, which is marginal).

## Scan interface (context)

From `firmware/esp32_spectrum/README.md`: the ESP32 scans at 161 ns/bit
(`phi`/`phi_bar` high 20–30 ns), writes in 26 µs and reads in 45 µs per
access. At the ESP32's default pad drive, ground bounce on the jumper wiring
reached about 1.25 V on `load_chip`/`load_chain` (scope) and occasionally
upset the level-sensitive clock latch. Drive 0 keeps it at about 0.8 V.

## Reproduce

```sh
python tools/esp_cmd.py bringup
python tools/esp_cmd.py "clkfreq 05"          # frequency only, leaves rst_n asserted
python tools/esp_cmd.py "clktest 05 10 3"     # cfg in hex, then n256, n1024
python tools/edu36311a.py status
# VCORE (CH2 only, 0.65-1.40 V); assert rst_n before changing it:
python tools/esp_cmd.py reset
python tools/edu36311a.py "VOLT 1.000,(@2)"
# Cross-check a frequency on the Saleae (CH6 = rst_n, CH7 = slow_clk_o):
python tools/saleae_clock_windows.py digital.csv clkfreq_log.txt
```
