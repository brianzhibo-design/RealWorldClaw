// RWC-H1A V1 吸盘手参考固件主机单元测试（C++17，-Wall -Wextra -Werror -Wshadow + ASan/UBSan）。
// 仅验证主机侧参考逻辑与 STM32G030 桩编译，不代表真片硬件实测。
#include <cmath>
#include <cstdio>
#include <cstring>
#include <limits>

#include "hal_stm32g030_stub.hpp"
#include "hand_v1_core.hpp"

namespace {
int checks = 0;
int fails = 0;

#define CHECK(cond, ...)                               \
  do {                                                 \
    ++checks;                                          \
    if (!(cond)) {                                     \
      ++fails;                                         \
      std::printf("FAIL %s:%d: ", __FILE__, __LINE__); \
      std::printf(__VA_ARGS__);                        \
      std::printf("\n");                               \
    }                                                  \
  } while (0)

using namespace hand_v1;
namespace B = hand_v1::board;
namespace R = hand_v1::board::reg;

// 辅助换算：物理量 -> 12 位 ADC / INA219 寄存器原始值
uint16_t vac_pa_to_adc(float pa) {
  const float v = B::VAC_V_MIN + ((pa - B::VAC_PA_MIN) / (B::VAC_PA_MAX - B::VAC_PA_MIN)) * (B::VAC_V_MAX - B::VAC_V_MIN);
  const float raw = v / (static_cast<float>(B::VDD_MV) / 1000.0f) * static_cast<float>(B::ADC_MAX);
  return static_cast<uint16_t>(std::lround(raw));
}

uint16_t temp_c_to_ntc_adc(float tc) {
  const float tk = tc + 273.15f;
  const float r_ntc = B::NTC_R0_OHM * std::exp(B::NTC_BETA_K * ((1.0f / tk) - (1.0f / B::NTC_T0_K)));
  const float raw = static_cast<float>(B::ADC_MAX) * r_ntc / (B::NTC_R_PULLUP_OHM + r_ntc);
  return static_cast<uint16_t>(std::lround(raw));
}

int16_t ma_to_ina_shunt(float ma) {
  return static_cast<int16_t>(std::lround(ma * B::INA219_SHUNT_OHM / 0.01f));
}

uint16_t mv_to_ina_bus(uint16_t mv) {
  return static_cast<uint16_t>(((mv / 4u) & 0x1FFFu) << 3);
}

struct FakeV1Hal : HandV1Hal {
  uint32_t now_ms = 0;
  uint16_t adc_vac = 0;
  uint16_t adc_ntc = 0;
  bool ina_ok = true;
  int16_t ina_shunt = 0;
  uint16_t ina_bus = 0;
  uint8_t pump_duty = 255;
  bool valve_seal = true;
  uint32_t kicks = 0;

  FakeV1Hal() {
    adc_vac = vac_pa_to_adc(0.0f);
    adc_ntc = temp_c_to_ntc_adc(25.0f);
    ina_shunt = ma_to_ina_shunt(0.0f);
    ina_bus = mv_to_ina_bus(12000);
  }

