#include "sim_hal.hpp"

#include <sys/socket.h>
#include <unistd.h>

#include <cerrno>
#include <chrono>
#include <cstdlib>

namespace {
constexpr float PI_F = 3.14159265f;
constexpr float OPEN_MM = 56.0f, MM_PER_RAD = 20.0f;
int parent_of(int port) { return port == 4 ? 1 : (port == 5 ? 2 : -1); }
int bus_of(int port) { return port < 4 ? port : parent_of(port); }
uint16_t rd16(const uint8_t* p) { return static_cast<uint16_t>(p[0] | (p[1] << 8)); }
void wr16(uint8_t* p, uint16_t v) { p[0] = static_cast<uint8_t>(v); p[1] = static_cast<uint8_t>(v >> 8); }
uint8_t chk(const uint8_t* p, size_t n) {
  unsigned s = 0;
  for (size_t k = 0; k < n; ++k) s += p[k];
  return static_cast<uint8_t>(~s & 0xFF);
}
}  // namespace

SimHal::SimHal() {
  t0_ = static_cast<uint64_t>(std::chrono::duration_cast<std::chrono::microseconds>(
                                  std::chrono::steady_clock::now().time_since_epoch()).count());
}

uint64_t SimHal::micros() {
  if (use_fake_clock) return static_cast<uint64_t>(fake_ms) * 1000u;
  uint64_t now = static_cast<uint64_t>(std::chrono::duration_cast<std::chrono::microseconds>(
                                           std::chrono::steady_clock::now().time_since_epoch()).count());
  return now - t0_;
}
uint32_t SimHal::millis() { return static_cast<uint32_t>(micros() / 1000); }

size_t SimHal::host_read(uint8_t* buf, size_t max) {
  if (fd < 0) return 0;
  ssize_t n = ::recv(fd, buf, max, MSG_DONTWAIT);
  if (n > 0) return static_cast<size_t>(n);
  if (n == 0 || (errno != EAGAIN && errno != EWOULDBLOCK)) { ::close(fd); fd = -1; }
  return 0;
}

void SimHal::host_write(const uint8_t* buf, size_t n) {
  while (fd >= 0 && n) {
    ssize_t k = ::send(fd, buf, n, 0);
    if (k <= 0) { ::close(fd); fd = -1; return; }
    buf += k;
    n -= static_cast<size_t>(k);
  }
}

void SimHal::power_5v(int port, bool on) {
  if (port < 0 || port >= 4) return;
  p5[port] = on;
  update_latch();
}

void SimHal::power_12v(int port, bool on) {
  if (port < 0 || port >= 4) return;
  p12[port] = on;
  update_latch();
}

bool SimHal::efuse_fault(int port) {
  if (port < 0 || port >= 4) return false;
  update_latch();
  return efuse[port] || latch_trip(port);
}

void SimHal::set_sys_arm(bool on) {
  sys_arm = on;
  update_latch();
}

void SimHal::pulse_latch_rst() {
  ++latch_pulses;
  latch_rst = true;
  update_latch();
  latch_rst = false;
  update_latch();
}

bool SimHal::estop() {
  update_latch();
  return estop_on;
}

bool SimHal::rst_sys() const { return por_n && sys_arm && !estop_on; }
bool SimHal::eff_5v(int port) const { return port >= 0 && port < 4 && p5[port] && armed[port]; }
bool SimHal::eff_12v(int port) const { return port >= 0 && port < 4 && p12[port] && armed[port] && rail_on; }
bool SimHal::eff_usb(int port) const { return eff_5v(port); }
bool SimHal::latch_trip(int port) const { return port >= 0 && port < 4 && p5[port] && !armed[port]; }

void SimHal::reboot(SimServo& s) const {     // RAM 从 EEPROM 重新装载，力矩限制 = 最大力矩
  std::memcpy(s.reg, s.eeprom, sizeof(s.eeprom));
  std::memset(s.reg + 0x28, 0, 8);           // 力矩关、加速度 0、目标位置和目标速度 0
  std::memcpy(s.reg + 0x30, s.reg + 0x10, 2);
  s.reg[0x37] = 1;
}

