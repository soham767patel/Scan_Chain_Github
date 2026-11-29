# ECE598 chip: clock and voltage characterization (2026-11-29)

These are bench results for **one chip**: Group 9 FFT, TSMC 65LP, signed off
at 200 MHz in the SS corner with +0.238 ns setup slack. Conditions:

- **Supplies:** VDDIO 3.3 V; VCORE as stated below (EDU36311A CH2). Room temperature.
- **Driver:** the ESP32-S3 scan driver (`firmware/esp32_spectrum`): full-speed
  scan (161 ns/bit), pad drive 0, 5 µs settle.
- **Clock:** the chip's own ring oscillator, set by `static_config_clk`
  (`osc_sel` [1:0], `div_sel` [4:2]).

## How it was measured

`clktest <cfg> <n256> <n1024>` (ESP32 console, `python tools/esp_cmd.py`):

1. Assert `rst_n`, write the clock config, read it back, release `rst_n`.
2. Chip clock = `slow_clk_o` × 1024. The ESP32 counts `slow_clk_o` by
   polling, which is only valid up to about 400 MHz; faster values come from
   the Saleae.
3. **Golden FFTs:** 3 × the 256-point `fft_golden.py` vector, compared bit for bit.
4. **Random FFTs:** n256 × 256-point and n1024 × 1024-point random binary16
   inputs, compared word for word with the ESP32's bit-exact reference engine.
5. **SRAM:** 1024 Group 9 SRAM words, random data written and read back.

PASS means every word of every check matched. The core current was read
from the supply right after each test, with the chip running and the FFT
block idle after the test. It is higher than the "idle after reset" current
in the first table.

## 1. Clock configs at VCORE 1.20 V

Measured with a Saleae on `slow_clk_o`. Each config was released from reset
for 150 ms. The current is with the chip running idle.

| cfg | osc_sel | divide | `slow_clk_o` | chip clock | VCORE current |
|---|---|---|---|---|---|
| 0x13 | 3 | /16 | 22.92 kHz | 23.5 MHz | 2.41 mA |
| 0x12 | 2 | /16 | 27.69 kHz | 28.4 MHz | 2.88 mA |
| 0x11 | 1 | /16 | 35.44 kHz | 36.3 MHz | 3.71 mA |
| 0x10 | 0 | /16 | 48.81 kHz | 50.0 MHz | 5.11 mA |
| 0x0F | 3 | /8 | 45.61 kHz | 46.7 MHz | 4.50 mA |
| 0x0E | 2 | /8 | 55.05 kHz | 56.4 MHz | 5.42 mA |
| 0x0D | 1 | /8 | 70.34 kHz | 72.0 MHz | 6.95 mA |
| 0x0C | 0 | /8 | 96.59 kHz | 98.9 MHz | 9.52 mA |
| 0x0B | 3 | /4 | 90.33 kHz | 92.5 MHz | 8.67 mA |
| 0x0A | 2 | /4 | 108.82 kHz | 111.4 MHz | 10.41 mA |
| 0x09 | 1 | /4 | 138.59 kHz | 141.9 MHz | 13.21 mA |
| 0x08 | 0 | /4 | 189.22 kHz | 193.8 MHz | 17.91 mA |
| 0x07 | 3 | /2 | 177.27 kHz | 181.5 MHz | 16.58 mA |
| 0x06 | 2 | /2 | 212.76 kHz | 217.9 MHz | 19.82 mA |
| 0x05 | 1 | /2 | 269.31 kHz | 275.8 MHz | 24.90 mA |
| 0x04 | 0 | /2 | 363.86 kHz | 372.6 MHz | 33.26 mA |
| 0x03 | 3 | /1 | 341.97 kHz | 350.2 MHz | 31.13 mA |
| 0x02 | 2 | /1 | 407.56 kHz | 417.3 MHz | 36.76 mA |
| 0x01 | 1 | /1 | 514.81 kHz | 527.2 MHz | 42.28 mA |
| 0x00 | 0 | /1 | 706.09 kHz | 723.0 MHz | 44.60 mA |

The `slow_clk_o` duty cycle is 50.0–50.2 % in every config.

## 2. Over-clocking at VCORE 1.20 V

Each run: `clktest <cfg> 10 3` (3 golden, 10 × 256-pt, 3 × 1024-pt, 1024 SRAM words).