  uint32_t millis() override { return now_ms; }
  uint16_t read_adc_vac() override { return adc_vac; }
  uint16_t read_adc_ntc() override { return adc_ntc; }
  bool read_ina219_raw(int16_t& shunt_reg, uint16_t& bus_reg) override {
    if (!ina_ok) return false;
    shunt_reg = ina_shunt;
    bus_reg = ina_bus;
    return true;
  }
  void set_pump_pwm(uint8_t duty_pct) override { pump_duty = duty_pct; }
  void set_valve_seal(bool seal) override { valve_seal = seal; }
  void watchdog_kick() override { ++kicks; }
};

uint8_t read_u8(HandV1Core& c, uint8_t reg) {
  uint8_t v = 0;
  CHECK(c.i2c_read_reg(reg, &v, 1), "i2c_read_reg(0x%02x) 失败", reg);
  return v;
}

float read_f32(HandV1Core& c, uint8_t reg) {
  uint8_t b[4] = {0};
  CHECK(c.i2c_read_reg(reg, b, 4), "i2c_read_reg f32(0x%02x) 失败", reg);
  float v = 0.0f;
  std::memcpy(&v, b, 4);
  return v;
}

uint32_t read_u32(HandV1Core& c, uint8_t reg) {
  uint8_t b[4] = {0};
  CHECK(c.i2c_read_reg(reg, b, 4), "i2c_read_reg u32(0x%02x) 失败", reg);
  return static_cast<uint32_t>(b[0]) | (static_cast<uint32_t>(b[1]) << 8) |
         (static_cast<uint32_t>(b[2]) << 16) | (static_cast<uint32_t>(b[3]) << 24);
}

void write_u8(HandV1Core& c, uint8_t reg, uint8_t v) {
  CHECK(c.i2c_write_reg(reg, &v, 1), "i2c_write_reg(0x%02x) 失败", reg);
}

// 按 h-core core.cpp:1536-1539 相同顺序发起动作：0x21 -> 0x22.. -> 0x20 -> 0x3E
void invoke_grip(HandV1Core& c, uint8_t seq, float target_pa, float hold_s) {
  uint8_t args[8] = {0};
  std::memcpy(args, &target_pa, 4);
  std::memcpy(args + 4, &hold_s, 4);
  write_u8(c, R::ACT_SEQ, seq);
  CHECK(c.i2c_write_reg(R::ACT_ARGS, args, 8), "写 ACT_ARGS 失败");
  write_u8(c, R::ACT_INDEX, B::ACT_GRIP);
  write_u8(c, R::ACT_GO, 1);
}

void invoke_noarg(HandV1Core& c, uint8_t seq, uint8_t act_idx) {
  write_u8(c, R::ACT_SEQ, seq);
  write_u8(c, R::ACT_INDEX, act_idx);
  write_u8(c, R::ACT_GO, 1);
}

void step_ticks(FakeV1Hal& hal, HandV1Core& c, int n, bool feed_hb = true) {
  for (int i = 0; i < n; ++i) {
    hal.now_ms += 10;
    if (feed_hb && (hal.now_ms % 100 == 0)) {
      uint8_t one = 1;
      c.i2c_write_reg(R::HEARTBEAT, &one, 1);
    }
    c.tick();
  }
}

void test_board_constants_and_sensors() {
  // 1:1 锁定 hand-v1-board V1-draft-0.2 引脚与地址
  CHECK(B::HOST_I2C_ADDR == 0x40 && B::INA219_I2C_ADDR == 0x45, "I2C 地址锁定 0x40 / 0x45");
  CHECK(B::PIN_I2C1_SCL_TSSOP20 == 20 && B::PIN_I2C1_SDA_TSSOP20 == 1 && B::I2C1_AF == 6, "I2C1 PB6/PB7 引脚");
  CHECK(B::PIN_I2C2_SCL_TSSOP20 == 16 && B::PIN_I2C2_SDA_TSSOP20 == 17 && B::I2C2_AF == 6, "I2C2 PA11/PA12 AF6 引脚");
  CHECK(B::PIN_ADC_VAC_TSSOP20 == 7 && B::PIN_ADC_NTC_TSSOP20 == 8, "ADC PA0/PA1 引脚");
  CHECK(B::PIN_PUMP_EN_TSSOP20 == 9 && B::PIN_VALVE_EN_TSSOP20 == 10, "AO3400A PA2/PA3 引脚");

  // XGZP6847A (-100..0 kPa, 0.2..2.7 V) 换算与故障边界
  float pa = 0.0f;
  CHECK(adc_to_vacuum_pa(vac_pa_to_adc(0.0f), pa) && std::fabs(pa - 0.0f) < 150.0f, "XGZP6847A 0 kPa 换算（实得 %.1f）", pa);
  CHECK(adc_to_vacuum_pa(vac_pa_to_adc(-40000.0f), pa) && std::fabs(pa - (-40000.0f)) < 150.0f,
        "XGZP6847A -40 kPa 换算（实得 %.1f）", pa);
  CHECK(adc_to_vacuum_pa(vac_pa_to_adc(-100000.0f), pa) && std::fabs(pa - (-100000.0f)) < 150.0f,
        "XGZP6847A -100 kPa 换算（实得 %.1f）", pa);
  CHECK(!adc_to_vacuum_pa(50, pa), "XGZP6847A 对地短路 (< 0.10 V) 报错");
  CHECK(!adc_to_vacuum_pa(3950, pa), "XGZP6847A 开路/对电源短路 (> 3.00 V) 报错");

  // NTC 10k B=3950 + 10k 上拉（比率式分压）
  float tc = 0.0f;
  CHECK(adc_to_ntc_temp_c(temp_c_to_ntc_adc(25.0f), tc) && std::fabs(tc - 25.0f) < 0.2f, "NTC 25 °C（实得 %.2f）", tc);
  CHECK(adc_to_ntc_temp_c(temp_c_to_ntc_adc(60.0f), tc) && std::fabs(tc - 60.0f) < 0.3f, "NTC 60 °C（实得 %.2f）", tc);
  CHECK(adc_to_ntc_temp_c(temp_c_to_ntc_adc(55.0f), tc) && std::fabs(tc - 55.0f) < 0.3f, "NTC 55 °C（实得 %.2f）", tc);
  CHECK(!adc_to_ntc_temp_c(10, tc) && !adc_to_ntc_temp_c(4080, tc), "NTC 短路/开路报错");

  // INA219 (R7 = 0.1 Ω -> 0.1 mA/LSB, bus = 4 mV/LSB)
  CHECK(std::fabs(ina219_shunt_to_ma(ma_to_ina_shunt(900.0f)) - 900.0f) < 0.2f, "INA219 900 mA @ 0.1 Ω 解码");
  CHECK(ina219_bus_to_mv(mv_to_ina_bus(12000)) == 12000u, "INA219 12.000 V 总线解码");
}

void test_boot_failsafe_and_unarmed_reject() {
  FakeV1Hal hal;
  HandV1Core core(hal);
  CHECK(hal.pump_duty == 0 && !hal.valve_seal, "上电默认停泵且常开阀失电通大气泄压");
  CHECK(read_u8(core, R::MAGIC) == B::MAGIC_VALUE && read_u8(core, R::REGMAP_VER) == B::REGMAP_VERSION_VALUE &&
            read_u8(core, R::FW_VERSION) == B::FW_VERSION_VALUE,
        "版本与标识寄存器正确");
  CHECK(read_u8(core, R::ACT_STATE) == B::ACT_ST_IDLE, "上电 ACT_STATE=idle");
  step_ticks(hal, core, 2, false);
  // 未激活看门狗（主机尚未初始化）时拒绝 grip
  invoke_grip(core, 1, -40000.0f, 30.0f);
  CHECK(read_u8(core, R::ACT_STATE) == B::ACT_ST_FAILED && hal.pump_duty == 0 && !hal.valve_seal,
        "主机看门狗未激活前拒绝 grip 且保持安全断电");
}

void test_grip_hold_intermittent_repump_and_release() {
  FakeV1Hal hal;
  HandV1Core core(hal);
  write_u8(core, R::WDT_TIMEOUT, 50);  // 对齐 h-core attach_ready 写 50 (500 ms)
  step_ticks(hal, core, 1, true);
  CHECK((read_u8(core, R::STATUS) & B::ST_READY) != 0 && core.wdt_timeout_ms() == 500u, "看门狗 500 ms 激活且 READY");

  // 启动 grip(-40 kPa, hold_s=2.0)
  invoke_grip(core, 1, -40000.0f, 2.0f);
  CHECK(read_u8(core, R::ACT_STATE) == B::ACT_ST_RUNNING && hal.pump_duty == 100 && hal.valve_seal,
        "grip 启动后泵全速且常开阀通电封闭");

  // 压力抽到 -20 kPa 持续 300 ms 确认 holding，再抽到 -42 kPa 完成动作
  hal.adc_vac = vac_pa_to_adc(-20000.0f);
  hal.ina_shunt = ma_to_ina_shunt(450.0f);
  step_ticks(hal, core, 35, true);  // 350 ms >= 300 ms
  CHECK(core.holding() && std::fabs(read_f32(core, R::PROP_HOLDING) - 1.0f) < 0.01f, "持续 -20 kPa 300 ms 后 holding=1");
  CHECK(std::fabs(read_f32(core, R::PROP_CURRENT) - 450.0f) < 1.0f, "prop[4] pump_current=450 mA");
  CHECK(std::fabs(read_f32(core, R::DIAG_BUS_MV) - 12000.0f) < 5.0f, "诊断总线电压 12000 mV");

  hal.adc_vac = vac_pa_to_adc(-42000.0f);
  step_ticks(hal, core, 1, true);
  CHECK(read_u8(core, R::ACT_STATE) == B::ACT_ST_DONE && core.mode() == Mode::Holding && hal.pump_duty == 0 && hal.valve_seal,
        "达到 -40 kPa 目标后 ACT_STATE=done、停泵、保持阀闭合");
  CHECK(std::fabs(read_f32(core, R::PROP_PUMP_ON) - 0.0f) < 0.01f, "保压期间 pump_on=0");

  // 轻微漏气到 -34 kPa（超过 -40 + 5 = -35 kPa）：间歇补气开泵；回到 -41 kPa 后再次停泵
  hal.adc_vac = vac_pa_to_adc(-34000.0f);
  step_ticks(hal, core, 1, true);
  CHECK(hal.pump_duty == 100 && hal.valve_seal && core.mode() == Mode::Holding, "漏气超滞回带后自动间歇补气");
  hal.adc_vac = vac_pa_to_adc(-41000.0f);
  step_ticks(hal, core, 1, true);
  CHECK(hal.pump_duty == 0 && hal.valve_seal, "补气回目标后再次停泵");

  // 显式 release：立即停泵并常开阀失电泄压，气压回升至大气压后完成
  invoke_noarg(core, 2, B::ACT_RELEASE);
  CHECK(read_u8(core, R::ACT_STATE) == B::ACT_ST_RUNNING && hal.pump_duty == 0 && !hal.valve_seal,
        "release 立即停泵并失电泄压");
  hal.adc_vac = vac_pa_to_adc(-500.0f);
  step_ticks(hal, core, 1, true);
  CHECK(read_u8(core, R::ACT_STATE) == B::ACT_ST_DONE && core.mode() == Mode::Idle && !core.holding(),
        "泄压至大气压后 release 完成");

  // hold_s 超时自动释放（hold_s=1.0 s）
  invoke_grip(core, 3, -30000.0f, 1.0f);
  hal.adc_vac = vac_pa_to_adc(-32000.0f);
  step_ticks(hal, core, 35, true);
  CHECK(core.mode() == Mode::Holding && hal.valve_seal, "二次抓取进入保持态");
  step_ticks(hal, core, 105, true);  // 1.05 s > 1.0 s
  CHECK(core.mode() == Mode::Idle && hal.pump_duty == 0 && !hal.valve_seal && !core.holding(),
        "hold_s 到时自动停泵泄压释放");
}

void test_no_seal_seal_lost_and_control_stop() {
  FakeV1Hal hal;
  HandV1Core core(hal);
  write_u8(core, R::WDT_TIMEOUT, 50);
  step_ticks(hal, core, 1, true);

  // (a) no_seal: 2 s 未达 -15 kPa
  hal.adc_vac = vac_pa_to_adc(-5000.0f);
  invoke_grip(core, 1, -40000.0f, 10.0f);
  step_ticks(hal, core, 200, true);
  CHECK(read_u8(core, R::ACT_STATE) == B::ACT_ST_ABORTED && hal.pump_duty == 0 && !hal.valve_seal,
        "2 s 吸不住自动停泵泄压并置 aborted");
  CHECK((read_u8(core, R::STATUS) & B::ST_EVT) != 0, "no_seal 置位 STATUS.EVT");
  CHECK(read_u8(core, R::EVT_INDEX) == B::EVT_NO_SEAL && (read_u8(core, R::STATUS) & B::ST_EVT) == 0,
        "读 0x40 得 EVT_NO_SEAL(0) 并清零 STATUS.EVT");

  // (b) seal_lost: 保持中突然掉件（气压回到 -4 kPa）
  hal.adc_vac = vac_pa_to_adc(-42000.0f);
  invoke_grip(core, 2, -40000.0f, 30.0f);
  step_ticks(hal, core, 35, true);
  CHECK(core.mode() == Mode::Holding && core.holding(), "进入保持态");
  hal.adc_vac = vac_pa_to_adc(-4000.0f);
  step_ticks(hal, core, 1, true);
  CHECK(core.mode() == Mode::Idle && !core.holding() && hal.pump_duty == 0 && !hal.valve_seal,
        "保持期漏气掉件立即停泵泄压");
  CHECK((read_u8(core, R::STATUS) & B::ST_EVT) != 0 && read_u8(core, R::EVT_INDEX) == B::EVT_SEAL_LOST,
        "掉件上报 EVT_SEAL_LOST(1)");

  // (c) CONTROL = 0x02 (STOP / h-core safe_state) 与 ACT_STOP
  hal.adc_vac = vac_pa_to_adc(-25000.0f);
  invoke_grip(core, 3, -50000.0f, 30.0f);
  CHECK(hal.pump_duty == 100 && hal.valve_seal, "抓取运行中");
  write_u8(core, R::CONTROL, B::CTRL_STOP);
  CHECK(hal.pump_duty == 0 && !hal.valve_seal && read_u8(core, R::ACT_STATE) == B::ACT_ST_ABORTED,
        "CONTROL=0x02 立即停泵并常开阀泄压");
  invoke_noarg(core, 4, B::ACT_STOP);
  CHECK(read_u8(core, R::ACT_STATE) == B::ACT_ST_DONE && hal.pump_duty == 0 && !hal.valve_seal,
        "动作索引 2 (stop) 安全完成");
}

void test_watchdog_timeout_and_recovery() {
  FakeV1Hal hal;
  HandV1Core core(hal);
  write_u8(core, R::WDT_TIMEOUT, 0);  // 0 不得关闭看门狗，应回落默认 500 ms
  CHECK(core.wdt_timeout_ms() == 500u && read_u8(core, R::WDT_TIMEOUT) == 50, "WDT_TIMEOUT=0 钳位回 500 ms");
  step_ticks(hal, core, 1, true);

  hal.adc_vac = vac_pa_to_adc(-25000.0f);
  invoke_grip(core, 1, -45000.0f, 30.0f);
  CHECK(hal.pump_duty == 100 && hal.valve_seal, "抓取开始");

  // 停止喂狗 520 ms -> 看门狗超时切断
  step_ticks(hal, core, 52, false);
  CHECK((read_u8(core, R::STATUS) & (B::ST_FAULT | B::ST_WDT)) == (B::ST_FAULT | B::ST_WDT),
        "主机失联 500 ms 置位 STATUS.WDT 与 FAULT");
  CHECK((read_u8(core, R::FAULT_BITS) & B::FLT_WDT) != 0 && hal.pump_duty == 0 && !hal.valve_seal,
        "看门狗超时立即停泵并常开阀泄压");

  // 主机恢复心跳：清除 FLT_WDT，但绝不自动重启泵或阀
  uint32_t hb_before = read_u32(core, R::DIAG_HB_COUNT);
  write_u8(core, R::HEARTBEAT, 1);
  step_ticks(hal, core, 1, false);
  CHECK(read_u32(core, R::DIAG_HB_COUNT) == hb_before + 1 && read_u8(core, R::FAULT_BITS) == 0 &&
            hal.pump_duty == 0 && !hal.valve_seal,
        "恢复心跳后清 WDT 故障且不自动重启泵/阀");
}

void test_thermal_overcurrent_and_sensor_faults() {
  FakeV1Hal hal;
  HandV1Core core(hal);
  write_u8(core, R::WDT_TIMEOUT, 50);
  step_ticks(hal, core, 1, true);

  // (a) NTC 60 °C 硬切断 + 55 °C 滞回恢复 + 必须显式清故障
  hal.adc_vac = vac_pa_to_adc(-25000.0f);
  invoke_grip(core, 1, -45000.0f, 30.0f);
  hal.adc_ntc = temp_c_to_ntc_adc(60.5f);
  step_ticks(hal, core, 1, true);
  CHECK((read_u8(core, R::FAULT_BITS) & B::FLT_OVERTEMP) != 0 && hal.pump_duty == 0 && !hal.valve_seal,
        "NTC >= 60 °C 硬切断停泵并泄压");
  // 降温到 57 °C（高于 55 °C 滞回线）：清故障被拒
  hal.adc_ntc = temp_c_to_ntc_adc(57.0f);
  step_ticks(hal, core, 1, true);
  write_u8(core, R::CONTROL, B::CTRL_CLEAR_FAULT);
  CHECK((read_u8(core, R::FAULT_BITS) & B::FLT_OVERTEMP) != 0, "57 °C 未低于 55 °C 滞回线，拒绝清过温故障");
  // 降温到 54 °C 但未显式清故障：仍锁存且拒绝 grip
  hal.adc_ntc = temp_c_to_ntc_adc(54.0f);
  step_ticks(hal, core, 1, true);
  invoke_grip(core, 2, -40000.0f, 20.0f);
  CHECK(read_u8(core, R::ACT_STATE) == B::ACT_ST_FAILED && (read_u8(core, R::FAULT_BITS) & B::FLT_OVERTEMP) != 0,
        "未显式清过温故障前拒绝新 grip");
  // 显式 CTRL_CLEAR_FAULT 后恢复
  write_u8(core, R::CONTROL, B::CTRL_CLEAR_FAULT);
  CHECK(read_u8(core, R::FAULT_BITS) == 0 && (read_u8(core, R::STATUS) & B::ST_READY) != 0,
        "冷却 < 55 °C 并显式清故障后恢复 READY");

  // (b) INA219 过流锁存 (> 900 mA)
  invoke_grip(core, 3, -45000.0f, 30.0f);
  hal.ina_shunt = ma_to_ina_shunt(950.0f);
  step_ticks(hal, core, 1, true);
  CHECK((read_u8(core, R::FAULT_BITS) & B::FLT_OVERCURRENT) != 0 && hal.pump_duty == 0 && !hal.valve_seal,
        "INA219 > 900 mA 立即过流锁存停泵泄压");
  hal.ina_shunt = ma_to_ina_shunt(0.0f);
  step_ticks(hal, core, 1, true);
  write_u8(core, R::CONTROL, B::CTRL_CLEAR_FAULT);
  CHECK(read_u8(core, R::FAULT_BITS) == 0, "过流恢复并显式清故障");

  // (c) INA219 I2C2 NACK 与 12 V 欠压保护
  invoke_grip(core, 4, -45000.0f, 30.0f);
  hal.ina_ok = false;
  step_ticks(hal, core, 1, true);
  CHECK((read_u8(core, R::FAULT_BITS) & B::FLT_INA219) != 0 && hal.pump_duty == 0 && !hal.valve_seal,
        "动作期间 INA219 NACK 立即失效安全切断");
  hal.ina_ok = true;
  step_ticks(hal, core, 1, true);
  write_u8(core, R::CONTROL, B::CTRL_CLEAR_FAULT);
  CHECK(read_u8(core, R::FAULT_BITS) == 0, "INA219 恢复并清故障");

  invoke_grip(core, 5, -45000.0f, 30.0f);
  hal.ina_bus = mv_to_ina_bus(8500);
  step_ticks(hal, core, 1, true);
  CHECK((read_u8(core, R::FAULT_BITS) & B::FLT_BUS_UV) != 0 && hal.pump_duty == 0 && !hal.valve_seal,
        "12 V 母线欠压 < 9.0 V 立即切断");
  hal.ina_bus = mv_to_ina_bus(12000);
  step_ticks(hal, core, 1, true);
  write_u8(core, R::CONTROL, B::CTRL_CLEAR_FAULT);
  CHECK(read_u8(core, R::FAULT_BITS) == 0, "母线电压恢复并清故障");

  // (d) XGZP6847A / NTC 开路短路故障
  invoke_grip(core, 6, -45000.0f, 30.0f);
  hal.adc_vac = 20;  // 对地短路
  step_ticks(hal, core, 1, true);
  CHECK((read_u8(core, R::FAULT_BITS) & B::FLT_VAC_SENSOR) != 0 && hal.pump_duty == 0 && !hal.valve_seal,
        "XGZP6847A 短路故障立即切断");
  hal.adc_vac = vac_pa_to_adc(0.0f);
  hal.adc_ntc = 4090;  // NTC 开路
  step_ticks(hal, core, 1, true);
  CHECK((read_u8(core, R::FAULT_BITS) & B::FLT_NTC_SENSOR) != 0, "NTC 开路故障锁存");
  hal.adc_ntc = temp_c_to_ntc_adc(25.0f);
  step_ticks(hal, core, 1, true);
  write_u8(core, R::CONTROL, B::CTRL_CLEAR_FAULT);
  CHECK(read_u8(core, R::FAULT_BITS) == 0, "双传感器恢复后显式清故障");
}

void test_input_clamping_and_stm32_stub() {
  FakeV1Hal hal;
  HandV1Core core(hal);
  write_u8(core, R::WDT_TIMEOUT, 50);
  write_u8(core, R::PUMP_DUTY, 180);  // 钳位至 100
  CHECK(read_u8(core, R::PUMP_DUTY) == 100, "PUMP_DUTY > 100 钳位到 100");
  step_ticks(hal, core, 1, true);

  // 非有限数拒绝；越界目标钳位到 -70000 Pa
  invoke_grip(core, 1, std::numeric_limits<float>::quiet_NaN(), 10.0f);
  CHECK(read_u8(core, R::ACT_STATE) == B::ACT_ST_FAILED, "NaN 目标参数被拒");
  invoke_grip(core, 2, -95000.0f, 300.0f);
  CHECK(read_u8(core, R::ACT_STATE) == B::ACT_ST_RUNNING &&
            std::fabs(read_f32(core, R::DIAG_TARGET_PA) - B::LIMIT_VACUUM_MIN_PA) < 1.0f,
        "超下限目标钳位至 -70000 Pa");
  write_u8(core, R::CONTROL, B::CTRL_STOP);

  // STM32G030F6P6 桩实现：验证引脚配置、默认安全输出及与核心集成
  HalStm32G030Stub stub;
  CHECK(stub.init() && stub.initialized() && stub.last_pump_duty() == 0 && !stub.last_valve_seal(),
        "STM32G030 桩初始化保持停泵且常开阀失电");
  CHECK(stub.config().i2c1_slave_addr == 0x40 && stub.config().ina219_addr == 0x45 &&
            stub.config().pump_en_pin == 9 && stub.config().valve_en_pin == 10,
        "STM32G030 桩引脚表与 hand-v1-board V1-draft-0.2 一致");
  HandV1Core stub_core(stub);
  stub_core.tick();
  CHECK(stub.wdt_kicks() == 1 && stub.last_pump_duty() == 0 && !stub.last_valve_seal() &&
            (stub_core.fault_bits() & (B::FLT_VAC_SENSOR | B::FLT_NTC_SENSOR)) != 0,
        "桩默认读数触发传感器故障并锁定安全断电");
}

}  // namespace

int main() {
  test_board_constants_and_sensors();
  test_boot_failsafe_and_unarmed_reject();
  test_grip_hold_intermittent_repump_and_release();
  test_no_seal_seal_lost_and_control_stop();
  test_watchdog_timeout_and_recovery();
  test_thermal_overcurrent_and_sensor_faults();
  test_input_clamping_and_stm32_stub();
  std::printf("V1 吸盘手固件检查 %d 项，失败 %d 项\n", checks, fails);
  return fails ? 1 : 0;
}
