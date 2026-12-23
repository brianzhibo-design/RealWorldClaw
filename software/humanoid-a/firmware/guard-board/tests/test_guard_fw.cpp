// RWC-H1A 感知板（RP2040）参考固件单元测试 + 与真实 h-core/src/guard.cpp 端到端线协议验证。
// 仅验证主机侧参考实现，未在真实 RP2040 硬件或实体传感器上实测。
#include <cmath>
#include <cstdio>
#include <cstring>
#include <vector>

#include "guard.hpp"       // 真实 h-core 端解码器与停车规则（software/humanoid-a/firmware/h-core/src/guard.hpp）
#include "guard_fw_core.hpp"
#include "hal_rp2040_stub.hpp"
#include "proto.hpp"       // 真实 h-core CRC-16/CCITT-FALSE 对照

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

using namespace guard_fw;
namespace B = guard_fw::board;

uint16_t mv_to_adc(uint16_t mv) {
  return static_cast<uint16_t>((static_cast<uint32_t>(mv) * B::ADC_MAX + B::VDD_MV / 2u) / B::VDD_MV);
}

int popcount8(uint8_t m) {
  int c = 0;
  for (int i = 0; i < 8; ++i) c += (m >> i) & 1;
  return c;
}

struct FakeGuardHal : GuardHal {
  uint32_t now_ms = 0;
  bool edge_bus = false;
  bool collar_bus = false;
  bool edge_pwr = false;
  bool collar_pwr = false;
  bool edge_mux_rst = true;
  uint8_t collar_drive_ma = B::COLLAR_DRIVE_RUN_MA;
  bool led = false;

  // 时序与安全不变量追踪
  uint32_t edge_pwr_on_ms = 0;
  uint32_t collar_pwr_on_ms = 0;
  uint32_t edge_pwr_off_ms = 0;
  uint32_t collar_pwr_off_ms = 0;
  bool saw_backfeed_edge = false;
  bool saw_backfeed_collar = false;
  bool saw_overlap_ranging = false;
  bool saw_runtime_multi_mux = false;
  bool saw_low_drive_broadcast = false;
  bool in_broadcast_phase = false;
  int broadcast_calls[2] = {0, 0};
  uint32_t broadcast_bytes[2] = {0, 0};
  int verify_calls = 0;
  int half_completed[2] = {0, 0};
  uint8_t last_collar_mux[2] = {0, 0};
  bool ranging_now[2][B::N_COLLAR_PER_HALF] = {{false}};
  uint32_t kicks = 0;

  // 注入传感器数据与故障
  uint16_t edge_mm[B::N_EDGE] = {91, 91, 91, 91, 91, 91, 91, 91};
  bool edge_valid[B::N_EDGE] = {true, true, true, true, true, true, true, true};
  bool edge_comm_ok[B::N_EDGE] = {true, true, true, true, true, true, true, true};
  uint16_t bump_adc[B::N_BUMP] = {2048, 2048, 2048, 2048};  // 默认 1.665 V 正常
  bool collar_verify_ok[B::N_COLLAR] = {true, true, true, true, true, true, true, true, true, true, true, true};
  bool collar_ready[B::N_COLLAR] = {true, true, true, true, true, true, true, true, true, true, true, true};
  bool collar_read_ok[B::N_COLLAR] = {true, true, true, true, true, true, true, true, true, true, true, true};
  ZoneFrame zones[B::N_COLLAR];

  FakeGuardHal() {
    clear_zones();
    for (int i = 0; i < B::N_BUMP; ++i) bump_adc[i] = mv_to_adc(1665);
  }

  void clear_zones() {
    for (int s = 0; s < B::N_COLLAR; ++s) {
      for (int z = 0; z < B::N_ZONES; ++z) {
        zones[s].dist_mm[z] = 3500;  // 超量程无障碍
        zones[s].status[z] = 0;
      }
    }
  }

  bool any_ranging(uint8_t half) const {
    for (int c = 0; c < B::N_COLLAR_PER_HALF; ++c)
      if (ranging_now[half][c]) return true;
    return false;
  }

  uint32_t millis() override { return now_ms; }

