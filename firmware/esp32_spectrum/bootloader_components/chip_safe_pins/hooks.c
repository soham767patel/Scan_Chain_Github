// Second-stage bootloader hook: drive every ECE598-facing output low within
// a few ms of any reset, long before app_main.
//
// The chip's pads are not fail-safe and its rst_n pad has an on-die pull-up,
// so an undriven rst_n takes the chip out of reset. Without a board pull-down
// the only undriven windows left are the ROM boot (before this hook) and
// esptool flashing. The internal pull-down on rst_n (~45 kOhm) is a weak
// backup only: it may not beat the on-die pull-up. A 4.7 kOhm resistor is
// still the real fix (see WIRING.md).
#include <stdint.h>

#include "esp_rom_gpio.h"
#include "hal/gpio_ll.h"
#include "soc/gpio_sig_map.h"
#include "soc/gpio_struct.h"

// phi, phi_bar, data_in, load_chip, load_chain, scan_id, rst_n, clk_i, bypass_i
static const uint32_t kChipOutputs[] = {15, 16, 17, 18, 1, 2, 7, 21, 40};
#define RST_N_GPIO 7

// Tells the linker to keep this file (the hooks are weak symbols).
void bootloader_hooks_include(void) {}

void bootloader_before_init(void) {
    for (unsigned i = 0; i < sizeof kChipOutputs / sizeof kChipOutputs[0]; i++) {
        const uint32_t pin = kChipOutputs[i];
        gpio_ll_set_level(&GPIO, pin, 0);              // level first: no high glitch
        esp_rom_gpio_pad_select_gpio(pin);
        esp_rom_gpio_connect_out_signal(pin, SIG_GPIO_OUT_IDX, false, false);
        gpio_ll_output_enable(&GPIO, pin);
    }
    gpio_ll_pullup_dis(&GPIO, RST_N_GPIO);
    gpio_ll_pulldown_en(&GPIO, RST_N_GPIO);
}
