// IEEE binary16 helpers, bit-exact with fft_golden.py.
//
// fft_golden.py rounds every add/sub/mul result to binary16 (round to nearest
// even, overflow -> inf) and then flushes subnormals to signed zero, because
// the AMD floating-point IP the design was verified against does that.
//
// Computing an op in float32 and then rounding to binary16 gives the same
// answer as Python's double -> binary16: float32 has 24 significand bits,
// which is >= 2*11 + 2, so the double rounding is innocuous for + - *.
//
// Portable C++: no Arduino headers, so the host test compiles it with g++.
#pragma once

#include <stdint.h>
#include <string.h>

namespace half {

inline uint32_t float_bits(float f) {
    uint32_t u;
    memcpy(&u, &f, sizeof u);
    return u;
}

inline float bits_float(uint32_t u) {
    float f;
    memcpy(&f, &u, sizeof f);
    return f;
}

// float32 -> binary16, round to nearest even. Produces subnormals; NaN keeps
// its sign and becomes the quiet NaN 0x7E00 (what Python's struct.pack emits).
inline uint16_t from_float(float f) {
    const uint32_t x = float_bits(f);
    const uint16_t sign = (uint16_t)((x >> 16) & 0x8000u);
    const uint32_t ax = x & 0x7FFFFFFFu;

    if (ax >= 0x7F800000u)                      // inf or NaN
        return sign | (ax > 0x7F800000u ? 0x7E00u : 0x7C00u);
    if (ax >= 0x477FF000u)                      // >= 65520 rounds to inf
        return sign | 0x7C00u;
    if (ax < 0x38800000u) {                     // below 2^-14: subnormal
        if (ax < 0x33000000u)                   // below 2^-25: rounds to 0
            return sign;
        const uint32_t e = ax >> 23;
        const uint32_t m = (ax & 0x7FFFFFu) | 0x800000u;
        const uint32_t shift = 126u - e;        // 14 .. 24
        uint32_t q = m >> shift;
        const uint32_t rem = m & ((1u << shift) - 1u);
        const uint32_t halfway = 1u << (shift - 1u);
        if (rem > halfway || (rem == halfway && (q & 1u)))
            q++;                                // may carry into 0x0400: fine
        return sign | (uint16_t)q;
    }
    uint32_t h = (ax - 0x38000000u) >> 13;      // rebias 127 -> 15
    const uint32_t rem = ax & 0x1FFFu;
    if (rem > 0x1000u || (rem == 0x1000u && (h & 1u)))
        h++;                                    // carry into exponent: fine
    return sign | (uint16_t)h;
}

// binary16 -> float32, exact (subnormals included).
inline float to_float(uint16_t h) {
    const uint32_t sign = (uint32_t)(h & 0x8000u) << 16;
    const uint32_t e = (h >> 10) & 0x1Fu;
    uint32_t m = h & 0x3FFu;
    if (e == 0x1Fu)
        return bits_float(sign | 0x7F800000u | (m << 13));
    if (e == 0) {
        if (m == 0)
            return bits_float(sign);
        int ee = 113;                           // normalise the subnormal
        while (!(m & 0x400u)) {
            m <<= 1;
            ee--;
        }
        return bits_float(sign | ((uint32_t)ee << 23) | ((m & 0x3FFu) << 13));
    }
    return bits_float(sign | ((e + 112u) << 23) | (m << 13));
}

// fft_golden.quantize(): subnormal -> signed zero.
inline uint16_t flush(uint16_t h) {
    return (h & 0x7C00u) ? h : (uint16_t)(h & 0x8000u);
}

// One fft_golden.scalar() operation: flush operands, op, round, flush.
inline float q(float v) { return to_float(flush(from_float(v))); }

inline uint32_t pack(float re, float im) {
    return ((uint32_t)from_float(re) << 16) | from_float(im);
}

inline float re(uint32_t word) { return to_float((uint16_t)(word >> 16)); }
inline float im(uint32_t word) { return to_float((uint16_t)(word & 0xFFFFu)); }

}  // namespace half