| cfg | chip clock | golden | random 256-pt | random 1024-pt | SRAM | result | VCORE after |
|---|---|---|---|---|---|---|---|
| 0x08 | 192.6 MHz | 0/3 | 0/10 | 0/3 | 0/1024 | PASS | 29.6 mA |
| 0x06 | 216.5 MHz | 0/3 | 0/10 | 0/3 | 0/1024 | PASS | 32.8 mA |
| 0x05 | 274.4 MHz | 0/3 | 0/10 | 0/3 | 0/1024 | PASS | 40.7 mA |
| 0x03 | 347.9 MHz | 3/3 bad | 10/10 bad (736 words) | 3/3 bad (1398 words) | 0/1024 | FAIL | 50.2 mA |
| 0x04 | 370.0 MHz | 3/3 bad | 10/10 bad (2560 words) | 3/3 bad (3072 words) | 944/1024 bad | FAIL | 54.1 mA |
| 0x02 | 414.5 MHz | timeouts | 10/10 timeouts | 3/3 timeouts | 1024 not ready | FAIL | 36.7 mA |
| 0x01 | ~527 MHz¹ | timeouts | 10/10 timeouts | 3/3 timeouts | 1024 not ready | FAIL | 42.4 mA |
| 0x00 | ~723 MHz¹ | 3/3 bad | 10/10 bad | 3/3 bad | 1023/1024 bad | FAIL | **118.4 mA**, sweep stopped |

¹ Above the polling counter's range; the frequency is from table 1.

The slow clocks were also checked at 1.20 V (`clktest <cfg> 5 1`): 0x13
(23.4 MHz), 0x10 (49.9 MHz), 0x0C (98.8 MHz) and 0x08 (192.6 MHz) all PASS.

**Findings at 1.20 V:**

- **f_max:** 274 MHz ≤ f_max < 348 MHz. There is no ring-oscillator
  setting in between, and an external clock on `clk_i` would need a source
  faster than the ESP32.
- **Implied TT/SS ratio:** signoff gives about 210 MHz at SS
  (1 / (5 ns − 0.238 ns)), so this chip's TT/SS speed ratio is between 1.31
  and 1.66.
- **What breaks first:** FFT arithmetic (about 29 % of output words wrong at
  348 MHz while SRAM and the scan interface still work). Then SRAM
  (370 MHz), then the access control logic (≥ 415 MHz: reads never become
  ready).
- **Avoid 0x00:** with the logic failing, 0x00 drew 118 mA.

## 3. Undervolting VCORE

Each step: `rst_n` asserted, VCORE lowered, then `bringup` (chain length +
199 worst-case scan patterns at full scan speed), then `clktest 06 10 3` and
`clktest 05 10 3`. 0x06 is the config nearest the 200 MHz signoff at
1.20 V; 0x05 is one step faster. The ring oscillator slows with VCORE, so
the chip clock falls with the voltage. VDDIO stayed at 3.3 V and drew
≤ 0.1 mA throughout.

| VCORE (set / meas.) | scan | 0x06 clock | 0x06 result | 0x06 VCORE | 0x05 clock | 0x05 result | 0x05 VCORE |
|---|---|---|---|---|---|---|---|
| 1.20 / 1.202 V | full speed OK | 216.6 MHz | PASS | 32.7 mA | 274.3 MHz | PASS | 40.7 mA |
| 1.15 / 1.152 V | full speed OK | 198.8 MHz | PASS | 28.8 mA | 251.7 MHz | PASS | 35.9 mA |
| 1.10 / 1.102 V | full speed OK | 180.6 MHz | PASS | 25.1 mA | 228.6 MHz | PASS | 31.3 mA |
| 1.05 / 1.052 V | full speed OK | 162.2 MHz | PASS | 21.6 mA | 205.0 MHz | PASS | 26.9 mA |
| 1.00 / 1.002 V | full speed OK | 143.4 MHz | PASS | 18.2 mA | 181.0 MHz | PASS | 22.7 mA |
| 0.95 / 0.952 V | full speed OK | 124.7 MHz | PASS | 15.1 mA | 157.1 MHz | PASS | 18.8 mA |
| 0.90 / 0.902 V | full speed OK | 105.7 MHz | PASS | 12.1 mA | 133.3 MHz | PASS | 15.2 mA |
| 0.85 / 0.852 V | full speed OK | 87.2 MHz | **PASS** | 9.5 mA | 109.7 MHz | **PASS** | 11.8 mA |
| 0.80 / 0.802 V | full speed OK | 69.0 MHz | FAIL (FFT; SRAM OK) | 7.1 mA | 87.2 MHz | FAIL (FFT; SRAM OK) | 8.8 mA |
| 0.75 / 0.752 V | full speed OK | 52.0 MHz | FAIL (FFT; SRAM OK) | 5.0 mA | 65.8 MHz | FAIL (FFT; SRAM OK) | 6.3 mA |
| 0.70 / 0.702 V | slow only² | 36.8 MHz | FAIL (FFT; 1 SRAM word) | 3.6 mA | 46.7 MHz | FAIL (FFT; 1 SRAM word) | 4.2 mA |
| 0.65 / 0.652 V | dead³ | — | — | — | — | — | — |

² The full-speed scan failed bring-up; it passed with ~200 ns holds (`spins 8 8`).
³ No 1 ever came out of `scan_data_out`, even with slow holds. The sweep stopped there.

