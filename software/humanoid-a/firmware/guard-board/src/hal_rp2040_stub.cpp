// RP2040（guard-board G-draft-0.1）板级 HAL 桩实现（主机端可编译骨架）。
// 重要声明：尚未接入 Raspberry Pi Pico SDK / ST VL53L5CX ULD / VL53L4CD ULD，未在真实 RP2040 硬件上验证；
// 上板移植时须逐项替换下列外设驱动，并用示波器实测 +3V3_C / +3V3_E 上升沿 (>= 12 V/ms)、470 mm W55 I²C 波形与 5 V 电流。
#include "hal_rp2040_stub.hpp"

namespace guard_fw {

bool HalRp2040Stub::init() {
  // 真实 RP2040 初始化顺序（guard-board/设计说明.md §2, §6）：
  // 1. GPIO9 (EN_COLLAR_N) / GPIO10 (EN_EDGE_N) 置高（关断 Q1/Q2）；GPIO8 (MUX_RST_N) 置低复位 U4。
  // 2. GPIO2/3 (EDGE) 与 GPIO4..7 (FRONT/REAR PIO I2C) 先保持输入高阻态（禁上拉），防止断电期经保护二极管倒灌。
  // 3. GPIO0/1 配为硬件 I2C0 从机（7 位地址 0x30，禁内部上拉，上拉在核心板 H），中断回调锁存 32 B 快照并受理 0x20 MASK。
  // 4. GPIO26–29 配为 ADC0–3（禁数字缓冲与上下拉）采样四段防撞圈分压；GPIO16/17 配 UART0 调试；GPIO25 配蓝灯输出。
  // 5. 启动硬件看门狗（watchdog_enable）。
  edge_power_ = false;
  collar_power_ = false;
  edge_bus_enabled_ = false;
  collar_bus_enabled_ = false;
  edge_mux_reset_ = true;
  collar_drive_ma_ = board::COLLAR_DRIVE_RUN_MA;
  status_led_ = false;
  initialized_ = true;
  return true;
}

uint32_t HalRp2040Stub::millis() { return now_ms_; }
void HalRp2040Stub::set_edge_bus_enabled(bool enabled) { edge_bus_enabled_ = enabled; }
void HalRp2040Stub::set_collar_bus_enabled(bool enabled) { collar_bus_enabled_ = enabled; }
void HalRp2040Stub::set_edge_power(bool on) { edge_power_ = on; }
void HalRp2040Stub::set_collar_power(bool on) { collar_power_ = on; }
void HalRp2040Stub::set_edge_mux_reset(bool in_reset) { edge_mux_reset_ = in_reset; }
void HalRp2040Stub::set_collar_drive_ma(uint8_t ma) { collar_drive_ma_ = ma; }
void HalRp2040Stub::set_status_led(bool on) { status_led_ = on; }

bool HalRp2040Stub::select_edge_mux(uint8_t) { return false; }
bool HalRp2040Stub::vl53l4cd_init(uint8_t) { return false; }
bool HalRp2040Stub::vl53l4cd_read_mm(uint8_t, uint16_t& dist_mm, bool& valid) {
  dist_mm = 0;
  valid = false;
  return false;
}

bool HalRp2040Stub::select_collar_mux(uint8_t, uint8_t) { return false; }
bool HalRp2040Stub::vl53l5cx_broadcast_fw(uint8_t, uint32_t) { return false; }
bool HalRp2040Stub::vl53l5cx_verify_sensor(uint8_t, uint8_t) { return false; }
bool HalRp2040Stub::vl53l5cx_start_ranging(uint8_t, uint8_t) { return false; }
bool HalRp2040Stub::vl53l5cx_stop_ranging(uint8_t, uint8_t) { return false; }
bool HalRp2040Stub::vl53l5cx_data_ready(uint8_t, uint8_t) { return false; }
bool HalRp2040Stub::vl53l5cx_read_zones(uint8_t, uint8_t, ZoneFrame&) { return false; }

uint16_t HalRp2040Stub::read_bumper_adc(uint8_t) {
  // 桩值：返回满量程 4095（等价防撞圈断线/按下 -> 保守停车）
  return board::ADC_MAX;
}

void HalRp2040Stub::watchdog_kick() { ++wdt_kicks_; }

}  // namespace guard_fw
