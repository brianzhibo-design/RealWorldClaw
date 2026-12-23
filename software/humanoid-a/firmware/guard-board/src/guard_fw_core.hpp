// RWC-H1A 感知板（RP2040）参考固件核心（硬件无关 C++17）。
// 仅在电脑端仿真测试，尚未在真实 RP2040 芯片或实体传感器上验证。
#pragma once
#include <cstddef>
#include <cstdint>

#include "guard_board_pins.hpp"

namespace guard_fw {

struct ZoneFrame {
  uint16_t dist_mm[board::N_ZONES] = {0};     // 4×4 测距结果 (mm)
  uint8_t status[board::N_ZONES] = {0};       // VL53L5CX 目标状态（5 或 9 为有效，见 ST UM2884）
};

// 硬件抽象接口：RP2040 板级桩在 hal_rp2040_stub.{hpp,cpp}，主机测试可注入假硬件与时序断言。
struct GuardHal {
  virtual ~GuardHal() = default;
  virtual uint32_t millis() = 0;

  // 电源轨与防倒灌总线控制（必须先释放总线引脚再关电源，关断保持 >= 300 ms，两路开启错开 >= 1 ms）
  virtual void set_edge_bus_enabled(bool enabled) = 0;
  virtual void set_collar_bus_enabled(bool enabled) = 0;
  virtual void set_edge_power(bool on) = 0;      // GPIO10 EN_EDGE_N (低=开)
  virtual void set_collar_power(bool on) = 0;    // GPIO9  EN_COLLAR_N (低=开)
  virtual void set_edge_mux_reset(bool in_reset) = 0;  // GPIO8 MUX_RST_N (低=复位)
  virtual void set_collar_drive_ma(uint8_t ma) = 0;    // 启动广播写 12 mA，运行态 4 mA
  virtual void set_status_led(bool on) = 0;      // GPIO25 LED_STAT

  // 边沿总线：U4 TCA9548A (0x70) + 8× VL53L4CD (0x29)
  virtual bool select_edge_mux(uint8_t mask) = 0;
  virtual bool vl53l4cd_init(uint8_t ch) = 0;
  virtual bool vl53l4cd_read_mm(uint8_t ch, uint16_t& dist_mm, bool& valid) = 0;

  // 领圈前后半环 PIO I²C：U201 TCA9548A (0x71) + 6× VL53L5CX (0x29)
  virtual bool select_collar_mux(uint8_t half, uint8_t mask) = 0;
  // 启动广播写 86,016 B 固件（half=0 前半、half=1 后半，均在 0x3F 六通道齐开 + 12 mA 驱动下执行）
  virtual bool vl53l5cx_broadcast_fw(uint8_t half, uint32_t fw_bytes) = 0;
  // 广播写完后逐只单通道核对固件存活并停留在待机态
  virtual bool vl53l5cx_verify_sensor(uint8_t half, uint8_t ch) = 0;
  // 严格非重叠交替测距控制：同一时刻绝不允许前半与后半同时处于测距态
  virtual bool vl53l5cx_start_ranging(uint8_t half, uint8_t ch) = 0;
  virtual bool vl53l5cx_stop_ranging(uint8_t half, uint8_t ch) = 0;
  virtual bool vl53l5cx_data_ready(uint8_t half, uint8_t ch) = 0;
  virtual bool vl53l5cx_read_zones(uint8_t half, uint8_t ch, ZoneFrame& out) = 0;

  // 4 路防撞圈 ADC（GPIO26–29，12 位 0..4095）
  virtual uint16_t read_bumper_adc(uint8_t ch) = 0;
  virtual void watchdog_kick() = 0;
};

// 纯函数工具（CRC-16/CCITT-FALSE 与底盘外形几何，1:1 对齐 h-core/proto.cpp 与 rwc_h1a/sim/world.py）
uint16_t crc16_ccitt_false(const uint8_t* data, size_t n);
float base_outline_gap(float x, float y);
bool base_sweep_travel(float cx, float cy, float ux, float uy, float& out_t);
void project_collar_zone(uint8_t sensor_idx, uint8_t row, uint8_t col, uint16_t dist_mm,
                         float& out_x, float& out_y, float& out_z);
bool point_filtered_out(float x, float y, float z, uint8_t arm_mask);

enum class BootPhase : uint8_t {
  Off,
  EdgePowerWait,
  CollarPowerWait,
  CollarBroadcastBoot,
  Running,
  EdgeResetHold,
  CollarResetHold,
};

enum class BumperState : uint8_t { Normal, PressedOrOpen, ShortFault };
BumperState classify_bumper_adc(uint16_t adc_raw);

class GuardFwCore {
 public:
  explicit GuardFwCore(GuardHal& hal, bool collar_fitted = true);