  void set_edge_bus_enabled(bool en) override {
    if (en && !edge_pwr) saw_backfeed_edge = true;
    edge_bus = en;
  }
  void set_collar_bus_enabled(bool en) override {
    if (en && !collar_pwr) saw_backfeed_collar = true;
    collar_bus = en;
  }
  void set_edge_power(bool on) override {
    if (!on && edge_bus) saw_backfeed_edge = true;  // 关电前必须先释放总线
    if (on && !edge_pwr) edge_pwr_on_ms = now_ms;
    if (!on && edge_pwr) edge_pwr_off_ms = now_ms;
    edge_pwr = on;
  }
  void set_collar_power(bool on) override {
    if (!on && collar_bus) saw_backfeed_collar = true;
    if (on && !collar_pwr) collar_pwr_on_ms = now_ms;
    if (!on && collar_pwr) collar_pwr_off_ms = now_ms;
    collar_pwr = on;
  }
  void set_edge_mux_reset(bool in_reset) override { edge_mux_rst = in_reset; }
  void set_collar_drive_ma(uint8_t ma) override { collar_drive_ma = ma; }
  void set_status_led(bool on) override { led = on; }

  bool select_edge_mux(uint8_t) override { return edge_pwr && edge_bus && !edge_mux_rst; }
  bool vl53l4cd_init(uint8_t ch) override { return ch < B::N_EDGE && edge_pwr && edge_bus && edge_comm_ok[ch]; }
  bool vl53l4cd_read_mm(uint8_t ch, uint16_t& dist_mm, bool& valid) override {
    if (ch >= B::N_EDGE || !edge_pwr || !edge_bus || !edge_comm_ok[ch]) return false;
    dist_mm = edge_mm[ch];
    valid = edge_valid[ch];
    return true;
  }

  bool select_collar_mux(uint8_t half, uint8_t mask) override {
    if (half >= B::N_COLLAR_HALF || !collar_pwr || !collar_bus) return false;
    if (popcount8(mask) > 1) {
      if (mask == B::COLLAR_BROADCAST_MASK && collar_drive_ma >= B::COLLAR_DRIVE_BOOT_MA) {
        in_broadcast_phase = true;
      } else {
        saw_runtime_multi_mux = true;
      }
    }
    last_collar_mux[half] = mask;
    return true;
  }
  bool vl53l5cx_broadcast_fw(uint8_t half, uint32_t fw_bytes) override {
    if (half >= B::N_COLLAR_HALF || !collar_pwr || !collar_bus) return false;
    if (last_collar_mux[half] != B::COLLAR_BROADCAST_MASK || collar_drive_ma < B::COLLAR_DRIVE_BOOT_MA) {
      saw_low_drive_broadcast = true;
      return false;
    }
    ++broadcast_calls[half];
    broadcast_bytes[half] = fw_bytes;
    // 模拟 400 kHz 并行广播耗时约 2000 ms（只在后半调用推进一次时间，体现两半并行）
    if (half == 1) now_ms += 2000;
    return true;
  }
  bool vl53l5cx_verify_sensor(uint8_t half, uint8_t ch) override {
    if (half >= B::N_COLLAR_HALF || ch >= B::N_COLLAR_PER_HALF) return false;
    if (popcount8(last_collar_mux[half]) != 1) saw_runtime_multi_mux = true;
    ++verify_calls;
    return collar_verify_ok[half * B::N_COLLAR_PER_HALF + ch];
  }
  bool vl53l5cx_start_ranging(uint8_t half, uint8_t ch) override {
    if (half >= B::N_COLLAR_HALF || ch >= B::N_COLLAR_PER_HALF) return false;
    if (popcount8(last_collar_mux[half]) != 1) saw_runtime_multi_mux = true;
    if (any_ranging(static_cast<uint8_t>(half ^ 1u))) saw_overlap_ranging = true;
    ranging_now[half][ch] = true;
    return true;
  }
  bool vl53l5cx_stop_ranging(uint8_t half, uint8_t ch) override {
    if (half >= B::N_COLLAR_HALF || ch >= B::N_COLLAR_PER_HALF) return false;
    if (popcount8(last_collar_mux[half]) != 1) saw_runtime_multi_mux = true;
    if (ranging_now[half][ch] && ch == 0) ++half_completed[half];
    ranging_now[half][ch] = false;
    return true;
  }
  bool vl53l5cx_data_ready(uint8_t half, uint8_t ch) override {
    if (half >= B::N_COLLAR_HALF || ch >= B::N_COLLAR_PER_HALF) return false;
    if (popcount8(last_collar_mux[half]) != 1) saw_runtime_multi_mux = true;
    return collar_ready[half * B::N_COLLAR_PER_HALF + ch];
  }
  bool vl53l5cx_read_zones(uint8_t half, uint8_t ch, ZoneFrame& out) override {
    if (half >= B::N_COLLAR_HALF || ch >= B::N_COLLAR_PER_HALF) return false;
    if (popcount8(last_collar_mux[half]) != 1) saw_runtime_multi_mux = true;
    const int idx = half * B::N_COLLAR_PER_HALF + ch;
    if (!collar_read_ok[idx]) return false;
    out = zones[idx];
    return true;
  }