void SimHal::sync_power() {
  for (int p = 1; p <= 2; ++p) {
    if (!eff_5v(p)) { tca_out[p] = 0; tca_cfg[p] = 0xFF; }   // 臂板失 5 V 时 TCA9534 复位
  }
  for (auto& b : buses) {
    for (auto& kv : b.second) {
      SimServo& s = kv.second;
      bool on = powered(s);
      if (on && !s.was_powered) {            // 上电
        reboot(s);
      } else if (!on && s.was_powered) {     // 断电：易失性力矩使能立即清零
        s.reg[0x28] = 0;
      }
      s.was_powered = on;
    }
  }
}

void SimHal::update_latch() {
  bool sys = rst_sys();
  if (!sys) mux_reset = true;
  for (int i = 0; i < 4; ++i) {
    bool present = mod[i].present && swap_ms[i] == 0;
    bool det_ok = sys && !prebreak[i] && present;            // U13 & U51: ~RST_SYS & ~PB_FILT & ~DET_N
    bool clk = latch_rst && !p5[i];                          // U52: LATCH_RST & ~EN_5V_MCU
    if (!det_ok) armed[i] = false;                           // U53 ~CLR 异步低有效清零
    else if (clk && !prev_clk[i]) armed[i] = true;           // U53 上升沿采样 D = DET_OK (= 1)
    prev_clk[i] = clk;
  }
  sync_power();
}

void SimHal::bounce(int port) {
  if (port < 0 || port >= 4 || !mod[port].present) return;
  mod[port].present = false;
  update_latch();
  mod[port].present = true;
  update_latch();
}

void SimHal::soft_reset() {
  sys_arm = false;
  latch_rst = false;
  update_latch();
}

void SimHal::set_estop(bool on, const std::string& fault) {
  estop_on = on && fault != "line";
  rail_on = !on || fault == "rail";
  update_latch();
}

void SimHal::set_prebreak(int port, bool open) {
  if (port < 0 || port >= 4) return;
  prebreak[port] = open;
  update_latch();
}

void SimHal::set_por(bool active) {
  por_n = !active;
  update_latch();
}

void SimHal::ow_account(uint32_t bits, uint32_t bytes, uint32_t us) {
  ++id_reads_tick;
  ++id_reads_total;
  if (id_reads_tick > id_reads_max) id_reads_max = id_reads_tick;
  ow_bits_tick += bits;
  if (ow_bits_tick > ow_bits_max) ow_bits_max = ow_bits_tick;
  ow_bytes_tick += bytes;
  if (ow_bytes_tick > ow_bytes_max) ow_bytes_max = ow_bytes_tick;
  ow_us_tick += us;
  if (ow_us_tick > ow_us_max) ow_us_max = ow_us_tick;
}

bool SimHal::ow_search_begin(int bus_port) {
  ow_chips_.clear();
  ow_bus_ = -1;
  ow_idx_ = 0;
  ow_bit_ = 0;
  ow_done_ = true;
  ow_read_chip_ = -1;
  if (bus_port < 0 || bus_port > 3) return false;
  ow_bus_ = bus_port;
  auto push_chip = [&](uint8_t tag, const uint8_t img[128]) {
    if (static_cast<int>(ow_chips_.size()) >= rwc::OW_MAX_CHIPS) return;
    OwChip c{};
    c.rom[0] = 0x2D;
    c.rom[1] = static_cast<uint8_t>(bus_port);
    c.rom[2] = tag;
    std::memcpy(c.img, img, 128);
    ow_chips_.push_back(c);
  };
  if (mod[bus_port].present && swap_ms[bus_port] == 0) {
    push_chip(0, mod[bus_port].img);
    int child = bus_port == 1 ? 4 : (bus_port == 2 ? 5 : -1);
    if (child >= 0 && mod[bus_port].key == "arm-h1a" && here(child)) push_chip(1, mod[child].img);
  }
  uint8_t etag = 2;
  for (const auto& ec : extra_ow[bus_port]) push_chip(etag++, ec.img);
  ow_done_ = false;
  return true;
}

