// ECE598 live-audio spectrum demo, ESP32-S3.
//
//   core 0: INMP441 capture (audio_in.cpp)
//   core 1: frame -> FftEngine -> bars on the ST7789 (this file)
//
// The FFT runs through FftEngine: ChipEngine (the ECE598 chip over the scan
// chain, chip_scan.cpp) when bring-up passes, otherwise ReferenceEngine (the
// fft_golden.py model on the ESP32). Bring-up runs on core 1 because the
// dedicated-GPIO scan bundle belongs to the core that creates it.
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "driver/gpio.h"
#include "driver/pulse_cnt.h"
#include "driver/uart.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "sdkconfig.h"

#include "audio_in.h"
#include "chip_engine.h"
#include "chip_scan.h"
#include "fft_engine.h"
#include "golden_vector.h"
#include "half.h"
#include "lcd.h"
#include "spectrum.h"

namespace {

const char *TAG = "spectrum";
constexpr int kPoints = CONFIG_SPECTRUM_FFT_POINTS;   // real samples per frame
#ifdef CONFIG_SPECTRUM_HALF_SIZE_FFT
constexpr spectrum::Packing kPacking = spectrum::Packing::kHalfSize;
#else
constexpr spectrum::Packing kPacking = spectrum::Packing::kReal;
#endif
constexpr int kEnginePoints = spectrum::engine_points(kPoints, kPacking);
static_assert(audio::kRingSamples >= 2 * kPoints, "audio ring too small");
static_assert(kEnginePoints >= fft_ref::kMinPoints && kEnginePoints <= fft_ref::kMaxPoints,
              "engine FFT size outside the chip's 8..1024");

// Golden vector from fft_golden.py through the engine, compared bit for bit.
// Returns the number of mismatched words, or -1 if the engine failed to run.
int self_test(FftEngine &engine) {
    static uint32_t data[kGoldenPoints];
    memcpy(data, kGoldenInput, sizeof data);
    if (!engine.run(data, kGoldenPoints, kGoldenStages))
        return -1;
    int bad = 0;
    for (int i = 0; i < kGoldenPoints; i++)
        bad += data[i] != kGoldenExpected[i];
    return bad;
}

// Splash-screen log: one line per bring-up step, also on the serial console.
struct Splash {
    int scale = 1, line_h = 12, row = 0;
    void init() {
        scale = lcd::height() >= 170 ? 2 : 1;
        line_h = lcd::char_h(scale) + 4;
        lcd::clear(lcd::kBlack);
        add("ECE598 FFT DEMO", lcd::kWhite);
    }
    void add(const char *text, uint16_t color) {
        lcd::draw_text(4, 4 + row * line_h, text, color, lcd::kBlack, scale);
        row++;
    }
};

// Times `count` calls of fn, returns microseconds per call.
template <typename F> float time_us(int count, F fn) {
    const int64_t t0 = esp_timer_get_time();
    for (int i = 0; i < count; i++)
        fn(i);
    return (float)(esp_timer_get_time() - t0) / count;
}

// Lower the scan step until the chip fails: integrity patterns + golden FFTs.
void speed_sweep(ChipEngine &chip_engine) {
    static const uint32_t kSteps[] = {200, 100, 50, 30, 20, 15, 10, 5, 0};
    const uint32_t keep = chip::step_ns();
    ESP_LOGI(TAG, "scan speed sweep (step = hold after every pin change, 4 steps/bit):");
    for (uint32_t step : kSteps) {
        chip::set_step_ns(step);
        const int bad_patterns = chip::integrity_errors();
        int bad_fft = 0;
        const float fft_us = time_us(5, [&](int) { bad_fft += self_test(chip_engine) != 0; });
        uint32_t v;
        const float w_us = time_us(100, [&](int i) { chip::write((uint32_t)i, 0x3C00u + i); });
        const float r_us = time_us(100, [&](int i) { chip::read((uint32_t)i, &v); });
        const int64_t t0 = esp_timer_get_time();
        uint8_t z[chip::kChainLength] = {};
        for (int i = 0; i < 100; i++)
            chip::shift(z, chip::kChainLength);
        const float bit_ns = (float)(esp_timer_get_time() - t0) * 1000.0f / (100 * chip::kChainLength);
        ESP_LOGI(TAG, "  step %3lu ns: %5.0f ns/bit | patterns %3d bad | 256-pt golden FFT %d/5 bad, "
                      "%6.0f us each | write %5.1f us, read %5.1f us",
                 (unsigned long)step, bit_ns, bad_patterns, bad_fft, fft_us, w_us, r_us);
    }
    chip::set_step_ns(keep);
}

ReferenceEngine s_reference;
#ifdef CONFIG_SPECTRUM_USE_CHIP
ChipEngine s_chip_engine;
#endif

#ifdef CONFIG_SPECTRUM_USE_CHIP
// One timing point of the limit search: 64 random SRAM words written and read
// back, 3 golden 256-point FFTs. Then, at safe timing, check the clock config
// (a corrupted frame can hit it) and restore it if needed.
void limit_point(const char *label, uint32_t shift_spin, uint32_t update_spin,
                 uint32_t capture_spin) {
    const uint32_t safe = (uint32_t)(200.0f / chip::ns_per_spin() + 0.5f);
    chip::set_spins3(shift_spin, update_spin, capture_spin);
    const float bit_ns = chip::measure_bit_ns();        // shifts zeros: safe frame for...
    const float strobe_ns = chip::measure_strobe_ns();  // ...the UPDATE this pulses
    static uint32_t x = 598;
    uint32_t vals[64];
    for (uint32_t &v : vals) {
        x ^= x << 13; x ^= x >> 17; x ^= x << 5;
        v = x;
    }
    for (int i = 0; i < 64; i++)
        chip::write((uint32_t)i, vals[i]);
    int sram_bad = 0, not_ready = 0, fft_bad = 0;
    for (int i = 0; i < 64; i++) {
        uint32_t v = 0;
        if (!chip::read((uint32_t)i, &v))
            not_ready++;
        else if (v != vals[i])
            sram_bad++;
    }
    for (int k = 0; k < 3; k++)
        fft_bad += self_test(s_chip_engine) != 0;
    chip::set_spins(safe, safe);
    uint32_t cfg = 0;
    const bool ready = chip::read_clk_config(&cfg);
    const bool clk_ok = ready && (cfg & 0x1F) == CONFIG_SPECTRUM_CHIP_CLK_CONFIG;
    if (!clk_ok) {
        chip::write_clk_config(CONFIG_SPECTRUM_CHIP_CLK_CONFIG);
        chip::read_clk_config(&cfg);
    }
    printf("LIMIT %-7s shift %2lu update %2lu capture %2lu | %6.1f ns/bit (%5.1f ns/change) strobe %5.1f ns/change"
           " | sram %2d/64 bad, %2d not ready | fft %d/3 bad | clock %s%s\n",
           label, (unsigned long)shift_spin, (unsigned long)update_spin,
           (unsigned long)capture_spin, bit_ns, bit_ns / 4,
           strobe_ns, sram_bad, not_ready, fft_bad, clk_ok ? "ok" : "CORRUPTED -> restored",
           (sram_bad || not_ready || fft_bad || !clk_ok) ? "  <-- FAIL" : "");
}

void limit_search() {
    const uint32_t safe = (uint32_t)(200.0f / chip::ns_per_spin() + 0.5f);
    printf("LIMIT ns per spin %.2f, safe spin %lu (~200 ns)\n", chip::ns_per_spin(),
           (unsigned long)safe);
    for (uint32_t sp = 0; sp <= 3; sp++)
        limit_point("shift", sp, safe, safe);         // only shifting pushed
    for (uint32_t sp = 0; sp <= 3; sp++)
        limit_point("update", safe, sp, safe);        // only the load_chip pulse pushed
    for (uint32_t sp = 0; sp <= 3; sp++)
        limit_point("capture", safe, safe, sp);       // only the capture sequence pushed
    chip::set_step_ns(CONFIG_SPECTRUM_CHIP_STEP_NS);
}
#endif

#ifdef CONFIG_SPECTRUM_USE_CHIP
// Chip clock from slow_clk_o (= chip clock / 1024), counted by the ESP32's
// hardware pulse counter (polling undercounted above ~420 MHz). GPIO 14.
float chip_clock_mhz(int ms) {
    static pcnt_unit_handle_t unit = nullptr;
    if (!unit) {
        pcnt_unit_config_t ucfg = {};
        ucfg.low_limit = -1;
        ucfg.high_limit = 30000;
        ucfg.flags.accum_count = 1;                 // keep counting past high_limit
        ESP_ERROR_CHECK(pcnt_new_unit(&ucfg, &unit));
        pcnt_chan_config_t ccfg = {};
        ccfg.edge_gpio_num = 14;                    // slow_clk_o (WIRING.md)
        ccfg.level_gpio_num = -1;
        pcnt_channel_handle_t chan = nullptr;
        ESP_ERROR_CHECK(pcnt_new_channel(unit, &ccfg, &chan));
        ESP_ERROR_CHECK(pcnt_channel_set_edge_action(chan, PCNT_CHANNEL_EDGE_ACTION_INCREASE,
                                                     PCNT_CHANNEL_EDGE_ACTION_HOLD));
        ESP_ERROR_CHECK(pcnt_unit_add_watch_point(unit, ucfg.high_limit));
        ESP_ERROR_CHECK(pcnt_unit_enable(unit));
    }
    pcnt_unit_clear_count(unit);
    const int64_t t0 = esp_timer_get_time();
    pcnt_unit_start(unit);
    vTaskDelay(pdMS_TO_TICKS(ms));
    pcnt_unit_stop(unit);
    const int64_t t1 = esp_timer_get_time();
    int count = 0;
    pcnt_unit_get_count(unit, &count);
    return count * 1024.0f / (float)(t1 - t0);          // edges/us * 1024 = MHz
}

// Frequency only: configure in reset, release, measure, assert reset again.
void clock_freq(uint32_t cfg) {
    chip::reset_assert();
    chip::write_clk_config(cfg);
    uint32_t rb = 0;
    const bool ready = chip::read_clk_config(&rb);
    chip::reset_release();
    vTaskDelay(pdMS_TO_TICKS(2));
    const float mhz = chip_clock_mhz(100);
    chip::reset_assert();
    printf("CLKFREQ cfg 0x%02lX (read 0x%02lX%s) %7.2f MHz\n", (unsigned long)cfg,
           (unsigned long)(rb & 0x1F), ready ? "" : " NOT READY", mhz);
}

// Over-clock test at one clock config: configure in reset, release, then
// golden FFTs, random FFTs checked against the bit-exact ESP32 reference,
// and a full 1024-word SRAM write/read-back.
void clock_test(uint32_t cfg, int n256, int n1024) {
    static uint32_t chip_buf[1024], ref_buf[1024];
    static uint32_t x = 0x5EED598;
    auto rnd = [&]() { x ^= x << 13; x ^= x >> 17; x ^= x << 5; return x; };
    auto rnd_unit = [&]() { return (float)(rnd() >> 8) / 8388608.0f - 1.0f; };   // [-1, 1)

    chip::reset_assert();
    chip::write_clk_config(cfg);
    uint32_t rb = 0;
    const bool ready = chip::read_clk_config(&rb);
    chip::reset_release();
    vTaskDelay(pdMS_TO_TICKS(2));
    const float mhz = chip_clock_mhz(100);

    int golden_bad = 0;
    for (int k = 0; k < 3; k++)
        golden_bad += self_test(s_chip_engine) != 0;

    int bad_runs[2] = {}, bad_words[2] = {}, failed[2] = {};
    const int sizes[2] = {256, 1024}, counts[2] = {n256, n1024};
    for (int s_i = 0; s_i < 2; s_i++) {
        const int n = sizes[s_i], stages = fft_ref::log2_points(n);
        for (int k = 0; k < counts[s_i]; k++) {
            for (int i = 0; i < n; i++)
                chip_buf[i] = ref_buf[i] = half::pack(rnd_unit(), rnd_unit());
            fft_ref::run(ref_buf, n, stages);
            if (!s_chip_engine.run(chip_buf, n, stages)) {
                failed[s_i]++;
                bad_runs[s_i]++;
                continue;
            }
            int w = 0;
            for (int i = 0; i < n; i++)
                w += chip_buf[i] != ref_buf[i];
            bad_words[s_i] += w;
            bad_runs[s_i] += w > 0;
        }
    }

    int sram_bad = 0, not_ready = 0;
    for (int i = 0; i < 1024; i++)
        chip::write((uint32_t)i, chip_buf[i] = rnd());
    for (int i = 0; i < 1024; i++) {
        uint32_t v = 0;
        if (!chip::read((uint32_t)i, &v))
            not_ready++;
        else
            sram_bad += v != chip_buf[i];
    }
    const bool pass = ready && (rb & 0x1F) == cfg && !golden_bad && !bad_runs[0] && !bad_runs[1] &&
                      !sram_bad && !not_ready;
    printf("CLKTEST cfg 0x%02lX (read 0x%02lX) %6.1f MHz | golden %d/3 bad | 256-pt %d/%d bad (%d words, %d timeouts)"
           " | 1024-pt %d/%d bad (%d words, %d timeouts) | sram %d/1024 bad, %d not ready | %s\n",
           (unsigned long)cfg, (unsigned long)(rb & 0x1F), mhz, golden_bad, bad_runs[0], n256,
           bad_words[0], failed[0], bad_runs[1], n1024, bad_words[1], failed[1], sram_bad, not_ready,
           pass ? "PASS" : "FAIL");
}
#endif

// Chain length, scan patterns, clock config, release rst_n. Logs to splash.
bool chip_bring_up(Splash &splash) {
#ifdef CONFIG_SPECTRUM_USE_CHIP
    char text[48];
    auto fail = [&](const char *why) {
        chip::reset_assert();
        ESP_LOGE(TAG, "chip bring-up failed: %s", why);
        splash.add(why, lcd::kRed);
        return false;
    };
    chip::reset_assert();
    const int len = chip::detect_length(256);
    ESP_LOGI(TAG, "chain length %d (expect %d)", len, chip::kChainLength);
    snprintf(text, sizeof text, "CHAIN %d", len);
    splash.add(text, len == chip::kChainLength ? lcd::kGreen : lcd::kRed);
    if (len != chip::kChainLength)
        return fail("NO CHIP / BAD CHAIN");
    const int bad = chip::integrity_errors();
    ESP_LOGI(TAG, "scan integrity: %d bad patterns (of 199)", bad);
    splash.add(bad ? "SCAN PATTERNS FAIL" : "SCAN PATTERNS OK", bad ? lcd::kRed : lcd::kGreen);
    if (bad)
        return fail("SCAN FAIL");
    uint32_t cfg = 0;
    chip::write_clk_config(CONFIG_SPECTRUM_CHIP_CLK_CONFIG);
    const bool ready = chip::read_clk_config(&cfg);
    ESP_LOGI(TAG, "clock config 0x%02X read back 0x%02lX ready=%d", CONFIG_SPECTRUM_CHIP_CLK_CONFIG,
             (unsigned long)(cfg & 0x1F), ready);
    snprintf(text, sizeof text, "CLK CFG 0x%02lX", (unsigned long)(cfg & 0x1F));
    splash.add(text, (cfg & 0x1F) == CONFIG_SPECTRUM_CHIP_CLK_CONFIG ? lcd::kGreen : lcd::kRed);
    if (!ready || (cfg & 0x1F) != CONFIG_SPECTRUM_CHIP_CLK_CONFIG)
        return fail("CLK CFG FAIL");
    chip::reset_release();
    vTaskDelay(pdMS_TO_TICKS(2));
    return true;
#else
    (void)splash;
    return false;
#endif
}

// BOOT button (GPIO 0, active low; board pull-up): stop / restart.
bool boot_pressed() {
    if (gpio_get_level(GPIO_NUM_0) != 0)
        return false;
    vTaskDelay(pdMS_TO_TICKS(20));                   // debounce
    if (gpio_get_level(GPIO_NUM_0) != 0)
        return false;
    while (gpio_get_level(GPIO_NUM_0) == 0)          // wait for release
        vTaskDelay(pdMS_TO_TICKS(10));
    return true;
}

void uart_init_once() {
    static bool done = false;
    if (!done) {
        uart_driver_install(UART_NUM_0, 1024, 0, 0, nullptr, 0);
        done = true;
    }
}

// Non-blocking: true once a full "stop" line has arrived on UART0.
bool serial_stop_requested() {
    static char line[16];
    static size_t len = 0;
    size_t avail = 0;
    uart_get_buffered_data_len(UART_NUM_0, &avail);
    while (avail--) {
        uint8_t ch;
        if (uart_read_bytes(UART_NUM_0, &ch, 1, 0) != 1)
            break;
        if (ch == '\n' || ch == '\r') {
            line[len] = 0;
            const bool stop = len && !strcmp(line, "stop");
            len = 0;
            if (stop)
                return true;
        } else if (len < sizeof line - 1) {
            line[len++] = (char)ch;
        }
    }
    return false;
}

// Serial console (UART0, the board's UART port). With auto-start armed it also
// watches for chip power and brings the chip up on its own; any command
// switches to manual mode ("auto" re-arms). Returns the engine to run.
FftEngine *console(Splash &splash, bool autostart) {
    uart_init_once();
    bool manual = !autostart;
    int powered = 0;
    int64_t next_probe = 0;
    splash.add(manual ? "WAITING FOR HOST" : "WAITING FOR CHIP POWER", lcd::kYellow);
    printf("\nREADY commands: wiring | bringup | sweep | limit | point <shift> <update> <capture> | clkfreq <cfg> | clktest <cfg> [n256] [n1024] | drive <0-3> | probe | auto | start | ref | reset\n");
    if (!manual)
        printf("AUTO: waiting for chip power (any command = manual mode)\n");
    bool chip_ok = false;
    char line[64];
    size_t len = 0;
    for (;;) {
        uint8_t ch;
        if (uart_read_bytes(UART_NUM_0, &ch, 1, pdMS_TO_TICKS(50)) != 1) {
#ifdef CONFIG_SPECTRUM_USE_CHIP
            const int64_t now = esp_timer_get_time();
            if (!manual && now >= next_probe) {
                next_probe = now + 250000;
                powered = chip::vddio_present() ? powered + 1 : 0;
                if (powered >= 3) {                  // stable for ~0.5 s
                    powered = 0;
                    splash.init();
                    splash.add("CHIP POWER DETECTED", lcd::kWhite);
                    printf("AUTO: chip power detected, bringing up\n");
                    if (chip_bring_up(splash))
                        return &s_chip_engine;
                    chip::park();
                    printf("AUTO: bring-up failed (VCORE not up yet?), retrying\n");
                    splash.add("RETRYING (VCORE?)", lcd::kYellow);
                    next_probe = now + 1000000;
                }
            }
#endif
            continue;
        }
        if (!manual) {                               // a host is talking: hand over
            manual = true;
            printf("MANUAL: auto-start paused (send \"auto\" to re-arm)\n");
            splash.add("MANUAL MODE (HOST)", lcd::kYellow);
        }
        if (ch != '\n' && ch != '\r') {
            if (len < sizeof line - 1)
                line[len++] = (char)ch;
            continue;
        }
        if (!len)
            continue;
        line[len] = 0;
        len = 0;
        printf("CMD %s\n", line);
#ifdef CONFIG_SPECTRUM_USE_CHIP
        if (!strcmp(line, "wiring")) {
            const chip::WiringResult r = chip::wiring_pattern();
            printf("WIRING marker_first=%d marker_ones=%d clk_ready=%d clk_readback=0x%02lX "
                   "slow_clk_edges=%d\n", r.marker_first, r.marker_ones, r.clk_ready,
                   (unsigned long)r.clk_readback, r.slow_clk_edges);
        } else if (!strcmp(line, "bringup")) {
            chip_ok = chip_bring_up(splash);
            printf("BRINGUP %s\n", chip_ok ? "OK" : "FAIL");
        } else if (!strcmp(line, "sweep")) {
            if (!chip_ok)
                printf("SWEEP needs a successful bringup first\n");
            else
                speed_sweep(s_chip_engine);
            printf("SWEEP done\n");
        } else if (!strcmp(line, "limit")) {
            if (!chip_ok)
                printf("LIMIT needs a successful bringup first\n");
            else
                limit_search();
        } else if (!strncmp(line, "spins ", 6)) {
            unsigned a = 0, b = 0;
            if (sscanf(line + 6, "%u %u", &a, &b) == 2) {
                chip::set_spins(a, b);
                printf("SPINS shift %u strobe %u (%.1f ns/bit)\n", a, b, chip::measure_bit_ns());
            }
        } else if (!strncmp(line, "clkfreq ", 8)) {
            unsigned cfg = 0;
            if (chip_ok && sscanf(line + 8, "%x", &cfg) == 1 && cfg <= 0x1F)
                clock_freq(cfg);
            else
                printf("CLKFREQ usage: clkfreq <cfg hex> (after bringup; leaves rst_n asserted)\n");
        } else if (!strncmp(line, "clktest ", 8)) {
            unsigned cfg = 0;
            int a = 10, b = 3;
            if (chip_ok && sscanf(line + 8, "%x %d %d", &cfg, &a, &b) >= 1 && cfg <= 0x1F)
                clock_test(cfg, a, b);
            else
                printf("CLKTEST usage: clktest <cfg hex> [n256] [n1024] (after bringup)\n");
        } else if (!strncmp(line, "drive ", 6)) {
            const int cap = atoi(line + 6);
            if (cap >= 0 && cap <= 3) {
                chip::set_drive(cap);
                printf("DRIVE %d\n", cap);
            }
        } else if (!strncmp(line, "point ", 6)) {
            unsigned a = 0, b = 0, d = 0;
            if (chip_ok && sscanf(line + 6, "%u %u %u", &a, &b, &d) == 3)
                limit_point("point", a, b, d);
        } else if (!strcmp(line, "start")) {
            if (chip_ok)
                return &s_chip_engine;
            printf("START: chip not brought up, using the reference engine\n");
            return &s_reference;
        } else if (!strcmp(line, "probe")) {
            const int pd = chip::rst_n_probe(true), fl = chip::rst_n_probe(false);
            printf("PROBE rst_n with pull-down=%d, floating=%d -> VDDIO %s\n", pd, fl,
                   pd ? "present" : "not detected");
        } else if (!strcmp(line, "auto")) {
            manual = false;
            powered = 0;
            printf("AUTO: waiting for chip power, then bring-up + demo\n");
            splash.add("AUTO-START ARMED", lcd::kYellow);
        } else if (!strcmp(line, "reset")) {
            chip::reset_assert();
            chip_ok = false;
            printf("RESET rst_n asserted\n");
        } else
#endif
        if (!strcmp(line, "ref")) {
            return &s_reference;
        } else {
            printf("unknown command\n");
        }
        printf("READY\n");
    }
}

enum class Stop { kButton, kSerial, kChipLost, kSelfTest };

// Golden self-test, then the live spectrum until a stop request or the chip
// stops answering.
Stop run_demo(FftEngine &engine, Splash &splash) {
    {
        char text[48];
        snprintf(text, sizeof text, "ENGINE %s", engine.name());
        splash.add(text, lcd::kWhite);
        const int64_t t0 = esp_timer_get_time();
        const int bad = self_test(engine);
        const int64_t us = esp_timer_get_time() - t0;
        if (bad == 0) {
            ESP_LOGI(TAG, "self-test PASS: %s matches fft_golden.py (%d points, %lld us)",
                     engine.name(), kGoldenPoints, us);
            splash.add("SELF-TEST PASS", lcd::kGreen);
        } else {
            ESP_LOGE(TAG, "self-test FAIL: %d/%d words differ from fft_golden.py", bad,
                     kGoldenPoints);
            snprintf(text, sizeof text, "SELF-TEST FAIL %d", bad);
            splash.add(text, lcd::kRed);
            vTaskDelay(pdMS_TO_TICKS(1500));
            return Stop::kSelfTest;
        }
        vTaskDelay(pdMS_TO_TICKS(1500));
    }

    const int stages = fft_ref::log2_points(kEnginePoints);
    static float samples[kPoints];
    static uint32_t words[kEnginePoints];
    float db[spectrum::kMaxBars];

    spectrum::Analyzer analyzer;
    analyzer.init(kPoints, CONFIG_SPECTRUM_SAMPLE_RATE, CONFIG_SPECTRUM_BARS,
                  (float)CONFIG_SPECTRUM_F_MIN, kPacking);
    ESP_LOGI(TAG, "%d-sample frames -> %d-point %s FFT", kPoints, kEnginePoints,
             kPacking == spectrum::Packing::kHalfSize ? "half-size packed" : "real-input");
    spectrum::View view;
    view.init(analyzer, (float)CONFIG_SPECTRUM_DB_FLOOR, (float)CONFIG_SPECTRUM_DB_CEIL);
    view.status("WAITING FOR MIC");

    uint32_t used = 0;                         // audio::total_samples() at last frame
    int64_t last_frame = esp_timer_get_time(), window_start = last_frame;
    int frames = 0, failures = 0;
    int64_t prep_us = 0, fft_us = 0, draw_us = 0;
    float input_peak = 0;
    int64_t last_clock_check = 0;
    int clock_restores = 0;

    int consecutive_failures = 0;
    for (;;) {
        // Stop requests: BOOT button or "stop" on the serial console.
        if (boot_pressed())
            return Stop::kButton;
        if (serial_stop_requested())
            return Stop::kSerial;
        // New frame every n/2 samples (50% overlap); nothing to do until then.
        const uint32_t total = audio::total_samples();
        if (total - used < (uint32_t)kPoints / 2 || !audio::latest(samples, kPoints)) {
            vTaskDelay(1);
            continue;
        }
        used = total;

        const int64_t t0 = esp_timer_get_time();
        const spectrum::Prepared p = spectrum::prepare(samples, words, kPoints, kPacking);
        const int64_t t1 = esp_timer_get_time();
        const bool ok = engine.run(words, kEnginePoints, stages);
        const int64_t t2 = esp_timer_get_time();
        if (ok) {
            consecutive_failures = 0;
            analyzer.levels(words, p, db);
            view.draw(db, (float)(t2 - last_frame) * 1e-6f);
        } else {
            failures++;
            if (++consecutive_failures >= 3)          // chip unpowered or broken
                return Stop::kChipLost;
        }
#ifdef CONFIG_SPECTRUM_USE_CHIP
        // Clock-config watchdog: once a second, or after a failed frame. A rare
        // upset (ground bounce on load_chip with scan_id = 1) can rewrite the
        // level-sensitive clock latch; everything then fails at the wrong clock.
        if (&engine == &s_chip_engine &&
            (!ok || esp_timer_get_time() - last_clock_check >= 1000000)) {
            uint32_t cfg = 0;
            const bool ready = chip::read_clk_config(&cfg);
            if (!ready || (cfg & 0x1F) != CONFIG_SPECTRUM_CHIP_CLK_CONFIG) {
                chip::write_clk_config(CONFIG_SPECTRUM_CHIP_CLK_CONFIG);
                clock_restores++;
                ESP_LOGW(TAG, "clock config was 0x%02lX (ready=%d): restored 0x%02X (%d so far)",
                         (unsigned long)(cfg & 0x1F), ready, CONFIG_SPECTRUM_CHIP_CLK_CONFIG,
                         clock_restores);
            }
            last_clock_check = esp_timer_get_time();
        }
#endif
        const int64_t t3 = esp_timer_get_time();
        last_frame = t2;

        frames++;
        prep_us += t1 - t0;
        fft_us += t2 - t1;
        draw_us += t3 - t2;
        if (p.peak > input_peak)
            input_peak = p.peak;

        if (t3 - window_start >= 1000000) {
            const float secs = (float)(t3 - window_start) * 1e-6f;
            const float fps = frames / secs;
            const float fft_ms = fft_us / 1000.0f / frames;
            const float peak_db = input_peak > 0 ? 20.0f * log10f(input_peak) : -200.0f;
            char line[64];
            if (input_peak == 0)
                snprintf(line, sizeof line, "%s NO SIGNAL - CHECK MIC", engine.name());
            else if (failures)
                snprintf(line, sizeof line, "%s %d FFT FAILED", engine.name(), failures);
            else
                snprintf(line, sizeof line, "%s %dPT %.0fFPS FFT %.1fMS", engine.name(),
                         kEnginePoints, fps, fft_ms);
            view.status(line);
            ESP_LOGI(TAG, "%s: %.1f fps | prep %lld us, fft %lld us, draw %lld us | "
                          "input peak %.1f dBFS | %d failed | %d clock restores",
                     engine.name(), fps, prep_us / frames, fft_us / frames, draw_us / frames,
                     peak_db, failures, clock_restores);
            frames = failures = 0;
            prep_us = fft_us = draw_us = 0;
            input_peak = 0;
            window_start = t3;
        }
    }
}

void spectrum_task(void *) {
    Splash splash;
    splash.init();
#ifdef CONFIG_SPECTRUM_USE_CHIP
    chip::init(CONFIG_SPECTRUM_CHIP_STEP_NS, CONFIG_SPECTRUM_CHIP_SETTLE_US);
#endif
#ifdef CONFIG_SPECTRUM_AUTOSTART
    bool autostart = true;
#else
    bool autostart = false;
#endif
    for (;;) {
        FftEngine *engine = console(splash, autostart);
        const Stop why = run_demo(*engine, splash);
#ifdef CONFIG_SPECTRUM_USE_CHIP
        chip::park();                                // all chip pins low, rst_n low
#endif
        splash.init();
        if (why == Stop::kButton || why == Stop::kSerial) {
            printf("STOPPED (%s): chip parked, rst_n low, all pins low - safe to power off\n",
                   why == Stop::kButton ? "BOOT button" : "serial");
            splash.add("STOPPED: CHIP PARKED", lcd::kGreen);
            splash.add("SAFE TO POWER OFF", lcd::kGreen);
            splash.add("BOOT = RESTART", lcd::kWhite);
            printf("READY stopped (BOOT restarts; power-cycle the chip to auto-restart; any command = manual)\n");
            // Wait: BOOT restarts, a serial command goes to the manual console,
            // and the chip losing power re-arms auto-start for its next power-up.
            autostart = false;
            for (;;) {
                if (boot_pressed()) {
                    autostart = true;
                    break;
                }
                size_t avail = 0;
                uart_get_buffered_data_len(UART_NUM_0, &avail);
                if (avail)
                    break;                           // console() will read it
#ifdef CONFIG_SPECTRUM_USE_CHIP
                if (!chip::vddio_present()) {
                    printf("AUTO: chip power is off; auto-start re-armed\n");
                    autostart = true;
                    break;
                }
#endif
                vTaskDelay(pdMS_TO_TICKS(250));
            }
            splash.init();
        } else {
            printf("STOPPED (%s): chip parked; waiting for chip power again\n",
                   why == Stop::kChipLost ? "chip stopped responding" : "self-test failed");
            splash.add(why == Stop::kChipLost ? "CHIP NOT RESPONDING" : "SELF-TEST FAILED", lcd::kRed);
            autostart = true;
        }
    }
}

}  // namespace

extern "C" void app_main(void) {
    chip::init_pins_low();          // pads are not fail-safe: every chip pin low first
    gpio_config_t boot = {};
    boot.pin_bit_mask = 1ULL << GPIO_NUM_0;     // BOOT button: stop / restart the demo
    boot.mode = GPIO_MODE_INPUT;
    boot.pull_up_en = GPIO_PULLUP_ENABLE;
    gpio_config(&boot);
    lcd::init();
    audio::start();
    xTaskCreatePinnedToCore(spectrum_task, "spectrum", 8192, nullptr, 5, nullptr, 1);
}
