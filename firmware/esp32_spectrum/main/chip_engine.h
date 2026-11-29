// FftEngine on the ECE598 chip: Group 9 (group selector 0) over the scan chain.
//
// Same register sequence as tests/test_joe_fft.py / tools/fft_frame_bench.py:
//   reset=0, start=0, point=log2(n)-3, stage=stages-1, reset=1,
//   n SRAM writes, start=1, poll done bit 0, n SRAM reads.
// Requires chip::init() on this core, the clock configured and rst_n released.
#pragma once

#include "chip_scan.h"
#include "esp_timer.h"
#include "fft_engine.h"

class ChipEngine final : public FftEngine {
public:
    static constexpr uint32_t kPoint = 0x600, kStart = 0x500, kReset = 0x480, kDone = 0x440,
                              kStage = 0x420;

    const char *name() const override { return "CHIP"; }

    bool run(uint32_t *data, int n, int stages) override {
        if (!fft_ref::valid_points(n) || stages < 1 || stages > fft_ref::log2_points(n))
            return false;
        chip::write(kReset, 0);
        chip::write(kStart, 0);
        chip::write(kPoint, (uint32_t)(fft_ref::log2_points(n) - 3));
        chip::write(kStage, (uint32_t)(stages - 1));
        chip::write(kReset, 1);
        for (int i = 0; i < n; i++)
            chip::write((uint32_t)i, data[i]);
        chip::write(kStart, 1);
        const int64_t deadline = esp_timer_get_time() + 100000;   // 100 ms
        for (;;) {
            uint32_t done = 0;
            if (chip::read(kDone, &done) && (done & 1))
                break;
            if (esp_timer_get_time() > deadline) {
                last_error_ = "done timeout";
                return false;
            }
        }
        for (int i = 0; i < n; i++) {
            if (!chip::read((uint32_t)i, &data[i])) {
                last_error_ = "SRAM read not ready";
                return false;
            }
        }
        return true;
    }

    const char *last_error() const { return last_error_; }

private:
    const char *last_error_ = "";
};