rwc::OwSearch SimHal::ow_search_step(uint8_t rom[8], uint8_t max_bits) {
  if (ow_bus_ < 0 || ow_done_) return rwc::OwSearch::Done;
  uint8_t steps = (max_bits == 0 || max_bits > rwc::OW_SEARCH_BITS) ? rwc::OW_SEARCH_BITS : max_bits;
  if (ow_idx_ >= ow_chips_.size() || !det(ow_bus_)) {
    ow_account(0, 0, 960);
    ow_done_ = true;
    return rwc::OwSearch::Done;
  }
  uint32_t us = ow_bit_ == 0 ? (960u + 560u) : 0u;
  uint8_t rem = static_cast<uint8_t>(64 - ow_bit_);
  uint8_t take = steps < rem ? steps : rem;
  ow_bit_ = static_cast<uint8_t>(ow_bit_ + take);
  us += static_cast<uint32_t>(take) * 3u * 70u;
  ow_account(take, 0, us);
  if (ow_bit_ < 64) return rwc::OwSearch::Busy;
  std::memcpy(rom, ow_chips_[ow_idx_].rom, 8);
  ++ow_idx_;
  ow_bit_ = 0;
  if (ow_idx_ >= ow_chips_.size()) {
    ow_done_ = true;
    return rwc::OwSearch::FoundLast;
  }
  return rwc::OwSearch::Found;
}

bool SimHal::ow_read_begin(int bus_port, const uint8_t rom[8], uint16_t addr) {
  ++ow_reads_started;
  ow_account(0, 0, 960u + 12u * 560u);
  ow_read_chip_ = -1;
  ow_read_off_ = addr;
  ow_corrupt_this_ = false;
  if (bus_port < 0 || bus_port > 3 || bus_port != ow_bus_ || !det(bus_port) || addr >= 128) return false;
  for (size_t i = 0; i < ow_chips_.size(); ++i) {
    if (std::memcmp(ow_chips_[i].rom, rom, 8) == 0) {
      ow_read_chip_ = static_cast<int>(i);
      if (ow_corrupt_crc_once && ow_chips_[i].img[4] != 0x04) {
        ow_corrupt_crc_once = false;
        ow_corrupt_this_ = true;
      }
      return true;
    }
  }
  return false;
}

bool SimHal::ow_read_chunk(int bus_port, uint8_t* out, size_t n) {
  ow_account(0, static_cast<uint32_t>(n), static_cast<uint32_t>(n) * 8u * 70u);
  if (bus_port < 0 || bus_port > 3 || bus_port != ow_bus_ || ow_read_chip_ < 0 || !det(bus_port)) return false;
  if (n > rwc::OW_READ_CHUNK || ow_read_off_ + n > 128) return false;
  std::memcpy(out, ow_chips_[static_cast<size_t>(ow_read_chip_)].img + ow_read_off_, n);
  if (ow_corrupt_this_ && ow_read_off_ == 0 && n > 0) out[0] ^= 0xFF;
  ow_read_off_ += n;
  return true;
}

void SimHal::ow_abort() {
  if (ow_bus_ >= 0) ++ow_aborts;
  ow_bus_ = -1;
  ow_chips_.clear();
  ow_idx_ = 0;
  ow_bit_ = 0;
  ow_done_ = true;
  ow_read_chip_ = -1;
  ow_read_off_ = 0;
  ow_corrupt_this_ = false;
}

void SimHal::make_devices(int port) {
  const std::string& k = mod[port].key;
  int bus = bus_of(port);
  auto add = [&](uint8_t id, bool wheel) {
    SimServo s;
    std::memset(s.reg, 0, sizeof(s.reg));
    s.reg[0x05] = id;
    wr16(s.reg + 0x10, 1000);                // MAX_TORQUE 100 %
    s.reg[0x21] = wheel ? init_wheel_mode : 0;
    s.reg[0x37] = 1;                         // LOCK
    std::memcpy(s.eeprom, s.reg, sizeof(s.eeprom));
    wr16(s.reg + 0x30, 1000);
    wr16(s.reg + 0x38, 2048);
    wr16(s.reg + 0x2A, 2048);
    s.reg[0x3E] = 120;                       // 12.0 V
    s.reg[0x3F] = 30;                        // 30 °C
    s.owner = port;
    buses[bus][port * 256 + id] = s;
  };
  if (k == "head-h1a") { add(7, false); add(8, false); }
  if (k == "arm-h1a") for (uint8_t id = 1; id <= 5; ++id) add(id, false);
  if (k == "base-h1a") for (uint8_t id = 11; id <= 14; ++id) add(id, true);
  if (k == "hand-p1") add(6, false);
  if (k == "hand-v1") {
    std::memset(mod[port].sreg, 0, sizeof(mod[port].sreg));
    mod[port].sreg[0x03] = 0x01;             // READY
    mod[port].sreg[0x07] = 50;
  }
}

