# Chip 2: preliminary characterization (2026-12-03)

**Status: preliminary.** Chip 2 has an intermittent fault (below). This report combines the points that weren't affected by it with targeted repeats. A full rerun of the shmoo is in progress and will replace this, and chip 2's power measurements come after that.

Bench: FT232H scan driver, VDDIO 3.3 V, room temperature. Same test content as chip 1's 2026-11-29 characterization:

- **Clock frequency:** `slow_clk_o` × 1024, timed on the Saleae.
- **At each shmoo point:** 3 golden and 10 random 256-point FFTs, 3 random 1024-point FFTs, and 1024 random SRAM words. Every word is checked.
- **Verdicts:** pass, marginal (up to a third of the FFT runs bad, with no SRAM error and no timeout), or fail.
- **VCORE is set at the chip:** the supply is raised by I × 0.5 Ω to cover the shunt, which chip 1's characterization didn't have, and is never set above 1.40 V.

Tool: `tools/chip_shmoo.py`. Raw data: `../shmoo_run1_intermittent/` (the first run) and `repeat_1p30_1p25V_results.json`.

## Bring-up

Log: [`../bringup_log.txt`](../bringup_log.txt).

- **First attempt:** chip 2 was inserted with both rails on. Chain length (87) and the scan shift path passed. But clock-config writes didn't stick: every value read back as `0xF7FCFB58`. SRAM reads returned ready = 0, and every FFT stopped at the clock-config check.
- **After a power cycle in the documented order** (rst_n low, VCORE off, VDDIO off, VDDIO on, VCORE on), everything passed: chain length, scan integrity, clock config, all 1024 SRAM words with both patterns plus the control register, and FFTs at 8, 256 and 1024 points.
- A Saleae wiring check showed the five scan-control pins reaching the board correctly. The chip's ring oscillator ran (about 49 MHz) during the reset glitch when the FT232H opens.

## The intermittent fault

In the first full shmoo run, nobody was near the bench. Chip 2 still fell back into the same failure as the first bring-up attempt for stretches of minutes:

- **Readback failures:** the clock-config readback failed at almost every config at 1.30 V, 1.25 V and 1.15–0.95 V.
- **Datapath failures:** where the readback did work, even the slowest shmoo config (0x08) failed all 16 FFT runs and all 1024 SRAM words.
- **The chip recovered on its own in between:** 1.20 V, 0.90 V and below were normal.
- **Not voltage-dependent:** right afterwards, the same chip passed a quick clock-config, SRAM and 256-point FFT check 5 out of 5 times at 1.20, 1.10 and 1.00 V. A complete repeat of 1.30 V and 1.25 V was also clean.

So the fault comes and goes over time and doesn't depend on the operating point. The likely causes are an intermittent socket contact on a scan-control or core pin, or a marginal die. **Suggested check:** reseat chip 2 with the power off and see whether the fault comes back.

Because of this, the first run is only used at voltages with no glitch. Three odd points there are marked as suspect, because a slower config failed while a faster one passed:

- 0x06 at 1.20 V: marginal, 1 of 16 bad;
- 0x08 at 0.875 V: marginal, 1 of 16 bad;
- 0x06 at 0.85 V: fail, 1 of 16 bad plus 23 SRAM errors.

## Shmoo (preliminary)

![log](shmoo_log.png)

![above 1 V](shmoo_above1v.png)

The data comes from the first run at 1.40, 1.35, 1.20 and 0.90–0.70 V, and from the repeat at 1.30 and 1.25 V. 1.15–0.95 V is pending.

🟢 pass · 🟠 marginal (occasional bad runs) · 🔴 fail. Each cell is the measured chip clock in MHz. Blank: not tested. 0x00 and 0x01 were never run.

