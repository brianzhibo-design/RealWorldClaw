// RWC-H1A V1 吸盘手参考固件核心实现（硬件无关 C++17）。
// 仅在主机端编译与仿真测试，尚未在真实 STM32G030 芯片上验证。
#include "hand_v1_core.hpp"

#include <cmath>
#include <cstring>

namespace hand_v1 {
namespace {

float read_f32_le(const uint8_t* p) {
  float v = 0.0f;
  std::memcpy(&v, p, sizeof(v));
  return v;
}

void write_f32_le(uint8_t* p, float v) {
  std::memcpy(p, &v, sizeof(v));
}

void write_u32_le(uint8_t* p, uint32_t v) {
  p[0] = static_cast<uint8_t>(v & 0xFFu);
  p[1] = static_cast<uint8_t>((v >> 8) & 0xFFu);
  p[2] = static_cast<uint8_t>((v >> 16) & 0xFFu);
  p[3] = static_cast<uint8_t>((v >> 24) & 0xFFu);
}

float clampf(float v, float lo, float hi) {
  return v < lo ? lo : (v > hi ? hi : v);
}

}  // namespace

bool adc_to_vacuum_pa(uint16_t adc_raw, float& out_pa) {
  if (adc_raw > board::ADC_MAX) return false;
  const float v = static_cast<float>(adc_raw) / static_cast<float>(board::ADC_MAX) *
                  (static_cast<float>(board::VDD_MV) / 1000.0f);
  if (v < board::VAC_V_FAULT_LO || v > board::VAC_V_FAULT_HI) return false;
  const float span = board::VAC_V_MAX - board::VAC_V_MIN;
  const float pa = board::VAC_PA_MIN + ((v - board::VAC_V_MIN) / span) * (board::VAC_PA_MAX - board::VAC_PA_MIN);
  out_pa = clampf(pa, board::VAC_PA_MIN, board::VAC_PA_MAX);
  return true;
}

bool adc_to_ntc_temp_c(uint16_t adc_raw, float& out_temp_c) {
  if (adc_raw <= board::NTC_ADC_FAULT_LO || adc_raw >= board::NTC_ADC_FAULT_HI || adc_raw >= board::ADC_MAX) {
    return false;
  }
  const float denom = static_cast<float>(board::ADC_MAX - adc_raw);
  const float r_ntc = board::NTC_R_PULLUP_OHM * static_cast<float>(adc_raw) / denom;
  if (!(r_ntc > 0.0f)) return false;
  const float inv_t = (1.0f / board::NTC_T0_K) + std::log(r_ntc / board::NTC_R0_OHM) / board::NTC_BETA_K;
  if (!(inv_t > 0.0f)) return false;
  const float tc = (1.0f / inv_t) - 273.15f;
  if (!std::isfinite(tc) || tc < -40.0f || tc > 150.0f) return false;
  out_temp_c = tc;
  return true;
}

float ina219_shunt_to_ma(int16_t shunt_reg) {
  // TI SBOS448: 10 µV/LSB; I(mA) = (raw * 0.01 mV) / R_shunt(Ohm)
  return (static_cast<float>(shunt_reg) * 0.01f) / board::INA219_SHUNT_OHM;
}

uint16_t ina219_bus_to_mv(uint16_t bus_reg) {
  return static_cast<uint16_t>((bus_reg >> 3) * 4u);
}

HandV1Core::HandV1Core(HandV1Hal& hal) : hal_(hal) {
  // 上电默认失效安全：停泵、常开阀失电通大气泄压
  apply_safe_off();
}

void HandV1Core::apply_outputs(uint8_t pump_duty, bool valve_seal) {
  if (pump_duty > 100) pump_duty = 100;
  pump_duty_applied_ = pump_duty;
  valve_sealed_ = valve_seal;
  hal_.set_pump_pwm(pump_duty_applied_);
  hal_.set_valve_seal(valve_sealed_);
}

void HandV1Core::apply_safe_off() {
  mode_ = Mode::Idle;
  holding_ = false;
  below_hold_thresh_ = false;
  pump_repump_ = false;
  apply_outputs(0, false);
}

void HandV1Core::latch_fault(uint8_t bit) {
  faults_ |= bit;
  if (act_state_ == board::ACT_ST_RUNNING) act_state_ = board::ACT_ST_ABORTED;
  apply_safe_off();
}

void HandV1Core::emit_event(uint8_t evt_index) {
  evt_pending_ = true;
  evt_index_ = evt_index;
}

uint8_t HandV1Core::status_byte() const {
  uint8_t st = 0;
  if (faults_ == 0 && wdt_armed_) st |= board::ST_READY;
  if (mode_ == Mode::Gripping || mode_ == Mode::Releasing) st |= board::ST_BUSY;
  if (faults_ != 0) st |= board::ST_FAULT;
  if ((faults_ & board::FLT_WDT) != 0) st |= board::ST_WDT;
  if (evt_pending_) st |= board::ST_EVT;
  return st;
}

void HandV1Core::try_clear_faults() {
  // 仅当对应物理条件已恢复到安全滞回区时才允许清除故障位
  if ((faults_ & board::FLT_OVERTEMP) && ntc_ok_ && temp_c_ < board::LIMIT_TEMP_RECOVER_C) {
    faults_ = static_cast<uint8_t>(faults_ & ~board::FLT_OVERTEMP);
  }
  if ((faults_ & board::FLT_OVERCURRENT) && ina_ok_ && current_ma_ <= board::LIMIT_CURRENT_MAX_MA) {
    faults_ = static_cast<uint8_t>(faults_ & ~board::FLT_OVERCURRENT);
  }
  if ((faults_ & board::FLT_VAC_SENSOR) && vac_ok_) {
    faults_ = static_cast<uint8_t>(faults_ & ~board::FLT_VAC_SENSOR);
  }
  if ((faults_ & board::FLT_NTC_SENSOR) && ntc_ok_) {
    faults_ = static_cast<uint8_t>(faults_ & ~board::FLT_NTC_SENSOR);
  }
  if ((faults_ & board::FLT_INA219) && ina_ok_) {
    faults_ = static_cast<uint8_t>(faults_ & ~board::FLT_INA219);
  }
  if ((faults_ & board::FLT_BUS_UV) && ina_ok_ && bus_mv_ >= board::BUS_UV_RECOVER_MV) {
    faults_ = static_cast<uint8_t>(faults_ & ~board::FLT_BUS_UV);
  }
  if ((faults_ & board::FLT_WDT) && wdt_armed_ && (uptime_ms_ - last_hb_ms_ < wdt_timeout_ms_)) {
    faults_ = static_cast<uint8_t>(faults_ & ~board::FLT_WDT);
  }
}

void HandV1Core::handle_control(uint8_t cmd, uint32_t /*now*/) {
  if (cmd & board::CTRL_STOP) {
    if (act_state_ == board::ACT_ST_RUNNING) act_state_ = board::ACT_ST_ABORTED;
    apply_safe_off();
  }
  if (cmd & board::CTRL_CLEAR_FAULT) {
    try_clear_faults();
  }
}

void HandV1Core::handle_act_go(uint32_t now) {
  if (act_index_ == board::ACT_STOP) {
    apply_safe_off();
    act_state_ = board::ACT_ST_DONE;
    return;
  }
  if (act_index_ == board::ACT_RELEASE) {
    // 任何状态下均允许 release（立即停泵并常开阀泄压）
    holding_ = false;
    below_hold_thresh_ = false;
    pump_repump_ = false;
    apply_outputs(0, false);
    mode_ = Mode::Releasing;
    action_start_ms_ = now;
    act_state_ = board::ACT_ST_RUNNING;
    return;
  }
  if (act_index_ != board::ACT_GRIP) {
    act_state_ = board::ACT_ST_FAILED;
    return;
  }
  // grip 前必须通过安全门禁：主机看门狗已激活且无任何锁存故障，传感器有效且未超温
  if (!wdt_armed_ || faults_ != 0 || !vac_ok_ || !ntc_ok_ || !ina_ok_ ||
      temp_c_ >= board::LIMIT_TEMP_CUTOFF_C || current_ma_ > board::LIMIT_CURRENT_MAX_MA ||
      bus_mv_ < board::BUS_UV_CUTOFF_MV) {
    apply_safe_off();
    act_state_ = board::ACT_ST_FAILED;
    return;
  }
  const float raw_target = read_f32_le(act_args_raw_);
  const float raw_hold_s = read_f32_le(act_args_raw_ + 4);
  if (!std::isfinite(raw_target) || !std::isfinite(raw_hold_s)) {
    apply_safe_off();
    act_state_ = board::ACT_ST_FAILED;
    return;
  }
  target_pa_ = clampf(raw_target, board::LIMIT_VACUUM_MIN_PA, board::LIMIT_VACUUM_MAX_PA);
  const float hold_s = clampf(raw_hold_s, board::LIMIT_HOLD_MIN_S, board::LIMIT_HOLD_MAX_S);
  hold_limit_ms_ = static_cast<uint32_t>(hold_s * 1000.0f + 0.5f);

  mode_ = Mode::Gripping;
  action_start_ms_ = now;
  hold_start_ms_ = now;
  holding_ = false;
  below_hold_thresh_ = false;
  pump_repump_ = true;
  act_state_ = board::ACT_ST_RUNNING;
  apply_outputs(pump_duty_cmd_, true);
}

void HandV1Core::tick() {
  const uint32_t now = hal_.millis();
  uptime_ms_ = now;
  hal_.watchdog_kick();

  // 1) 采样本地传感器：XGZP6847A 真空表压 + NTC 泵温 + 私有 I2C2 INA219 (0x45)
  float vac = 0.0f;
  vac_ok_ = adc_to_vacuum_pa(hal_.read_adc_vac(), vac);
  if (vac_ok_) {
    vacuum_pa_ = vac;
  } else {
    latch_fault(board::FLT_VAC_SENSOR);
  }

  float tc = 0.0f;
  ntc_ok_ = adc_to_ntc_temp_c(hal_.read_adc_ntc(), tc);
  if (ntc_ok_) {
    temp_c_ = tc;
    if (temp_c_ >= board::LIMIT_TEMP_CUTOFF_C) {
      latch_fault(board::FLT_OVERTEMP);
    }
  } else {
    latch_fault(board::FLT_NTC_SENSOR);
  }

  int16_t shunt_raw = 0;
  uint16_t bus_raw = 0;
  const bool active = (mode_ == Mode::Gripping || mode_ == Mode::Holding);
  if (hal_.read_ina219_raw(shunt_raw, bus_raw)) {
    ina_ok_ = true;
    ina_nack_streak_ = 0;
    current_ma_ = ina219_shunt_to_ma(shunt_raw);
    bus_mv_ = ina219_bus_to_mv(bus_raw);
    if (current_ma_ > board::LIMIT_CURRENT_MAX_MA) {
      latch_fault(board::FLT_OVERCURRENT);
    }
    if (active && bus_mv_ < board::BUS_UV_CUTOFF_MV) {
      latch_fault(board::FLT_BUS_UV);
    }
  } else {
    ina_ok_ = false;
    if (ina_nack_streak_ < 255) ++ina_nack_streak_;
    if (active || ina_nack_streak_ >= board::INA219_IDLE_NACK_MAX) {
      latch_fault(board::FLT_INA219);
    }
  }

  // 2) 主机 I2C 看门狗（500 ms 默认）：超时立即停泵并常开阀泄压
  if (wdt_armed_ && (now - last_hb_ms_ >= wdt_timeout_ms_)) {
    latch_fault(board::FLT_WDT);
  }

  // 若存在任何锁存故障，仅允许 Releasing 收尾泄压，其余强制保持停泵 + 泄压
  if (faults_ != 0 && mode_ != Mode::Releasing) {
    apply_safe_off();
    return;
  }

  // 3) 推进真空抓取/保持/释放状态机
  switch (mode_) {
    case Mode::Idle:
      apply_outputs(0, false);
      break;

    case Mode::Gripping:
      if (vacuum_pa_ <= board::HOLD_THRESHOLD_PA) {
        if (!below_hold_thresh_) {
          below_hold_thresh_ = true;
          below_hold_since_ms_ = now;
        } else if (!holding_ && (now - below_hold_since_ms_ >= board::HOLD_CONFIRM_MS)) {
          holding_ = true;
        }
      } else {
        below_hold_thresh_ = false;
      }

      if (vacuum_pa_ <= target_pa_ && holding_) {
        // 达到目标真空并确认吸稳：停泵保压，动作完成进入间歇补气保持态
        mode_ = Mode::Holding;
        hold_start_ms_ = now;
        pump_repump_ = false;
        act_state_ = board::ACT_ST_DONE;
        apply_outputs(0, true);
      } else if (!below_hold_thresh_ && !holding_ && (now - action_start_ms_ >= board::NO_SEAL_TIMEOUT_MS)) {
        // 2 s 内未达到 -15 kPa：吸不住，上报 no_seal 并泄压退出
        emit_event(board::EVT_NO_SEAL);
        act_state_ = board::ACT_ST_ABORTED;
        apply_safe_off();
      } else if (!holding_ && (now - action_start_ms_ >= board::NO_SEAL_TIMEOUT_MS + board::HOLD_CONFIRM_MS)) {
        emit_event(board::EVT_NO_SEAL);
        act_state_ = board::ACT_ST_ABORTED;
        apply_safe_off();
      } else {
        // 已到目标但尚未满 300 ms 确认期时停泵等待；否则按设定占空比抽气
        const uint8_t duty = (vacuum_pa_ <= target_pa_) ? 0 : pump_duty_cmd_;
        apply_outputs(duty, true);
      }
      break;

    case Mode::Holding: {
      if (vacuum_pa_ > board::SEAL_LOST_PA) {
        emit_event(board::EVT_SEAL_LOST);
        apply_safe_off();
        break;
      }
      if (now - hold_start_ms_ >= hold_limit_ms_) {
        // 达到最长保持时间（hold_s / pump_time_max）：自动停泵泄压释放
        apply_safe_off();
        break;
      }
      const float repump_hi = clampf(target_pa_ + board::RE_PUMP_HYST_PA, board::LIMIT_VACUUM_MIN_PA, board::HOLD_THRESHOLD_PA);
      if (!pump_repump_ && vacuum_pa_ > repump_hi) {
        pump_repump_ = true;
      } else if (pump_repump_ && vacuum_pa_ <= target_pa_) {
        pump_repump_ = false;
      }
      apply_outputs(pump_repump_ ? pump_duty_cmd_ : 0, true);
      break;
    }

    case Mode::Releasing:
      apply_outputs(0, false);
      if ((vac_ok_ && vacuum_pa_ >= board::VENT_DONE_PA) || (now - action_start_ms_ >= board::VENT_TIMEOUT_MS)) {
        mode_ = Mode::Idle;
        act_state_ = board::ACT_ST_DONE;
      }
      break;
  }
}

bool HandV1Core::i2c_write_reg(uint8_t reg, const uint8_t* data, size_t len) {
  if (!data || len == 0) return false;
  const uint32_t now = hal_.millis();

  // ACT_ARGS (0x22..0x3D) 支持最多 28 字节连续写入（h-core 一次写 4*nargs 字节）
  if (reg >= board::reg::ACT_ARGS && reg < board::reg::ACT_GO) {
    const size_t off = static_cast<size_t>(reg - board::reg::ACT_ARGS);
    if (off + len > sizeof(act_args_raw_)) return false;
    std::memcpy(act_args_raw_ + off, data, len);
    return true;
  }

  for (size_t i = 0; i < len; ++i) {
    const uint8_t r = static_cast<uint8_t>(reg + i);
    const uint8_t v = data[i];
    switch (r) {
      case board::reg::CONTROL:
        handle_control(v, now);
        break;
      case board::reg::PUMP_DUTY:
        pump_duty_cmd_ = v > 100 ? 100 : v;
        break;
      case board::reg::WDT_TIMEOUT: {
        // 拒绝 0（禁止关闭看门狗）；合法范围 10..250（100..2500 ms）
        uint8_t clamped = v == 0 ? static_cast<uint8_t>(board::WDT_DEFAULT_MS / 10u) : v;
        if (clamped < board::WDT_MIN_10MS) clamped = board::WDT_MIN_10MS;
        if (clamped > board::WDT_MAX_10MS) clamped = board::WDT_MAX_10MS;
        wdt_timeout_ms_ = static_cast<uint32_t>(clamped) * 10u;
        wdt_armed_ = true;
        last_hb_ms_ = now;
        break;
      }
      case board::reg::HEARTBEAT:
        wdt_armed_ = true;
        last_hb_ms_ = now;
        ++hb_count_;
        // 恢复心跳可清除看门狗故障位，但不自动重启泵/阀（须主机重新显式下发 grip）
        faults_ = static_cast<uint8_t>(faults_ & ~board::FLT_WDT);
        break;
      case board::reg::ACT_INDEX:
        act_index_ = v;
        break;
      case board::reg::ACT_SEQ:
        act_seq_ = v;
        break;
      case board::reg::ACT_GO:
        if (v == 1) handle_act_go(now);
        break;
      default:
        return false;
    }
  }
  return true;
}

bool HandV1Core::read_single_reg_byte(uint8_t reg, uint8_t& out) {
  switch (reg) {
    case board::reg::MAGIC: out = board::MAGIC_VALUE; return true;
    case board::reg::REGMAP_VER: out = board::REGMAP_VERSION_VALUE; return true;
    case board::reg::FW_VERSION: out = board::FW_VERSION_VALUE; return true;
    case board::reg::STATUS: out = status_byte(); return true;
    case board::reg::FAULT_BITS: out = faults_; return true;
    case board::reg::PUMP_DUTY: out = pump_duty_cmd_; return true;
    case board::reg::WDT_TIMEOUT: out = static_cast<uint8_t>(wdt_timeout_ms_ / 10u); return true;
    case board::reg::ACT_INDEX: out = act_index_; return true;
    case board::reg::ACT_SEQ: out = act_seq_; return true;
    case board::reg::ACT_STATE: out = act_state_; return true;
    case board::reg::EVT_INDEX:
      out = evt_index_;
      evt_pending_ = false;  // 读后清零 STATUS.EVT，允许后续同类事件重新上报
      return true;
    default:
      break;
  }

  // 4 字节对齐属性与诊断寄存器（0x80..0xA7，支持整块或逐字节读）
  if (reg >= board::reg::PROP_BASE && reg < board::reg::DIAG_UPTIME_MS + 4) {
    uint8_t block[40] = {0};
    write_f32_le(block + 0, vacuum_pa_);
    write_f32_le(block + 4, holding_ ? 1.0f : 0.0f);
    write_f32_le(block + 8, pump_duty_applied_ > 0 ? 1.0f : 0.0f);
    write_f32_le(block + 12, temp_c_);
    write_f32_le(block + 16, current_ma_);
    write_f32_le(block + 20, vacuum_pa_ / 1000.0f);
    write_f32_le(block + 24, static_cast<float>(bus_mv_));
    write_f32_le(block + 28, target_pa_);
    write_u32_le(block + 32, hb_count_);
    write_u32_le(block + 36, uptime_ms_);
    out = block[reg - board::reg::PROP_BASE];
    return true;
  }
  return false;
}

bool HandV1Core::i2c_read_reg(uint8_t reg, uint8_t* out, size_t len) {
  if (!out || len == 0) return false;
  for (size_t i = 0; i < len; ++i) {
    if (!read_single_reg_byte(static_cast<uint8_t>(reg + i), out[i])) return false;
  }
  return true;
}

}  // namespace hand_v1
