idf_component_register(SRCS "prism.c" "panel.c" "../../../nova/firmware/main/orbit.c" INCLUDE_DIRS "." "../../../nova/firmware/main" REQUIRES esp_driver_usb_serial_jtag esp_psram esp_driver_spi esp_driver_uart esp_driver_gpio esp_timer esp_netif esp_event nvs_flash esp_wifi esp_http_client json)

# Keep per-pixel math in hardware on the S3.
set_source_files_properties("../../../nova/firmware/main/orbit.c" PROPERTIES COMPILE_OPTIONS "-O3;-fno-math-errno")