void SimHal::attach(int port, const std::string& key, const uint8_t img[128]) {
  if (mod[port].present) {                   // 换模块：先拔 80 ms，核心要看得见
    detach(port);
    swap_ms[port] = millis() + 80;
  }
  mod[port] = SimModule();
  mod[port].present = true;
  mod[port].key = key;
  std::memcpy(mod[port].img, img, 128);
  if (port == 3) { ring_alive = (img[0x43] & 0x10) != 0; ring_on_s = 0; }
  make_devices(port);
  update_latch();
}

void SimHal::detach(int port) {
  int bus = bus_of(port);
  for (auto it = buses[bus].begin(); it != buses[bus].end();) {
    if (it->second.owner == port) it = buses[bus].erase(it); else ++it;
  }
  mod[port].present = false;
  update_latch();
}

bool SimHal::powered(const SimServo& s) const {
  if (s.owner < 4) return eff_12v(s.owner) && mod[s.owner].present;
  int par = parent_of(s.owner);
  return eff_12v(par) && eff_5v(par) && mod[par].present && mod[par].key == "arm-h1a" && (tca_out[par] & 0x10) && here(s.owner);
}

SimServo* SimHal::servo(int bus, uint8_t id) {     // 同一总线上同号的舵机：取有电的那只
  auto b = buses.find(bus);
  if (b == buses.end()) return nullptr;
  SimServo* any = nullptr;
  for (auto& kv : b->second) {
    if (kv.second.reg[0x05] != id && (kv.first & 0xFF) != id) continue;
    if (powered(kv.second)) return &kv.second;
    if (!any) any = &kv.second;
  }
  return any;
}

size_t SimHal::bus_txrx(int bus, const uint8_t* tx, size_t n, uint8_t* rx, size_t rxmax, uint32_t) {
  update_latch();
  if (bus < 0 || bus >= 4 || !armed[bus]) return 0;          // SEL_ACT = SEL & PORT_ARMED（未布防时缓冲器高阻）
  if (n < 6 || tx[0] != 0xFF || tx[1] != 0xFF) return 0;
  uint8_t id = tx[2], len = tx[3], ins = tx[4];
  if (static_cast<size_t>(len) + 4 != n || chk(tx + 2, static_cast<size_t>(len) + 1) != tx[n - 1]) return 0;
  const uint8_t* prm = tx + 5;
  size_t np = static_cast<size_t>(len) - 2;
  auto write = [&](SimServo& s, uint8_t addr, const uint8_t* d, size_t k) {
    const bool was_on = s.reg[0x28] != 0;
    const int was_goal = rd16(s.reg + 0x2A);
    for (size_t j = 0; j < k && addr + j < 256; ++j) {
      size_t a = addr + j;
      if (a == 0x37 && d[j] == 0 && lock_stuck.count(bus * 256 + s.reg[0x05])) continue;
      if (a < sizeof(s.eeprom) && s.reg[0x37] != 0) continue;   // EPROM 上锁时忽略写入（与真实 STS3215 一致）
      s.reg[a] = d[j];
      if (a < sizeof(s.eeprom)) s.eeprom[a] = d[j];             // 解锁时同步写入 EEPROM
    }
    if (!s.reg[0x28]) return;
    const int goal = rd16(s.reg + 0x2A), pos = rd16(s.reg + 0x38);
    const int far = (s.owner >= 4 && mod[s.owner].key == "hand-p1") ? 70 : 57;   // 5°；夹爪过力时有意一次松 2 mm（65 步），放宽到 70
    if (s.reg[0x21] == 1) jumps += (!was_on && (rd16(s.reg + 0x2E) & 0x7FFF)) ? 1 : 0;   // 轮子：一上力就转
    else jumps += (std::abs(goal - pos) > far && (!was_on || std::abs(goal - was_goal) > far)) ? 1 : 0;
  };
  if (ins == 0x83) {                         // SYNC_WRITE：无应答
    if (np < 2) return 0;
    uint8_t addr = prm[0], per = prm[1];
    for (size_t off = 2; off + 1 + per <= np; off += 1u + per) {
      SimServo* sv = servo(bus, prm[off]);
      if (sv && powered(*sv) && !dead_servos.count(bus * 256 + prm[off])) write(*sv, addr, prm + off + 1, per);
    }
    return 0;
  }
  SimServo* s = servo(bus, id);
  if (!s || !powered(*s) || dead_servos.count(bus * 256 + id)) return 0;          // 不在、没电或故障：超时
  uint8_t out[80];
  size_t m = 0;
  out[m++] = 0xFF; out[m++] = 0xFF; out[m++] = id;
  size_t lenpos = m++;
  out[m++] = 0;                              // 错误位
  if (ins == 0x02 && np == 2) {
    for (uint8_t j = 0; j < prm[1] && m < 70; ++j) out[m++] = s->reg[(prm[0] + j) & 0xFF];
  } else if (ins == 0x03 && np >= 1) {
    write(*s, prm[0], prm + 1, np - 1);
  } else if (ins != 0x01) {
    return 0;
  }
  out[lenpos] = static_cast<uint8_t>(m - 3);  // LEN = 参数数 + 2
  out[m] = chk(out + 2, m - 2);
  ++m;
  if (!rx || m > rxmax) return 0;
  std::memcpy(rx, out, m);
  return m;
}

