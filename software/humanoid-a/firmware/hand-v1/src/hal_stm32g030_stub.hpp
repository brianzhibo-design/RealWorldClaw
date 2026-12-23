// STM32G030F6P6（TSSOP-20）板级 HAL 桩实现（仅用于主机端编译检查与接口对接）。
// 重要声明：本文件未链接 STM32CubeG0 / CMSIS，未用 arm-none-eabi 交叉编译，亦未在真片上运行。
#pragma once
#include <cstdint>

#include "hand_v1_core.hpp"

namespace hand_v1 {

struct Stm32G030PinConfig {
  uint8_t i2c1_scl_pin = board::PIN_I2C1_SCL_TSSOP20;  // PB6 (AF6)
  uint8_t i2c1_sda_pin = board::PIN_I2C1_SDA_TSSOP20;  // PB7 (AF6)
  uint8_t i2c1_slave_addr = board::HOST_I2C_ADDR;      // 0x40
  uint8_t i2c2_scl_pin = board::PIN_I2C2_SCL_TSSOP20;  // PA11 (AF6)
  uint8_t i2c2_sda_pin = board::PIN_I2C2_SDA_TSSOP20;  // PA12 (AF6)
  uint8_t ina219_addr = board::INA219_I2C_ADDR;        // 0x45
  uint8_t adc_vac_pin = board::PIN_ADC_VAC_TSSOP20;    // PA0 (ADC_IN0)
  uint8_t adc_ntc_pin = board::PIN_ADC_NTC_TSSOP20;    // PA1 (ADC_IN1)
  uint8_t pump_en_pin = board::PIN_PUMP_EN_TSSOP20;    // PA2 (TIM2_CH3)
  uint8_t valve_en_pin = board::PIN_VALVE_EN_TSSOP20;  // PA3 (GPIO, NO valve)
};

class HalStm32G030Stub : public HandV1Hal {
 public:
  // 上板移植入口：配置 RCC、GPIOA/B、I2C1 从机 0x40、I2C2 主机 AF6、ADC1 CH0/1、TIM2_CH3、IWDG
  bool init();

  uint32_t millis() override;
  uint16_t read_adc_vac() override;
  uint16_t read_adc_ntc() override;
  bool read_ina219_raw(int16_t& shunt_reg, uint16_t& bus_reg) override;
  void set_pump_pwm(uint8_t duty_pct) override;
  void set_valve_seal(bool seal) override;
  void watchdog_kick() override;

  const Stm32G030PinConfig& config() const { return cfg_; }
  bool initialized() const { return initialized_; }
  uint8_t last_pump_duty() const { return pump_duty_; }
  bool last_valve_seal() const { return valve_seal_; }
  uint32_t wdt_kicks() const { return wdt_kicks_; }

 private:
  Stm32G030PinConfig cfg_{};
  bool initialized_ = false;
  uint32_t tick_ms_ = 0;
  uint8_t pump_duty_ = 0;
  bool valve_seal_ = false;
  uint32_t wdt_kicks_ = 0;
};

}  // namespace hand_v1
