// RP2040（guard-board G-draft-0.1）板级 HAL 桩实现（主机端可编译骨架）。
// 重要声明：未链接 Raspberry Pi Pico SDK，未用 arm-none-eabi 交叉编译，亦未在真实 RP2040 芯片上验证。
#pragma once
#include <cstdint>

#include "guard_fw_core.hpp"

namespace guard_fw {

struct Rp2040GuardPinMap {
  uint8_t waist_sda = board::PIN_WAIST_SDA;            // GPIO0 (I2C0 slave 0x30, 无本板上拉)
  uint8_t waist_scl = board::PIN_WAIST_SCL;            // GPIO1
  uint8_t waist_addr = board::WAIST_I2C_ADDR;          // 0x30
  uint8_t edge_sda = board::PIN_EDGE_SDA;              // GPIO2 (I2C1 master -> U4 0x70)
  uint8_t edge_scl = board::PIN_EDGE_SCL;              // GPIO3
  uint8_t edge_mux_rst_n = board::PIN_EDGE_MUX_RST_N;  // GPIO8 (低有效)
  uint8_t front_sda = board::PIN_FRONT_SDA;            // GPIO4 (PIO0 I2C -> U201 0x71)
  uint8_t front_scl = board::PIN_FRONT_SCL;            // GPIO5
  uint8_t rear_sda = board::PIN_REAR_SDA;              // GPIO6 (PIO1 I2C -> U201 0x71)
  uint8_t rear_scl = board::PIN_REAR_SCL;              // GPIO7
  uint8_t en_collar_n = board::PIN_EN_COLLAR_N;        // GPIO9  (低=开，复位保持高)
  uint8_t en_edge_n = board::PIN_EN_EDGE_N;            // GPIO10 (低=开，复位保持高)
  uint8_t dbg_tx = board::PIN_DBG_TX;                  // GPIO16 (UART0 TX)
  uint8_t dbg_rx = board::PIN_DBG_RX;                  // GPIO17 (UART0 RX)
  uint8_t led_stat = board::PIN_LED_STAT;              // GPIO25 (蓝灯 D3)
  uint8_t bump_adc[4] = {board::PIN_ADC_BUMP[0], board::PIN_ADC_BUMP[1],
                         board::PIN_ADC_BUMP[2], board::PIN_ADC_BUMP[3]};
};

class HalRp2040Stub : public GuardHal {
 public:
  bool init();

  uint32_t millis() override;
  void set_edge_bus_enabled(bool enabled) override;
  void set_collar_bus_enabled(bool enabled) override;
  void set_edge_power(bool on) override;
  void set_collar_power(bool on) override;
  void set_edge_mux_reset(bool in_reset) override;
  void set_collar_drive_ma(uint8_t ma) override;
  void set_status_led(bool on) override;

  bool select_edge_mux(uint8_t mask) override;
  bool vl53l4cd_init(uint8_t ch) override;
  bool vl53l4cd_read_mm(uint8_t ch, uint16_t& dist_mm, bool& valid) override;

  bool select_collar_mux(uint8_t half, uint8_t mask) override;
  bool vl53l5cx_broadcast_fw(uint8_t half, uint32_t fw_bytes) override;
  bool vl53l5cx_verify_sensor(uint8_t half, uint8_t ch) override;
  bool vl53l5cx_start_ranging(uint8_t half, uint8_t ch) override;
  bool vl53l5cx_stop_ranging(uint8_t half, uint8_t ch) override;
  bool vl53l5cx_data_ready(uint8_t half, uint8_t ch) override;
  bool vl53l5cx_read_zones(uint8_t half, uint8_t ch, ZoneFrame& out) override;

  uint16_t read_bumper_adc(uint8_t ch) override;
  void watchdog_kick() override;

  const Rp2040GuardPinMap& pins() const { return pins_; }
  bool initialized() const { return initialized_; }
  bool edge_power() const { return edge_power_; }
  bool collar_power() const { return collar_power_; }
  bool edge_bus_enabled() const { return edge_bus_enabled_; }
  bool collar_bus_enabled() const { return collar_bus_enabled_; }
  uint8_t collar_drive_ma() const { return collar_drive_ma_; }
  uint32_t wdt_kicks() const { return wdt_kicks_; }

 private:
  Rp2040GuardPinMap pins_{};
  bool initialized_ = false;
  uint32_t now_ms_ = 0;
  bool edge_power_ = false;
  bool collar_power_ = false;
  bool edge_bus_enabled_ = false;
  bool collar_bus_enabled_ = false;
  bool edge_mux_reset_ = true;
  uint8_t collar_drive_ma_ = board::COLLAR_DRIVE_RUN_MA;
  bool status_led_ = false;
  uint32_t wdt_kicks_ = 0;
};

}  // namespace guard_fw