float SimHal::grip_width(int port) {
  SimServo* s = servo(bus_of(port), 6);
  if (!s) return OPEN_MM;
  int zero = static_cast<int16_t>(rd16(mod[port].img + 0x68));
  float deg = (static_cast<int>(rd16(s->reg + 0x38)) - zero) * 360.0f / 4096.0f;
  return OPEN_MM - deg * PI_F / 180.0f * MM_PER_RAD;
}

bool SimHal::i2c_read(int port, uint8_t addr, uint8_t reg, uint8_t* buf, size_t n) {
  update_latch();
  if (!rst_sys()) return false;                              // TCA9546A ~RESET 处于低电平复位态
  mux_reset = false;
  int bus = bus_of(port);
  // 臂板 TCA9534（5 V 供电）
  if (addr == 0x20 && (bus == 1 || bus == 2) && mod[bus].present && mod[bus].key == "arm-h1a" && eff_5v(bus)) {
    int w = bus == 1 ? 4 : 5;
    uint8_t in = 0xFF;
    in = static_cast<uint8_t>((in & ~0x11) | (tca_out[bus] & 0x11));
    if (here(w)) in &= static_cast<uint8_t>(~0x02);
    if (teach[bus]) in &= static_cast<uint8_t>(~0x04);
    for (size_t k = 0; k < n; ++k) {
      uint8_t r = static_cast<uint8_t>(reg + k);
      buf[k] = r == 0 ? in : (r == 1 ? tca_out[bus] : (r == 3 ? tca_cfg[bus] : 0));
    }
    return true;
  }
  // 腕口模块：要臂板开了腕口 5 V
  int wport = port >= 4 ? port : -1;
  bool wrist_on = wport >= 0 && here(wport) && mod[bus].present && mod[bus].key == "arm-h1a" && eff_5v(bus) && (tca_out[bus] & 0x01);
  if (addr == 0x2A && wrist_on && mod[wport].key == "hand-p1") {   // NAU7802
    if (mod[wport].nau_dead) return false;
    if (reg == 0x12 && n == 3) {
      float scale, f = 0;
      int32_t off;
      std::memcpy(&scale, mod[wport].img + 0x60, 4);
      std::memcpy(&off, mod[wport].img + 0x64, 4);
      SimModule& m = mod[wport];
      float w = grip_width(wport);
      if (m.obj && w < m.obj_w) f = m.obj_k * (m.obj_w - w);
      int32_t raw = off + (scale > 0 ? static_cast<int32_t>(std::lround(f / scale)) : 0);
      buf[0] = static_cast<uint8_t>(raw >> 16); buf[1] = static_cast<uint8_t>(raw >> 8); buf[2] = static_cast<uint8_t>(raw);
      return true;
    }
    for (size_t k = 0; k < n; ++k) buf[k] = mod[wport].nreg[(reg + k) & 0x1F];   // 其余寄存器：PUR、CALS 等
    return true;
  }
  if (addr == 0x40 && wrist_on && mod[wport].key == "hand-v1") {
    for (size_t k = 0; k < n; ++k) buf[k] = mod[wport].sreg[(reg + k) & 0xFF];
    return true;
  }
  if (addr == rwc::GUARD_ADDR && port == 3 && mod[3].present && eff_5v(3) && ring_alive && reg == 0 && n == rwc::GUARD_LEN) {
    rwc::guard_pack(ring, buf);
    return true;
  }
  if (addr == 0x6A && port == 3 && mod[3].present && mod[3].key == "base-h1a" && eff_5v(3)) {   // IMU
    uint8_t r[0x30] = {0};
    r[0x0F] = 0x6A;
    float rate = 0.0f;
    if (reg == 0x22 && n >= 6) {
      const uint32_t now = millis();
      if (imu_seen_ && now > imu_last_ms_) {
        const float dt_imu = static_cast<float>(now - imu_last_ms_) / 1000.0f;
        rate = (tilt_now_ - tilt_imu_) / dt_imu;
      }
      tilt_imu_ = tilt_now_;
      imu_last_ms_ = now;
      imu_seen_ = true;
    }
    const float t = tilt_now_ * PI_F / 180.0f, d = tilt_dir * PI_F / 180.0f;
    // 加速度计量的是重力加车体加速度；陀螺仪带 2 °/s 零偏，按两次采样窗口平均角速度上报避免 10 ms/20 ms 拍频混叠
    const float acc[3] = {std::sin(t) * std::sin(d) + acc_[0] / 9810.0f, -std::sin(t) * std::cos(d) + acc_[1] / 9810.0f, std::cos(t)};
    const float gyr[3] = {-rate * std::cos(d) + 2.0f, -rate * std::sin(d) - 2.0f, 1.0f};
    for (int k = 0; k < 3; ++k) {
      wr16(r + 0x22 + 2 * k, static_cast<uint16_t>(static_cast<int16_t>(std::lround(gyr[k] / 0.00875f))));
      wr16(r + 0x28 + 2 * k, static_cast<uint16_t>(static_cast<int16_t>(std::lround(acc[k] / 0.000061f))));
    }
    for (size_t k = 0; k < n; ++k) buf[k] = (reg + k) < sizeof(r) ? r[reg + k] : 0;
    return true;
  }
  return false;
}