### Same configs across voltage

The FFT result is the same at every voltage down to 0.85 V, because the
ring oscillator and the logic slow down together:

| cfg | 1.20 V | 1.05 V | 1.00 V | result |
|---|---|---|---|---|
| 0x05 | 274.3 MHz | 205.0 MHz | 181.1 MHz | PASS at all |
| 0x03 | 347.9 MHz | 261.8 MHz (481 words bad) | 231.6 MHz (746 words bad) | FAIL at all |
| 0x04 | 370.0 MHz | — | 244.8 MHz (FFT + 731 SRAM words bad) | FAIL at all |

### Near the minimum voltage (`clktest <cfg> 5 1`)

| VCORE | cfg | chip clock | result | detail | VCORE |
|---|---|---|---|---|---|
| 0.825 V | 0x13 | 8.3 MHz | FAIL | golden 3/3, 256-pt 2/5 | 1.0 mA |
| 0.825 V | 0x10 | 17.5 MHz | FAIL | golden 1/3, 256-pt 1/5 (8 words), 1024-pt 1/1 (2 words) | 2.0 mA |
| 0.825 V | 0x0F | 16.6 MHz | FAIL | 256-pt 1/5 (8 words) | 1.8 mA |
| 0.825 V | 0x0B | 33.0 MHz | FAIL | 256-pt 1/5 (8 words), 1024-pt 1/1 (8 words) | 3.6 mA |
| 0.825 V | 0x0C | 34.8 MHz | FAIL | 256-pt 1/5 (8 words) | 3.8 mA |
| 0.825 V | 0x07 | 65.1 MHz | PASS | | 6.9 mA |
| 0.825 V | 0x08 | 68.5 MHz | PASS | | 7.3 mA |
| 0.825 V | 0x06 | 78.0 MHz | PASS | | 8.2 mA |
| 0.800 V | 0x13 | 7.4 MHz | FAIL | golden 3/3, 256-pt 5/5, 1024-pt 1/1 | 0.8 mA |
| 0.800 V | 0x10 | 15.5 MHz | FAIL | golden 3/3, 256-pt 5/5, 1024-pt 1/1 | 1.7 mA |
| 0.800 V | 0x06 | 69.0 MHz | FAIL | golden 3/3, 256-pt 5/5, 1024-pt 1/1 | 7.1 mA |
| 0.775 V | 0x13 | 6.4 MHz | FAIL | golden 3/3, 256-pt 5/5, 1024-pt 1/1 | 0.7 mA |

SRAM read/write passed in every row of this table.

**Findings:**

- **About 216 MHz:** confirmed down to about **1.08 V**, where 0x05 crosses
  216 MHz (229 MHz PASS at 1.10 V, 205 MHz PASS at 1.05 V). The true minimum
  voltage for a fixed 216 MHz lies between about 0.97 V and 1.08 V. With
  only the on-chip oscillator, the bound cannot be tightened: 0x05 is the
  fastest setting that passes, and 0x03 (232 MHz at 1.00 V) fails. A fixed
  external clock on `clk_i` (`bypass_i`) would settle it.
- **Power near 216–229 MHz:** about 34 mW at 1.10 V (0x05) against about
  39 mW at 1.20 V (0x06).
- **Functional minimum voltage:** the FFT works down to **0.85 V** (87 MHz,
  9.5 mA, about 8 mW) and fails at every clock at ≤ 0.80 V. SRAM works down
  to 0.75 V. The scan chain works at full speed down to 0.75 V, with slow
  holds at 0.70 V, and is dead at 0.65 V.
- **Slow-clock failure near the minimum voltage:** at 0.825 V the FFT
  passes at 65–78 MHz but fails at ≤ 35 MHz on both oscillator 0 and 3,
  with a few wrong words. The same slow configs pass at 1.20 V, so this is
  not the test. It fits a storage node losing its value between slow
  clock edges (a dynamic or weakly held circuit) near the minimum voltage.
  The cause is not identified.

## Scan interface (context)

From `firmware/esp32_spectrum/README.md`: the ESP32 scans at 161 ns/bit
(`phi`/`phi_bar` high 20–30 ns), writes in 26 µs and reads in 45 µs per
access. At the ESP32's default pad drive, ground bounce on the jumper wiring
reached about 1.25 V on `load_chip`/`load_chain` (scope) and occasionally
upset the level-sensitive clock latch. Drive 0 keeps it at about 0.8 V.
That also means clock-config upsets are a property of the wiring, not of
the chip.

## Reproduce

```sh
python tools/esp_cmd.py bringup
python tools/esp_cmd.py "clktest 05 10 3"     # cfg in hex, then n256, n1024
python tools/edu36311a.py status
# VCORE (CH2 only, never above 1.20 V); assert rst_n before changing it:
python tools/esp_cmd.py reset
python tools/edu36311a.py "VOLT 1.000,(@2)"
```
