#include "lcd.h"

#include <ctype.h>

#include "driver/gpio.h"
#include "driver/spi_master.h"
#include "esp_check.h"
#include "esp_heap_caps.h"
#include "esp_lcd_panel_io.h"
#include "esp_lcd_panel_ops.h"
#include "esp_lcd_panel_st7789.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "sdkconfig.h"

#include "font5x7.h"

namespace lcd {

namespace {

const char *TAG = "lcd";

// Panel geometry and RAM offsets, copied from Adafruit_ST7789::init() and
// setRotation() so a given rotation number looks the same as with Adafruit's
// Arduino library. The ST7789 has 240x320 of RAM; smaller glass sits at an
// offset inside it, and the offset depends on the scan direction.
struct Model {
    int w, h;                       // native portrait size
    int colstart, colstart2, rowstart, rowstart2;
};

#if CONFIG_SPECTRUM_LCD_240X240
constexpr Model kModel = {240, 240, 0, 0, 80, 0};
#elif CONFIG_SPECTRUM_LCD_170X320
constexpr Model kModel = {170, 320, 35, 35, 0, 0};
#elif CONFIG_SPECTRUM_LCD_135X240
constexpr Model kModel = {135, 240, 53, 52, 40, 40};
#else
constexpr Model kModel = {240, 320, 0, 0, 0, 0};
#endif

constexpr int kBufPixels = 320 * 16;   // DMA scratch: 10 KB

esp_lcd_panel_handle_t s_panel = nullptr;
SemaphoreHandle_t s_done = nullptr;
uint16_t *s_buf = nullptr;
int s_width = 0, s_height = 0;

bool IRAM_ATTR on_trans_done(esp_lcd_panel_io_handle_t, esp_lcd_panel_io_event_data_t *, void *) {
    BaseType_t woken = pdFALSE;
    xSemaphoreGiveFromISR(s_done, &woken);
    return woken == pdTRUE;
}

// The panel wants big-endian RGB565 and SPI sends bytes in memory order.
inline uint16_t wire(uint16_t color) { return (uint16_t)((color >> 8) | (color << 8)); }

// Sends s_buf to the window and waits, so s_buf can be reused at once.
void blit(int x, int y, int w, int h) {
    ESP_ERROR_CHECK(esp_lcd_panel_draw_bitmap(s_panel, x, y, x + w, y + h, s_buf));
    xSemaphoreTake(s_done, portMAX_DELAY);
}

const Glyph *find_glyph(char c) {
    c = (char)toupper((unsigned char)c);
    const Glyph *fallback = nullptr;
    for (const Glyph &g : kFont5x7) {
        if (g.c == c)
            return &g;
        if (g.c == '?')
            fallback = &g;
    }
    return fallback;
}

}  // namespace

void init() {
    const int rot = CONFIG_SPECTRUM_LCD_ROTATION;
    s_done = xSemaphoreCreateBinary();
    s_buf = (uint16_t *)heap_caps_malloc(kBufPixels * sizeof(uint16_t), MALLOC_CAP_DMA);
    assert(s_done && s_buf);

    spi_bus_config_t bus = {};
    bus.sclk_io_num = CONFIG_SPECTRUM_LCD_SCLK;
    bus.mosi_io_num = CONFIG_SPECTRUM_LCD_MOSI;
    bus.miso_io_num = -1;
    bus.quadwp_io_num = -1;
    bus.quadhd_io_num = -1;
    bus.max_transfer_sz = kBufPixels * sizeof(uint16_t);
    ESP_ERROR_CHECK(spi_bus_initialize(SPI2_HOST, &bus, SPI_DMA_CH_AUTO));

    esp_lcd_panel_io_spi_config_t io_cfg = {};
    io_cfg.cs_gpio_num = (gpio_num_t)CONFIG_SPECTRUM_LCD_CS;
    io_cfg.dc_gpio_num = (gpio_num_t)CONFIG_SPECTRUM_LCD_DC;
    io_cfg.spi_mode = 0;
    io_cfg.pclk_hz = CONFIG_SPECTRUM_LCD_PCLK_MHZ * 1000 * 1000;
    io_cfg.trans_queue_depth = 4;
    io_cfg.on_color_trans_done = on_trans_done;
    io_cfg.lcd_cmd_bits = 8;
    io_cfg.lcd_param_bits = 8;
    esp_lcd_panel_io_handle_t io = nullptr;
    ESP_ERROR_CHECK(esp_lcd_new_panel_io_spi((esp_lcd_spi_bus_handle_t)SPI2_HOST, &io_cfg, &io));

    esp_lcd_panel_dev_config_t panel_cfg = {};
    panel_cfg.reset_gpio_num = (gpio_num_t)CONFIG_SPECTRUM_LCD_RST;
    panel_cfg.rgb_ele_order = LCD_RGB_ELEMENT_ORDER_RGB;
    panel_cfg.bits_per_pixel = 16;
    ESP_ERROR_CHECK(esp_lcd_new_panel_st7789(io, &panel_cfg, &s_panel));
    ESP_ERROR_CHECK(esp_lcd_panel_reset(s_panel));
    ESP_ERROR_CHECK(esp_lcd_panel_init(s_panel));
    ESP_ERROR_CHECK(esp_lcd_panel_invert_color(s_panel, true));  // as Adafruit does

    // Adafruit rotation -> MADCTL bits and RAM offset.
    int xgap = 0, ygap = 0;
    switch (rot) {
    case 0:
        ESP_ERROR_CHECK(esp_lcd_panel_mirror(s_panel, true, true));
        xgap = kModel.colstart;
        ygap = kModel.rowstart;
        break;
    case 1:
        ESP_ERROR_CHECK(esp_lcd_panel_swap_xy(s_panel, true));
        ESP_ERROR_CHECK(esp_lcd_panel_mirror(s_panel, false, true));
        xgap = kModel.rowstart;
        ygap = kModel.colstart2;
        break;
    case 2:
        xgap = kModel.colstart2;
        ygap = kModel.rowstart2;
        break;
    default:
        ESP_ERROR_CHECK(esp_lcd_panel_swap_xy(s_panel, true));
        ESP_ERROR_CHECK(esp_lcd_panel_mirror(s_panel, true, false));
        xgap = kModel.rowstart2;
        ygap = kModel.colstart;
        break;
    }
    ESP_ERROR_CHECK(esp_lcd_panel_set_gap(s_panel, xgap, ygap));
    s_width = (rot & 1) ? kModel.h : kModel.w;
    s_height = (rot & 1) ? kModel.w : kModel.h;

    clear(kBlack);
    ESP_ERROR_CHECK(esp_lcd_panel_disp_on_off(s_panel, true));

    if (CONFIG_SPECTRUM_LCD_BL >= 0) {
        const gpio_num_t bl = (gpio_num_t)CONFIG_SPECTRUM_LCD_BL;
        gpio_reset_pin(bl);
        gpio_set_direction(bl, GPIO_MODE_OUTPUT);
        gpio_set_level(bl, 1);
    }
    ESP_LOGI(TAG, "ST7789 %dx%d, rotation %d, gap (%d,%d), %d MHz", s_width, s_height, rot,
             xgap, ygap, CONFIG_SPECTRUM_LCD_PCLK_MHZ);
}

int width() { return s_width; }
int height() { return s_height; }

void fill_rect(int x, int y, int w, int h, uint16_t color) {
    if (x < 0) { w += x; x = 0; }
    if (y < 0) { h += y; y = 0; }
    if (x + w > s_width) w = s_width - x;
    if (y + h > s_height) h = s_height - y;
    if (w <= 0 || h <= 0)
        return;

    int rows = kBufPixels / w;
    if (rows > h)
        rows = h;
    const uint16_t c = wire(color);
    for (int i = 0; i < rows * w; i++)
        s_buf[i] = c;
    for (int row = 0; row < h; row += rows) {
        const int n = (h - row < rows) ? h - row : rows;
        blit(x, y + row, w, n);
    }
}

void draw_text(int x, int y, const char *text, uint16_t fg, uint16_t bg, int scale) {
    const int cw = char_w(scale), ch = char_h(scale);
    const uint16_t f = wire(fg), b = wire(bg);
    for (; *text; text++, x += cw) {
        if (x + cw > s_width || y + ch > s_height)
            return;
        const Glyph *g = find_glyph(*text);
        for (int py = 0; py < ch; py++) {
            const int gy = py / scale;
            for (int px = 0; px < cw; px++) {
                const int gx = px / scale;
                const bool lit = gy < 7 && gx < 5 && g->rows[gy][gx] == '#';
                s_buf[py * cw + px] = lit ? f : b;
            }
        }
        blit(x, y, cw, ch);
    }
}

}  // namespace lcd