bool SimHal::i2c_write(int port, uint8_t addr, uint8_t reg, const uint8_t* buf, size_t n) {
  update_latch();
  if (!rst_sys()) return false;                              // TCA9546A ~RESET 处于低电平复位态
  mux_reset = false;
  int bus = bus_of(port);
  if (addr == 0x20 && (bus == 1 || bus == 2) && mod[bus].present && mod[bus].key == "arm-h1a" && eff_5v(bus)) {
    for (size_t k = 0; k < n; ++k) {
      uint8_t r = static_cast<uint8_t>(reg + k);
      if (r == 1) tca_out[bus] = buf[k];
      if (r == 3) tca_cfg[bus] = buf[k];
    }
    sync_power();
    return true;
  }
  int wport = port >= 4 ? port : -1;
  bool wrist_on = wport >= 0 && here(wport) && mod[bus].present && mod[bus].key == "arm-h1a" && eff_5v(bus) && (tca_out[bus] & 0x01);
  if (addr == 0x2A && wrist_on && mod[wport].key == "hand-p1") {   // NAU7802：复位、上电、校准（校准立即完成）
    SimModule& m = mod[wport];
    if (m.nau_dead) return false;
    for (size_t k = 0; k < n; ++k) {
      uint8_t r = static_cast<uint8_t>((reg + k) & 0x1F), v = buf[k];
      if (r == 0x00) {
        if (v & 0x01) { std::memset(m.nreg, 0, sizeof(m.nreg)); continue; }
        v = static_cast<uint8_t>((v & ~0x28) | ((v & 0x02) ? 0x08 : 0));   // PUD → PUR 置位
      }
      if (r == 0x02 && (v & 0x04)) { v = static_cast<uint8_t>(v & ~0x04); ++m.nau_cals; }   // CALS 写入即完成
      m.nreg[r] = v;
    }
    return true;
  }
  if (addr == 0x40 && wrist_on && mod[wport].key == "hand-v1") {
    SimModule& m = mod[wport];
    for (size_t k = 0; k < n; ++k) m.sreg[(reg + k) & 0xFF] = buf[k];
    if (reg == 0x08) m.hb_ms = millis();
    if (reg == 0x3E && buf[0] == 1) { m.sreg[0x3F] = 1; m.act_t = 0; }
    if (reg == 0x05 && (buf[0] & 0x02) && m.sreg[0x3F] == 1) { m.sreg[0x3F] = 3; m.act_t = -1; }
    return true;
  }
  if (addr == 0x6A && port == 3 && mod[3].present && eff_5v(3)) {
    imu_seen_ = false;
    tilt_imu_ = tilt_now_;
    return true;
  }
  return false;
}

