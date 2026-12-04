// ECE598 scan chain driven directly from the ESP32-S3 (replaces the FT232H).
//
// Same protocol as ece598_scan.py: 87-bit two-phase latch chain, LSB first,
// SHIFT / UPDATE (load_chip) / CAPTURE (load_chain + one phi/phi_bar pair),
// scan_id edge = one group access. The six scan pins are one dedicated-GPIO
// bundle, so a pin change is a single CPU instruction; `step_ns` is the hold
// time after every change (the FT232H's safe fast mode was 200 ns).
//
// Everything except init_pins_low() must run on ONE core (the bundle belongs
// to the core that created it): call init() from the task that will use it.
#pragma once

#include <stdint.h>

namespace chip {

constexpr int kChainLength = 87;
constexpr uint32_t kGroupClk = 3;            // static_addr[19:18] = 11

// Drive every chip-facing output low as plain GPIOs. Call first thing at boot.
void init_pins_low();

// Creates the dedicated-GPIO bundles on the calling core, all low, rst_n low.
bool init(uint32_t step_ns, uint32_t settle_us);
void set_step_ns(uint32_t step_ns);   // sets both holds below
uint32_t step_ns();
void set_drive(int cap);             // output drive strength 0..3 (default 2)
// Separate holds (NOP-loop iterations): shift = phi/phi_bar/data_in while
// shifting; strobe = load_chip, capture sequence, scan_id.
void set_spins(uint32_t shift_spin, uint32_t strobe_spin);
// Separately: load_chip (UPDATE) pulse holds and the CAPTURE sequence holds.
void set_spins3(uint32_t shift_spin, uint32_t update_spin, uint32_t capture_spin);
uint32_t shift_spin();
uint32_t strobe_spin();
float ns_per_spin();
float measure_bit_ns();      // CPU-timed 87-bit shift, ns per bit
float measure_strobe_ns();   // CPU-timed, ns per strobe-class pin change

void reset_assert();          // rst_n = 0
// Read rst_n released as an input (optionally with the ESP32's weak ~45 kOhm
// pull-down), then drive it low again. Nothing is driven high: the chip's
// on-die rst_n pull-up can only raise the pin when the chip's VDDIO is up.
int rst_n_probe(bool pulldown);
inline bool vddio_present() { return rst_n_probe(true) == 1; }
// Every chip-facing output low and rst_n asserted (safe to power the chip off).
void park();
void reset_release();         // rst_n = 1
int slow_clk_level();

// -- chain primitives (bits[i] = chip bit i, bits[0] shifted first) --------
void shift(const uint8_t *bits, int n);
void shift_sample(const uint8_t *bits_in, uint8_t *bits_out, int n);
void update();
void capture();
int data_out();

// -- register accesses (ScanBus.write / ScanBus.read) ----------------------
void write(uint32_t addr, uint32_t data);
bool read(uint32_t addr, uint32_t *data);   // returns static_ready
void write_clk_config(uint32_t value);
bool read_clk_config(uint32_t *value);

// -- bring-up --------------------------------------------------------------
int detect_length(int max_length);          // -1 if no 1 ever arrives
// Worst-case patterns, each written over its complement; returns bad patterns.
int integrity_errors();

// Saleae pin identification (same timeline as the FT232H check), chip powered:
//   in reset: phi 1, phi_bar 2, data_in 3, load_chip 5, load_chain 6 pulses (2 ms)
//   data_out: slow walk of a 1111 marker through the chain, then a fast sampled pass
//   clock config 0x13 written + read back, rst_n released 300 ms (slow_clk_o)
struct WiringResult {
    int marker_first;        // sample index where the marker appeared (expect 87)
    int marker_ones;         // ones seen (expect 4)
    bool clk_ready;
    uint32_t clk_readback;   // expect 0x13
    int slow_clk_edges;      // rising edges in the 300 ms release (~6900 at 0x13)
};
WiringResult wiring_pattern();

}  // namespace chip
