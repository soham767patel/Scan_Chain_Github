#include "audio_in.h"

#include <atomic>

#include "driver/i2s_std.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "sdkconfig.h"

namespace audio {

namespace {

const char *TAG = "audio";
constexpr int kBlock = 240;                    // samples per i2s_channel_read
#ifdef CONFIG_SPECTRUM_MIC_RIGHT                // Kconfig leaves "n" bools undefined
constexpr bool kRightSlot = true;
#else
constexpr bool kRightSlot = false;
#endif

i2s_chan_handle_t s_rx = nullptr;
int32_t s_ring[kRingSamples];
std::atomic<uint32_t> s_written{0};            // total samples written
portMUX_TYPE s_lock = portMUX_INITIALIZER_UNLOCKED;

void capture_task(void *) {
    static int32_t block[kBlock];
    for (;;) {
        size_t got = 0;
        if (i2s_channel_read(s_rx, block, sizeof block, &got, 1000) != ESP_OK) {
            ESP_LOGW(TAG, "I2S read timeout -- is the INMP441 wired?");
            continue;
        }
        const int n = (int)(got / sizeof(int32_t));
        uint32_t w = s_written.load(std::memory_order_relaxed);
        taskENTER_CRITICAL(&s_lock);
        for (int i = 0; i < n; i++)
            s_ring[(w + i) & (kRingSamples - 1)] = block[i];
        s_written.store(w + n, std::memory_order_release);
        taskEXIT_CRITICAL(&s_lock);
    }
}

}  // namespace

void start() {
    i2s_chan_config_t chan = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_0, I2S_ROLE_MASTER);
    ESP_ERROR_CHECK(i2s_new_channel(&chan, nullptr, &s_rx));

    // INMP441: 24-bit data, MSB first, in 32-bit Philips I2S slots.
    i2s_std_config_t cfg = {};
    cfg.clk_cfg = I2S_STD_CLK_DEFAULT_CONFIG(CONFIG_SPECTRUM_SAMPLE_RATE);
    cfg.slot_cfg = I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_32BIT, I2S_SLOT_MODE_MONO);
    cfg.slot_cfg.slot_mask = kRightSlot ? I2S_STD_SLOT_RIGHT : I2S_STD_SLOT_LEFT;
    cfg.gpio_cfg.mclk = GPIO_NUM_NC;
    cfg.gpio_cfg.bclk = (gpio_num_t)CONFIG_SPECTRUM_MIC_BCLK;
    cfg.gpio_cfg.ws = (gpio_num_t)CONFIG_SPECTRUM_MIC_WS;
    cfg.gpio_cfg.dout = GPIO_NUM_NC;
    cfg.gpio_cfg.din = (gpio_num_t)CONFIG_SPECTRUM_MIC_DIN;
    ESP_ERROR_CHECK(i2s_channel_init_std_mode(s_rx, &cfg));
    ESP_ERROR_CHECK(i2s_channel_enable(s_rx));

    xTaskCreatePinnedToCore(capture_task, "audio", 4096, nullptr, 10, nullptr, 0);
    ESP_LOGI(TAG, "INMP441 at %d Hz, %s slot", CONFIG_SPECTRUM_SAMPLE_RATE,
             kRightSlot ? "right" : "left");
}

uint32_t total_samples() { return s_written.load(std::memory_order_acquire); }

bool latest(float *dst, int n) {
    if (n > kRingSamples || total_samples() < (uint32_t)n)
        return false;
    constexpr float kScale = 1.0f / 2147483648.0f;
    taskENTER_CRITICAL(&s_lock);
    const uint32_t end = s_written.load(std::memory_order_relaxed);
    for (int i = 0; i < n; i++)
        dst[i] = (float)s_ring[(end - n + i) & (kRingSamples - 1)] * kScale;
    taskEXIT_CRITICAL(&s_lock);
    return true;
}

}  // namespace audio
