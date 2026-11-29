#include "spectrum.h"

#include <math.h>
#include <stdio.h>
#include <string.h>

#include "fft_ref.h"
#include "half.h"
#include "lcd.h"

namespace spectrum {

namespace {

constexpr int kMarkerRows = 2;            // peak marker thickness
constexpr float kHoldSeconds = 0.6f;      // peak marker pause before falling
constexpr float kLevelFall = 1.5f;        // bar fall, plot heights per second
constexpr float kPeakFall = 0.5f;         // marker fall, plot heights per second

float s_window[fft_ref::kMaxPoints];
int s_window_n = 0;

void make_window(int n) {
    if (s_window_n == n)
        return;
    for (int i = 0; i < n; i++)
        s_window[i] = 0.5f - 0.5f * cosf(2.0f * (float)M_PI * i / n);   // periodic Hann
    s_window_n = n;
}

uint16_t hue_color(float hue_deg) {
    const float h = fmodf(hue_deg, 360.0f) / 60.0f;
    const float x = 1.0f - fabsf(fmodf(h, 2.0f) - 1.0f);
    float r = 0, g = 0, b = 0;
    switch ((int)h) {
    case 0: r = 1; g = x; break;
    case 1: r = x; g = 1; break;
    case 2: g = 1; b = x; break;
    case 3: g = x; b = 1; break;
    case 4: r = x; b = 1; break;
    default: r = 1; b = x; break;
    }
    return lcd::rgb((uint8_t)(r * 255), (uint8_t)(g * 255), (uint8_t)(b * 255));
}

}  // namespace

Prepared prepare(const float *samples, uint32_t *words, int n, Packing packing) {
    make_window(n);
    float mean = 0;
    for (int i = 0; i < n; i++)
        mean += samples[i];
    mean /= n;

    float peak = 0;
    for (int i = 0; i < n; i++) {
        const float y = fabsf((samples[i] - mean) * s_window[i]);
        if (y > peak)
            peak = y;
    }
    int k = 0;
    if (peak > 0) {
        k = (int)floorf(log2f(0.5f / peak));      // peak * 2^k in (0.25, 0.5]
        if (k < 0) k = 0;
        if (k > 40) k = 40;
    } else {
        k = 40;
    }
    auto scaled = [&](int i) { return ldexpf((samples[i] - mean) * s_window[i], k); };
    if (packing == Packing::kHalfSize) {
        for (int m = 0; m < n / 2; m++)
            words[m] = half::pack(scaled(2 * m), scaled(2 * m + 1));
    } else {
        for (int i = 0; i < n; i++)
            words[i] = half::pack(scaled(i), 0.0f);
    }
    return {k, peak};
}

void Analyzer::init(int n, int sample_rate, int bars, float f_min, Packing packing) {
    n_ = n;
    packing_ = packing;
    out_bits_ = fft_ref::log2_points(engine_points(n, packing));
    if (packing == Packing::kHalfSize) {
        for (int k = 0; k < n / 2 && k < 512; k++) {
            cos_[k] = cosf(2.0f * (float)M_PI * k / n);
            sin_[k] = sinf(2.0f * (float)M_PI * k / n);
        }
    }
    bars_ = bars > kMaxBars ? kMaxBars : bars;
    f_min_ = f_min;
    f_max_ = sample_rate / 2.0f;
    const float df = (float)sample_rate / n;
    const int top = n / 2 - 1;
    auto clamp_bin = [&](long k) { return (int)(k < 1 ? 1 : (k > top ? top : k)); };
    for (int i = 0; i < bars_; i++) {
        const float f0 = f_min_ * powf(f_max_ / f_min_, (float)i / bars_);
        const float f1 = f_min_ * powf(f_max_ / f_min_, (float)(i + 1) / bars_);
        const int lo = clamp_bin(lroundf(f0 / df));
        int hi = clamp_bin(lroundf(f1 / df) - 1);
        if (hi < lo)
            hi = lo;
        lo_[i] = (uint16_t)lo;
        hi_[i] = (uint16_t)hi;
    }
}

void Analyzer::levels(const uint32_t *words, const Prepared &p, float *db) const {
    // Full-scale real sine through a Hann window: |X| = (n/2) * 0.5.
    const float ref_db = 20.0f * log10f(ldexpf(n_ / 4.0f, p.gain_log2));
    for (int i = 0; i < bars_; i++) {
        float best = 0;
        for (int k = lo_[i]; k <= hi_[i]; k++) {
            const float m2 = bin_power(words, k);
            if (m2 > best)
                best = m2;
        }
        db[i] = best > 0 ? 10.0f * log10f(best) - ref_db : -200.0f;
    }
}

float Analyzer::bin_power(const uint32_t *words, int k) const {
    if (packing_ == Packing::kReal) {
        const uint32_t w = words[fft_ref::bitrev((uint32_t)k, out_bits_)];
        const float re = half::re(w), im = half::im(w);
        return re * re + im * im;
    }
    // Z = FFT_{n/2}(x_even + j*x_odd). With m = n/2 and 1 <= k < m:
    //   E[k] = (Z[k] + conj(Z[m-k])) / 2        FFT of the even samples
    //   O[k] = (Z[k] - conj(Z[m-k])) / (2j)     FFT of the odd samples
    //   X[k] = E[k] + exp(-j*2*pi*k/n) * O[k]   the n-point real-input FFT
    const int m = n_ / 2;
    const uint32_t a = words[fft_ref::bitrev((uint32_t)k, out_bits_)];
    const uint32_t b = words[fft_ref::bitrev((uint32_t)(m - k), out_bits_)];
    const float ar = half::re(a), ai = half::im(a);
    const float br = half::re(b), bi = half::im(b);
    const float er = 0.5f * (ar + br), ei = 0.5f * (ai - bi);
    const float orr = 0.5f * (ai + bi), oi = -0.5f * (ar - br);
    const float c = cos_[k], s = sin_[k];          // w = c - j*s
    const float xr = er + c * orr + s * oi;
    const float xi = ei + c * oi - s * orr;
    return xr * xr + xi * xi;
}

void View::init(const Analyzer &a, float db_floor, float db_ceil) {
    const int w = lcd::width(), h = lcd::height();
    bars_ = a.bars();
    db_floor_ = db_floor;
    db_ceil_ = db_ceil > db_floor ? db_ceil : db_floor + 1;
    scale_ = h >= 170 ? 2 : 1;
    const int text_h = lcd::char_h(scale_) + 4;
    plot_y_ = text_h;
    plot_h_ = h - 2 * text_h;
    pitch_ = w / bars_;
    bar_w_ = pitch_ >= 5 ? pitch_ - 2 : (pitch_ > 1 ? pitch_ - 1 : 1);
    const int span_x = (w - pitch_ * bars_) / 2;
    x0_ = span_x + (pitch_ - bar_w_) / 2;

    lcd::clear(lcd::kBlack);
    lcd::fill_rect(0, plot_y_ + plot_h_, w, 1, lcd::kGrey);          // baseline

    // Frequency labels under the bars, skipping any that would collide.
    static const struct { float f; const char *text; } kLabels[] = {
        {100, "100"}, {200, "200"}, {500, "500"}, {1000, "1K"}, {2000, "2K"},
        {5000, "5K"}, {10000, "10K"}, {20000, "20K"}};
    const int cw = lcd::char_w(scale_);
    int last_right = -1000;
    for (const auto &l : kLabels) {
        if (l.f < a.f_min() || l.f > a.f_max())
            continue;
        const float pos = logf(l.f / a.f_min()) / logf(a.f_max() / a.f_min());
        const int tw = (int)strlen(l.text) * cw - scale_;
        int left = span_x + (int)(pos * pitch_ * bars_) - tw / 2;
        if (left + tw > w) left = w - tw;                               // keep edge labels on screen
        if (left < 0) left = 0;
        if (left < last_right + cw)
            continue;
        lcd::draw_text(left, plot_y_ + plot_h_ + 3, l.text, lcd::kGrey, lcd::kBlack, scale_);
        last_right = left + tw;
    }

    for (int i = 0; i < bars_; i++) {
        color_[i] = hue_color(280.0f * (1.0f - (float)i / (bars_ > 1 ? bars_ - 1 : 1)));
        level_[i] = peak_[i] = hold_until_[i] = 0;
        drawn_h_[i] = drawn_p_[i] = 0;
        fill_rows(i, 0, kMarkerRows, lcd::kWhite);                      // resting markers
    }
    now_ = 0;
}

int View::bar_x(int i) const { return x0_ + i * pitch_; }

void View::fill_rows(int i, int from, int to, uint16_t color) const {
    if (to > plot_h_) to = plot_h_;
    if (from < 0) from = 0;
    if (to <= from)
        return;
    lcd::fill_rect(bar_x(i), plot_y_ + plot_h_ - to, bar_w_, to - from, color);
}

void View::draw(const float *db, float dt_s) {
    now_ += dt_s;
    const float range = db_ceil_ - db_floor_;
    for (int i = 0; i < bars_; i++) {
        float target = (db[i] - db_floor_) / range * plot_h_;
        if (target < 0) target = 0;
        if (target > plot_h_) target = (float)plot_h_;

        // Bars jump up and fall smoothly; markers hold, then fall.
        const float fallen = level_[i] - kLevelFall * plot_h_ * dt_s;
        level_[i] = target >= level_[i] ? target : (target > fallen ? target : fallen);
        if (level_[i] >= peak_[i]) {
            peak_[i] = level_[i];
            hold_until_[i] = now_ + kHoldSeconds;
        } else if (now_ > hold_until_[i]) {
            const float p = peak_[i] - kPeakFall * plot_h_ * dt_s;
            peak_[i] = p > level_[i] ? p : level_[i];
        }

        const int nh = (int)level_[i];
        int np = (int)peak_[i];
        if (np > plot_h_ - kMarkerRows) np = plot_h_ - kMarkerRows;
        const int oh = drawn_h_[i], op = drawn_p_[i];

        if (nh > oh)
            fill_rows(i, oh, nh, color_[i]);
        else if (nh < oh)
            fill_rows(i, nh, oh, lcd::kBlack);

        const int lo = oh < nh ? oh : nh, hi = oh < nh ? nh : oh;
        const bool touched = lo < op + kMarkerRows && op < hi;
        if (np != op || touched) {
            // Repaint the old marker's rows as bar or background, then draw the new one.
            fill_rows(i, op, op + kMarkerRows < nh ? op + kMarkerRows : nh, color_[i]);
            fill_rows(i, op > nh ? op : nh, op + kMarkerRows, lcd::kBlack);
            fill_rows(i, np, np + kMarkerRows, lcd::kWhite);
        }
        drawn_h_[i] = nh;
        drawn_p_[i] = np;
    }
}

void View::status(const char *text) {
    const int cols = lcd::width() / lcd::char_w(scale_);
    char line[96];
    snprintf(line, sizeof line, "%-*.*s", cols, cols, text);
    lcd::draw_text(0, 2, line, lcd::kWhite, lcd::kBlack, scale_);
}

}  // namespace spectrum
