// 核心板硬件层（ESP-IDF 5.2 及以上）。未上板验证：首台按 PR-001 附录的点亮清单逐项核对。
#pragma once
#include "driver/i2c_master.h"
#include "esp_adc/adc_cali.h"
#include "esp_adc/adc_oneshot.h"
#include "freertos/FreeRTOS.h"
#include "hal.hpp"

class HalEsp32 : public rwc::Hal {
 public:
  void begin();
  uint32_t millis() override;
  uint64_t micros() override;
  size_t host_read(uint8_t* buf, size_t max) override;
  void host_write(const uint8_t* buf, size_t n) override;
  bool det(int port) override;
  bool read_id(int port, int index, uint8_t out[128]) override;
  void power_5v(int port, bool on) override;
  void power_12v(int port, bool on) override;
  bool efuse_fault(int port) override;
  void usb(int port, bool on) override;
  void set_sys_arm(bool on) override;
  void pulse_latch_rst() override;
  size_t bus_txrx(int bus, const uint8_t* tx, size_t n, uint8_t* rx, size_t rxmax, uint32_t timeout_us) override;
  bool i2c_read(int port, uint8_t addr, uint8_t reg, uint8_t* buf, size_t n) override;
  bool i2c_write(int port, uint8_t addr, uint8_t reg, const uint8_t* buf, size_t n) override;
  bool estop() override;
  bool confirm_button() override;
  float vbat() override;
  void led(uint8_t rgb) override;
  void watchdog_kick() override;

 private:
  // 单线（1-Wire）
  bool ow_reset(int pin);
  void ow_write_bit(int pin, bool b);
  bool ow_read_bit(int pin);
  void ow_write(int pin, uint8_t v);
  uint8_t ow_read(int pin);
  int ow_search(int pin, uint8_t roms[][8], int max);
  bool ow_read_mem(int pin, const uint8_t rom[8], uint8_t out[128]);
  // I²C
  i2c_master_dev_handle_t dev(uint8_t addr);
  bool mux(int ch);
  bool exp_write(uint8_t reg, uint8_t v);
  bool raw_read(uint8_t addr, uint8_t reg, uint8_t* buf, size_t n);
  bool raw_write(uint8_t addr, uint8_t reg, const uint8_t* buf, size_t n);

  i2c_master_bus_handle_t bus_ = nullptr;
  struct DevSlot { uint8_t addr; i2c_master_dev_handle_t h; };
  DevSlot devs_[12] = {};
  int ndev_ = 0;
  int mux_ch_ = -1;
  uint8_t out0_ = 0, out1_ = 0;
  uint8_t in1_ = 0xFF;
  uint32_t in1_ms_ = 0;
  bool in1_valid_ = false;
  int sel_bus_[2] = {-1, -1};
  adc_oneshot_unit_handle_t adc_ = nullptr;
  adc_cali_handle_t cali_ = nullptr;
  float vbat_ = 0;
  uint32_t vbat_ms_ = 0;
  portMUX_TYPE ow_lock_ = portMUX_INITIALIZER_UNLOCKED;
};