bool SimHal::read_power_ina219(uint16_t& bus_mv, int32_t& current_ma) {
  ++ina219_reads;
  if (!ina219_present) return false;
  uint16_t braw = static_cast<uint16_t>(((static_cast<uint32_t>(ina219_bus_mv) / 4u) & 0x1FFFu) << 3);
  int32_t slsb = ina219_current_ma / 5;
  if (slsb > 32767) slsb = 32767;
  if (slsb < -32768) slsb = -32768;
  bus_mv = rwc::ina219_decode_bus_mv(braw);
  current_ma = rwc::ina219_decode_current_ma(static_cast<int16_t>(slsb));
  return true;
}

// 轮子：按转速寄存器和加速度寄存器转；没电的靠滚动阻力慢下来（计算书第 11 节）；卡住的不转。车体跟着轮子走
void SimHal::step_base(float dt) {
  if (!mod[3].present) {
    imu_seen_ = false;
    tilt_imu_ = tilt_now_;
    return;
  }
  float vx = 0, vy = 0, wz = 0;
  for (auto& kv : buses[3]) {
    SimServo& s = kv.second;
    const uint16_t g = rd16(s.reg + 0x2E);
    const bool drive = powered(s) && s.reg[0x28];
    const float goal = drive ? ((g & 0x8000) ? -1.0f : 1.0f) * (g & 0x7FFF) : 0.0f;
    const float per_mm = 4096.0f / (2.0f * PI_F * 50.0f);
    const float a = drive ? (s.reg[0x29] ? s.reg[0x29] * 100.0f : 1e9f) : 276.0f * per_mm;
    s.wv += std::fmax(-a * dt, std::fmin(a * dt, goal - s.wv));
    if (stuck_servos.count(3 * 256 + s.reg[0x05])) s.wv = 0;
    s.wp = std::fmod(s.wp + s.wv * dt + 4096.0f, 4096.0f);
    const uint16_t sp = static_cast<uint16_t>(std::lround(std::fabs(s.wv)) | (s.wv < 0 ? 0x8000 : 0));
    wr16(s.reg + 0x38, static_cast<uint16_t>(static_cast<int>(s.wp) & 0xFFF));
    wr16(s.reg + 0x3A, sp);
    const float ph = (45.0f + 90.0f * ((kv.first & 0xFF) - 11)) * PI_F / 180.0f, rim = -s.wv / per_mm;
    vx += -std::sin(ph) * rim / 2; vy += std::cos(ph) * rim / 2; wz += rim / (4 * 194.0f);
  }
  acc_[0] = (vx - vel_[0]) / dt; acc_[1] = (vy - vel_[1]) / dt;
  vel_[0] = vx; vel_[1] = vy;
  const double yaw = world.pose[2] * SimWorld::PI / 180;
  world.pose[0] += (vx * std::cos(yaw) - vy * std::sin(yaw)) * dt;
  world.pose[1] += (vx * std::sin(yaw) + vy * std::cos(yaw)) * dt;
  world.pose[2] += static_cast<double>(wz * dt * 180.0f / PI_F);
  tilt_now_ += std::fmax(-60 * dt, std::fmin(60 * dt, tilt - tilt_now_));
  if (!eff_5v(3)) {
    imu_seen_ = false;
    tilt_imu_ = tilt_now_;
  }
}

