# Wiring — ESP32-S3-DevKitC-1 v1.0

All signals are 3.3 V. Every GPIO below can be changed in
`idf.py menuconfig` → *ECE598 spectrum demo*.

```
                ESP32-S3-DevKitC-1                   INMP441
              ┌──────────────────┐                 ┌─────────┐
              │ 3V3 ─────────────┼─────────────────┤ VDD     │
              │ GND ─────────────┼──────────┬──────┤ GND     │
              │                  │          └──────┤ L/R     │  (GND = left slot)
              │ GPIO4 ───────────┼─────────────────┤ SCK     │
              │ GPIO5 ───────────┼─────────────────┤ WS      │
              │ GPIO6 ───────────┼─────────────────┤ SD      │
              │                  │                 └─────────┘
              │                  │                 Adafruit ST7789
              │                  │                 ┌─────────┐
              │ 3V3 ─────────────┼─────────────────┤ Vin     │
              │ GND ─────────────┼─────────────────┤ GND     │
              │ GPIO12 ──────────┼─────────────────┤ SCK     │
              │ GPIO11 ──────────┼─────────────────┤ MOSI/SI │
              │ GPIO10 ──────────┼─────────────────┤ TFTCS   │
              │ GPIO9 ───────────┼─────────────────┤ DC      │
              │ GPIO8 ───────────┼─────────────────┤ RST     │
              │                  │        (open)   ┤ Lite    │  backlight on by default
              │                  │        (open)   ┤ MISO    │
              │                  │        (open)   ┤ SDCS    │
              └──────────────────┘                 └─────────┘
```

## INMP441 microphone

| INMP441 | ESP32-S3 |
|---|---|
| VDD | 3V3 |
| GND | GND |
| L/R | GND (left slot; tie to 3V3 and enable *L/R tied to 3V3* in menuconfig for right) |
| SCK | GPIO 4 |
| WS  | GPIO 5 |
| SD  | GPIO 6 |

## Adafruit ST7789 TFT

| Breakout | ESP32-S3 |
|---|---|
| Vin | 3V3 |
| GND | GND |
| SCK | GPIO 12 |
| MOSI (SI) | GPIO 11 |
| TFTCS | GPIO 10 |
| DC | GPIO 9 |
| RST | GPIO 8 |
| Lite | open (backlight on) |
| MISO, SDCS | open |

Pick your panel size in menuconfig → *Display* → *Panel* (default 2.0" 320x240).

## ECE598 chip (replaces the FT232H)

Disconnect the FT232H from the chip header first: never let both drive the
same nets. Scan-critical outputs are all in GPIO 0–31 so one register write
can move them together.

| Chip signal | Dir (ESP32) | GPIO | Was FT232H | Saleae |
|---|---|---|---|---|
| `scan_phi` | out | 15 | C2 | CH0 |
| `scan_phi_bar` | out | 16 | C3 | CH1 |
| `scan_data_in` | out | 17 | C4 | CH2 |
| `scan_data_out` | in | 13 | C5 | CH3 |
| `scan_load_chip` | out | 18 | C1 | CH4 |
| `scan_load_chain` | out | 1 | C0 | CH5 |
| `rst_n` | out | 7 | C6 | CH6 |
| `slow_clk_o` | in | 14 | D4 | CH7 |
| `scan_id` | out | 2 | C7 | — |
| `clk_i` | out | 21 | D0 | — |
| `bypass_i` | out | 40 | D3 | — |
| `halt` | in | 47 | D5 | — (optional: block 1 only, unused by the firmware) |
| GND | — | any G | GND | GND |

- VDDIO measured 3.3 V (2026-11-29), same as the ESP32's I/O: no level shifting.
- Put a 4.7 kΩ pull-down from `rst_n` to GND when you can. The chip's `rst_n`
  pad has an on-die pull-up, so an undriven pin takes the chip out of reset
  (seen on the Saleae as a 2.2 ms glitch with the FT232H). Without the
  resistor, the firmware narrows the window: a second-stage bootloader hook
  (`bootloader_components/chip_safe_pins`) drives every chip output low a few
  ms after any reset and enables the ESP32's internal ~45 kΩ pull-down on
  `rst_n` (a weak backup; it may not beat the on-die pull-up). `rst_n` is
  still undriven during the ROM boot and while esptool is flashing, so flash
  with the chip unpowered, or accept that the chip runs briefly.
- The pads are not fail-safe (main README, section 5). Standalone use:
  1. **Power-up:** ESP32 on USB first (every chip pin is driven low at boot),
     then VDDIO, then VCORE. The firmware starts the demo on its own once
     it detects the chip powered.
  2. **Power-down:** press the ESP32's **BOOT** button (or send `stop`). The
     screen shows "SAFE TO POWER OFF" with the chip parked (`rst_n` low, all
     pins low). Then VCORE off, VDDIO off, then USB.
- **Chip power detection:** the ESP32 briefly releases `rst_n` with its weak
  pull-down. The chip's on-die `rst_n` pull-up only works with **both**
  VDDIO and VCORE up (measured 2026-11-29: VDDIO alone reads 0), so nothing
  is ever driven high into a chip that is unpowered or half powered.

## Pins to avoid on this board

| GPIO | Why |
|---|---|
| 0, 3, 45, 46 | strapping pins, sampled at boot |
| 19, 20 | native USB D-/D+ |
| 43, 44 | UART0 (serial console) |
| 48 | onboard RGB LED (v1.0) |
| 35, 36, 37 | octal PSRAM on N8R8 / N16R8 modules |

Use the board's **UART** USB connector for `idf.py flash monitor`.