  uint16_t read_bumper_adc(uint8_t ch) override { return ch < B::N_BUMP ? bump_adc[ch] : B::ADC_MAX; }
  void watchdog_kick() override { ++kicks; }
};

void step_ms(FakeGuardHal& hal, GuardFwCore& fw, uint32_t total_ms, uint32_t dt_ms = 10) {
  for (uint32_t elapsed = 0; elapsed < total_ms; elapsed += dt_ms) {
    hal.now_ms += dt_ms;
    fw.tick();
  }
}

void boot_to_running(FakeGuardHal& hal, GuardFwCore& fw) {
  hal.now_ms = 10;
  fw.tick();  // Off -> EdgePowerWait
  for (int i = 0; i < 10 && fw.boot_phase() != BootPhase::Running; ++i) {
    hal.now_ms += 5;
    fw.tick();
  }
}

bool read_and_parse_hcore(GuardFwCore& fw, rwc::GuardBlock& out_blk) {
  uint8_t raw[B::REG_BLOCK_LEN] = {0};
  fw.i2c_slave_begin_read();
  if (!fw.i2c_slave_read(0x00, raw, sizeof(raw))) return false;
  return rwc::guard_parse(raw, out_blk);
}

void test_pin_and_protocol_lock() {
  CHECK(B::WAIST_I2C_ADDR == rwc::GUARD_ADDR && B::REG_BLOCK_LEN == rwc::GUARD_LEN, "0x30 与 32 字节锁定");
  CHECK(B::PIN_WAIST_SDA == 0 && B::PIN_WAIST_SCL == 1, "GPIO 0/1 腰口从机");
  CHECK(B::PIN_EDGE_SDA == 2 && B::PIN_EDGE_SCL == 3 && B::EDGE_MUX_ADDR == 0x70 && B::PIN_EDGE_MUX_RST_N == 8,
        "GPIO 2/3/8 边沿总线与 U4 0x70");
  CHECK(B::PIN_FRONT_SDA == 4 && B::PIN_FRONT_SCL == 5 && B::PIN_REAR_SDA == 6 && B::PIN_REAR_SCL == 7 &&
            B::COLLAR_MUX_ADDR == 0x71,
        "GPIO 4/5 & 6/7 领圈 PIO I2C 与 U201 0x71");
  CHECK(B::PIN_EN_COLLAR_N == 9 && B::PIN_EN_EDGE_N == 10 && B::PIN_DBG_TX == 16 && B::PIN_DBG_RX == 17 &&
            B::PIN_LED_STAT == 25,
        "电源开关 GPIO 9/10、UART 16/17、LED 25");
  CHECK(B::PIN_ADC_BUMP[0] == 26 && B::PIN_ADC_BUMP[1] == 27 && B::PIN_ADC_BUMP[2] == 28 && B::PIN_ADC_BUMP[3] == 29,
        "防撞圈 ADC GPIO 26–29");

  // CRC-16/CCITT-FALSE 与 h-core proto.cpp 逐位一致
  const uint8_t sample[9] = {'1', '2', '3', '4', '5', '6', '7', '8', '9'};
  CHECK(crc16_ccitt_false(sample, 9) == 0x29B1u &&
            crc16_ccitt_false(sample, 9) == rwc::crc16_ccitt_false(sample, 9),
        "CRC-16/CCITT-FALSE 与 h-core 完全一致");

  // RP2040 桩编译与初始安全态检查
  HalRp2040Stub stub;
  CHECK(stub.init() && stub.initialized() && !stub.edge_power() && !stub.collar_power() &&
            !stub.edge_bus_enabled() && !stub.collar_bus_enabled(),
        "RP2040 桩初始断电且总线高阻");
  GuardFwCore stub_fw(stub);
  CHECK(stub.read_bumper_adc(0) == B::ADC_MAX, "桩防撞圈默认返回断线安全态");
  stub_fw.tick();
  CHECK(stub.wdt_kicks() == 1, "桩喂狗计数递增");
}

