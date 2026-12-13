// 面部屏固件入口：ST7789 屏 + LVGL + USB 虚拟串口（产品名 "RWC Face"，树莓派上是 /dev/rwc-face）。
// 引脚（微雪 ESP32-S3-Touch-LCD-2.8 维基）：SCLK 40、MOSI 45、CS 42、DC 41、RST 39、背光 5。触摸（CST328）暂不用。
// 屏原生 240×320 竖屏；在头里横装，这里让屏控制器自己转成 320×240（交换 XY + 镜像），LVGL 直接按横屏画。
// 转哪个方向、要不要镜像，首台对着实物核对（PR-001 附录 C）：画面倒了改 MIRROR_X / MIRROR_Y。
#include "driver/spi_master.h"
#include "esp_lcd_panel_io.h"
#include "esp_lcd_panel_ops.h"
#include "esp_lcd_panel_st7789.h"
#include "esp_lvgl_port.h"
#include "face_proto.hpp"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "nvs_flash.h"
#include "tinyusb.h"
#include "tusb.h"
#include "tusb_cdc_acm.h"
#include "view_lvgl.hpp"

namespace {
constexpr int W = 320, H = 240;          // 逻辑分辨率（横屏）
constexpr bool MIRROR_X = true, MIRROR_Y = false;
LvglView g_view;

void lcd_init() {
  spi_bus_config_t bus = {};
  bus.sclk_io_num = 40;
  bus.mosi_io_num = 45;
  bus.miso_io_num = -1;
  bus.quadwp_io_num = -1;
  bus.quadhd_io_num = -1;
  bus.max_transfer_sz = W * 40 * 2;
  ESP_ERROR_CHECK(spi_bus_initialize(SPI2_HOST, &bus, SPI_DMA_CH_AUTO));
  esp_lcd_panel_io_handle_t io = nullptr;
  esp_lcd_panel_io_spi_config_t ioc = {};
  ioc.dc_gpio_num = 41;
  ioc.cs_gpio_num = 42;
  ioc.pclk_hz = 40 * 1000 * 1000;
  ioc.lcd_cmd_bits = 8;
  ioc.lcd_param_bits = 8;
  ioc.spi_mode = 0;
  ioc.trans_queue_depth = 10;
  ESP_ERROR_CHECK(esp_lcd_new_panel_io_spi(reinterpret_cast<esp_lcd_spi_bus_handle_t>(SPI2_HOST), &ioc, &io));
  esp_lcd_panel_handle_t panel = nullptr;
  esp_lcd_panel_dev_config_t pc = {};
  pc.reset_gpio_num = 39;
  pc.rgb_ele_order = LCD_RGB_ELEMENT_ORDER_RGB;
  pc.bits_per_pixel = 16;
  ESP_ERROR_CHECK(esp_lcd_new_panel_st7789(io, &pc, &panel));
  ESP_ERROR_CHECK(esp_lcd_panel_reset(panel));
  ESP_ERROR_CHECK(esp_lcd_panel_init(panel));
  ESP_ERROR_CHECK(esp_lcd_panel_invert_color(panel, true));   // IPS 屏一般要反色；颜色不对先改这里
  ESP_ERROR_CHECK(esp_lcd_panel_swap_xy(panel, true));
  ESP_ERROR_CHECK(esp_lcd_panel_mirror(panel, MIRROR_X, MIRROR_Y));
  ESP_ERROR_CHECK(esp_lcd_panel_disp_on_off(panel, true));
  const lvgl_port_cfg_t lc = ESP_LVGL_PORT_INIT_CONFIG();
  ESP_ERROR_CHECK(lvgl_port_init(&lc));
  lvgl_port_display_cfg_t dc = {};
  dc.io_handle = io;
  dc.panel_handle = panel;
  dc.buffer_size = W * 40;
  dc.double_buffer = true;
  dc.hres = W;
  dc.vres = H;
  dc.monochrome = false;
  dc.rotation.swap_xy = true;                // 和上面直接设的一致：不管端口库初始化时会不会再设一遍，结果都一样
  dc.rotation.mirror_x = MIRROR_X;
  dc.rotation.mirror_y = MIRROR_Y;
  dc.color_format = LV_COLOR_FORMAT_RGB565;
  dc.flags.buff_dma = true;
  dc.flags.swap_bytes = true;
  lvgl_port_add_disp(&dc);
}

void usb_write(const char* s, size_t n) {
  if (!tud_cdc_n_connected(0)) return;
  for (int tries = 0; n && tries < 20; ++tries) {
    uint32_t k = tud_cdc_n_write(0, s, static_cast<uint32_t>(n));
    tud_cdc_n_write_flush(0);
    s += k;
    n -= k;
    if (n) vTaskDelay(1);
  }
}

void usb_task(void*) {
  static face::Proto proto(g_view);
  static uint8_t buf[256];
  for (;;) {
    uint32_t n = tud_cdc_n_available(0) ? tud_cdc_n_read(0, buf, sizeof(buf)) : 0;
    if (n) proto.feed(buf, n, usb_write);
    else vTaskDelay(pdMS_TO_TICKS(5));
  }
}
}  // namespace

extern "C" void app_main(void) {
  esp_err_t e = nvs_flash_init();
  if (e == ESP_ERR_NVS_NO_FREE_PAGES || e == ESP_ERR_NVS_NEW_VERSION_FOUND) {
    nvs_flash_erase();
    nvs_flash_init();
  }
  lcd_init();
  g_view.begin();
  tinyusb_config_t tc = {};
  ESP_ERROR_CHECK(tinyusb_driver_install(&tc));
  tinyusb_config_cdcacm_t ac = {};
  ac.usb_dev = TINYUSB_USBDEV_0;
  ac.cdc_port = TINYUSB_CDC_ACM_0;
  ac.rx_unread_buf_sz = 256;
  ESP_ERROR_CHECK(tusb_cdc_acm_init(&ac));
  xTaskCreate(usb_task, "face_usb", 8192, nullptr, 5, nullptr);
}
