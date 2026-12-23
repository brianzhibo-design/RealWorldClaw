// RWC-H1A 感知板（RP2040）参考固件核心实现（硬件无关 C++17）。
// 仅在电脑端编译与仿真测试，尚未在真实 RP2040 芯片或实体传感器上验证。
#include "guard_fw_core.hpp"

#include <cmath>
#include <cstring>

namespace guard_fw {
namespace {

constexpr float PI_F = 3.14159265358979323846f;
constexpr float RAD_F = PI_F / 180.0f;

// 底盘八边形外框（1:1 对齐 rwc_h1a/sim/world.py:11-15）
constexpr float OCT_K = board::BASE_DIAG_MM * 1.4142135623730950488f - board::BASE_AXIS_MM;
constexpr float OCT_X[8] = {board::BASE_AXIS_MM, board::BASE_AXIS_MM, OCT_K, -OCT_K,
                            -board::BASE_AXIS_MM, -board::BASE_AXIS_MM, -OCT_K, OCT_K};
constexpr float OCT_Y[8] = {-OCT_K, OCT_K, board::BASE_AXIS_MM, board::BASE_AXIS_MM,
                            OCT_K, -OCT_K, -board::BASE_AXIS_MM, -board::BASE_AXIS_MM};
constexpr float SQRT1_2 = 0.7071067811865475244f;
constexpr float OCT_NX[8] = {1.0f, SQRT1_2, 0.0f, -SQRT1_2, -1.0f, -SQRT1_2, 0.0f, SQRT1_2};
constexpr float OCT_NY[8] = {0.0f, SQRT1_2, 1.0f, SQRT1_2, 0.0f, -SQRT1_2, -1.0f, -SQRT1_2};
constexpr float OCT_H[8] = {board::BASE_AXIS_MM, board::BASE_DIAG_MM, board::BASE_AXIS_MM, board::BASE_DIAG_MM,
                            board::BASE_AXIS_MM, board::BASE_DIAG_MM, board::BASE_AXIS_MM, board::BASE_DIAG_MM};

bool vl53l5cx_status_valid(uint8_t st) {
  return st == 5 || st == 9;  // ST UM2884: 5 = range valid, 9 = range valid with large pulse
}

uint8_t mm_to_unit(float mm) {
  if (mm <= 0.0f) return 0;
  const float u = std::floor(mm / board::GUARD_UNIT_MM);
  if (u >= static_cast<float>(board::GUARD_CLEAR)) return board::GUARD_CLEAR;
  return static_cast<uint8_t>(u);
}

}  // namespace

uint16_t crc16_ccitt_false(const uint8_t* data, size_t n) {
  uint16_t c = 0xFFFFu;
  for (size_t k = 0; k < n; ++k) {
    c ^= static_cast<uint16_t>(static_cast<uint16_t>(data[k]) << 8);
    for (int b = 0; b < 8; ++b) {
      c = (c & 0x8000u) ? static_cast<uint16_t>((c << 1) ^ 0x1021u) : static_cast<uint16_t>(c << 1);
    }
  }
  return c;
}

float base_outline_gap(float x, float y) {
  float best = -1e9f;
  for (int k = 0; k < 8; ++k) {
    const float d = OCT_NX[k] * x + OCT_NY[k] * y - OCT_H[k];
    if (d > best) best = d;
  }
  if (best <= 0.0f) return best;
  float d2 = 1e18f;
  for (int k = 0; k < 8; ++k) {
    const int kn = (k + 1) & 7;
    const float ax = OCT_X[k], ay = OCT_Y[k];
    const float ex = OCT_X[kn] - ax, ey = OCT_Y[kn] - ay;
    float t = ((x - ax) * ex + (y - ay) * ey) / (ex * ex + ey * ey);
    if (t < 0.0f) t = 0.0f;
    if (t > 1.0f) t = 1.0f;
    const float dx = x - (ax + t * ex), dy = y - (ay + t * ey);
    const float cur = dx * dx + dy * dy;
    if (cur < d2) d2 = cur;
  }
  return std::sqrt(d2);
}

bool base_sweep_travel(float cx, float cy, float ux, float uy, float& out_t) {
  // 1:1 对齐 rwc_h1a/sim/world.py:travel(cx, cy, r=0, ux, uy)
  if (base_outline_gap(cx, cy) <= 0.0f) {
    out_t = 0.0f;
    return true;
  }
  bool found = false;
  float best = 1e18f;
  for (int k = 0; k < 8; ++k) {
    const float nx = OCT_NX[k], ny = OCT_NY[k];
    const float c = nx * ux + ny * uy;
    if (c > 1e-6f) {
      const float t = (nx * cx + ny * cy - OCT_H[k]) / c;
      if (t >= 0.0f && (!found || t < best)) {
        const float px = cx - t * ux, py = cy - t * uy;
        const float s = -ny * px + nx * py;
        const int kn = (k + 1) & 7;
        const float s0 = -ny * OCT_X[k] + nx * OCT_Y[k];
        const float s1 = -ny * OCT_X[kn] + nx * OCT_Y[kn];
        if (s >= s0 - 1e-4f && s <= s1 + 1e-4f) {
          best = t;
          found = true;
        }
      }
    }
  }
  if (found) out_t = best;
  return found;
}

void project_collar_zone(uint8_t sensor_idx, uint8_t row, uint8_t col, uint16_t dist_mm,
                         float& out_x, float& out_y, float& out_z) {
  const auto& m = board::COLLAR_MOUNTS[sensor_idx < board::N_COLLAR ? sensor_idx : 0];
  const float a = m.yaw_deg * RAD_F;
  const float el = m.pitch_deg * RAD_F;
  const float half = std::tan(board::VL53L5CX_HALF_FOV_DEG * RAD_F);
  const float ux = (((static_cast<float>(col) + 0.5f) / 4.0f) * 2.0f - 1.0f) * half;
  const float uy = (((static_cast<float>(row) + 0.5f) / 4.0f) * 2.0f - 1.0f) * half;

  const float ca = std::cos(a), sa = std::sin(a);
  const float ce = std::cos(el), se = std::sin(el);
  const float fx = ce * ca, fy = ce * sa, fz = se;
  const float rx = sa, ry = -ca, rz = 0.0f;
  // u = r × f（对齐 calc/sense_a.py:397）
  const float upx = ry * fz - rz * fy;
  const float upy = rz * fx - rx * fz;
  const float upz = rx * fy - ry * fx;

  float dx = fx + ux * rx + uy * upx;
  float dy = fy + ux * ry + uy * upy;
  float dz = fz + ux * rz + uy * upz;
  const float norm = std::sqrt(dx * dx + dy * dy + dz * dz);
  if (norm > 1e-6f) {
    dx /= norm;
    dy /= norm;
    dz /= norm;
  }

  const float ox = board::COLLAR_RADIUS_MM * ca;
  const float oy = board::COLLAR_RADIUS_MM * sa;
  const float oz = m.z_mm;
  const float d = static_cast<float>(dist_mm);
  out_x = ox + d * dx;
  out_y = oy + d * dy;
  out_z = oz + d * dz;
}

bool point_filtered_out(float x, float y, float z, uint8_t arm_mask) {
  if (z <= board::FLOOR_FILTER_Z_MM || z > board::CEILING_FILTER_Z_MM) return true;
  if (z < 200.0f && base_outline_gap(x, y) <= 0.0f) return true;
  if (z >= 200.0f && std::hypot(x, y) <= board::SELF_TORSO_R_MM) return true;
  // 0x20 MASK：忽略抬起手臂自身遮挡扇区（仅 z > 260 mm，绝不屏蔽底盘高度障碍）
  if ((arm_mask & board::MASK_RIGHT_ARM) && z > 260.0f && z < 950.0f &&
      x > 80.0f && x < 420.0f && y > -120.0f && y < 460.0f) {
    return true;
  }
  if ((arm_mask & board::MASK_LEFT_ARM) && z > 260.0f && z < 950.0f &&
      x < -80.0f && x > -420.0f && y > -120.0f && y < 460.0f) {
    return true;
  }
  return false;
}

BumperState classify_bumper_adc(uint16_t adc_raw) {
  const uint32_t mv = (static_cast<uint32_t>(adc_raw) * board::VDD_MV) / board::ADC_MAX;
  if (mv >= board::BUMP_NORMAL_LO_MV && mv <= board::BUMP_NORMAL_HI_MV) return BumperState::Normal;
  if (mv > board::BUMP_NORMAL_HI_MV) return BumperState::PressedOrOpen;
  return BumperState::ShortFault;
}

GuardFwCore::GuardFwCore(GuardHal& hal, bool collar_fitted)
    : hal_(hal), collar_fitted_(collar_fitted) {
  // 上电初始安全态：总线先释放、两路电源关断、U4 保持复位、状态灯灭
  hal_.set_edge_bus_enabled(false);
  hal_.set_collar_bus_enabled(false);
  hal_.set_edge_mux_reset(true);
  hal_.set_edge_power(false);
  hal_.set_collar_power(false);
  hal_.set_status_led(false);
  rebuild_snapshot(false);
  std::memcpy(latched_block_, live_block_, sizeof(latched_block_));
}

void GuardFwCore::request_edge_rail_reset() {
  // 防倒灌顺序（设计说明.md §6.4）：先释放总线与复位 U4，再关电源，并强制关够 >= 300 ms
  hal_.set_edge_bus_enabled(false);
  hal_.set_edge_mux_reset(true);
  hal_.set_edge_power(false);
  edge_pwr_ = false;
  edge_ok_ = false;
  ready_ = false;
  edge_bits_ = 0xFF;
  boot_ = BootPhase::EdgeResetHold;
  phase_t_ = hal_.millis();
  rebuild_snapshot(false);
}

void GuardFwCore::request_collar_rail_reset() {
  // 防倒灌顺序：先停测距与释放总线，再关领圈电源，强制关够 >= 300 ms
  if (collar_pwr_) {
    stop_collar_half(0);
    stop_collar_half(1);
  }
  hal_.set_collar_bus_enabled(false);
  hal_.set_collar_power(false);
  collar_pwr_ = false;
  range_ok_ = false;
  std::memset(zone_valid_, 0, sizeof(zone_valid_));
  std::memset(collar_sensor_ok_, 0, sizeof(collar_sensor_ok_));
  boot_ = BootPhase::CollarResetHold;
  phase_t_ = hal_.millis();
  rebuild_snapshot(false);
}

bool GuardFwCore::init_edge_sensors() {
  edge_sensor_ok_ = 0;
  uint8_t first_fail = 0;
  for (uint8_t ch = 0; ch < board::N_EDGE; ++ch) {
    const uint8_t mask = static_cast<uint8_t>(1u << ch);
    if (hal_.select_edge_mux(mask) && hal_.vl53l4cd_init(ch)) {
      edge_sensor_ok_ |= mask;
    } else if (!first_fail) {
      first_fail = static_cast<uint8_t>(board::FAULT_EDGE_BASE + ch);
    }
  }
  hal_.select_edge_mux(0x00);
  if (first_fail != 0) {
    edge_ok_ = false;
    fault_ = first_fail;
    return false;
  }
  edge_ok_ = true;
  return true;
}

bool GuardFwCore::boot_collar_broadcast() {
  // 设计说明.md §6.2–6.3：12 mA 驱动 + 六通道齐开 (0x3F)，每半环广播一次 86,016 B 固件，随后逐只单通道核对
  hal_.set_collar_drive_ma(board::COLLAR_DRIVE_BOOT_MA);
  const bool mux_f = hal_.select_collar_mux(0, board::COLLAR_BROADCAST_MASK);
  const bool mux_r = hal_.select_collar_mux(1, board::COLLAR_BROADCAST_MASK);
  const bool fw_f = mux_f && hal_.vl53l5cx_broadcast_fw(0, board::VL53L5CX_FW_BYTES);
  const bool fw_r = mux_r && hal_.vl53l5cx_broadcast_fw(1, board::VL53L5CX_FW_BYTES);
  hal_.select_collar_mux(0, 0x00);
  hal_.select_collar_mux(1, 0x00);
  hal_.set_collar_drive_ma(board::COLLAR_DRIVE_RUN_MA);

  std::memset(collar_sensor_ok_, 0, sizeof(collar_sensor_ok_));
  uint8_t first_fail = 0;
  for (uint8_t half = 0; half < board::N_COLLAR_HALF; ++half) {
    const bool half_fw_ok = (half == 0) ? fw_f : fw_r;
    for (uint8_t ch = 0; ch < board::N_COLLAR_PER_HALF; ++ch) {
      const int idx = half * board::N_COLLAR_PER_HALF + ch;
      const uint8_t single = static_cast<uint8_t>(1u << ch);
      if (half_fw_ok && hal_.select_collar_mux(half, single) && hal_.vl53l5cx_verify_sensor(half, ch)) {
        collar_sensor_ok_[idx] = true;
      } else if (!first_fail) {
        first_fail = static_cast<uint8_t>(board::FAULT_RANGE_BASE + idx);
      }
    }
    hal_.select_collar_mux(half, 0x00);
  }
  if (first_fail != 0) {
    range_ok_ = false;
    if (fault_ == board::FAULT_NONE) fault_ = first_fail;
    return false;
  }
  range_ok_ = true;
  return true;
}

void GuardFwCore::stop_collar_half(uint8_t half) {
  if (half >= board::N_COLLAR_HALF) return;
  for (uint8_t ch = 0; ch < board::N_COLLAR_PER_HALF; ++ch) {
    const int idx = half * board::N_COLLAR_PER_HALF + ch;
    if (!collar_sensor_ok_[idx]) continue;
    if (hal_.select_collar_mux(half, static_cast<uint8_t>(1u << ch))) {
      hal_.vl53l5cx_stop_ranging(half, ch);
    }
  }
  hal_.select_collar_mux(half, 0x00);
  half_ranging_[half] = false;
}

void GuardFwCore::start_collar_half(uint8_t half, uint32_t now) {
  if (half >= board::N_COLLAR_HALF) return;
  // 硬约束（设计说明.md §6.1）：启动本半环前确保另一半环完全停测，绝不允许重叠
  const uint8_t other = static_cast<uint8_t>(half ^ 1u);
  if (half_ranging_[other]) stop_collar_half(other);

  bool any_started = false;
  for (uint8_t ch = 0; ch < board::N_COLLAR_PER_HALF; ++ch) {
    const int idx = half * board::N_COLLAR_PER_HALF + ch;
    if (!collar_sensor_ok_[idx]) continue;
    const uint8_t single = static_cast<uint8_t>(1u << ch);
    if (hal_.select_collar_mux(half, single) && hal_.vl53l5cx_start_ranging(half, ch)) {
      any_started = true;
    } else {
      collar_sensor_ok_[idx] = false;
      range_ok_ = false;
      if (fault_ == board::FAULT_NONE) fault_ = static_cast<uint8_t>(board::FAULT_RANGE_BASE + idx);
    }
  }
  hal_.select_collar_mux(half, 0x00);
  half_ranging_[half] = any_started;
  active_half_ = half;
  half_start_ms_ = now;
}

void GuardFwCore::poll_bumpers() {
  uint8_t bits = 0;
  uint8_t first_short = 0;
  for (uint8_t ch = 0; ch < board::N_BUMP; ++ch) {
    const BumperState st = classify_bumper_adc(hal_.read_bumper_adc(ch));
    if (st == BumperState::PressedOrOpen) {
      bits |= static_cast<uint8_t>(1u << ch);
    } else if (st == BumperState::ShortFault) {
      bits |= static_cast<uint8_t>(1u << ch);
      if (!first_short) first_short = static_cast<uint8_t>(board::FAULT_BUMP_BASE + ch);
    }
  }
  bump_bits_ = bits;
  if (first_short != 0) {
    bump_ok_ = false;
    if (fault_ == board::FAULT_NONE || fault_ >= board::FAULT_RANGE_BASE) fault_ = first_short;
  } else {
    bump_ok_ = true;
  }
}

void GuardFwCore::poll_edges(uint32_t now) {
  if (edge_polled_ && (now - last_edge_poll_ms_ < board::EDGE_POLL_MS)) return;
  edge_polled_ = true;
  last_edge_poll_ms_ = now;

  uint8_t bits = 0;
  uint8_t first_fail = 0;
  for (uint8_t ch = 0; ch < board::N_EDGE; ++ch) {
    const uint8_t mask = static_cast<uint8_t>(1u << ch);
    uint16_t dist = 0;
    bool valid = false;
    if (!hal_.select_edge_mux(mask) || !hal_.vl53l4cd_read_mm(ch, dist, valid)) {
      bits |= mask;  // 通信失败或传感器故障：保守置悬空并报错
      if (!first_fail) first_fail = static_cast<uint8_t>(board::FAULT_EDGE_BASE + ch);
      continue;
    }
    if (!valid || dist > board::EDGE_CLIFF_MM || dist > board::EDGE_MAX_VALID_MM) {
      bits |= mask;
    }
  }
  hal_.select_edge_mux(0x00);
  edge_bits_ = bits;
  if (first_fail != 0) {
    edge_ok_ = false;
    fault_ = first_fail;
  } else if (edge_sensor_ok_ == 0xFF) {
    edge_ok_ = true;
  }
}

void GuardFwCore::step_collar_alternating(uint32_t now) {
  if (!collar_fitted_ || !collar_pwr_) return;
  if (!half_ranging_[0] && !half_ranging_[1]) {
    start_collar_half(0, now);
    return;
  }
  const uint8_t h = active_half_;
  if (now - half_start_ms_ < board::COLLAR_HALF_CYCLE_MS) return;

  bool all_ready = true;
  for (uint8_t ch = 0; ch < board::N_COLLAR_PER_HALF; ++ch) {
    const int idx = h * board::N_COLLAR_PER_HALF + ch;
    if (!collar_sensor_ok_[idx]) continue;
    const uint8_t single = static_cast<uint8_t>(1u << ch);
    if (!hal_.select_collar_mux(h, single) || !hal_.vl53l5cx_data_ready(h, ch)) {
      all_ready = false;
      break;
    }
  }
  hal_.select_collar_mux(h, 0x00);
  // 若超过 2 倍周期仍未就绪，判该半环未就绪传感器故障并切换，防止单只卡死拖垮整环
  const bool timed_out = !all_ready && (now - half_start_ms_ >= 2u * board::COLLAR_HALF_CYCLE_MS);
  if (!all_ready && !timed_out) return;

  for (uint8_t ch = 0; ch < board::N_COLLAR_PER_HALF; ++ch) {
    const int idx = h * board::N_COLLAR_PER_HALF + ch;
    if (!collar_sensor_ok_[idx]) continue;
    const uint8_t single = static_cast<uint8_t>(1u << ch);
    ZoneFrame frame{};
    bool ok = hal_.select_collar_mux(h, single) && hal_.vl53l5cx_data_ready(h, ch) &&
              hal_.vl53l5cx_read_zones(h, ch, frame);
    if (ok) {
      zone_cache_[idx] = frame;
      zone_valid_[idx] = true;
    } else {
      collar_sensor_ok_[idx] = false;
      zone_valid_[idx] = false;
      range_ok_ = false;
      if (fault_ == board::FAULT_NONE) fault_ = static_cast<uint8_t>(board::FAULT_RANGE_BASE + idx);
    }
  }
  hal_.select_collar_mux(h, 0x00);

  // 先彻底停止当前半环，再重算自由距离，再启动另一半环（绝不重叠！）
  stop_collar_half(h);
  recompute_free_map();
  start_collar_half(static_cast<uint8_t>(h ^ 1u), now);
}

void GuardFwCore::recompute_free_map() {
  std::memset(free_, board::GUARD_CLEAR, sizeof(free_));
  free_ccw_ = board::GUARD_CLEAR;
  free_cw_ = board::GUARD_CLEAR;
  hard_mask_ = 0;
  near_unit_ = board::GUARD_CLEAR;

  float dir_x[16], dir_y[16];
  for (int k = 0; k < 16; ++k) {
    const float ang = static_cast<float>(k) * (PI_F / 8.0f);
    dir_x[k] = std::cos(ang);
    dir_y[k] = std::sin(ang);
  }

  for (uint8_t s = 0; s < board::N_COLLAR; ++s) {
    if (!zone_valid_[s]) continue;
    const ZoneFrame& zf = zone_cache_[s];
    for (uint8_t z = 0; z < board::N_ZONES; ++z) {
      if (!vl53l5cx_status_valid(zf.status[z])) continue;
      const uint16_t d = zf.dist_mm[z];
      if (d < board::TOF_MIN_VALID_MM || d > board::TOF_MAX_VALID_MM) continue;
      const uint8_t row = static_cast<uint8_t>(z / 4u);
      const uint8_t col = static_cast<uint8_t>(z % 4u);
      float px = 0.0f, py = 0.0f, pz = 0.0f;
      project_collar_zone(s, row, col, d, px, py, pz);
      if (point_filtered_out(px, py, pz, arm_mask_)) continue;

      const bool overhead = pz > board::BUMPER_TOP_Z_MM;
      const uint8_t ng = mm_to_unit(base_outline_gap(px, py));
      if (ng < near_unit_) near_unit_ = ng;

      for (int k = 0; k < 16; ++k) {
        float t = 0.0f;
        if (!base_sweep_travel(px, py, dir_x[k], dir_y[k], t)) continue;
        if (t >= static_cast<float>(board::GUARD_CLEAR) * board::GUARD_UNIT_MM) continue;
        const uint8_t u = mm_to_unit(t);
        if (u < free_[k]) {
          free_[k] = u;
          if (overhead) hard_mask_ |= static_cast<uint16_t>(1u << k);
          else hard_mask_ &= static_cast<uint16_t>(~(1u << k));
        } else if (u == free_[k] && overhead) {
          hard_mask_ |= static_cast<uint16_t>(1u << k);
        }
      }

      if (std::hypot(px, py) < board::TURN_CHECK_R_MM) {
        for (int j = 0; j < 2; ++j) {
          const float sign = (j == 0) ? -1.0f : 1.0f;  // 0: CCW, 1: CW（对齐 world.py:112）
          uint8_t& lim = (j == 0) ? free_ccw_ : free_cw_;
          for (int a = 0; a <= board::TURN_CHECK_MAX_DEG; ++a) {
            if (static_cast<uint8_t>(a) >= lim) break;
            const float ca = std::cos(static_cast<float>(a) * RAD_F);
            const float sa = sign * std::sin(static_cast<float>(a) * RAD_F);
            if (base_outline_gap(ca * px - sa * py, sa * px + ca * py) <= 0.0f) {
              lim = static_cast<uint8_t>(a);
              break;
            }
          }
        }
      }
    }
  }
}

void GuardFwCore::rebuild_snapshot(bool bump_seq) {
  if (bump_seq) seq_ = static_cast<uint8_t>((seq_ + 1u) & 0xFFu);

  uint8_t st = 0;
  if (ready_) st |= board::ST_READY;
  if (edge_ok_) st |= board::ST_EDGE_OK;
  if (bump_ok_) st |= board::ST_BUMP_OK;
  if (range_ok_) st |= board::ST_RANGE_OK;
  if (collar_fitted_) st |= board::ST_RANGE_FITTED;
  if (fault_ != board::FAULT_NONE) st |= board::ST_FAULT;
  status_ = st;

  uint8_t buf[board::REG_BLOCK_LEN] = {0};
  buf[board::REG_ID] = board::GUARD_ID_VAL;
  buf[board::REG_VER] = board::GUARD_VER_VAL;
  buf[board::REG_STATUS] = status_;
  buf[board::REG_FAULT] = fault_;
  buf[board::REG_SEQ] = seq_;
  buf[board::REG_EDGE] = edge_bits_;
  buf[board::REG_BUMP] = bump_bits_;
  std::memcpy(buf + board::REG_FREE_BASE, free_, 16);
  buf[board::REG_FREE_CCW] = free_ccw_;
  buf[board::REG_FREE_CW] = free_cw_;
  buf[board::REG_HARD_LO] = static_cast<uint8_t>(hard_mask_ & 0xFFu);
  buf[board::REG_HARD_HI] = static_cast<uint8_t>(hard_mask_ >> 8);
  buf[board::REG_NEAR] = near_unit_;
  const uint16_t crc = crc16_ccitt_false(buf, 30);
  buf[board::REG_CRC_LO] = static_cast<uint8_t>(crc & 0xFFu);
  buf[board::REG_CRC_HI] = static_cast<uint8_t>(crc >> 8);
  std::memcpy(live_block_, buf, sizeof(live_block_));
}

void GuardFwCore::tick() {
  const uint32_t now = hal_.millis();
  hal_.watchdog_kick();

  switch (boot_) {
    case BootPhase::Off:
      // 第 1 步：仅开启边沿电源轨，等待 >= POWER_STAGGER_MS 再开领圈电源（错峰 >= 1 ms）
      hal_.set_edge_power(true);
      edge_pwr_ = true;
      boot_ = BootPhase::EdgePowerWait;
      phase_t_ = now;
      rebuild_snapshot(false);
      return;

    case BootPhase::EdgePowerWait:
      if (now - phase_t_ < board::POWER_STAGGER_MS) return;
      hal_.set_edge_bus_enabled(true);
      hal_.set_edge_mux_reset(false);
      init_edge_sensors();
      poll_bumpers();
      if (collar_fitted_) {
        hal_.set_collar_power(true);
        collar_pwr_ = true;
        boot_ = BootPhase::CollarPowerWait;
        phase_t_ = now;
      } else {
        ready_ = true;
        boot_ = BootPhase::Running;
      }
      rebuild_snapshot(false);
      return;

    case BootPhase::CollarPowerWait:
      if (now - phase_t_ < board::RAIL_SETTLE_MS) return;
      hal_.set_collar_bus_enabled(true);
      boot_ = BootPhase::CollarBroadcastBoot;
      phase_t_ = now;
      rebuild_snapshot(false);
      return;

    case BootPhase::CollarBroadcastBoot:
      boot_collar_broadcast();
      ready_ = true;
      boot_ = BootPhase::Running;
      edge_polled_ = false;
      poll_bumpers();
      poll_edges(now);
      if (range_ok_) start_collar_half(0, now);
      hal_.set_status_led(fault_ == board::FAULT_NONE);
      rebuild_snapshot(true);
      return;

    case BootPhase::EdgeResetHold:
      if (now - phase_t_ < board::RAIL_DISCHARGE_MS) {
        rebuild_snapshot(false);
        return;
      }
      fault_ = board::FAULT_NONE;
      hal_.set_edge_power(true);
      edge_pwr_ = true;
      boot_ = BootPhase::EdgePowerWait;
      phase_t_ = now;
      rebuild_snapshot(false);
      return;

    case BootPhase::CollarResetHold:
      poll_bumpers();
      poll_edges(now);
      if (now - phase_t_ < board::RAIL_DISCHARGE_MS) {
        rebuild_snapshot(true);
        return;
      }
      if (fault_ >= board::FAULT_RANGE_BASE && fault_ < board::FAULT_RANGE_BASE + board::N_COLLAR) {
        fault_ = board::FAULT_NONE;
      }
      hal_.set_collar_power(true);
      collar_pwr_ = true;
      boot_ = BootPhase::CollarPowerWait;
      phase_t_ = now;
      rebuild_snapshot(true);
      return;

    case BootPhase::Running:
      poll_bumpers();
      poll_edges(now);
      step_collar_alternating(now);
      hal_.set_status_led(fault_ == board::FAULT_NONE);
      rebuild_snapshot(true);
      return;
  }
}

void GuardFwCore::i2c_slave_begin_read() {
  std::memcpy(latched_block_, live_block_, sizeof(latched_block_));
}

bool GuardFwCore::i2c_slave_read(uint8_t reg_offset, uint8_t* out, size_t len) const {
  if (!out || len == 0) return false;
  if (reg_offset == board::REG_MASK && len == 1) {
    out[0] = arm_mask_;
    return true;
  }
  if (static_cast<size_t>(reg_offset) + len > board::REG_BLOCK_LEN) return false;
  std::memcpy(out, latched_block_ + reg_offset, len);
  return true;
}

bool GuardFwCore::i2c_slave_write(uint8_t reg_offset, uint8_t val) {
  if (reg_offset != board::REG_MASK) return false;
  const uint8_t next = static_cast<uint8_t>(val & (board::MASK_RIGHT_ARM | board::MASK_LEFT_ARM));
  if (next != arm_mask_) {
    arm_mask_ = next;
    if (boot_ == BootPhase::Running && collar_fitted_) {
      recompute_free_map();
      rebuild_snapshot(false);
    }
  }
  return true;
}

}  // namespace guard_fw
