# Chip 2: characterization and power (2026-12-03)

The second chip, measured with the same tests as chip 1 (`../chip_characterization.md`, `../power/`). Bench: FT232H scan driver, VDDIO 3.3 V, room temperature, 0.5 Ω shunt in VCORE.

## Bring-up

Log: [`bringup_log.txt`](bringup_log.txt).

- **Inserted with the rails on, it failed:** chain length (87) and the scan shift path passed, but clock-config writes didn't stick (every value read back as `0xF7FCFB58`), SRAM reads returned ready = 0, and every FFT stopped at the clock-config check.
- **After a power cycle in the documented order** (rst_n low, VCORE off, VDDIO off, VDDIO on, VCORE on), everything passed: chain length, scan integrity, clock config, all 1024 SRAM words with both patterns plus the control register, and FFTs at 8, 256 and 1024 points.

## Intermittent fault (first shmoo run)

In the first full shmoo run, with nobody near the bench, chip 2 fell back into the same failure for minutes at a time and then recovered on its own:

- **Readback failures:** the clock-config readback failed at almost every config at 1.30, 1.25 and 1.15–0.95 V.
- **Datapath failures:** where the readback did work, even 0x08 failed every FFT and every SRAM word.

A full rerun straight afterwards was clean, with no glitch retries and every clock measured. Spot checks at the affected voltages also passed. So the fault comes and goes over time and doesn't depend on the operating point. The likely causes are an intermittent socket contact or a marginal die, so reseating chip 2 is worth trying if it comes back. The first run is kept as evidence in [`shmoo_run1_intermittent/`](shmoo_run1_intermittent/) (with `run.log`). The shmoo below is the rerun.

## Shmoo

Tool: `tools/chip_shmoo.py`. Same content per point as chip 1's sweep: 3 golden and 10 random 256-point FFTs, 3 random 1024-point FFTs, and 1024 random SRAM words, every word checked. That's 16 runs per point. Unlike chip 1, chip 2 has no 33-run re-tests at the edges, so 🟠 means at least 1 bad run in 16.

- **VCORE is set at the chip:** the supply is raised by I × 0.5 Ω to cover the shunt, and is never set above 1.40 V. So the 1.40 V row is really about 1.38 V at the chip.
- **Clock:** `slow_clk_o` × 1024, timed on the Saleae (`tools/logic2_mcp.py`).

![Shmoo, log scale](shmoo/shmoo_log.png)

![Shmoo above 1.0 V](shmoo/shmoo_above1v.png)

🟢 pass · 🟠 marginal (occasional bad runs) · 🔴 fail. Each cell is the measured chip clock in MHz. Blank: not tested. 0x00 and 0x01 were never run.

| VCORE (V) | 0x13 | 0x10 | 0x0C | 0x08 | 0x06 | 0x05 | 0x03 | 0x04 | 0x02 | fastest pass (MHz) |
|---|---|---|---|---|---|---|---|---|---|---|
| 1.400 |  |  |  | 🟢 248 | 🟢 278 | 🟢 353 | 🟢 440 | 🔴 470 | 🔴 524 | 440 |
| 1.350 |  |  |  | 🟢 237 | 🟢 267 | 🟢 340 | 🟢 426 | 🔴 454 | 🔴 510 | 426 |
| 1.300 |  |  |  | 🟢 222 | 🟢 250 | 🟢 319 | 🟢 400 | 🔴 426 | 🔴 479 | 400 |
| 1.250 |  |  |  | 🟢 207 | 🟢 234 | 🟠 298 | 🟠 374 | 🔴 397 | 🔴 447 | 234 |
| 1.200 |  |  |  | 🟢 191 | 🟢 216 | 🟢 275 | 🟠 346 | 🔴 366 | 🔴 415 | 275 |
| 1.150 |  |  |  | 🟢 175 | 🟢 198 | 🟢 253 | 🟠 318 | 🔴 337 | 🔴 380 | 253 |
| 1.100 |  |  |  | 🟢 158 | 🟢 181 | 🟢 230 | 🔴 289 | 🔴 304 | 🔴 347 | 230 |
| 1.050 |  |  |  | 🟢 142 | 🟢 162 | 🟢 206 | 🔴 259 | 🔴 273 | 🔴 310 | 206 |
| 1.000 |  |  |  | 🟢 124 | 🟢 143 | 🟠 182 | 🔴 229 | 🔴 241 | 🔴 275 | 143 |
| 0.950 |  |  |  | 🟢 108 | 🟢 124 | 🟢 158 | 🔴 200 | 🔴 208 | 🔴 239 | 158 |
| 0.900 |  |  |  | 🟢 90 | 🟢 105 | 🟠 133 | 🔴 169 | 🔴 175 | 🔴 203 | 105 |
| 0.875 | 🟢 10 | 🟢 21 | 🟢 42 | 🟢 82 | 🟢 96 | 🟢 121 | 🔴 154 | 🔴 160 | 🔴 186 | 121 |
| 0.850 | 🟢 9 | 🟢 19 | 🟢 37 | 🟢 74 | 🟢 86 | 🟢 110 | 🔴 139 | 🔴 144 | 🔴 168 | 110 |
| 0.825 | 🔴 8 | 🔴 17 | 🔴 33 | 🟠 66 | 🟠 77 | 🔴 98 | 🔴 125 | 🔴 129 | 🔴 152 | none |
| 0.800 | 🔴 7 | 🔴 15 | 🔴 29 | 🔴 58 | 🔴 68 | 🔴 86 | 🔴 110 | 🔴 113 | 🔴 134 | none |
| 0.775 | 🔴 6 | 🔴 13 | 🔴 25 | 🔴 51 | 🔴 60 | 🔴 76 | 🔴 97 | 🔴 99 | 🔴 117 | none |
| 0.750 | 🔴 5 | 🔴 11 | 🔴 22 | 🔴 43 | 🔴 51 | 🔴 65 | 🔴 84 | 🔴 86 | 🔴 101 | none |
| 0.700 | 🔴 4 | 🔴 8 | 🔴 15 | 🔴 30 | 🔴 36 | 🔴 46 | 🔴 59 | 🔴 59 | 🔴 72 | none |


