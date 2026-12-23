// STM32G030F6P6（TSSOP-20）板级 HAL 桩实现（主机端可编译骨架）。
// 重要声明：尚未接入 STM32CubeG0 LL/HAL 驱动，未在真实 STM32G030 芯片上验证；
// 上板移植须逐项替换下列外设读写，并实测 I2C1 0x40 时钟延展、I2C2 AF6 引脚复用（SYSCFG_CFGR1 PA11/PA12 重映射）与泵启动浪涌。
#include "hal_stm32g030_stub.hpp"

namespace hand_v1 {

bool HalStm32G030Stub::init() {
  // 真实板级初始化顺序（ST DS12991 + RM0454）：
  // 1. GPIOA/GPIOB 时钟使能；先将 PA2 (PUMP_EN) 与 PA3 (VALVE_EN) 置低，保证复位期间停泵且常开阀通大气泄压。
  // 2. 配置 PB6/PB7 为 AF6 开漏 I2C1 从机（7 位地址 0x40，400 kHz）。
  // 3. 配置 SYSCFG_CFGR1 PA11_RMP/PA12_RMP（TSSOP-20 封装 PA11[PA9]/PA12[PA10] 复用），
  //    并将 PA11/PA12 设为 AF6 开漏 I2C2 主机，向本地 INA219 (0x45) 写 reg 0x00 = 0x399F。
  // 4. 配置 PA0 (ADC_IN0, XGZP6847A) 与 PA1 (ADC_IN1, NTC) 为模拟输入，执行 ADC1 内部校准。
  // 5. 配置 TIM2_CH3 (PA2) PWM 输出（初值 CCR3 = 0）并启动 IWDG 独立看门狗。
  pump_duty_ = 0;
  valve_seal_ = false;
  initialized_ = true;
  return true;
}

uint32_t HalStm32G030Stub::millis() {
  return tick_ms_;
}

uint16_t HalStm32G030Stub::read_adc_vac() {
  // 桩值：返回 0（触发失效安全传感器故障，防止误将桩实现当作有效硬件读数）
  return 0;
}

uint16_t HalStm32G030Stub::read_adc_ntc() {
  // 桩值：返回 0（触发失效安全传感器故障，防止误将桩实现当作有效硬件读数）
  return 0;
}

bool HalStm32G030Stub::read_ina219_raw(int16_t& shunt_reg, uint16_t& bus_reg) {
  // 桩实现：未接硬件时返回 false（NACK），触发失效安全停泵泄压
  shunt_reg = 0;
  bus_reg = 0;
  return false;
}

void HalStm32G030Stub::set_pump_pwm(uint8_t duty_pct) {
  pump_duty_ = duty_pct > 100 ? 100 : duty_pct;
}

void HalStm32G030Stub::set_valve_seal(bool seal) {
  valve_seal_ = seal;
}

void HalStm32G030Stub::watchdog_kick() {
  ++wdt_kicks_;
}

}  // namespace hand_v1