void test_power_sequencing_zero_backfeed_and_discharge() {
  FakeGuardHal hal;
  GuardFwCore fw(hal);
  CHECK(!hal.edge_pwr && !hal.collar_pwr && !hal.edge_bus && !hal.collar_bus && hal.edge_mux_rst,
        "构造结束两路断电、总线高阻、U4 复位");

  boot_to_running(hal, fw);
  CHECK(fw.boot_phase() == BootPhase::Running, "启动成功进入 Running");
  CHECK(hal.collar_pwr_on_ms >= hal.edge_pwr_on_ms + 1u,
        "两路电源上电错开 >= 1 ms（edge=%u collar=%u）", hal.edge_pwr_on_ms, hal.collar_pwr_on_ms);
  CHECK(!hal.saw_backfeed_edge && !hal.saw_backfeed_collar, "启动期间无总线倒灌");
  CHECK(hal.now_ms < B::BOOT_DEADLINE_MS, "并行广播启动耗时 %u ms < 6000 ms", hal.now_ms);

  // 领圈轨复位：先释放总线再关电，保持关断 >= 300 ms
  fw.request_collar_rail_reset();
  const uint32_t t_off = hal.collar_pwr_off_ms;
  CHECK(!hal.collar_pwr && !hal.collar_bus && !hal.saw_backfeed_collar && fw.boot_phase() == BootPhase::CollarResetHold,
        "领圈复位先释放总线再断电（零倒灌）");
  step_ms(hal, fw, 290, 10);
  CHECK(!hal.collar_pwr && fw.boot_phase() == BootPhase::CollarResetHold, "290 ms 内领圈电源严格保持关断");
  step_ms(hal, fw, 30, 10);
  CHECK(hal.collar_pwr && hal.collar_pwr_on_ms >= t_off + B::RAIL_DISCHARGE_MS &&
            fw.boot_phase() == BootPhase::Running,
        "关断满 >= 300 ms 后领圈重启并恢复就绪（off=%u on=%u）", t_off, hal.collar_pwr_on_ms);
  CHECK(!hal.saw_backfeed_collar, "领圈断电恢复全程零倒灌");

  // 边沿轨复位：先释放总线与复位 U4 再关电，保持关断 >= 300 ms
  fw.request_edge_rail_reset();
  const uint32_t e_off = hal.edge_pwr_off_ms;
  CHECK(!hal.edge_pwr && !hal.edge_bus && hal.edge_mux_rst && !hal.saw_backfeed_edge,
        "边沿复位先释放总线与复位 U4 再断电（零倒灌）");
  step_ms(hal, fw, 290, 10);
  CHECK(!hal.edge_pwr, "290 ms 内边沿电源严格保持关断");
  step_ms(hal, fw, 30, 10);
  CHECK(hal.edge_pwr && hal.edge_pwr_on_ms >= e_off + B::RAIL_DISCHARGE_MS && !hal.saw_backfeed_edge,
        "边沿关断满 >= 300 ms 后恢复供电且零倒灌");
}

