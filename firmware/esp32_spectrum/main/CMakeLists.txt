idf_component_register(
    SRCS "main.cpp" "audio_in.cpp" "chip_scan.cpp" "fft_ref.cpp" "lcd.cpp" "spectrum.cpp"
    INCLUDE_DIRS "."
    PRIV_REQUIRES esp_driver_i2s esp_driver_spi esp_driver_gpio esp_driver_pcnt esp_driver_uart esp_lcd esp_timer)
