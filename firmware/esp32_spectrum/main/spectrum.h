// Audio frame -> chip input words, chip output words -> bar levels -> screen.
#pragma once

#include <stdint.h>

namespace spectrum {

constexpr int kMaxBars = 64;

// How a frame of n real audio samples is handed to the FFT engine.
enum class Packing {
    // n words, imaginary = 0, n-point FFT. Simple, but the upper half of the
    // output mirrors the lower half: half the engine's work is wasted.
    kReal,
    // n/2 words: z[m] = x[2m] + j*x[2m+1], n/2-point FFT, then a float post-pass
    // rebuilds the n-point spectrum. Half the scan writes and reads on the chip.
    kHalfSize,
};

// Words (= FFT points) the engine processes for an n-sample frame.
constexpr int engine_points(int n, Packing p) { return p == Packing::kHalfSize ? n / 2 : n; }

struct Prepared {
    int gain_log2;   // input was scaled by 2^gain_log2 before packing
    float peak;      // windowed input peak before scaling, full scale = 1
};

// DC removal, Hann window, then an exact power-of-two gain that puts the
// peak in (0.25, 0.5]. binary16 flushes anything below 6.1e-5 to zero, and
// a quiet room is around -60 dBFS (1e-3), so without the gain most of the
// signal would vanish. With the peak at 0.5, no bin can exceed n * 0.5
// (512 at 1024 points), far below the 65504 binary16 limit.
// Writes engine_points(n, packing) words.
Prepared prepare(const float *samples, uint32_t *words, int n, Packing packing);

// Log-spaced bars from f_min to sample_rate/2.
class Analyzer {
public:
    // n = real samples per frame (the spectrum has n/2 bins).
    void init(int n, int sample_rate, int bars, float f_min, Packing packing);
    // words = engine output in raw SRAM order (bit-reversed). Writes dBFS per
    // bar, where a full-scale sine reads 0 dBFS.
    void levels(const uint32_t *words, const Prepared &p, float *db) const;
    // |X[k]|^2 of the n-point DFT of the packed (windowed, scaled) frame,
    // for 1 <= k < n/2. Public for the host tests.
    float bin_power(const uint32_t *words, int k) const;
    int bars() const { return bars_; }
    float f_min() const { return f_min_; }
    float f_max() const { return f_max_; }

private:
    int n_ = 0, bars_ = 0;
    int out_bits_ = 0;               // log2 of the engine's FFT size
    Packing packing_ = Packing::kReal;
    float f_min_ = 0, f_max_ = 0;
    uint16_t lo_[kMaxBars] = {}, hi_[kMaxBars] = {};
    float cos_[512] = {}, sin_[512] = {};   // exp(-j*2*pi*k/n), k < n/2 (half-size only)
};

// Bars with falling peak markers. Draws only the pixels that change.
class View {
public:
    void init(const Analyzer &a, float db_floor, float db_ceil);
    void draw(const float *db, float dt_s);
    // Replaces the status line (top of the screen).
    void status(const char *text);

private:
    int bar_x(int i) const;
    void fill_rows(int i, int from, int to, uint16_t color) const;

    int bars_ = 0, scale_ = 1, pitch_ = 1, bar_w_ = 1, x0_ = 0, plot_y_ = 0, plot_h_ = 1;
    float db_floor_ = -100, db_ceil_ = -30, now_ = 0;
    float level_[kMaxBars] = {}, peak_[kMaxBars] = {}, hold_until_[kMaxBars] = {};
    int drawn_h_[kMaxBars] = {}, drawn_p_[kMaxBars] = {};
    uint16_t color_[kMaxBars] = {};
};

}  // namespace spectrum
