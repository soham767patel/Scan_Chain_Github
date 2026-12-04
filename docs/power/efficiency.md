# Energy efficiency of the 1024-point FFT (2026-12-03)

Derived from the voltage sweep in [`voltage/`](voltage/README.md): one chip, room temperature, VCORE measured at the chip, random ±1 data, every run verified against the golden model.

**Energy per FFT** = average VCORE power while computing × compute time. This is the same as P × N / throughput, the formula behind the literature table: 60.3 mW × 1024 / 800 MS/s = 77.2 nJ. **Throughput** = 1024 samples / compute time.

| Chip V | Config | Clock (MHz) | Power while computing (mW) | Compute time (µs) | Throughput (MS/s) | Energy per FFT (nJ) | FFT share above the started level (nJ) |
|---|---|---|---|---|---|---|---|
| 0.849 | 0x05 | 110 | 24.2 | 14.48 | 70.7 | **351** | 207 |
| 0.874 | 0x05 | 121 | 28.0 | 13.63 | 75.1 | **382** | 217 |
| 0.899 | 0x05 | 133 | 32.4 | 12.42 | 82.5 | **403** | 231 |
| 0.950 | 0x05 | 158 | 41.6 | 10.78 | 95.0 | **449** | 245 |
| 1.001 | 0x06 | 145 | 44.1 | 11.10 | 92.2 | **490** | 283 |
| 1.050 | 0x05 | 206 | 65.4 | 7.87 | 130.1 | **515** | 285 |
| 1.102 | 0x05 | 231 | 79.3 | 7.30 | 140.2 | **579** | 310 |
| 1.152 | 0x05 | 254 | 93.4 | 6.78 | 150.9 | **633** | 334 |
| 1.203 | 0x05 | 277 | 108.5 | 6.14 | 166.7 | **667** | 364 |
| 1.251 | 0x05 | 298 | 122.4 | 5.82 | 175.8 | **713** | 392 |
| 1.302 | 0x05 | 320 | 141.8 | 5.38 | 190.5 | **762** | 423 |
| 1.354 | 0x05 | 341 | 160.0 | 5.15 | 198.8 | **824** | 450 |

**Most efficient point: 0.849 V at 110 MHz: 24.2 mW, 351 nJ per 1024-point FFT, 70.7 MS/s.** Energy is still falling at the lowest working voltage. The minimum is set by where the chip stops working (0.825 V and below fail), not by leakage taking over. At each voltage the fastest always-passing clock is also the most efficient, because a slower clock only adds leakage time per FFT.

## Column for the literature comparison

| Specification | This chip (Group 9) |
|---|---|
| FFT length (N) | 1024 (8–1024 supported) |
| Technology | TSMC 65 nm LP |
| Word length | 32 bit: complex binary16 (16-bit floating-point real + imaginary) |
| Topology | Memory-based, in-place radix-2 DIF; about 3 butterflies per cycle (5,120 butterflies in about 1,700 cycles, measured) |
| Supply voltage | 0.85–1.40 V (FFT verified); scan chain works down to 0.70 V |
| Die area | *from the layout* |
| # of adders / multipliers | *from the RTL* |
| Memory size | *from the RTL* (1024-word Group 9 SRAM, 32 bit) |
| Power consumption | **24.2 mW @ 0.85 V** (110 MHz); 108.5 mW @ 1.20 V (277 MHz) |
| Max clock frequency | 360 MHz always passing (1.40 V); 455 MHz marginal |
| Energy per FFT | **351 nJ @ 0.85 V, 70.7 MS/s**; 667 nJ @ 1.20 V, 167 MS/s |

## Caveats for the comparison

- **Compute only.** The data is already in SRAM, and loading and unloading it over the scan chain isn't counted. The literature designs are streaming pipelines with I/O at full rate, so their throughput is sustained, while ours is per FFT.
- **Whole-die VCORE.** The power includes everything on VCORE: the clock tree and logic that's active but not computing (25 mA idle out of reset, 40 mA once started, at 1.2 V). The last column of the first table counts only the energy above the "started" level. That's closer to the FFT datapath alone: 207 nJ at 0.85 V.
- **Floating-point datapath.** binary16 arithmetic costs more energy per operation than the 10–16-bit fixed-point designs in the table, and it doesn't overflow the way fixed point can.
- **Throughput normalisation:** the "normalized energy" column for [24], [5] and [7] in the literature table doesn't follow P × N / throughput from their own numbers, so check how that paper normalised before putting our number beside theirs.
- VDDIO (3.3 V) isn't included.