All 20 configs' clock frequencies are in [`shmoo/clock_table.md`](shmoo/clock_table.md) (and `.csv`).

## Chip 1 vs chip 2

The "fastest always-pass" column gives the fastest config whose result and every slower config's result are all 🟢 at that VCORE.

| VCORE target (V) | Chip 2 VCORE at the chip (V) | Chip 1, 0x05 (MHz) | Chip 2, 0x05 (MHz) | Chip 2 vs chip 1 | Chip 1 fastest always-pass (MHz) | Chip 2 fastest always-pass (MHz) |
|---|---|---|---|---|---|---|
| 1.400 | 1.382 | 360 🟢 | 353 🟢 | -1.8% | 360 (0x05) | 440 (0x03) |
| 1.350 | 1.350 | 339 🟢 | 340 🟢 | +0.2% | 339 (0x05) | 426 (0x03) |
| 1.300 | 1.300 | 319 🟢 | 319 🟢 | +0.2% | 319 (0x05) | 400 (0x03) |
| 1.250 | 1.250 | 297 🟢 | 298 🟠 | +0.1% | 297 (0x05) | 234 (0x06) |
| 1.200 | 1.200 | 275 🟢 | 275 🟢 | +0.0% | 275 (0x05) | 275 (0x05) |
| 1.150 | 1.150 | 253 🟢 | 253 🟢 | +0.2% | 253 (0x05) | 253 (0x05) |
| 1.100 | 1.100 | 230 🟢 | 230 🟢 | +0.1% | 230 (0x05) | 230 (0x05) |
| 1.050 | 1.050 | 206 🟢 | 206 🟢 | -0.0% | 206 (0x05) | 206 (0x05) |
| 1.000 | 1.000 | 182 🟢 | 182 🟠 | +0.2% | 182 (0x05) | 143 (0x06) |
| 0.950 | 0.950 | 158 🟢 | 158 🟢 | -0.1% | 158 (0x05) | 158 (0x05) |
| 0.900 | 0.900 | 134 🟢 | 133 🟠 | -0.4% | 134 (0x05) | 105 (0x06) |
| 0.875 | 0.875 | 122 🟢 | 121 🟢 | -0.3% | 122 (0x05) | 121 (0x05) |
| 0.850 | 0.850 | 110 🟢 | 110 🟢 | -0.3% | 110 (0x05) | 110 (0x05) |
| 0.825 | 0.825 | 98 🟢 | 98 🔴 | -0.1% | none | none |

- **Same ring oscillator:** at the same VCORE at the chip, chip 2's clocks match chip 1's within about 0.5%. The 1.40 V row is lower only because the shunt and the supply cap left chip 2 at 1.38 V.
- **Chip 2's logic is faster at the top:** 0x03 (400–440 MHz) passes the shmoo at 1.30–1.40 V (but at 1.30 V it fails a specific input; see Power), where it was marginal on chip 1 at 1.35–1.40 V and failed at 1.30 V. Below 1.30 V it's marginal at 1.25–1.15 V and fails, as on chip 1.
- **0x05 is near chip 2's edge in the middle:** single bad runs at 1.25, 1.00 and 0.90 V (1, 1 and 2 of 16), so the fastest always-pass drops to 0x06 there. Chip 1 also had 1 bad 0x05 run in 74 at 1.00 V.
- **Same floor:** both chips work down to 0.85 V. At 0.825 V chip 2's 0x08 and 0x06 are marginal (3 of 16 bad) and 0x05 fails, while chip 1's 0x05 passed but its slower configs failed. Below that, both fail.

## Power

Full results: [`power/README.md`](power/README.md). Chip 2's power matches chip 1 within a few percent everywhere:

- **1.2 V, 1024 points:** 98.1 mW while computing (chip 1: 97.7 mW), and about 70 pJ per butterfly on both chips.
- **Most efficient point:** 0.85 V at 109 MHz, 24.7 mW, **353 nJ per FFT** at 71.5 MS/s (chip 1: 351 nJ).
- **Static current in reset:** tens of µA, at the limit of the supply readback.
- **0x03 isn't always-pass at 1.30 V,** even though the shmoo shows it green there. It fails a specific 1024-point input every time (the same 16 words). The 16-run shmoo can't rule out data-dependent failures like this, so the power sweep uses 0x05 at 1.30 and 1.35 V.