void test_broadcast_boot_and_alternating_ranging() {
  FakeGuardHal hal;
  GuardFwCore fw(hal);
  boot_to_running(hal, fw);

  CHECK(hal.broadcast_calls[0] == 1 && hal.broadcast_calls[1] == 1 &&
            hal.broadcast_bytes[0] == B::VL53L5CX_FW_BYTES && hal.broadcast_bytes[1] == B::VL53L5CX_FW_BYTES,
        "领圈前后半环各广播一次 86,016 B 固件");
  CHECK(hal.verify_calls == B::N_COLLAR && !hal.saw_low_drive_broadcast && hal.collar_drive_ma == B::COLLAR_DRIVE_RUN_MA,
        "12 mA 广播后回 4 mA，并逐只核对全部 12 只 VL53L5CX");

  // 连续运行 700 ms（20+ 次半环切换）：严格无重叠交替测距、运行态仅单通道选通、SEQ 每拍推进
  uint8_t prev_seq = fw.current_seq();
  int seq_bumps = 0;
  for (int i = 0; i < 70; ++i) {
    hal.now_ms += 10;
    fw.tick();
    CHECK(!(fw.collar_ranging_half(0) && fw.collar_ranging_half(1)), "前后半环测距绝不重叠");
    if (fw.current_seq() != prev_seq) {
      ++seq_bumps;
      prev_seq = fw.current_seq();
    }
  }
  CHECK(!hal.saw_overlap_ranging && !hal.saw_runtime_multi_mux, "全程 0 重叠测距且运行态 0 多通道选通");
  CHECK(hal.half_completed[0] >= 8 && hal.half_completed[1] >= 8 && seq_bumps == 70,
        "前后半环均交替完成 >= 8 轮且 SEQ 稳定推进（f=%d r=%d seq=%d）",
        hal.half_completed[0], hal.half_completed[1], seq_bumps);

  // 单只领圈传感器校验失败：报 FAULT 17..28、清 RANGE_OK，但 h-core 仍可用并降速到 100 mm/s
  FakeGuardHal hal2;
  hal2.collar_verify_ok[8] = false;  // 后半环 ch 2 -> FAULT 25
  GuardFwCore fw2(hal2);
  boot_to_running(hal2, fw2);
  rwc::GuardBlock blk{};
  CHECK(read_and_parse_hcore(fw2, blk), "单只测距故障时 32 B 帧仍通过 h-core 校验");
  CHECK(blk.usable() && !blk.ranging() && blk.fault == 25 && (blk.status & B::ST_FAULT) != 0,
        "单只领圈故障置 FAULT=25 且降级为 usable && !ranging（st=0x%02x f=%u）", blk.status, blk.fault);
  const rwc::GuardLimit lim = rwc::guard_limit(&blk, 0.0, 120.0, 0.0, false);
  CHECK(lim.why == rwc::Way::Slow && std::fabs(lim.scale * 120.0 - 100.0) < 0.1,
        "降级后 h-core 限速至 100 mm/s（实得 %.1f）", lim.scale * 120.0);
}

void test_edge_and_bumper_with_hcore_guard() {
  FakeGuardHal hal;
  GuardFwCore fw(hal);
  boot_to_running(hal, fw);

  // 1) 全部正常：平地 91 mm + 防撞圈 1.665 V -> h-core 全速放行
  rwc::GuardBlock blk{};
  CHECK(read_and_parse_hcore(fw, blk) && blk.usable() && blk.ranging() && blk.edge == 0 && blk.bump == 0 && blk.fault == 0,
        "正常态 h-core 解析全通过");
  CHECK(rwc::guard_limit(&blk, 0.0, 120.0, 0.0, false).why == rwc::Way::Ok, "无障碍时 120 mm/s 放行");

  // 2) 右前边沿传感器 a (ch 0) > 114 mm 踩空 -> h-core 禁向右前、允许向左后退
  hal.edge_mm[0] = 115;
  step_ms(hal, fw, 30);
  CHECK(read_and_parse_hcore(fw, blk) && blk.edge == 0x01 && blk.usable(), "ch 0 = 115 mm 置位 EDGE bit0");
  CHECK(rwc::guard_limit(&blk, 80.0, 80.0, 0.0, false).why == rwc::Way::Edge, "向右前开被 h-core 判 Edge 拦截");
  const rwc::GuardLimit esc = rwc::guard_limit(&blk, -60.0, -60.0, 0.0, false);
  CHECK(esc.scale > 0.0 && esc.why != rwc::Way::Edge, "向左后逃离放行");

  // 3) 8 只边沿全悬空（抬起）-> h-core 判 Lifted
  for (int i = 0; i < B::N_EDGE; ++i) hal.edge_mm[i] = 200;
  step_ms(hal, fw, 30);
  CHECK(read_and_parse_hcore(fw, blk) && blk.edge == 0xFF, "8 只全悬空 EDGE=0xFF");
  CHECK(rwc::guard_limit(&blk, -60.0, -60.0, 0.0, false).why == rwc::Way::Lifted, "h-core 判 Lifted 禁动");
  for (int i = 0; i < B::N_EDGE; ++i) hal.edge_mm[i] = 91;
  step_ms(hal, fw, 30);

  // 4) 防撞圈窗口比较器：压下/断线 (3.33 V) -> BUMP 置位且可往回退；短路 (0 V) -> BUMP + FAULT 9..12 且清 BUMP_OK
  hal.bump_adc[0] = mv_to_adc(3300);  // FR 压下或断线
  step_ms(hal, fw, 20);
  CHECK(read_and_parse_hcore(fw, blk) && blk.bump == 0x01 && blk.usable(), "FR 3.3 V 置 BUMP bit0 且保持 BUMP_OK");
  CHECK(rwc::guard_limit(&blk, 80.0, 80.0, 0.0, false).why == rwc::Way::Bump, "h-core 判 Bump 停");
  hal.bump_adc[0] = mv_to_adc(1665);
  hal.bump_adc[1] = mv_to_adc(100);   // FL 短路到地
  step_ms(hal, fw, 20);
  CHECK(read_and_parse_hcore(fw, blk) && (blk.bump & 0x02) != 0 && blk.fault == 10 && !blk.usable(),
        "FL 短路置 BUMP bit1、FAULT=10 且清 BUMP_OK（f=%u st=0x%02x）", blk.fault, blk.status);

  // 5) 边沿传感器通信失败 -> FAULT 1..8 且清 EDGE_OK
  hal.bump_adc[1] = mv_to_adc(1665);
  hal.edge_comm_ok[2] = false;  // ch 2 -> FAULT 3
  step_ms(hal, fw, 30);
  CHECK(read_and_parse_hcore(fw, blk) && (blk.edge & 0x04) != 0 && blk.fault == 3 && (blk.status & B::ST_EDGE_OK) == 0,
        "边沿 ch 2 通信失败置 FAULT=3 与 EDGE bit2 并清 EDGE_OK");
}