| VCORE (V) | 0x13 | 0x10 | 0x0C | 0x08 | 0x06 | 0x05 | 0x03 | 0x04 | 0x02 | fastest pass (MHz) |
|---|---|---|---|---|---|---|---|---|---|---|
| 1.400 |  |  |  | 🟢 248 | 🟢 278 | 🟢 353 | 🟢 440 | 🔴 469 | 🔴 525 | 440 |
| 1.350 |  |  |  | 🟢 237 | 🟢 267 | 🟢 340 | 🟢 426 | 🔴 454 | 🔴 510 | 426 |
| 1.300 |  |  |  | 🟢 222 | 🟢 250 | 🟢 319 | 🟠 400 | 🔴 426 | 🔴 479 | 319 |
| 1.250 |  |  |  | 🟢 207 | 🟢 234 | 🟢 298 | 🟢 374 | 🔴 397 | 🔴 447 | 374 |
| 1.200 |  |  |  | 🟢 191 | 🟠 216 | 🟢 275 | 🟢 346 | 🔴 366 | 🔴 415 | 346 |
| 0.900 |  |  |  | 🟢 90 | 🟢 105 | 🟢 133 | 🔴 169 | 🔴 175 | 🔴 203 | 133 |
| 0.875 | 🟢 10 | 🟢 21 | 🟢 42 | 🟠 82 | 🟢 96 | 🟢 121 | 🔴 154 | 🔴 160 | 🔴 186 | 121 |
| 0.850 | 🟢 9 | 🟠 19 | 🟠 37 | 🟢 74 | 🔴 86 | 🟢 110 | 🔴 139 | 🔴 144 | 🔴 168 | 110 |
| 0.825 | 🔴 8 | 🔴 17 | 🔴 33 | 🔴 66 | 🔴 77 | 🔴 98 | 🔴 125 | 🔴 129 | 🔴 152 | none |
| 0.800 | 🔴 7 | 🔴 15 | 🔴 29 | 🔴 58 | 🔴 68 | 🔴 86 | 🔴 110 | 🔴 113 | 🔴 134 | none |
| 0.775 | 🔴 6 | 🔴 13 | 🔴 26 | 🔴 51 | 🔴 60 | 🔴 76 | 🔴 97 | 🔴 99 | 🔴 118 | none |
| 0.750 | 🔴 5 | 🔴 11 | 🔴 22 | 🔴 44 | 🔴 52 | 🔴 65 | 🔴 84 | 🔴 86 | 🔴 102 | none |
| 0.700 | 🔴 4 | 🔴 8 | 🔴 15 | 🔴 30 | 🔴 36 | 🔴 46 | 🔴 59 | 🔴 60 | 🔴 72 | none |


## Chip 1 vs chip 2

| VCORE target (V) | Chip 2 VCORE at the chip (V) | Chip 1, 0x05 (MHz) | Chip 2, 0x05 (MHz) | Chip 2 vs chip 1 | Chip 1 fastest pass (MHz) | Chip 2 fastest pass (MHz) |
|---|---|---|---|---|---|---|
| 1.400 | 1.382 | 360 🟢 | 353 🟢 | -1.8% | 360 (0x05) | 440 (0x03) |
| 1.350 | 1.350 | 339 🟢 | 340 🟢 | +0.2% | 339 (0x05) | 426 (0x03) |
| 1.300 | 1.300 | 319 🟢 | 319 🟢 | +0.2% | 319 (0x05) | 319 (0x05) |
| 1.250 | 1.250 | 297 🟢 | 298 🟢 | +0.1% | 297 (0x05) | 374 (0x03) |
| 1.200 | 1.200 | 275 🟢 | 275 🟢 | +0.0% | 275 (0x05) | 346 (0x03) |
| 1.150 | — | 253 🟢 | pending |  | 253 (0x05) | pending |
| 1.100 | — | 230 🟢 | pending |  | 230 (0x05) | pending |
| 1.050 | — | 206 🟢 | pending |  | 206 (0x05) | pending |
| 1.000 | — | 182 🟢 | pending |  | 182 (0x05) | pending |
| 0.950 | — | 158 🟢 | pending |  | 158 (0x05) | pending |
| 0.900 | 0.900 | 134 🟢 | 133 🟢 | -0.4% | 134 (0x05) | 133 (0x05) |
| 0.875 | 0.875 | 122 🟢 | 121 🟢 | -0.3% | 122 (0x05) | 121 (0x05) |
| 0.850 | 0.850 | 110 🟢 | 110 🟢 | -0.2% | 110 (0x05) | 110 (0x05) |
| 0.825 | 0.825 | 98 🟢 | 98 🔴 | +0.0% | 98 (0x05) | none |

- **Same ring oscillator:** at the same VCORE at the chip, chip 2's clock matches chip 1's within 0.4% (0x05 at 1.20 V: 275 MHz on both). The 1.40 V row is 1.8% lower only because the shunt left chip 2 at 1.382 V, the supply cap.
- **Chip 2's logic has more margin at the top.** 0x03 (346–440 MHz) passes at 1.20, 1.25, 1.35 and 1.40 V, where chip 1 was marginal or failing. But it was marginal at 1.30 V (1 of 16 bad), and in an earlier trial at 1.20 V (5 of 16 bad). So **0x03 is chip 2's edge, and 0x05 is its dependable top clock** up to 1.30 V.
- **Chip 2 stops slightly earlier at the bottom.** Everything fails at 0.825 V: 6–10 of 16 runs bad, with clean SRAM. Chip 1 still passed 0x05 at 0.825 V (though its slower configs failed). The lowest working voltage for both chips is **0.85 V**.

## Still to do

1. **Full shmoo rerun:** running now. A point that fails on a clock-config readback is retried up to twice, and the retries are recorded, which also shows how often the glitch happens.
2. **Chip 2 power measurements:** the 8–1024-point size sweep and the 512-point patterns (supply 1.200 V, as for chip 1), the voltage sweep at chip 2's fastest always-passing clocks, and the efficiency point.