void SimHal::step_ring(float dt) {           // 每 10 ms 一轮，测距每 33 ms 更新一次
  if (!eff_5v(3)) { ring = rwc::GuardBlock(); ring_on_s = 0; ring_t_ = 0.01f; range_t_ = 0; return; }
  ring_on_s += dt;
  ring_t_ += dt;
  if (ring_t_ < 0.0099f) return;
  range_t_ -= ring_t_;
  ring_t_ = 0;
  ++ring.seq;
  ring.status = static_cast<uint8_t>(ring_on_s >= ring_boot ? ring_status : ring_status & ~1);
  ring.fault = ring_fault;
  world.edge_bump(ring);
  if (range_t_ <= 0) { range_t_ = 0.033f; world.ranges(ring); }
}

void SimHal::step(float dt) {
  id_reads_tick = 0;
  ow_bytes_tick = 0;
  ow_bits_tick = 0;
  ow_us_tick = 0;
  uint32_t now = millis();
  for (uint32_t& t : swap_ms) if (t && now >= t) t = 0;
  update_latch();
  if (confirm_until && now >= confirm_until) confirm_until = 0;
  if (dt > 0) { step_base(dt); step_ring(dt); }
  for (auto& b : buses) {
    for (auto& kv : b.second) {
      SimServo& s = kv.second;
      bool on = powered(s);
      if (!on || !s.reg[0x28] || s.reg[0x21] == 1) continue;   // 没电、没上力或轮模式：位置不跟
      if (stuck_servos.count(b.first * 256 + s.reg[0x05])) continue;   // 被挡住：有力也走不动
      uint16_t goal = rd16(s.reg + 0x2A);
      if (s.owner >= 4 && mod[s.owner].key == "hand-p1") {      // 夹爪：碰到物体后被挡住，力不超过力矩上限
        SimModule& m = mod[s.owner];
        int zero = static_cast<int16_t>(rd16(m.img + 0x68));
        float wgoal = OPEN_MM - (static_cast<int>(goal) - zero) * 360.0f / 4096.0f * PI_F / 180.0f * MM_PER_RAD;
        float tl = rd16(s.reg + 0x30) / 1000.0f * 2.94f;        // N·m
        float fmax = tl / (2.0f * 0.010f);                      // 一只齿轮推两根齿条
        float w = wgoal;
        if (m.obj && w < m.obj_w - fmax / m.obj_k) w = m.obj_w - fmax / m.obj_k;
        float deg = (OPEN_MM - w) / MM_PER_RAD * 180.0f / PI_F;
        int st = zero + static_cast<int>(std::lround(deg * 4096.0f / 360.0f));
        wr16(s.reg + 0x38, static_cast<uint16_t>(st < 0 ? 0 : (st > 4095 ? 4095 : st)));
        continue;
      }
      wr16(s.reg + 0x38, goal);              // 头、臂：跟随目标（固件每拍都发插值后的目标）
    }
  }
  for (int w = 4; w < 6; ++w) {             // 吸盘手：动作 0.5 s 完成
    SimModule& m = mod[w];
    if (!m.present || m.key != "hand-v1" || m.act_t < 0) continue;
    m.act_t += dt;
    if (m.act_t >= 0.5f) {
      m.sreg[0x3F] = 2;
      m.act_t = -1;
      float vac = m.sreg[0x20] == 0 ? -60.0f : 0.0f, hold = m.sreg[0x20] == 0 ? 1.0f : 0.0f;
      std::memcpy(m.sreg + 0x80, &vac, 4);
      std::memcpy(m.sreg + 0x84, &hold, 4);
    }
  }
}