void test_3d_projection_sweep_hard_mask_and_hcore_wire() {
  // 找到某传感器某格射线击中目标点的测距值：用于精准构造 3D 障碍物
  FakeGuardHal hal;
  GuardFwCore fw(hal);
  boot_to_running(hal, fw);

  // 1) 地板点过滤：下排前传感器 (sensor 2: yaw=90°, el=-20°, z=236) 中心格打到地面约 d=690 mm (z ≈ 0)
  float gx = 0, gy = 0, gz = 0;
  project_collar_zone(2, 1, 1, 700, gx, gy, gz);
  CHECK(gz <= B::FLOOR_FILTER_Z_MM && point_filtered_out(gx, gy, gz, 0), "地面点 z=%.1f 被正确过滤", gz);
  hal.zones[2].dist_mm[5] = 700;
  hal.zones[2].status[5] = 5;
  step_ms(hal, fw, 90);
  rwc::GuardBlock blk{};
  CHECK(read_and_parse_hcore(fw, blk) && blk.free[4] == 255 && blk.near == 255, "仅地面点时 FREE 全 255");

  // 2) 正前方 (+Y, dir k=4) 低处障碍：sensor 2 (r=60, z=236, el=-20°), row=1 col=1 (下倾约 -25.9°)
  // 算出该格单位方向并反求距车头 100 mm (y = 225 + 100 = 325 mm) 的 dist（z ≈ 107 mm < 150 mm）
  float p1x = 0, p1y = 0, p1z = 0;
  project_collar_zone(2, 1, 1, 1000, p1x, p1y, p1z);
  const float dy_u = (p1y - B::COLLAR_RADIUS_MM) / 1000.0f;
  const uint16_t d_100 = static_cast<uint16_t>(std::lround((325.0f - B::COLLAR_RADIUS_MM) / dy_u));
  project_collar_zone(2, 1, 1, d_100, gx, gy, gz);
  CHECK(std::fabs(gy - 325.0f) < 3.0f && gz > B::FLOOR_FILTER_Z_MM && gz < B::BUMPER_TOP_Z_MM,
        "低处障碍坐标 (%.1f, %.1f, %.1f) 低于防撞圈上沿 150 mm", gx, gy, gz);
  hal.clear_zones();
  hal.zones[2].dist_mm[1 * 4 + 1] = d_100;
  hal.zones[2].status[1 * 4 + 1] = 5;
  step_ms(hal, fw, 90);
  CHECK(read_and_parse_hcore(fw, blk) && blk.free[4] >= 23 && blk.free[4] <= 27 && ((blk.hard >> 4) & 1) == 0,
        "前方 100 mm 低障碍 FREE[4]=%u（约 25）且 HARD bit4=0", blk.free[4]);
  const rwc::GuardLimit slow = rwc::guard_limit(&blk, 0.0, 120.0, 0.0, false);
  CHECK(slow.why == rwc::Way::Slow && slow.scale > 0.4 && slow.scale < 0.8,
        "h-core 对 100 mm 前方障碍平稳减速（scale=%.2f）", slow.scale);

  // 更近的低处障碍（20 mm 处，y=245 mm，row=0 col=1 约 -37.3°，z ≈ 95 mm < 150 mm）：自动模式停，人遥控可 30 mm/s 贴近
  float p0x = 0, p0y = 0, p0z = 0;
  project_collar_zone(2, 0, 1, 1000, p0x, p0y, p0z);
  const float dy_u0 = (p0y - B::COLLAR_RADIUS_MM) / 1000.0f;
  const uint16_t d_20 = static_cast<uint16_t>(std::lround((245.0f - B::COLLAR_RADIUS_MM) / dy_u0));
  project_collar_zone(2, 0, 1, d_20, gx, gy, gz);
  CHECK(std::fabs(gy - 245.0f) < 3.0f && gz > B::FLOOR_FILTER_Z_MM && gz < B::BUMPER_TOP_Z_MM,
        "20 mm 低处障碍坐标 (%.1f, %.1f, %.1f) 低于防撞圈上沿 150 mm", gx, gy, gz);
  hal.clear_zones();
  hal.zones[2].dist_mm[0 * 4 + 1] = d_20;
  hal.zones[2].status[0 * 4 + 1] = 5;
  step_ms(hal, fw, 90);
  CHECK(read_and_parse_hcore(fw, blk) && blk.free[4] <= 7 && ((blk.hard >> 4) & 1) == 0,
        "前方 20 mm 低障碍 FREE[4]=%u 且 HARD bit4=0", blk.free[4]);
  CHECK(rwc::guard_limit(&blk, 0.0, 120.0, 0.0, false).why == rwc::Way::Blocked, "20 mm 处自动模式停");
  CHECK(rwc::guard_limit(&blk, 0.0, 120.0, 0.0, true).why == rwc::Way::Slow, "20 mm 低障碍人遥控允许 30 mm/s 贴靠");

  // 3) 头顶桌沿障碍（sensor 5: 前上排 yaw=90°, el=+52°, z=240）：y=245 mm, z ≈ 475 mm > 150 mm -> HARD bit4=1！
  hal.clear_zones();
  float u1x = 0, u1y = 0, u1z = 0;
  project_collar_zone(5, 1, 1, 1000, u1x, u1y, u1z);
  const float udy = (u1y - B::COLLAR_RADIUS_MM) / 1000.0f;
  const uint16_t d_desk = static_cast<uint16_t>(std::lround((245.0f - B::COLLAR_RADIUS_MM) / udy));
  project_collar_zone(5, 1, 1, d_desk, gx, gy, gz);
  CHECK(std::fabs(gy - 245.0f) < 3.0f && gz > B::BUMPER_TOP_Z_MM, "桌沿点 z=%.1f > 150 mm", gz);
  hal.zones[5].dist_mm[1 * 4 + 1] = d_desk;
  hal.zones[5].status[1 * 4 + 1] = 5;
  step_ms(hal, fw, 90);
  CHECK(read_and_parse_hcore(fw, blk) && blk.free[4] <= 7 && ((blk.hard >> 4) & 1) == 1,
        "前方 20 mm 桌沿置位 HARD bit4=1（free=%u hard=0x%04x）", blk.free[4], blk.hard);
  CHECK(rwc::guard_limit(&blk, 0.0, 120.0, 0.0, true).why == rwc::Way::Blocked,
        "HARD 桌沿即使人遥控也被 h-core 彻底拦停（防撞圈碰不到）");

  // 4) 旋转自由角 FREE_CCW / FREE_CW：车头平边前 13 mm（y=238 mm，r < 255.7 mm 顶点半径），原地旋转必扫中
  hal.clear_zones();
  const uint16_t d_rot = static_cast<uint16_t>(std::lround((238.0f - B::COLLAR_RADIUS_MM) / dy_u0));
  project_collar_zone(2, 0, 1, d_rot, gx, gy, gz);
  CHECK(std::hypot(gx, gy) < B::TURN_CHECK_R_MM && base_outline_gap(gx, gy) > 0.0f &&
            gz > B::FLOOR_FILTER_Z_MM,
        "旋转障碍点 (%.1f, %.1f, %.1f) 位于八边形外且在旋转扫掠半径 256 mm 内", gx, gy, gz);
  hal.zones[2].dist_mm[0 * 4 + 1] = d_rot;
  hal.zones[2].status[0 * 4 + 1] = 5;
  step_ms(hal, fw, 90);
  CHECK(read_and_parse_hcore(fw, blk) && blk.ccw < 60 && blk.cw < 60,
        "车头近物同时限制左右旋转自由角（ccw=%u cw=%u）", blk.ccw, blk.cw);

  // 5) 0x20 MASK 右臂抬起屏蔽：sensor 4 (右上排 yaw=0°, el=+52°, z=240) 处打到手臂区域 (x ≈ 245, z ≈ 475)
  hal.clear_zones();
  float a1x = 0, a1y = 0, a1z = 0;
  project_collar_zone(4, 1, 1, 1000, a1x, a1y, a1z);
  const float adx = (a1x - B::COLLAR_RADIUS_MM) / 1000.0f;
  const uint16_t d_arm = static_cast<uint16_t>(std::lround((245.0f - B::COLLAR_RADIUS_MM) / adx));
  hal.zones[4].dist_mm[1 * 4 + 1] = d_arm;
  hal.zones[4].status[1 * 4 + 1] = 5;
  step_ms(hal, fw, 90);
  CHECK(read_and_parse_hcore(fw, blk) && blk.free[0] <= 7 && ((blk.hard >> 0) & 1) == 1,
        "MASK=0 时右臂区域点使 FREE[0]=%u 且 HARD bit0=1", blk.free[0]);
  CHECK(fw.i2c_slave_write(B::REG_MASK, B::MASK_RIGHT_ARM), "写 0x20 MASK=0x01 成功");
  uint8_t mread = 0;
  CHECK(fw.i2c_slave_read(B::REG_MASK, &mread, 1) && mread == B::MASK_RIGHT_ARM, "读回 0x20 MASK=0x01");
  CHECK(read_and_parse_hcore(fw, blk) && blk.free[0] == 255 && ((blk.hard >> 0) & 1) == 0,
        "MASK=0x01 忽略右臂遮挡点，FREE[0] 恢复 255");
  // 底盘高度点 (z < 260 mm) 绝不被 MASK 屏蔽
  hal.zones[0].dist_mm[0 * 4 + 1] = d_20;  // 右下排 sensor 0 低障碍
  hal.zones[0].status[0 * 4 + 1] = 5;
  step_ms(hal, fw, 90);
  CHECK(read_and_parse_hcore(fw, blk) && blk.free[0] <= 10, "即使右臂抬起 MASK=0x01，低处障碍仍照常报出（free[0]=%u）",
        blk.free[0]);
}

