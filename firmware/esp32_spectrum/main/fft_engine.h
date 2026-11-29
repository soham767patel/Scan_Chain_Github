// The swappable FFT back end.
//
// Every engine uses the chip's own data format, so the rest of the firmware
// never changes when the chip takes over: n packed binary16 complex words
// (real [31:16], imaginary [15:0]) in natural order go in, and the same buffer
// comes back in raw SRAM order (bit-reversed bins after a complete FFT).
//
//   ReferenceEngine  fft_golden.py's model on the ESP32 (bit-exact, see
//                    test_host/). Runs today, no chip needed.
//   ChipEngine       (to do, in the lab) writes the words into Group 9 SRAM
//                    over the scan chain, starts the FFT, polls done, reads
//                    the words back. Same interface, so main.cpp only changes
//                    which engine it constructs.
#pragma once

#include <stdint.h>

#include "fft_ref.h"

class FftEngine {
public:
    virtual ~FftEngine() = default;
    // Short uppercase label for the status line.
    virtual const char *name() const = 0;
    // In place; returns false if the engine could not run (bad size, chip
    // timeout, ...). stages = log2(n) for a complete FFT.
    virtual bool run(uint32_t *data, int n, int stages) = 0;
};

class ReferenceEngine final : public FftEngine {
public:
    const char *name() const override { return "REF"; }
    bool run(uint32_t *data, int n, int stages) override { return fft_ref::run(data, n, stages); }
};
