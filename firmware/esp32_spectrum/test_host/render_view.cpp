// Host preview: runs synthetic audio through prepare -> reference FFT ->
// Analyzer -> View with a fake 320x240 LCD and writes the screen as raw RGB.
// Also checks that a sine of known level lands at the right dBFS.
//
//   usage: render_view <out.rgb>     (run_render.py turns it into a PNG)
#include <cmath>
#include <cstdio>
#include <cstring>
#include <random>
#include <vector>

#include "fft_ref.h"
#include "font5x7.h"
#include "lcd.h"
#include "spectrum.h"

// ---- fake lcd ---------------------------------------------------------------
namespace lcd {
static const int W = 320, H = 240;
static std::vector<uint16_t> fb(W * H, 0);
void init() {}
int width() { return W; }
int height() { return H; }
void fill_rect(int x, int y, int w, int h, uint16_t c) {
    for (int yy = y; yy < y + h; yy++)
        for (int xx = x; xx < x + w; xx++)
            if (xx >= 0 && yy >= 0 && xx < W && yy < H)
                fb[yy * W + xx] = c;
}
void draw_text(int x, int y, const char *t, uint16_t fg, uint16_t bg, int s) {
    for (; *t; t++, x += char_w(s)) {
        char c = (char)toupper((unsigned char)*t);
        const Glyph *g = nullptr;
        for (const Glyph &k : kFont5x7)
            if (k.c == c || (!g && k.c == '?')) g = &k;
        for (const Glyph &k : kFont5x7)
            if (k.c == c) g = &k;
        for (int py = 0; py < char_h(s); py++)
            for (int px = 0; px < char_w(s); px++) {
                int gx = px / s, gy = py / s;
                bool lit = gy < 7 && gx < 5 && g->rows[gy][gx] == '#';
                fill_rect(x + px, y + py, 1, 1, lit ? fg : bg);
            }
    }
}
}  // namespace lcd

using spectrum::Packing;

static const char *name(Packing p) { return p == Packing::kHalfSize ? "half-size" : "real"; }

// prepare -> reference engine -> (analyzer does the rest). Returns Prepared.
static spectrum::Prepared run_frame(const std::vector<float> &x, std::vector<uint32_t> &w, int n,
                                    Packing packing) {
    const int m = spectrum::engine_points(n, packing);
    w.assign(m, 0);
    auto p = spectrum::prepare(x.data(), w.data(), n, packing);
    fft_ref::run(w.data(), m, fft_ref::log2_points(m));
    return p;
}

static void chord(std::vector<float> &x, int n, int fs, float t0, bool on, std::mt19937 &rng) {
    std::normal_distribution<float> noise(0, 3e-5f);   // ~ -90 dBFS
    x.resize(n);
    for (int i = 0; i < n; i++) {
        const float t = t0 + (float)i / fs;
        float s = noise(rng);
        if (on)
            s += 0.03f * sinf(2 * (float)M_PI * 220 * t) + 0.01f * sinf(2 * (float)M_PI * 880 * t) +
                 0.003f * sinf(2 * (float)M_PI * 3500 * t) + 0.001f * sinf(2 * (float)M_PI * 9000 * t);
        x[i] = s;
    }
}

