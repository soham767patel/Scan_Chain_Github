// INMP441 capture: an I2S task on core 0 keeps the newest samples in a ring.
#pragma once

#include <stdint.h>

namespace audio {

constexpr int kRingSamples = 4096;   // must be a power of two, >= 2 * FFT points

// Starts I2S and the capture task (pins and rate from menuconfig).
void start();

// Samples captured since start(); wraps after ~49 hours at 24 kHz, harmless.
uint32_t total_samples();

// Copies the newest n samples (oldest first) as floats in [-1, 1).
// Returns false until n samples have been captured.
bool latest(float *dst, int n);

}  // namespace audio
