idf_component_register(SRCS "nova.c" "orbit.c" "periph.c" INCLUDE_DIRS "." REQUIRES esp_driver_usb_serial_jtag esp_psram esp_driver_i2c esp_driver_spi esp_driver_uart esp_driver_gpio esp_driver_i2s esp_driver_ledc esp_timer esp_netif esp_event esp_lcd esp_hw_support lwip nvs_flash esp_wifi esp_http_client json)

# Keep per-pixel math in hardware on the S3.
set_source_files_properties("orbit.c" PROPERTIES COMPILE_OPTIONS "-O3;-fno-math-errno")
