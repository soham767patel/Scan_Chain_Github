#include "chip_scan.h"

#include <string.h>

#include <initializer_list>

#include "driver/dedic_gpio.h"
#include "driver/gpio.h"
#include "esp_cpu.h"
#include "esp_log.h"
#include "esp_rom_sys.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "hal/dedic_gpio_cpu_ll.h"

namespace chip {

namespace {

const char *TAG = "chip";

// Pins: firmware/esp32_spectrum/WIRING.md
constexpr int kPhi = 15, kPhiBar = 16, kDataIn = 17, kLoadChip = 18, kLoadChain = 1, kScanId = 2;
constexpr int kRstN = 7, kClkI = 21, kBypass = 40;
constexpr int kDataOut = 13, kSlowClk = 14, kHalt = 47;

// Bit positions inside the output bundle (order of kOutPins).
constexpr uint32_t PHI = 1u << 0, PHIB = 1u << 1, DIN = 1u << 2, LDCHIP = 1u << 3,
                   LDCHAIN = 1u << 4, SID = 1u << 5, ALL = 0x3Fu;
const int kOutPins[] = {kPhi, kPhiBar, kDataIn, kLoadChip, kLoadChain, kScanId};
const int kInPins[] = {kDataOut};

dedic_gpio_bundle_handle_t s_out = nullptr, s_in = nullptr;
uint32_t s_out_off = 0, s_in_off = 0;
uint32_t s_state = 0;            // bundle-relative output bits
// Hold after each pin change, as NOP-loop iterations (calibrated in init()).
// "shift" holds apply to phi / phi_bar / data_in while shifting; "strobe"
// holds to load_chip, the capture sequence and scan_id, so the two can be
// pushed separately when looking for the chip's limit.
uint32_t s_shift_spin = 0, s_strobe_spin = 0, s_update_spin = 0, s_capture_spin = 0;
float s_ns_per_spin = 12.5f;
uint32_t s_step_ns = 200;
uint32_t s_settle_us = 5;

inline void IRAM_ATTR spin(uint32_t n) {
    while (n--)
        __asm__ __volatile__("nop");
}

inline void IRAM_ATTR put_raw(uint32_t state) {
    s_state = state;
    dedic_gpio_cpu_ll_write_mask(ALL << s_out_off, state << s_out_off);
}

inline void IRAM_ATTR put(uint32_t state) {          // strobe-class change
    put_raw(state);
    spin(s_strobe_spin);
}

inline void IRAM_ATTR put_shift(uint32_t state) {    // shift-class change
    put_raw(state);
    spin(s_shift_spin);
}

inline int IRAM_ATTR sample_dout() { return (dedic_gpio_cpu_ll_read_in() >> s_in_off) & 1; }

void settle() { esp_rom_delay_us(s_settle_us); }

void plain_output_low(int pin) {
    gpio_config_t cfg = {};
    cfg.pin_bit_mask = 1ULL << pin;
    cfg.mode = GPIO_MODE_OUTPUT;
    // Keep the bootloader's weak pull-down on rst_n (bootloader_components/
    // chip_safe_pins): a backup for when the pin is not driven.
    if (pin == kRstN)
        cfg.pull_down_en = GPIO_PULLDOWN_ENABLE;
    gpio_set_level((gpio_num_t)pin, 0);
    gpio_config(&cfg);
    gpio_set_level((gpio_num_t)pin, 0);
}

void plain_input(int pin) {
    gpio_config_t cfg = {};
    cfg.pin_bit_mask = 1ULL << pin;
    cfg.mode = GPIO_MODE_INPUT;
    gpio_config(&cfg);
}

// One bit, 4 steps: data with phi rising, phi low, phi_bar high, phi_bar low.
inline void IRAM_ATTR shift_bit(int bit) {
    const uint32_t base = (s_state & ~(PHI | PHIB | DIN)) | (bit ? DIN : 0);
    put_shift(base | PHI);
    put_shift(base);
    put_shift(base | PHIB);
    put_shift(base);
}

void build_frame(uint8_t *bits, uint32_t wen, uint32_t ren, uint32_t addr, uint32_t wdata) {
    memset(bits, 0, kChainLength);
    bits[0] = wen & 1;
    bits[1] = ren & 1;
    for (int i = 0; i < 20; i++)
        bits[2 + i] = (addr >> i) & 1;
    for (int i = 0; i < 32; i++)
        bits[22 + i] = (wdata >> i) & 1;
}

}  // namespace

void init_pins_low() {
    for (int pin : {kPhi, kPhiBar, kDataIn, kLoadChip, kLoadChain, kScanId, kRstN, kClkI, kBypass})
        plain_output_low(pin);
    for (int pin : {kDataOut, kSlowClk, kHalt})
        plain_input(pin);
}

bool init(uint32_t step_ns, uint32_t settle_us) {
    init_pins_low();
    dedic_gpio_bundle_config_t out_cfg = {};
    out_cfg.gpio_array = kOutPins;
    out_cfg.array_size = sizeof kOutPins / sizeof kOutPins[0];
    out_cfg.flags.out_en = 1;
    dedic_gpio_bundle_config_t in_cfg = {};
    in_cfg.gpio_array = kInPins;
    in_cfg.array_size = 1;
    in_cfg.flags.in_en = 1;
    if (dedic_gpio_new_bundle(&out_cfg, &s_out) != ESP_OK ||
        dedic_gpio_new_bundle(&in_cfg, &s_in) != ESP_OK) {
        ESP_LOGE(TAG, "dedicated GPIO bundle allocation failed");
        return false;
    }
    dedic_gpio_get_out_offset(s_out, &s_out_off);
    dedic_gpio_get_in_offset(s_in, &s_in_off);
    s_settle_us = settle_us;
    const uint32_t t0 = esp_cpu_get_cycle_count();      // calibrate the NOP loop
    spin(10000);
    s_ns_per_spin = (esp_cpu_get_cycle_count() - t0) * 1000.0f /
                    (10000.0f * CONFIG_ESP_DEFAULT_CPU_FREQ_MHZ);
    set_step_ns(step_ns);
    // Weakest pad drive (~5 mA): edges slow enough that ground bounce on the
    // jumper wiring stays ~0.8 V (scope) instead of ~1.25 V at the default
    // drive, which upset load_chip about once per 300 test runs. Same timing.
    set_drive(0);
    put(0);
    reset_assert();
    ESP_LOGI(TAG, "scan pins on dedicated GPIO (out offset %lu, in offset %lu), step %lu ns, "
                  "%.2f ns per spin", (unsigned long)s_out_off, (unsigned long)s_in_off,
             (unsigned long)step_ns, s_ns_per_spin);
    return true;
}

void set_step_ns(uint32_t ns) {
    s_step_ns = ns;
    const uint32_t n = (uint32_t)(ns / s_ns_per_spin + 0.5f);
    set_spins(n, n);
}

void set_spins(uint32_t shift_spin, uint32_t strobe_spin) {
    set_spins3(shift_spin, strobe_spin, strobe_spin);
    s_strobe_spin = strobe_spin;
}

void set_spins3(uint32_t shift_spin, uint32_t update_spin, uint32_t capture_spin) {
    s_shift_spin = shift_spin;
    s_update_spin = update_spin;
    s_capture_spin = capture_spin;
    s_strobe_spin = update_spin > capture_spin ? update_spin : capture_spin;
}

uint32_t shift_spin() { return s_shift_spin; }
uint32_t strobe_spin() { return s_strobe_spin; }
float ns_per_spin() { return s_ns_per_spin; }

float measure_bit_ns() {
    static const uint8_t zeros[kChainLength] = {};
    const uint32_t t0 = esp_cpu_get_cycle_count();
    shift(zeros, kChainLength);
    return (esp_cpu_get_cycle_count() - t0) * 1000.0f /
           ((float)kChainLength * CONFIG_ESP_DEFAULT_CPU_FREQ_MHZ);
}

float measure_strobe_ns() {
    const uint32_t t0 = esp_cpu_get_cycle_count();
    update();                                            // two strobe-class changes
    return (esp_cpu_get_cycle_count() - t0) * 1000.0f / (2.0f * CONFIG_ESP_DEFAULT_CPU_FREQ_MHZ);
}

uint32_t step_ns() { return s_step_ns; }

void set_drive(int cap) {
    // Pad drive strength (IO_MUX), independent of the dedicated-GPIO routing.
    // 0 ~5 mA, 1 ~10 mA, 2 ~20 mA (default), 3 ~40 mA: weaker = slower edges,
    // less coupling into neighbouring jumper wires.
    for (int pin : {kPhi, kPhiBar, kDataIn, kLoadChip, kLoadChain, kScanId, kRstN, kClkI, kBypass})
        gpio_set_drive_capability((gpio_num_t)pin, (gpio_drive_cap_t)cap);
}

void reset_assert() { gpio_set_level((gpio_num_t)kRstN, 0); }

int rst_n_probe(bool pulldown) {
    const gpio_num_t pin = (gpio_num_t)kRstN;
    gpio_set_pull_mode(pin, pulldown ? GPIO_PULLDOWN_ONLY : GPIO_FLOATING);
    gpio_set_direction(pin, GPIO_MODE_INPUT);
    esp_rom_delay_us(200);                   // ~10 pF * 45 kOhm settles in a few us
    const int level = gpio_get_level(pin);
    gpio_set_level(pin, 0);
    gpio_set_direction(pin, GPIO_MODE_OUTPUT);
    gpio_set_pull_mode(pin, GPIO_PULLDOWN_ONLY); // keep the weak backup pull-down
    return level;
}

void park() {
    put(0);                                  // phi, phi_bar, data_in, loads, scan_id
    reset_assert();
    gpio_set_level((gpio_num_t)kClkI, 0);
    gpio_set_level((gpio_num_t)kBypass, 0);
}
void reset_release() { gpio_set_level((gpio_num_t)kRstN, 1); }
int slow_clk_level() { return gpio_get_level((gpio_num_t)kSlowClk); }
int data_out() { return sample_dout(); }

void IRAM_ATTR shift(const uint8_t *bits, int n) {
    for (int i = 0; i < n; i++)
        shift_bit(bits[i]);
    put_shift(s_state & ~DIN);
}

void IRAM_ATTR shift_sample(const uint8_t *bits_in, uint8_t *bits_out, int n) {
    // Sample BEFORE each shift: data_out shows the bit that is about to leave.
    for (int i = 0; i < n; i++) {
        bits_out[i] = (uint8_t)sample_dout();
        shift_bit(bits_in ? bits_in[i] : 0);
    }
    put_shift(s_state & ~DIN);
}

void IRAM_ATTR update() {
    put_raw(s_state | LDCHIP);
    spin(s_update_spin);
    put_raw(s_state & ~LDCHIP);
    spin(s_update_spin);
}

void IRAM_ATTR capture() {
    const uint32_t base = (s_state & ~(PHI | PHIB)) | LDCHAIN;
    const uint32_t states[] = {base, base | PHI, base, base | PHIB, base, base & ~LDCHAIN};
    for (uint32_t st : states) {
        put_raw(st);
        spin(s_capture_spin);
    }
}

static void set_scan_id(int level) { put(level ? (s_state | SID) : (s_state & ~SID)); }

void write(uint32_t addr, uint32_t data) {
    uint8_t frame[kChainLength];
    build_frame(frame, 1, 0, addr, data);
    const bool clock_target = (addr >> 18) == kGroupClk;
    if (clock_target)
        set_scan_id(0);
    shift(frame, kChainLength);
    update();
    settle();
    if (clock_target) {                 // config latch is open only while scan_id = 1
        set_scan_id(1);
        settle();
        set_scan_id(0);
    } else {
        set_scan_id(!(s_state & SID));  // one access per scan_id edge
    }
    settle();
}

bool read(uint32_t addr, uint32_t *data) {
    uint8_t frame[kChainLength], out[kChainLength];
    build_frame(frame, 0, 1, addr, 0);
    shift(frame, kChainLength);
    update();
    settle();
    if ((addr >> 18) != kGroupClk) {
        set_scan_id(!(s_state & SID));
        settle();
    }
    capture();
    shift_sample(frame, out, kChainLength);
    uint32_t v = 0;
    for (int i = 0; i < 32; i++)
        v |= (uint32_t)out[54 + i] << i;
    *data = v;
    return out[86] != 0;
}

void write_clk_config(uint32_t value) { write(kGroupClk << 18, value); }

bool read_clk_config(uint32_t *value) { return read(kGroupClk << 18, value); }

int detect_length(int max_length) {
    static uint8_t zeros[512];
    if (max_length > (int)sizeof zeros)
        max_length = sizeof zeros;
    shift(zeros, max_length);
    if (sample_dout() != 0)
        return -1;
    const uint8_t one = 1, zero = 0;
    shift(&one, 1);
    for (int pushed = 1; pushed <= max_length; pushed++) {
        if (sample_dout())
            return pushed;
        shift(&zero, 1);
    }
    return -1;
}

int integrity_errors() {
    uint8_t pat[kChainLength], inv[kChainLength], got[kChainLength];
    int bad = 0;
    auto run = [&](const char *name) {
        for (int i = 0; i < kChainLength; i++)
            inv[i] = !pat[i];
        shift(inv, kChainLength);                 // every latch flips next
        shift(pat, kChainLength);
        shift_sample(nullptr, got, kChainLength);
        if (memcmp(pat, got, kChainLength) != 0) {
            bad++;
            ESP_LOGW(TAG, "integrity FAIL: %s", name);
        }
    };
    for (int i = 0; i < kChainLength; i++) pat[i] = i & 1;
    run("alt 0101");
    for (int i = 0; i < kChainLength; i++) pat[i] = !(i & 1);
    run("alt 1010");
    memset(pat, 0, sizeof pat);
    run("all 0");
    memset(pat, 1, sizeof pat);
    run("all 1");
    for (int i = 0; i < kChainLength; i++) pat[i] = (i >> 1) & 1;
    run("pairs 0011");
    for (int k = 0; k < kChainLength; k++) {
        for (int i = 0; i < kChainLength; i++) pat[i] = i == k;
        run("walking 1");
        for (int i = 0; i < kChainLength; i++) pat[i] = i != k;
        run("walking 0");
    }
    uint32_t x = 598;                             // xorshift random patterns
    for (int t = 0; t < 20; t++) {
        for (int i = 0; i < kChainLength; i++) {
            x ^= x << 13; x ^= x >> 17; x ^= x << 5;
            pat[i] = x & 1;
        }
        run("random");
    }
    return bad;
}

static void pulses(uint32_t mask, int count) {
    for (int i = 0; i < count; i++) {
        put(s_state | mask);
        vTaskDelay(pdMS_TO_TICKS(2));
        put(s_state & ~mask);
        vTaskDelay(pdMS_TO_TICKS(2));
    }
    vTaskDelay(pdMS_TO_TICKS(30));
}

WiringResult wiring_pattern() {
    WiringResult r = {};
    reset_assert();
    put(0);
    vTaskDelay(pdMS_TO_TICKS(100));
    pulses(PHI, 1);
    pulses(PHIB, 2);
    pulses(DIN, 3);
    pulses(LDCHIP, 5);
    pulses(LDCHAIN, 6);

    static const uint8_t zeros[100] = {};
    shift(zeros, 100);
    for (int i = 0; i < 99; i++) {              // slow walk: 1 ms per shift
        const uint8_t bit = i < 4;
        shift(&bit, 1);
        vTaskDelay(pdMS_TO_TICKS(1));
    }
    vTaskDelay(pdMS_TO_TICKS(30));

    uint8_t in[99] = {1, 1, 1, 1}, out[99];
    shift_sample(in, out, 99);                  // fast pass, sampled
    r.marker_first = -1;
    for (int i = 0; i < 99; i++) {
        if (out[i] && r.marker_first < 0)
            r.marker_first = i;
        r.marker_ones += out[i];
    }
    vTaskDelay(pdMS_TO_TICKS(30));

    write_clk_config(0x13);
    r.clk_ready = read_clk_config(&r.clk_readback);
    r.clk_readback &= 0x1F;
    reset_release();
    const int64_t end = esp_timer_get_time() + 300000;
    int last = slow_clk_level();
    while (esp_timer_get_time() < end) {
        const int now = slow_clk_level();
        r.slow_clk_edges += now && !last;
        last = now;
    }
    reset_assert();
    return r;
}

}  // namespace chip
