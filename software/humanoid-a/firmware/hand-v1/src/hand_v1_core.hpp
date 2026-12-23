// RWC-H1A V1 吸盘手参考固件核心（硬件无关 C++17）。
// 仅在主机仿真测试，尚未在真实 STM32G030 芯片上编译或验证。
#pragma once
#include <cstddef>
#include <cstdint>

#include "hand_v1_board.hpp"

namespace hand_v1 {

// 硬件抽象接口：板级实现位于 hal_stm32g030_stub.{hpp,cpp}，主机测试可注入假外设。
struct HandV1Hal {
  virtual ~HandV1Hal() = default;
  virtual uint32_t millis() = 0;
  // 读取本地传感器（PA0 真空表压 ADC、PA1 泵体 NTC ADC，12 位 0..4095）
  virtual uint16_t read_adc_vac() = 0;
  virtual uint16_t read_adc_ntc() = 0;
  // 私有 I2C2 主机读取 U5 INA219 (0x45)：返回原始大端解包后的 16 位寄存器值（0x01 分流、0x02 总线）
  virtual bool read_ina219_raw(int16_t& shunt_reg, uint16_t& bus_reg) = 0;
  // 输出执行器：pump_duty_pct = 0..100（PA2 AO3400A）；valve_seal = true 通电封闭吸盘、false 失电通大气泄压（PA3 常开阀）
  virtual void set_pump_pwm(uint8_t duty_pct) = 0;
  virtual void set_valve_seal(bool seal) = 0;
  virtual void watchdog_kick() = 0;
};

// 纯函数传感器换算（供固件与单元测试共用）
bool adc_to_vacuum_pa(uint16_t adc_raw, float& out_pa);
bool adc_to_ntc_temp_c(uint16_t adc_raw, float& out_temp_c);
float ina219_shunt_to_ma(int16_t shunt_reg);
uint16_t ina219_bus_to_mv(uint16_t bus_reg);

enum class Mode : uint8_t { Idle, Gripping, Holding, Releasing };

class HandV1Core {
 public:
  explicit HandV1Core(HandV1Hal& hal);

  // 每周期（建议 10 ms / 100 Hz）调用一次：采样、安全保护、状态机推进、驱动输出与喂硬件看门狗
  void tick();

  // 主机 I2C1 (0x40) 从机寄存器访问（小端多字节，与 h-core/src/core.cpp 逐字节对齐）
  bool i2c_write_reg(uint8_t reg, const uint8_t* data, size_t len);
  bool i2c_read_reg(uint8_t reg, uint8_t* out, size_t len);

  // 状态查询（便于主机测试与诊断）
  Mode mode() const { return mode_; }
  uint8_t status_byte() const;
  uint8_t fault_bits() const { return faults_; }
  uint8_t act_state() const { return act_state_; }
  uint8_t pump_duty_applied() const { return pump_duty_applied_; }
  bool valve_sealed() const { return valve_sealed_; }
  bool holding() const { return holding_; }
  float vacuum_pa() const { return vacuum_pa_; }
  float temp_c() const { return temp_c_; }
  float current_ma() const { return current_ma_; }
  uint16_t bus_mv() const { return bus_mv_; }
  uint32_t heartbeat_count() const { return hb_count_; }
  uint32_t wdt_timeout_ms() const { return wdt_timeout_ms_; }
  bool wdt_armed() const { return wdt_armed_; }

 private:
  void apply_safe_off();
  void apply_outputs(uint8_t pump_duty, bool valve_seal);
  void latch_fault(uint8_t bit);
  void emit_event(uint8_t evt_index);
  void handle_control(uint8_t cmd, uint32_t now);
  void handle_act_go(uint32_t now);
  void try_clear_faults();
  bool read_single_reg_byte(uint8_t reg, uint8_t& out);

  HandV1Hal& hal_;
  Mode mode_ = Mode::Idle;
  uint8_t faults_ = 0;
  uint8_t act_index_ = 0;
  uint8_t act_seq_ = 0;
  uint8_t act_state_ = board::ACT_ST_IDLE;
  uint8_t act_args_raw_[28] = {0};
  uint8_t pump_duty_cmd_ = 100;
  uint8_t pump_duty_applied_ = 0;
  bool valve_sealed_ = false;
  bool pump_repump_ = false;

  // 事件锁存（STATUS.EVT + 0x40 读后清零）
  bool evt_pending_ = false;
  uint8_t evt_index_ = 0;

  // 看门狗与时基
  bool wdt_armed_ = false;
  uint32_t wdt_timeout_ms_ = board::WDT_DEFAULT_MS;
  uint32_t last_hb_ms_ = 0;
  uint32_t hb_count_ = 0;
  uint32_t uptime_ms_ = 0;

  // 动作计时与目标
  float target_pa_ = -40000.0f;
  uint32_t hold_limit_ms_ = 60000;
  uint32_t action_start_ms_ = 0;
  uint32_t hold_start_ms_ = 0;
  bool below_hold_thresh_ = false;
  uint32_t below_hold_since_ms_ = 0;
  bool holding_ = false;

  // 传感器最新值与健康标记
  float vacuum_pa_ = 0.0f;
  float temp_c_ = 25.0f;
  float current_ma_ = 0.0f;
  uint16_t bus_mv_ = 12000;
  bool vac_ok_ = false;
  bool ntc_ok_ = false;
  bool ina_ok_ = false;
  uint8_t ina_nack_streak_ = 0;
};

}  // namespace hand_v1