void test_atomic_snapshot_coherency() {
  FakeGuardHal hal;
  GuardFwCore fw(hal);
  boot_to_running(hal, fw);

  // 锁存快照读前 16 字节 -> 中途改边沿并 tick() -> 读后 16 字节 -> 拼合的 32 字节必须 CRC 完好且保持旧 SEQ
  fw.i2c_slave_begin_read();
  uint8_t buf[B::REG_BLOCK_LEN] = {0};
  CHECK(fw.i2c_slave_read(0x00, buf, 16), "读快照前半 16 B");
  const uint8_t seq_old = buf[B::REG_SEQ];

  hal.edge_mm[0] = 250;  // 制造悬空改变 live_block_
  step_ms(hal, fw, 30);
  CHECK(fw.current_seq() != seq_old && fw.current_edge() == 0x01, "后台 live_block_ 已推进新 SEQ 与 EDGE");

  CHECK(fw.i2c_slave_read(0x10, buf + 16, 16), "读快照后半 16 B");
  rwc::GuardBlock torn_check{};
  CHECK(rwc::guard_parse(buf, torn_check) && torn_check.seq == seq_old && torn_check.edge == 0x00,
        "跨 tick 读出的 32 B 快照保持原子一致且 CRC 通过（seq=%u edge=0x%02x）", torn_check.seq, torn_check.edge);

  // 下一次 begin_read 获取最新快照
  rwc::GuardBlock fresh{};
  CHECK(read_and_parse_hcore(fw, fresh) && fresh.seq == fw.current_seq() && fresh.edge == 0x01,
        "新一次 begin_read 读到最新 SEQ 与 EDGE=0x01");
}

}  // namespace

int main() {
  test_pin_and_protocol_lock();
  test_power_sequencing_zero_backfeed_and_discharge();
  test_broadcast_boot_and_alternating_ranging();
  test_edge_and_bumper_with_hcore_guard();
  test_3d_projection_sweep_hard_mask_and_hcore_wire();
  test_atomic_snapshot_coherency();
  std::printf("感知板固件检查 %d 项，失败 %d 项\n", checks, fails);
  return fails ? 1 : 0;
}