// Engine spectrum vs an exact double-precision DFT of the same windowed,
// scaled frame. Reports the error floor relative to the strongest bin and
// the worst dB error over bins within 40 dB of it.
static bool accuracy(int n, Packing packing) {
    const int fs = 24000;
    std::mt19937 rng(3);
    std::vector<float> x;
    std::vector<uint32_t> w;
    chord(x, n, fs, 0.0f, true, rng);
    spectrum::Analyzer a;
    a.init(n, fs, 32, 150, packing);
    auto p = run_frame(x, w, n, packing);

    double mean = 0;
    for (float v : x) mean += v;
    mean /= n;
    std::vector<double> y(n);
    for (int i = 0; i < n; i++)
        y[i] = ldexp((x[i] - mean) * (0.5 - 0.5 * cos(2 * M_PI * i / n)), p.gain_log2);

    std::vector<double> exact(n / 2), got(n / 2);
    double peak = 0;
    for (int k = 1; k < n / 2; k++) {
        double re = 0, im = 0;
        for (int i = 0; i < n; i++) {
            re += y[i] * cos(2 * M_PI * k * i / n);
            im -= y[i] * sin(2 * M_PI * k * i / n);
        }
        exact[k] = sqrt(re * re + im * im);
        got[k] = sqrt(a.bin_power(w.data(), k));
        peak = exact[k] > peak ? exact[k] : peak;
    }
    double max_err = 0, max_db = 0;
    for (int k = 1; k < n / 2; k++) {
        max_err = fmax(max_err, fabs(got[k] - exact[k]));
        if (exact[k] > peak * 0.01)
            max_db = fmax(max_db, fabs(20 * log10(got[k] / exact[k])));
    }
    const double floor_db = 20 * log10(max_err / peak);
    const bool ok = floor_db < -50 && max_db < 0.1;
    printf("  n=%4d %-9s engine %4d pt: error floor %6.1f dB below peak, strong bins within %.3f dB %s\n",
           n, name(packing), spectrum::engine_points(n, packing), -floor_db, max_db,
           ok ? "OK" : "FAIL");
    return ok;
}

int main(int argc, char **argv) {
    if (argc != 2) return 2;
    const int n = 256, fs = 24000, bars = 32;
    int fails = 0;
    std::vector<float> x(n);
    std::vector<uint32_t> w;
    float db[spectrum::kMaxBars];

    puts("accuracy vs exact double-precision DFT:");
    for (int size : {128, 256, 1024})
        for (Packing packing : {Packing::kReal, Packing::kHalfSize})
            fails += !accuracy(size, packing);

    // Level check: sine amplitude A should read 20*log10(A) dBFS in its bar.
    puts("calibration:");
    for (Packing packing : {Packing::kReal, Packing::kHalfSize}) {
        spectrum::Analyzer a;
        a.init(n, fs, bars, 150, packing);
        for (float amp_db : {-20.f, -40.f, -60.f, -80.f}) {
            const float amp = powf(10, amp_db / 20), f = 1500;
            for (int i = 0; i < n; i++) x[i] = amp * sinf(2 * (float)M_PI * f * i / fs);
            auto p = run_frame(x, w, n, packing);
            a.levels(w.data(), p, db);
            float best = -999;
            for (int i = 0; i < bars; i++) best = db[i] > best ? db[i] : best;
            const bool ok = fabsf(best - amp_db) < 1.5f;     // Hann scalloping < 1.5 dB
            fails += !ok;
            printf("  %-9s sine %5.0f dBFS -> loudest bar %6.1f dBFS (gain 2^%d) %s\n", name(packing),
                   amp_db, best, p.gain_log2, ok ? "OK" : "FAIL");
        }
    }

    // Screen preview (half-size): a chord that stops at frame 40, so the bars
    // fall while the peak markers hold, then fall. Snapshot mid-fall.
    spectrum::Analyzer a;
    a.init(n, fs, bars, 150, Packing::kHalfSize);
    spectrum::View v;
    v.init(a, -100, -30);
    v.status("REF 128PT 60FPS FFT 1.5MS");
    std::mt19937 rng(1);
    for (int frame = 0; frame < 52; frame++) {
        chord(x, n, fs, (float)(frame * n / 2) / fs, frame < 40, rng);
        auto p = run_frame(x, w, n, Packing::kHalfSize);
        a.levels(w.data(), p, db);
        v.draw(db, 0.02f);
    }

    FILE *f = fopen(argv[1], "wb");
    for (uint16_t c : lcd::fb) {
        unsigned char rgb[3] = {(unsigned char)((c >> 8) & 0xF8), (unsigned char)((c >> 3) & 0xFC),
                                (unsigned char)((c << 3) & 0xF8)};
        fwrite(rgb, 1, 3, f);
    }
    fclose(f);
    printf("%s\n", fails ? "FAIL" : "PASS");
    return fails != 0;
}