  // 每周期调用一次（建议 10 ms / 100 Hz；启动阶段同样每 1–10 ms 推进状态机）
  void tick();

  // 主动请求单路电源轨复位（严格执行：先释放总线 -> 关电 -> 保持 >= 300 ms -> 重启）
  void request_edge_rail_reset();
  void request_collar_rail_reset();

  // 腰口 I²C0 从机（0x30）接口：begin_read 时锁存原子 32 字节快照，确保读出帧内完全一致
  void i2c_slave_begin_read();
  bool i2c_slave_read(uint8_t reg_offset, uint8_t* out, size_t len) const;
  bool i2c_slave_write(uint8_t reg_offset, uint8_t val);

  // 状态查询（主机单元测试与诊断）
  BootPhase boot_phase() const { return boot_; }
  bool collar_ranging_half(uint8_t half) const { return half < 2 && half_ranging_[half]; }
  uint8_t arm_mask() const { return arm_mask_; }
  uint8_t current_seq() const { return seq_; }
  uint8_t current_status() const { return status_; }
  uint8_t current_fault() const { return fault_; }
  uint8_t current_edge() const { return edge_bits_; }
  uint8_t current_bump() const { return bump_bits_; }
  uint8_t current_near() const { return near_unit_; }
  uint16_t current_hard() const { return hard_mask_; }
  bool edge_power_on() const { return edge_pwr_; }
  bool collar_power_on() const { return collar_pwr_; }

 private:
  void poll_bumpers();
  void poll_edges(uint32_t now);
  bool init_edge_sensors();
  bool boot_collar_broadcast();
  void stop_collar_half(uint8_t half);
  void start_collar_half(uint8_t half, uint32_t now);
  void step_collar_alternating(uint32_t now);
  void recompute_free_map();
  void rebuild_snapshot(bool bump_seq);

  GuardHal& hal_;
  bool collar_fitted_ = true;
  BootPhase boot_ = BootPhase::Off;
  uint32_t phase_t_ = 0;
  bool edge_pwr_ = false;
  bool collar_pwr_ = false;
  bool edge_ok_ = false;
  bool bump_ok_ = false;
  bool range_ok_ = false;
  bool ready_ = false;

  uint8_t edge_sensor_ok_ = 0;         // bit 0..7
  bool collar_sensor_ok_[board::N_COLLAR] = {false};
  uint32_t last_edge_poll_ms_ = 0;
  bool edge_polled_ = false;

  // 严格交替的半环测距状态
  bool half_ranging_[2] = {false, false};
  uint8_t active_half_ = 0;            // 0 = 前半环，1 = 后半环
  uint32_t half_start_ms_ = 0;
  ZoneFrame zone_cache_[board::N_COLLAR];
  bool zone_valid_[board::N_COLLAR] = {false};

  // 32 字节寄存器块数据 + 双缓冲快照
  uint8_t status_ = 0;
  uint8_t fault_ = 0;
  uint8_t seq_ = 0;
  uint8_t edge_bits_ = 0xFF;           // 启动未就绪前默认全悬空（安全）
  uint8_t bump_bits_ = 0x0F;           // 启动未就绪前默认全触发（安全）
  uint8_t free_[16] = {255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255};
  uint8_t free_ccw_ = board::GUARD_CLEAR;
  uint8_t free_cw_ = board::GUARD_CLEAR;
  uint16_t hard_mask_ = 0;
  uint8_t near_unit_ = board::GUARD_CLEAR;
  uint8_t arm_mask_ = 0;

  uint8_t live_block_[board::REG_BLOCK_LEN] = {0};
  uint8_t latched_block_[board::REG_BLOCK_LEN] = {0};
};

}  // namespace guard_fw
