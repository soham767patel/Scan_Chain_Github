// Reference FFT: a bit-exact C++ port of fft_golden.expected_words().
//
// Same data format as the chip's Group 9 SRAM: one 32-bit word per complex
// sample, binary16 real in [31:16], imaginary in [15:0]. Radix-2 DIF with the
// chip's 512-entry twiddle ROM (fft_twiddle.hex); output stays in raw SRAM
// order, which is bit-reversed frequency order after a complete FFT.
//
// Portable C++ (no Arduino), so test_host/ can check it against Python.
#pragma once

#include <stdint.h>

namespace fft_ref {

constexpr int kMinPoints = 8;
constexpr int kMaxPoints = 1024;

// True for the sizes the chip supports: 8 .. 1024, powers of two.
bool valid_points(int n);

// log2(n) for a power of two.
int log2_points(int n);

// Runs `stages` DIF stages in place on data[0..n). A complete FFT uses
// stages = log2(n). Returns false (and leaves data untouched) on bad sizes.
bool run(uint32_t *data, int n, int stages);

// Bit-reverses the low `bits` bits of i: bin k lives at data[bitrev(k)].
inline uint32_t bitrev(uint32_t i, int bits) {
    uint32_t r = 0;
    for (int b = 0; b < bits; b++) {
        r = (r << 1) | (i & 1u);
        i >>= 1;
    }
    return r;
}

}  // namespace fft_ref
