// Minimal ST7789 drawing on top of ESP-IDF's esp_lcd: solid rectangles and
// 5x7 text. No framebuffer: callers redraw only what changed.
#pragma once

#include <stdint.h>

namespace lcd {

// RGB565 from 8-bit components.
constexpr uint16_t rgb(uint8_t r, uint8_t g, uint8_t b) {
    return (uint16_t)(((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3));
}

constexpr uint16_t kBlack = rgb(0, 0, 0);
constexpr uint16_t kWhite = rgb(255, 255, 255);
constexpr uint16_t kGrey = rgb(110, 110, 110);
constexpr uint16_t kGreen = rgb(60, 220, 90);
constexpr uint16_t kRed = rgb(240, 60, 50);
constexpr uint16_t kYellow = rgb(240, 210, 40);

// Brings the panel up per the menuconfig settings and clears it to black.
void init();

// Logical size after rotation.
int width();
int height();

void fill_rect(int x, int y, int w, int h, uint16_t color);
inline void clear(uint16_t color) { fill_rect(0, 0, width(), height(), color); }

// Each character cell is 6*scale x 8*scale pixels, background filled.
constexpr int char_w(int scale) { return 6 * scale; }
constexpr int char_h(int scale) { return 8 * scale; }
void draw_text(int x, int y, const char *text, uint16_t fg, uint16_t bg, int scale);

}  // namespace lcd
