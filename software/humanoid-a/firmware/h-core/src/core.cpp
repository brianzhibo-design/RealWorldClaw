#include "core.hpp"

#include <cmath>
#include <cstdarg>
#include <cstdio>
#include <cstring>

#include "manifest_tables.hpp"
#include "sts.hpp"

namespace rwc {
namespace {
// 截断时去掉末尾不完整的 UTF-8 序列（中文 3 字节，缓冲区满时不能切出半个字发给上位机）
void utf8_trim(char* s) {
  size_t n = std::strlen(s), i = n, cont = 0;
  while (i > 0 && cont < 4 && (static_cast<uint8_t>(s[i - 1]) & 0xC0) == 0x80) { --i; ++cont; }
  if (i == 0) { if (cont) s[0] = 0; return; }
  uint8_t lead = static_cast<uint8_t>(s[i - 1]);
  size_t need = lead < 0x80 ? 0 : (lead & 0xE0) == 0xC0 ? 1 : (lead & 0xF0) == 0xE0 ? 2 : (lead & 0xF8) == 0xF0 ? 3 : 99;
  if (lead < 0x80) { if (cont) s[i] = 0; return; }
  if (need != cont) s[i - 1] = 0;
}
__attribute__((format(printf, 3, 4))) void sfmt(char* dst, size_t cap, const char* fmt, ...) {
  if (!cap) return;
  va_list ap;
  va_start(ap, fmt);
  std::vsnprintf(dst, cap, fmt, ap);
  va_end(ap);
  utf8_trim(dst);
}
const int PARENT[NPORT] = {-1, -1, -1, -1, 1, 2};
const uint8_t KIND[NPORT] = {1, 2, 2, 3, 4, 4};
const char* const KIND_NAME[5] = {"?", "neck", "shoulder", "waist", "wrist"};
const char* const SEV[3] = {"info", "warning", "critical"};
enum : uint8_t { S_HOST = 1, S_ESTOP = 2, S_BATT = 4, S_OVERCURRENT = 8 };
constexpr uint8_t TCA = 0x20, NAU = 0x2A, SMART = 0x40, IMU = 0x6A;
constexpr float PI_F = 3.14159265f;
constexpr float BASE_R = 194.0f, WHEEL_R = 50.0f, OPEN_MM = 56.0f;
constexpr float YAW_K = 180.0f / PI_F / BASE_R;   // 轮缘 mm → 度
constexpr float BATT_WARN = 10.8f, BATT_CUT = 9.9f;
constexpr uint32_t REARM_STEP_MS = 20;            // 急停复电错峰间隔：单口 5 V / 12 V 各稳压 20 ms（防四口同启冲击 30 A 总险）
constexpr uint32_t INA219_POLL_MS = 100;          // 电源板 INA219（0x45，2 mΩ）遥测轮询周期：10 Hz
constexpr uint32_t OW_DETECT_TIMEOUT_MS = 1500;  // 单口分片识别超时（4 芯全重试 80 拍 ≈ 800 ms，留足节拍抖动余量）
constexpr uint8_t OW_CRC_MAX_RETRIES = 1;        // 每颗芯片记录 CRC-16 校验失败最多重读 1 次（共 2 次尝试）
// 夹爪舵机 EEPROM 力矩上限（0.1 % 额定）：15.0 % × 2.94 N·m = 0.441 N·m；
// 一只齿轮（节圆半径 10 mm）推两根齿条：每指夹持力 ≤ 0.441 / (2 × 0.010) ≈ 22 N（齿条效率按 1 计；压低对 2 kg 称重梁过载，仍高于 20 N 软件上限）。
constexpr uint16_t GRIP_TORQUE_CAP = 150;
// 软指（Fin Ray，p.kit == 1）固件侧夹持力上限（N），与 hand-p1.json x_h.finray_force_max 一致。
constexpr double FINRAY_FORCE_MAX = 8.0;
constexpr uint32_t OVER_FORCE_BACKOFF_MS = 200;
constexpr uint8_t NAU_ERR_MAX = 3;
// 底盘 halt 写入的轮舵机加速度寄存器 sts::ACC（0x29）：按 STS3215 手册 1 单位 = 100 steps/s²（未实测）。
// 73 × 100 / 4096 × 2π × 50 mm/s² ≈ 560 mm/s²（轮缘）≈ 792 mm/s²（45° X 全向直行，≤ accel_max 800 mm/s²，避免 0 = 无限制急刹）。
constexpr uint8_t WHEEL_STOP_ACC = 73;
// 舵机在线监视：连续没应答这么多次、又至少过了这么久，才算失联；失联后连续应答这么多次才算回来。
constexpr uint8_t SERVO_MISS_MAX = 5, SERVO_BACK_N = 10;
constexpr uint32_t SERVO_LOST_MS = 200;
constexpr uint32_t SERVO_BOOT_MS = 1000;          // 上电后等舵机应答的最长时间（舵机启动时间没有实测数据）
// 到位检查：规划走完后，每个关节的实测角要在目标附近。5° 是估计值，首台按实际下垂量收紧（BRINGUP-001）。
constexpr float ARRIVE_TOL = 5.0f;                // 度（头、臂）
constexpr float OPEN_TOL = 3.0f;                  // mm（夹爪）
constexpr uint32_t ARRIVE_MS = 800;
constexpr double HOT_RELEASE = 10.0;              // 过热锁定：降到上限以下 10 °C 才解除
// 电压：几只舵机同时起动会瞬间跌压，低于门限要持续一段时间才算数；跌到 9.0 V 以下（3.0 V/芯）或采样断线，只等 200 ms。
constexpr float BATT_FLOOR = 9.0f;
constexpr uint32_t BATT_HOLD_MS = 1000, BATT_FLOOR_MS = 200;
constexpr uint32_t FOLD_MS = 8000;                // 低电收臂最多用多久，之后断力
constexpr float FOLD_DEG_S = 45.0f;
// 急停：按下 3 s 后 12 V 还在 = 切断路径坏了（母线电容放电最坏约 1.2 s）；检测线说没按、12 V 却断了 0.2 s = 当急停处理
constexpr uint32_t RAIL_OFF_MS = 3000, RAIL_GONE_MS = 200;
constexpr double BENCH_S = 600.0;                 // 检修模式最长多久
constexpr uint8_t HF_GUARD = 0x10;                // 身份记录 h_flags（0x43）位 4：底盘装了感知系统
// 底盘走位和转不动（和上位机 sim/modules.py 的 BaseSim 一致）
constexpr float STALL_RIM = 20.0f, V_MIN = 8.0f, W_MIN = 2.5f, POS_TOL = 1.0f, YAW_TOL = 0.4f;
constexpr uint32_t STALL_MS = 300;
constexpr float BLOCK_S = 3.0f, CLEAR_S = 0.5f, IDLE_S = 1.5f;
// 手臂碰到东西：动着时实测落后规划超过 8° + 0.2 s × 角速度；停着、底盘在开时被顶偏超过 6°
constexpr float TOUCH_DEG = 8.0f, TOUCH_LAG = 0.2f, PUSH_DEG = 6.0f;
const char* const GUARD_STATE[5] = {"none", "starting", "ok", "limited", "fault"};

float clampf(float v, float lo, float hi) { return v < lo ? lo : (v > hi ? hi : v); }
float min_jerk(float s) {
  s = clampf(s, 0.0f, 1.0f);
  return s * s * s * (10.0f - 15.0f * s + 6.0f * s * s);
}
uint16_t rd16(const uint8_t* p) { return static_cast<uint16_t>(p[0] | (p[1] << 8)); }
bool eq(const char* a, const char* b) { return std::strcmp(a, b) == 0; }
bool key_is(const Port& p, const char* k) { return p.spec && eq(p.spec->key, k); }
// 舵机所在关节的名字，和清单属性的后缀一致
void joint_name(const Port& p, int k, char out[8]) {
  if (key_is(p, "head-h1a")) sfmt(out, 8, "%s", k == 0 ? "yaw" : "pitch");
  else if (key_is(p, "hand-p1")) sfmt(out, 8, "grip");
  else sfmt(out, 8, "%c%d", key_is(p, "base-h1a") ? 'w' : 's', k + 1);
}
void lost_text(const Port& p, int k, char* out, size_t cap) {
  char jn[8];
  joint_name(p, k, jn);
  sfmt(out, cap, "舵机 %u（%s）%s", p.spec->servos[k].id, jn, ((p.rebooted >> k) & 1u) ? "重启过" : "没有应答");
}
int first_bit(uint8_t v) { int k = 0; while (k < 7 && !(v & (1u << k))) ++k; return k; }
float grip_mm(const Port& p, float deg) {
  return clampf(OPEN_MM - deg * PI_F / 180.0f * p.spec->servos[0].mm_per_rad, 0.0f, OPEN_MM);
}
// 腕口是否需要 12 V：无源工具（class == 0x06，如 T1/G1）或 H 扩展声明 v12_max_ma == 0（10 mA 单位）时保持 12 V 断开
bool wrist_needs_12v(const Port& p) {
  if (!p.rec_ok || !p.spec) return false;
  if (p.rec[4] == 0x06) return false;
  if (p.rec[2] == 0x21 && rd16(p.rec + 0x44) == 0) return false;
  return true;
}
void put_f32(uint8_t* p, float v) { std::memcpy(p, &v, 4); }   // ESP32 和主机都是小端
void fmt_num(char* out, size_t cap, double v) {                  // 和 Python 的 str(float) 大致一样
  if (std::fabs(v - std::nearbyint(v)) < 1e-9 && std::fabs(v) < 1e15) sfmt(out, cap, "%.1f", v);
  else sfmt(out, cap, "%g", v);
}
void safe_list(mp::Writer& w, uint8_t safe) {     // 按字母序，和上位机 sorted() 一致
  int n = ((safe & S_BATT) ? 1 : 0) + ((safe & S_ESTOP) ? 1 : 0) + ((safe & S_HOST) ? 1 : 0) +
          ((safe & S_OVERCURRENT) ? 1 : 0);
  w.arr(static_cast<uint32_t>(n));
  if (safe & S_BATT) w.str("battery");
  if (safe & S_ESTOP) w.str("estop");
  if (safe & S_HOST) w.str("host_timeout");
  if (safe & S_OVERCURRENT) w.str("overcurrent");
}
}  // namespace

const char* pstate_name(PState s) {
  switch (s) {
    case PState::Empty: return "empty";
    case PState::Detect: case PState::Power5: case PState::Power12: return "powering";
    case PState::Ready: return "ready";
    case PState::Fault: return "fault";
    case PState::Unknown: return "unknown";
    case PState::Mismatch: return "mismatch";
  }
  return "?";
}

Core::Core(Hal& hal) : hal_(hal) {
  disarmed_ = true;
  hal_.set_sys_arm(false);                                   // 初始化期间保持全部硬件锁存撤防
  for (int i = 0; i < NPORT; ++i) {
    ports_[i].id = i;
    if (i < 4) power(i, false, false);                       // 清零 EN_5V_MCU / EN_12V_MCU（应对软复位后 TCA9535 残留）
  }
  last_tick_ = hal_.millis();
  if (!hal_.estop()) {                                       // 非急停状态下才允许后续按口脉冲布防（各口仍未布防）
    hal_.set_sys_arm(true);
    disarmed_ = false;
  } else {
    safe_ |= S_ESTOP;                                        // 急停冷启动同步置位，避免首次 tick 前松开急停出现 disarmed_=true 且 safe_=0
  }
}

// ================================================================ 上位机链路
void Core::poll() {
  uint8_t buf[256];
  for (;;) {
    size_t n = hal_.host_read(buf, sizeof(buf));
    if (!n) break;
    dfr_.feed(buf, n, [this](const uint8_t* raw, size_t m) { on_frame(raw, m); });
  }
}

void Core::send(uint8_t type, const mp::Writer& w, uint16_t ref, uint8_t flags, bool force) {
  if (!hello_ && !force) return;
  if (!w.ok()) return;                                   // 缓冲区不够：是核心的错，主机测试会抓
  size_t m = frame_build(type, flags, ++seq_, ref, w.data(), w.size(), wire_, sizeof(wire_));
  if (m) hal_.host_write(wire_, m);
}

void Core::send_err(uint16_t ref, uint8_t code, const char* detail) {
  mp::Writer w(tx_, sizeof(tx_));
  w.map(4);
  w.kvi("code", code);
  w.kv("name", err_name(code));
  w.kvi("ref", ref);
  w.kv("detail", detail ? detail : "");
  send(ERROR, w, ref, 0, true);
}

void Core::emit(int port, const char* ev, const char* source, const char* severity, const Kv* kv, int n, uint64_t t) {
  if (!hello_) {                                          // 链路没起来：先攒着，下次握手后补发
    for (auto& q : q_) {
      if (q.used) continue;
      q.used = true;
      q.t = t_us();
      q.port = static_cast<int8_t>(port);
      sfmt(q.ev, sizeof(q.ev), "%s", ev);
      sfmt(q.src, sizeof(q.src), "%s", source);
      sfmt(q.sev, sizeof(q.sev), "%s", severity);
      q.n = static_cast<uint8_t>(n > 3 ? 3 : n);
      for (int k = 0; k < q.n; ++k) {
        sfmt(q.kv[k].k, sizeof(q.kv[k].k), "%s", kv[k].k);
        q.kv[k].t = kv[k].t;
        q.kv[k].f = kv[k].f;
        sfmt(q.kv[k].s, sizeof(q.kv[k].s), "%s", kv[k].s ? kv[k].s : "");
      }
      return;
    }
    return;                                               // 攒满了：丢最新的（握手后 LIST_PORTS 能补全状态）
  }
  mp::Writer w(tx_, sizeof(tx_));
  w.map(6);
  w.kvi("port", port);
  w.kv("event", ev);
  w.kv("source", source);
  w.kvi("t_us", static_cast<int64_t>(t ? t : t_us()));      // 补发的旧事件带发生时的时刻：上位机靠它分清新旧
  w.str("data");
  w.map(static_cast<uint32_t>(n));
  for (int k = 0; k < n; ++k) {
    w.str(kv[k].k);
    switch (kv[k].t) {
      case 's': w.str(kv[k].s ? kv[k].s : ""); break;
      case 'b': w.boolean(kv[k].f != 0.0); break;
      case 'i': w.i64(static_cast<int64_t>(kv[k].f)); break;
      default: w.f64(kv[k].f);
    }
  }
  w.kv("severity", severity);
  send(EVENT, w, 0);
}

void Core::sys_event(int port, const char* ev, const Kv* kv, int n) {
  bool crit = eq(ev, "safe_stop") || eq(ev, "estop_pressed") || eq(ev, "host_timeout") || eq(ev, "overcurrent") ||
              eq(ev, "servo_lost") || eq(ev, "estop_fault");
  bool warn = eq(ev, "battery_low") || eq(ev, "power_thermal_warn");
  emit(port, ev, "core", crit ? "critical" : (warn ? "warning" : "info"), kv, n);
}

bool Core::has_event(const Port& p, const char* ev) const {
  if (!p.spec || !p.spec->events) return false;
  for (int k = 0; p.spec->events[k].id; ++k) if (eq(p.spec->events[k].id, ev)) return true;
  return false;
}

void Core::mod_event(Port& p, const char* ev, const Kv* kv, int n) {
  if (!p.spec || !p.spec->events) return;
  const EventSpec* e = nullptr;
  for (int k = 0; p.spec->events[k].id; ++k) if (eq(p.spec->events[k].id, ev)) e = &p.spec->events[k];
  if (!e) return;                                         // 清单没声明的事件不发
  emit(p.id, ev, "module", SEV[e->severity < 3 ? e->severity : 0], kv, n);
  if (e->reaction) {                                      // 清单 core_reaction：stop / power_off
    if (p.run.active) finish(p, "aborted", OK, ev);
    halt(p);
    if (e->reaction == 2) cut_port(p, ev);
  }
}

// 切掉一个口的 5 V 和 12 V，口进故障状态；要 reset 或重新插拔才能恢复
void Core::cut_port(Port& p, const char* why) {
  relax(p);
  for (int c = 4; c < NPORT; ++c)
    if (PARENT[c] == p.id && ports_[c].st != PState::Empty) detach(ports_[c], "上级口断电");
  power(p.id, false, false);
  p.st = PState::Fault;
  p.output = false;
  sfmt(p.detail, sizeof(p.detail), "%s，已断电", why);
}

void Core::flush_events() {
  for (auto& q : q_) {
    if (!q.used) continue;
    q.used = false;
    Kv kv[3];
    for (int k = 0; k < q.n; ++k) kv[k] = Kv{q.kv[k].k, q.kv[k].t, q.kv[k].f, q.kv[k].s};
    emit(q.port, q.ev, q.src, q.sev, kv, q.n, q.t);
  }
}

void Core::on_frame(const uint8_t* raw, size_t n) {
  FrameHdr h;
  const uint8_t* pl = nullptr;
  if (!frame_parse(raw, n, h, pl)) { ++dfr_.errors; return; }        // E_FRAME：只计数，不回
  static const uint8_t EMPTY_MAP[1] = {0x80};
  if (!(h.len ? doc_.parse(pl, h.len) : doc_.parse(EMPTY_MAP, 1))) { ++dfr_.errors; return; }
  if (!doc_.root() || doc_.root()->t != mp::T::Map) { ++dfr_.errors; return; }
  last_rx_ = hal_.millis();
  if (h.ver != PROTO_VER) return send_err(h.seq, E_VERSION, "帧版本不对");
  if (h.type == HELLO) return h_hello(doc_, h.seq);
  if (h.type == PING) {
    // 失联超时后握手状态已清：回“先发 HELLO”，上位机据此重新握手（只回 PONG 的话上位机会一直停在保护停止）
    if (!hello_) return send_err(h.seq, E_VERSION, "先发 HELLO");
    mp::Writer w(tx_, sizeof(tx_));
    w.map(2);
    w.kvi("t_core_us", static_cast<int64_t>(t_us()));
    w.str("t_host_us");
    const mp::Val* th = doc_.get(doc_.root(), "t_host_us");
    if (th && th->t == mp::T::Int) w.i64(th->i);
    else if (th && th->t == mp::T::Float) w.f64(th->f);
    else w.nil();
    send(PONG, w, h.seq, 0, true);
    return;
  }
  if (!hello_) return send_err(h.seq, E_VERSION, "先发 HELLO");
  switch (h.type) {
    case LIST_PORTS: return h_list_ports(h.seq);
    case GET_IDENTITY: return h_identity(doc_, h.seq);
    case READ: return h_read(doc_, h.seq);
    case INVOKE: return h_invoke(doc_, h.seq);
    case SUBSCRIBE: return h_subscribe(doc_, h.seq);
    case UNSUBSCRIBE: return h_unsubscribe(doc_, h.seq);
    case STOP_ALL: return h_stop_all(h.seq);
    case LIMITS_GET: return h_limits_get(doc_, h.seq);
    case LIMITS_LOWER: return h_limits_lower(doc_, h.seq);
    case PORT_CTRL: return h_port_ctrl(doc_, h.seq);
    default: {
      char d[24];
      sfmt(d, sizeof(d), "类型 0x%02x", h.type);
      return send_err(h.seq, E_UNSUPPORTED, d);
    }
  }
}

// ================================================================ 消息
void Core::h_hello(const mp::Doc& d, uint16_t ref) {
  const mp::Val* vs = d.get(d.root(), "versions");
  const char* chosen = nullptr;
  if (vs && vs->t == mp::T::Arr) {
    for (uint32_t k = 0; k < vs->n; ++k) {
      if (mp::Doc::is_str(d.child(vs, k), "2.1")) chosen = "2.1";
      else if (mp::Doc::is_str(d.child(vs, k), "2.0") && !chosen) chosen = "2.0";
    }
  }
  if (!chosen) return send_err(ref, E_VERSION, "支持：2.1,2.0");
  hello_ = true;
  for (auto& s : subs_) s.used = false;                 // 新会话：订阅清空，上位机重订
  if (safe_ & S_HOST) {
    safe_ &= static_cast<uint8_t>(~S_HOST);
    poll_estop();
    if (!safe_) {
      if (disarmed_) {
        rearm_ports(false, 0);
      } else {
        for (auto& p : ports_) p.output = true;
      }
    }
  }
  mp::Writer w(tx_, sizeof(tx_));
  w.map(8);
  w.kv("version", chosen);
  w.kv("fw", "h-core-0.1.0");
  w.kv("board", "RWC-H-CORE");
  w.kvi("ports", NPORT);
  w.str("caps"); w.arr(4); w.str("h_bus"); w.str("smart_i2c"); w.str("subports"); w.str("stop_all");
  w.kvi("max_frame", MAX_FRAME);
  w.str("safe_stop"); safe_list(w, safe_);
  w.kvi("t_us", static_cast<int64_t>(t_us()));
  send(HELLO_ACK, w, ref);
  flush_events();
}

void Core::h_list_ports(uint16_t ref) {
  constexpr size_t MAX_PAYLOAD = MAX_FRAME - HDR_LEN - 4;
  auto encode = [&](mp::Writer& wr, bool include_detail, size_t max_detail) {
    wr.map(2);
    wr.str("ports");
    wr.arr(NPORT);
    for (auto& p : ports_) {
      bool rec = p.rec_ok && p.st != PState::Empty && p.st != PState::Detect;
      char dtmp[sizeof(Port::detail)] = {0};
      if (include_detail && p.detail[0] && max_detail > 0) {
        size_t len = std::strlen(p.detail);
        size_t take = len < max_detail ? len : max_detail;
        if (take >= sizeof(dtmp)) take = sizeof(dtmp) - 1;
        std::memcpy(dtmp, p.detail, take);
        dtmp[take] = 0;
        utf8_trim(dtmp);
      }
      bool has_d = dtmp[0] != 0;
      int n = 3 + (has_d ? 1 : 0) + (PARENT[p.id] >= 0 ? 1 : 0) + (rec ? 5 : 0);
      wr.map(static_cast<uint32_t>(n));
      wr.kvi("port", p.id);
      wr.kv("kind", KIND_NAME[KIND[p.id]]);
      wr.kv("state", pstate_name(p.st));
      if (has_d) wr.kv("detail", dtmp);
      if (PARENT[p.id] >= 0) wr.kvi("parent", PARENT[p.id]);
      if (rec) {
        char model[17] = {0};
        std::memcpy(model, p.rec + 0x20, 16);
        wr.kv("model", model);
        wr.kvi("vid", rd16(p.rec + 6));
        wr.kvi("pid", rd16(p.rec + 8));
        uint32_t serial = static_cast<uint32_t>(p.rec[12]) | (static_cast<uint32_t>(p.rec[13]) << 8) |
                          (static_cast<uint32_t>(p.rec[14]) << 16) | (static_cast<uint32_t>(p.rec[15]) << 24);
        wr.kvi("serial", serial);
        wr.str("digest"); wr.bin(p.rec + 0x30, 8);
      }
    }
    wr.str("core");
    const bool bench = bench_on(ports_[3]);
    wr.map(4u + (ina_ok_ ? 1u : 0u) + (ibat_derate_ ? 1u : 0u) + (estop_fault_[0] ? 1u : 0u) + (bench ? 1u : 0u));
    wr.kv("vbat", static_cast<double>(read_vbat_v()));
    if (ina_ok_) wr.kvi("ibat_ma", ina_current_ma_);
    if (ibat_derate_) wr.kvb("power_derated", true);
    wr.kvb("estop", estop_);
    if (estop_fault_[0]) wr.kv("estop_fault", estop_fault_);
    if (bench) wr.kvi("bench_s", (ports_[3].ring.bench_until - hal_.millis() + 999) / 1000);
    wr.str("safe_stop"); safe_list(wr, safe_);
    wr.kvi("frame_errors", dfr_.errors);
  };
  mp::Writer w(tx_, MAX_PAYLOAD);
  encode(w, true, sizeof(Port::detail) - 1);
  if (!w.ok()) {
    // 多口同时带长 detail 超出 1011 B 载荷上限：按口均分剩余预算并按 UTF-8 边界截断，避免整帧静默丢弃
    size_t ndet = 0;
    for (const auto& p : ports_) if (p.detail[0]) ++ndet;
    mp::Writer wb(tx_, MAX_PAYLOAD);
    encode(wb, false, 0);
    size_t base = wb.ok() ? wb.size() : MAX_PAYLOAD;
    size_t per = (ndet && base < MAX_PAYLOAD) ? (MAX_PAYLOAD - base) / ndet : 0;
    size_t cap = per > 9 ? per - 9 : 0;                      // "detail" 键 7 B + str8 头最多 2 B = 9 B
    w = mp::Writer(tx_, MAX_PAYLOAD);
    encode(w, cap > 0, cap);
  }
  send(PORTS, w, ref);
}

void Core::h_identity(const mp::Doc& d, uint16_t ref) {
  const mp::Val* v = d.get(d.root(), "port");
  if (!v || v->t != mp::T::Int || v->i < 0 || v->i >= NPORT) return send_err(ref, E_NO_PORT, "");
  Port& p = ports_[v->i];
  if (!p.rec_ok) return send_err(ref, E_NO_MODULE, "");
  mp::Writer w(tx_, sizeof(tx_));
  w.map(4);
  w.kvi("port", p.id);
  w.str("raw"); w.bin(p.rec, 96);
  w.kvb("calib_valid", p.cal.valid);
  w.kv("state", pstate_name(p.st));
  send(IDENTITY, w, ref);
}

Port* Core::ready_port(const mp::Doc& d, uint16_t ref) {
  const mp::Val* v = d.get(d.root(), "port");
  if (!v || v->t != mp::T::Int || v->i < 0 || v->i >= NPORT) { send_err(ref, E_NO_PORT, ""); return nullptr; }
  Port& p = ports_[v->i];
  if (p.st != PState::Ready || rearm_pending_[p.id]) {
    send_err(ref, p.st == PState::Empty ? E_NO_MODULE : E_NOT_READY,
             rearm_pending_[p.id] ? "powering" : pstate_name(p.st));
    return nullptr;
  }
  return &p;
}

int Core::caller_of(const mp::Doc& d, uint16_t ref) {
  const mp::Val* c = d.get(d.root(), "caller");
  if (mp::Doc::is_str(c, "agent")) return C_AGENT;
  if (mp::Doc::is_str(c, "human")) return C_HUMAN;
  send_err(ref, E_PAYLOAD, "caller 必须是 agent 或 human");
  return 0;
}

int Core::prop_index(const Port& p, const char* id) const {
  for (int k = 0; p.spec->props[k].id; ++k)
    if (eq(p.spec->props[k].id, id)) return k;
  return -1;
}

void Core::h_read(const mp::Doc& d, uint16_t ref) {
  Port* pp = ready_port(d, ref);
  if (!pp) return;
  int caller = caller_of(d, ref);
  if (!caller) return;
  Port& p = *pp;
  const mp::Val* want = d.get(d.root(), "props");
  int idx[32];
  int n = 0;
  if (want && want->t == mp::T::Arr && want->n) {
    for (uint32_t k = 0; k < want->n && n < 32; ++k) {
      char id[24] = {0};
      mp::Doc::copy_str(d.child(want, k), id, sizeof(id));
      int pi = prop_index(p, id);
      if (pi < 0) return send_err(ref, E_UNKNOWN_ITEM, id);
      if (!(p.spec->props[pi].callers & caller)) return send_err(ref, E_PERMISSION, id);
      idx[n++] = pi;
    }
  } else {
    for (int k = 0; p.spec->props[k].id && n < 32; ++k)
      if (p.spec->props[k].callers & caller) idx[n++] = k;
  }
  mp::Writer w(tx_, sizeof(tx_));
  w.map(3);
  w.kvi("port", p.id);
  w.str("values");
  w.map(static_cast<uint32_t>(n));
  for (int k = 0; k < n; ++k) { w.str(p.spec->props[idx[k]].id); prop_write(p, idx[k], w); }
  w.kvi("t_us", static_cast<int64_t>(t_us()));
  send(READ_RESULT, w, ref);
}

void Core::h_invoke(const mp::Doc& d, uint16_t ref) {
  Port* pp = ready_port(d, ref);
  if (!pp) return;
  int caller = caller_of(d, ref);
  if (!caller) return;
  Port& p = *pp;
  char call_id[32] = {0};
  const mp::Val* cv = d.get(d.root(), "call_id");
  if (!cv || cv->t != mp::T::Str || !cv->n || !mp::Doc::copy_str(cv, call_id, sizeof(call_id)))
    return send_err(ref, E_PAYLOAD, "缺 call_id");
  char action[32] = {0};
  mp::Doc::copy_str(d.get(d.root(), "action"), action, sizeof(action));
  auto reject = [&](uint8_t code, const char* detail) {
    mp::Writer w(tx_, sizeof(tx_));
    w.map(detail ? 5 : 4);
    w.kv("call_id", call_id);
    w.kv("status", "rejected");
    w.str("applied"); w.map(0);
    w.kvi("code", code);
    if (detail) w.kv("detail", detail);
    send(INVOKE_ACK, w, ref);
  };
  if (eq(action, "stop")) {                                // 任何时候都可用，不查权限（v2 第 8.6 节）
    if (p.run.active) finish(p, "aborted", OK, "stop");
    halt(p);
    mp::Writer w(tx_, sizeof(tx_));
    w.map(4); w.kv("call_id", call_id); w.kv("status", "accepted"); w.str("applied"); w.map(0); w.kvi("code", OK);
    send(INVOKE_ACK, w, ref);
    mp::Writer w2(tx_, sizeof(tx_));
    w2.map(3); w2.kv("call_id", call_id); w2.kv("status", "done"); w2.kvi("code", OK);
    send(ACTION_DONE, w2, ref, F_FINAL);
    return;
  }
  int ai = -1;
  for (int k = 0; p.spec->actions[k].id; ++k)
    if (eq(p.spec->actions[k].id, action)) ai = k;
  char detail[96] = {0};
  if (ai < 0) {
    sfmt(detail, sizeof(detail), "没有动作 %s", action);
    return reject(E_UNKNOWN_ITEM, detail);
  }
  const ActionSpec& a = p.spec->actions[ai];
  double applied[8] = {0};
  bool clamped = false;
  int code = check_invoke(p, a, d, d.get(d.root(), "args"), caller, applied, clamped, detail, sizeof(detail));
  if (code != OK && code != W_CLAMPED) return reject(static_cast<uint8_t>(code), detail);
  if (safe_ && a.needs_output) {
    char why[80] = "保护停止中：";
    bool first = true;
    const char* names[4] = {"battery", "estop", "host_timeout", "overcurrent"};
    const uint8_t bits[4] = {S_BATT, S_ESTOP, S_HOST, S_OVERCURRENT};
    for (int k = 0; k < 4; ++k) {
      if (!(safe_ & bits[k])) continue;
      std::strncat(why, first ? "" : ",", sizeof(why) - std::strlen(why) - 1);
      std::strncat(why, names[k], sizeof(why) - std::strlen(why) - 1);
      first = false;
    }
    return reject(E_SAFE_STOP, why);
  }
  uint8_t bcode = OK;
  if (blocked(p, a, applied, caller, bcode, detail, sizeof(detail))) return reject(bcode, detail);
  uint32_t timeout = a.timeout_ms;
  double dl = 0;
  if (mp::Doc::num(d.get(d.root(), "deadline_ms"), dl) && dl > 0 && dl < timeout) timeout = static_cast<uint32_t>(dl);
  if (a.confirm_physical) {                                // 要人在 10 s 内按核心板确认键
    arm_pending(3, ref, p.id);
    pinv_ = PendInvoke();
    pinv_.ai = ai;
    std::memcpy(pinv_.v, applied, sizeof(applied));
    pinv_.clamped = clamped;
    pinv_.human = caller == C_HUMAN;
    pinv_.timeout = timeout;
    sfmt(pinv_.call_id, sizeof(pinv_.call_id), "%s", call_id);
    Kv kv[2] = {ki("ref", ref), ks("note", "请在 10 s 内按核心板确认键（背部电源键旁）")};
    sys_event(p.id, "confirm_requested", kv, 2);
    return;
  }
  start_invoke(p, ai, applied, clamped, ref, call_id, timeout, detail, caller == C_HUMAN);
}

// 清单检查之外的核心规则：有舵机失联，这个口就不动；过热还没降下来，不接受 agent 的动作；底盘要那个方向走得通。
// 停、断力、示教开关、换指尖不受影响；过热时张开夹爪、放开吸盘也不拦（要让人能把东西取下来）。
bool Core::blocked(const Port& p, const ActionSpec& a, const double* v, int caller, uint8_t& code, char* detail,
                   size_t dcap) const {
  if (!a.needs_output) return false;
  if (p.lost) {
    lost_text(p, first_bit(p.lost), detail, dcap);
    code = E_BUS;
    return true;
  }
  const bool lets_go = eq(a.id, "release") || (key_is(p, "hand-p1") && eq(a.id, "open") && v[0] >= static_cast<double>(p.width) - 1e-4);
  if (p.hot && caller == C_AGENT && !lets_go) {
    sfmt(detail, dcap, "%s 过热（%.0f °C），降到 %.0f °C 以下再动", p.hot_prop, static_cast<double>(p.hot_val),
         static_cast<double>(p.hot_max) - HOT_RELEASE);
    code = E_LIMIT;
    return true;
  }
  return key_is(p, "base-h1a") && base_refuse(p, a.id, v, caller == C_HUMAN, code, detail, dcap);
}

// 等人按确认键的事只有一件：新的顶掉旧的时，给旧请求回 E_CONFIRM，不让它干等
void Core::arm_pending(uint8_t kind, uint16_t ref, int port) {
  if (pending_.used) send_err(pending_.ref, E_CONFIRM, "被新的确认请求取代");
  pending_ = Pending();
  pending_.used = true;
  pending_.kind = kind;
  pending_.expires = hal_.millis() + 10000;
  pending_.port = static_cast<uint8_t>(port);
  pending_.ref = ref;
}

void Core::start_invoke(Port& p, int ai, const double* v, bool clamped, uint16_t ref, const char* call_id, uint32_t timeout,
                        const char* detail, bool human) {
  const ActionSpec& a = p.spec->actions[ai];
  if (p.run.active) {
    if (!p.spec->actions[p.run.act].interruptible) {
      mp::Writer w(tx_, sizeof(tx_));
      w.map(4); w.kv("call_id", call_id); w.kv("status", "rejected"); w.str("applied"); w.map(0); w.kvi("code", E_BUSY);
      send(INVOKE_ACK, w, ref);
      return;
    }
    finish(p, "aborted", OK, "superseded");
  }
  p.run = Run();
  p.run.active = true;
  p.run.act = ai;
  p.run.ref = ref;
  p.run.human = human;
  sfmt(p.run.call_id, sizeof(p.run.call_id), "%s", call_id);
  p.run.deadline = hal_.millis() + timeout;
  mp::Writer w(tx_, sizeof(tx_));
  w.map(5);
  w.kv("call_id", call_id);
  w.kv("status", clamped ? "clamped" : "accepted");
  w.str("applied");
  w.map(a.nargs);
  for (int k = 0; k < a.nargs; ++k) {
    const ArgSpec& s = a.args[k];
    w.str(s.id);
    if (s.type == T_BOOL) w.boolean(v[k] != 0.0);
    else if (s.type == T_ENUM) w.str(s.values[static_cast<int>(v[k])]);
    else if (s.type == T_INTEGER) w.i64(static_cast<int64_t>(v[k]));
    else w.f64(v[k]);
  }
  w.kvi("code", clamped ? W_CLAMPED : OK);
  w.kv("detail", detail ? detail : "");
  send(INVOKE_ACK, w, ref);
  why_ = nullptr;
  int err = begin(p, ai, v);
  if (err) finish(p, "failed", static_cast<uint8_t>(err), why_ ? why_ : err_name(static_cast<uint8_t>(err)), "detail");
}

int Core::effective_limit(const Port& p, int li, double& lo, double& hi, bool& has_lo, bool& has_hi) const {
  const LimitSpec& l = p.spec->limits[li];
  lo = l.lo; hi = l.hi; has_lo = l.has_lo; has_hi = l.has_hi;
  if (key_is(p, "hand-p1") && p.kit == 1 && eq(l.id, "force_max")) {
    if (!has_hi || FINRAY_FORCE_MAX < hi) { hi = FINRAY_FORCE_MAX; has_hi = true; }
  }
  if (li < MAXL && p.low[li]) {
    if (has_hi && p.low_max[li] < hi) hi = p.low_max[li];
    if (has_lo && p.low_min[li] > lo) lo = p.low_min[li];
  }
  return l.on_arg;
}

// 和上位机 rwc_h1a/manifest.py 的 check_invoke 逐条对应（顺序、码、取整方式都一样）。
int Core::check_invoke(Port& p, const ActionSpec& a, const mp::Doc& d, const mp::Val* args, int caller, double* applied,
                       bool& clamped, char* detail, size_t dcap) {
  if (!(a.callers & caller)) {
    sfmt(detail, dcap, "%s 不允许 %s 调用", a.id, caller == C_AGENT ? "agent" : "human");
    return E_PERMISSION;
  }
  if (!args || args->t != mp::T::Map) { sfmt(detail, dcap, "args 必须是映射"); return E_PAYLOAD; }
  clamped = false;
  char clist[64] = {0};
  for (int k = 0; k < a.nargs; ++k) {
    const ArgSpec& s = a.args[k];
    const mp::Val* v = d.get(args, s.id);
    if (!v) { sfmt(detail, dcap, "缺参数 %s", s.id); return E_PAYLOAD; }
    if (s.type == T_NUMBER || s.type == T_INTEGER) {
      double x;
      if (v->t == mp::T::Bool || !mp::Doc::num(v, x)) { sfmt(detail, dcap, "%s 必须是数", s.id); return E_PAYLOAD; }
      if (!std::isfinite(x)) { sfmt(detail, dcap, "%s 不是有限数", s.id); return E_PAYLOAD; }
      if (s.has_range && (x < s.lo || x > s.hi)) {
        char a1[24], a2[24], a3[24];
        fmt_num(a1, sizeof(a1), x); fmt_num(a2, sizeof(a2), s.lo); fmt_num(a3, sizeof(a3), s.hi);
        sfmt(detail, dcap, "%s=%s 超出器件范围 [%s, %s]", s.id, a1, a2, a3);
        return E_LIMIT;
      }
      if (s.limit >= 0) {
        double lo, hi;
        bool hl, hh;
        int on = effective_limit(p, s.limit, lo, hi, hl, hh);
        if ((hh && x > hi) || (hl && x < lo)) {
          if (on != CLAMP) {
            char a1[24];
            fmt_num(a1, sizeof(a1), x);
            sfmt(detail, dcap, "%s=%s 超过上限 %s", s.id, a1, p.spec->limits[s.limit].id);
            return E_LIMIT;
          }
          if (hh && x > hi) x = hi;
          if (hl && x < lo) x = lo;
          if (clamped) std::strncat(clist, ",", sizeof(clist) - std::strlen(clist) - 1);
          std::strncat(clist, s.id, sizeof(clist) - std::strlen(clist) - 1);
          clamped = true;
        }
      }
      if (s.type == T_INTEGER) x = std::nearbyint(x);       // Python round()：四舍六入五成双
      applied[k] = x;
    } else if (s.type == T_BOOL) {
      if (v->t != mp::T::Bool) { sfmt(detail, dcap, "%s 必须是 true/false", s.id); return E_PAYLOAD; }
      applied[k] = v->i ? 1.0 : 0.0;
    } else {
      int idx = -1;
      for (int j = 0; j < s.nvalues; ++j)
        if (mp::Doc::is_str(v, s.values[j])) idx = j;
      if (idx < 0) { sfmt(detail, dcap, "%s 只能取清单里的值", s.id); return E_PAYLOAD; }
      applied[k] = idx;
    }
  }
  if (clamped) { sfmt(detail, dcap, "已钳到上限：%s", clist); return W_CLAMPED; }
  detail[0] = 0;
  return OK;
}

void Core::h_subscribe(const mp::Doc& d, uint16_t ref) {
  Port* pp = ready_port(d, ref);
  if (!pp) return;
  int caller = caller_of(d, ref);
  if (!caller) return;
  Port& p = *pp;
  int slot = -1;
  for (int k = 0; k < MAX_SUBS; ++k) if (!subs_[k].used) { slot = k; break; }
  if (slot < 0) return send_err(ref, E_RESOURCE, "订阅满了（16 个）");
  Sub ns;
  const mp::Val* want = d.get(d.root(), "props");
  if (want && want->t == mp::T::Arr && want->n) {
    for (uint32_t k = 0; k < want->n && ns.n < 32; ++k) {
      char id[24] = {0};
      mp::Doc::copy_str(d.child(want, k), id, sizeof(id));
      int pi = prop_index(p, id);
      if (pi < 0) return send_err(ref, E_UNKNOWN_ITEM, id);
      if (!(p.spec->props[pi].callers & caller)) return send_err(ref, E_PERMISSION, id);
      ns.props[ns.n++] = static_cast<uint8_t>(pi);
    }
  } else {
    for (int k = 0; p.spec->props[k].id && ns.n < 32; ++k)
      if (p.spec->props[k].callers & caller) ns.props[ns.n++] = static_cast<uint8_t>(k);
  }
  double hz = 10;
  mp::Doc::num(d.get(d.root(), "rate_hz"), hz);
  if (!std::isfinite(hz)) return send_err(ref, E_PAYLOAD, "rate_hz 不是有限数");
  hz = hz < 0.5 ? 0.5 : (hz > 50 ? 50 : hz);
  ns.used = true;
  ns.port = static_cast<uint8_t>(p.id);
  ns.period = static_cast<uint32_t>(1000.0 / hz);
  ns.next = hal_.millis();
  subs_[slot] = ns;
  for (;;) {                                   // 号码回绕后跳过 0 和还在用的号
    uint16_t id = next_sub_++;
    if (!next_sub_) next_sub_ = 1;
    bool busy = id == 0;
    for (int k = 0; k < MAX_SUBS && !busy; ++k) busy = subs_[k].used && k != slot && sub_ids_[k] == id;
    if (!busy) { sub_ids_[slot] = id; break; }
  }
  mp::Writer w(tx_, sizeof(tx_));
  w.map(2); w.kvi("sub_id", sub_ids_[slot]); w.kv("rate_hz", hz);
  send(SUB_ACK, w, ref);
}

void Core::h_unsubscribe(const mp::Doc& d, uint16_t ref) {
  const mp::Val* v = d.get(d.root(), "sub_id");
  int64_t id = (v && v->t == mp::T::Int) ? v->i : -1;
  for (int k = 0; k < MAX_SUBS; ++k)
    if (subs_[k].used && sub_ids_[k] == id) subs_[k].used = false;
  mp::Writer w(tx_, sizeof(tx_));
  w.map(2);
  w.str("sub_id"); if (id >= 0) w.i64(id); else w.nil();
  w.kvi("rate_hz", 0);
  send(SUB_ACK, w, ref);
}

void Core::h_stop_all(uint16_t ref) {
  int stopped[NPORT];
  int n = 0;
  for (auto& p : ports_) {
    if (p.st != PState::Ready) continue;
    if (p.run.active) finish(p, "aborted", OK, "stop_all");
    halt(p);
    stopped[n++] = p.id;
  }
  mp::Writer w(tx_, sizeof(tx_));
  w.map(2);
  w.str("stopped"); w.arr(static_cast<uint32_t>(n));
  for (int k = 0; k < n; ++k) w.i64(stopped[k]);
  w.kvi("code", OK);
  send(STOP_ALL, w, ref);
}

void Core::write_limits(Port& p, uint16_t ref) {
  int n = 0;
  while (p.spec->limits[n].id) ++n;
  mp::Writer w(tx_, sizeof(tx_));
  w.map(2);
  w.kvi("port", p.id);
  w.str("limits"); w.arr(static_cast<uint32_t>(n));
  for (int k = 0; k < n; ++k) {
    const LimitSpec& l = p.spec->limits[k];
    double lo, hi; bool hl, hh;
    effective_limit(p, k, lo, hi, hl, hh);
    w.map(5);
    w.kv("id", l.id);
    w.str("max"); if (hh) w.f64(hi); else w.nil();
    w.str("min"); if (hl) w.f64(lo); else w.nil();
    w.kv("source", (k < MAXL && p.low[k]) ? "lowered" : "manifest");
    w.kvb("human_adjustable", l.human_adj);
  }
  send(LIMITS, w, ref);
}

void Core::h_limits_get(const mp::Doc& d, uint16_t ref) {
  Port* p = ready_port(d, ref);
  if (p) write_limits(*p, ref);
}

void Core::h_limits_lower(const mp::Doc& d, uint16_t ref) {
  Port* pp = ready_port(d, ref);
  if (!pp) return;
  if (!mp::Doc::is_str(d.get(d.root(), "caller"), "human")) return send_err(ref, E_PERMISSION, "只接受人工");
  char id[24] = {0};
  mp::Doc::copy_str(d.get(d.root(), "limit"), id, sizeof(id));
  int li = -1;
  for (int k = 0; pp->spec->limits[k].id; ++k) if (eq(pp->spec->limits[k].id, id)) li = k;
  if (li < 0 || li >= MAXL) return send_err(ref, E_UNKNOWN_ITEM, id);
  if (!pp->spec->limits[li].human_adj) {
    char m[48];
    sfmt(m, sizeof(m), "%s 不允许人工调整", id);
    return send_err(ref, E_PERMISSION, m);
  }
  arm_pending(1, ref, pp->id);
  pending_.limit = static_cast<int8_t>(li);
  double v;
  if (mp::Doc::num(d.get(d.root(), "max"), v) && pp->spec->limits[li].has_hi) {
    pending_.has_max = true;
    pending_.vmax = v < pp->spec->limits[li].hi ? v : pp->spec->limits[li].hi;
  }
  if (mp::Doc::num(d.get(d.root(), "min"), v) && pp->spec->limits[li].has_lo) {
    pending_.has_min = true;
    pending_.vmin = v > pp->spec->limits[li].lo ? v : pp->spec->limits[li].lo;
  }
  const mp::Val* r = d.get(d.root(), "restore");
  pending_.restore = r && r->t == mp::T::Bool && r->i;
  Kv kv[2] = {ki("ref", ref), ks("note", "请在 10 s 内按核心板确认键（背部电源键旁）")};
  sys_event(pp->id, "confirm_requested", kv, 2);
}

void Core::poll_ina219(uint32_t now, bool force) {
  if (!force && ina_polled_ && now - last_ina_ms_ < INA219_POLL_MS) return;
  ina_polled_ = true;
  last_ina_ms_ = now;
  uint16_t bmv = 0;
  int32_t cma = 0;
  if (hal_.read_power_ina219(bmv, cma)) {
    ina_ok_ = true;
    ina_bus_mv_ = bmv;
    ina_current_ma_ = cma;
  } else {
    ina_ok_ = false;
  }
}

float Core::read_vbat_v() {
  return ina_ok_ ? static_cast<float>(ina_bus_mv_) / 1000.0f : hal_.vbat();
}

bool Core::batt_bad(float vb) const {
  return (vb > 1.0f && vb < BATT_CUT + 0.6f) || (batt_seen_ && vb <= 1.0f);
}

void Core::h_port_ctrl(const mp::Doc& d, uint16_t ref) {
  if (!mp::Doc::is_str(d.get(d.root(), "caller"), "human")) return send_err(ref, E_PERMISSION, "只接受人工");
  const mp::Val* op = d.get(d.root(), "op");
  mp::Writer w(tx_, sizeof(tx_));
  if (mp::Doc::is_str(op, "resume")) {
    // 放宽保护要人在现场：检查过了，再等 10 s 内按一下确认键（v2 第 8.6 节）。上位机超时引起的保护停止不走这里，重新握手就解除。
    if (rearm_.active && !estop_) return send_err(ref, E_BUSY, "正在逐口恢复供电");
    if (const char* bad = power_bad()) return send_err(ref, E_SAFE_STOP, bad);
    arm_pending(4, ref);
    Kv kv[2] = {ki("ref", ref), ks("note", "请在 10 s 内按背部确认键，确认恢复")};
    sys_event(-1, "confirm_requested", kv, 2);
    return;
  }
  if (mp::Doc::is_str(op, "confirm")) {
    // 上位机请现场的人短按一下确认键（例如发操作员令牌前）：按了回 OK，10 s 没按回 E_CONFIRM。不改核心任何状态。
    arm_pending(5, ref);
    char note[124] = {0};                                    // 上位机最多发 40 个字（中文 120 字节）
    mp::Doc::copy_str(d.get(d.root(), "note"), note, sizeof(note));
    Kv kv[2] = {ki("ref", ref), ks("note", note[0] ? note : "请在 10 s 内按背部确认键")};
    sys_event(-1, "confirm_requested", kv, 2);
    return;
  }
  if (mp::Doc::is_str(op, "bench")) {
    // 检修模式：感知系统不参与，人看着，限速。架起来试轮子、传感器坏了要把机器人挪开时用
    double s = BENCH_S;
    mp::Doc::num(d.get(d.root(), "seconds"), s);
    Port& b = ports_[3];
    if (b.st != PState::Ready || !key_is(b, "base-h1a")) return send_err(ref, E_NO_MODULE, "");
    if (!(s >= 0.0 && s <= BENCH_S)) return send_err(ref, E_LIMIT, "0–600 s");
    if (s == 0.0) {                                          // 收紧不用按键
      b.ring.bench_until = 0;
      w.map(3); w.kv("op", "bench"); w.kvi("code", OK); w.kv("seconds", s);
      return send(PORT_CTRL, w, ref);
    }
    arm_pending(6, ref, 3);
    pending_.vmax = s;
    Kv kv[2] = {ki("ref", ref), ks("note", "请在 10 s 内按背部确认键，确认检修模式")};
    sys_event(-1, "confirm_requested", kv, 2);
    return;
  }
  if (mp::Doc::is_str(op, "set_host_timeout")) {
    double s = 1.0;
    mp::Doc::num(d.get(d.root(), "seconds"), s);
    if (!(s >= 0.2 && s <= 5.0)) return send_err(ref, E_LIMIT, "0.2–5 s");
    arm_pending(2, ref);
    pending_.vmax = s;
    Kv kv[2] = {ki("ref", ref), ks("note", "请在 10 s 内按核心板确认键（背部电源键旁）")};
    sys_event(-1, "confirm_requested", kv, 2);
    return;
  }
  if (mp::Doc::is_str(op, "reset")) {
    const mp::Val* pv = d.get(d.root(), "port");
    if (!pv || pv->t != mp::T::Int || pv->i < 0 || pv->i >= NPORT || !ports_[pv->i].rec_ok) return send_err(ref, E_NO_MODULE, "");
    Port& p = ports_[pv->i];
    if (p.run.active) finish(p, "aborted", OK, "reset");
    for (int c = 4; c < NPORT; ++c)
      if (PARENT[c] == p.id && ports_[c].st != PState::Empty) detach(ports_[c], "上级口复位");
    ow_abort(p.id);
    rearm_pending_[p.id] = false;
    power(p.id, false, false);
    p.st = PState::Empty;                                    // 下一拍重新识别、重新上电
    p.rec_ok = false;
    p.spec = nullptr;
    w.map(3); w.kv("op", "reset"); w.kvi("code", OK); w.kv("state", "powering");
    return send(PORT_CTRL, w, ref);
  }
  char m[40];
  char ops[16] = {0};
  mp::Doc::copy_str(op, ops, sizeof(ops));
  sfmt(m, sizeof(m), "op %s", ops);
  send_err(ref, E_UNSUPPORTED, m);
}

// ================================================================ 口
bool Core::tca_read(int parent, uint8_t& v) { return hal_.i2c_read(parent, TCA, 0x00, &v, 1); }
void Core::tca_write(int parent, uint8_t reg, uint8_t v) { hal_.i2c_write(parent, TCA, reg, &v, 1); }

bool Core::det(int port) {
  if (port < 4) return hal_.det(port);
  const Port& par = ports_[PARENT[port]];
  uint8_t v;
  if (par.st != PState::Ready || !hal_.det(PARENT[port]) || !key_is(par, "arm-h1a") || !tca_read(PARENT[port], v)) return false;
  return !(v & 0x02);                                        // 臂板 TCA9534 P1：腕口 DET，低 = 在位
}

void Core::ow_abort(int only_port) {
  if (ow_.phase == OwScan::Phase::Idle) return;
  if (only_port >= 0 && ow_.port != only_port && ow_.bus_port != only_port) return;
  int finished = ow_.port;
  hal_.ow_abort();
  ow_ = OwScan();
  if (finished >= 0) id_cursor_ = (finished + 1) % NPORT;
}

int Core::ow_finish_scan(Port& p) {
  // 腕部模块是臂 ID 线上的第 2 只（口位字节 0x42 = 4）；线上仅 1 颗时主口取它以便报错“口位编码不符”。
  const int index = p.id < 4 ? 0 : 1;
  const uint8_t* chosen = nullptr;
  if (index == 0) {
    if (ow_.count == 1) chosen = ow_.has_main ? ow_.main_rec : (ow_.has_wrist ? ow_.wrist_rec : nullptr);
    else if (ow_.has_main) chosen = ow_.main_rec;
  } else if (ow_.count >= 2 && ow_.has_wrist) {
    chosen = ow_.wrist_rec;
  }
  if (chosen) std::memcpy(p.rec, chosen, 128);
  else std::memset(p.rec, 0, sizeof(p.rec));
  hal_.ow_abort();
  ow_ = OwScan();
  id_cursor_ = (p.id + 1) % NPORT;
  return chosen ? 1 : -1;
}

int Core::ow_step(Port& p, uint32_t now) {
  if (ow_.phase == OwScan::Phase::Idle) {
    ow_ = OwScan();
    ow_.port = p.id;
    ow_.bus_port = p.id < 4 ? p.id : PARENT[p.id];
    ow_.started_ms = now;
    if (!hal_.ow_search_begin(ow_.bus_port)) {
      ow_ = OwScan();
      id_cursor_ = (p.id + 1) % NPORT;
      return -1;
    }
    ow_.phase = OwScan::Phase::Search;
  }
  if (now - ow_.started_ms >= OW_DETECT_TIMEOUT_MS) {
    ow_abort();
    return -2;
  }
  auto next_chip = [&]() -> int {
    ++ow_.chip;
    ow_.retries = 0;
    if (ow_.chip < ow_.nchips) {
      ow_.phase = OwScan::Phase::ReadBegin;
      return 0;
    }
    return ow_finish_scan(p);
  };
  switch (ow_.phase) {
    case OwScan::Phase::Idle:
      return -1;
    case OwScan::Phase::Search: {
      OwSearch r = hal_.ow_search_step(ow_.roms[ow_.nchips], OW_SEARCH_BITS);
      if (r == OwSearch::Busy) return 0;
      if (r == OwSearch::Found || r == OwSearch::FoundLast) ++ow_.nchips;
      if (r == OwSearch::Found && ow_.nchips < OW_MAX_CHIPS) return 0;
      if (ow_.nchips == 0) return ow_finish_scan(p);
      ow_.chip = 0;
      ow_.retries = 0;
      ow_.phase = OwScan::Phase::ReadBegin;
      return 0;
    }
    case OwScan::Phase::ReadBegin:
      if (!hal_.ow_read_begin(ow_.bus_port, ow_.roms[ow_.chip], 0)) return next_chip();
      ow_.off = 0;
      ow_.phase = OwScan::Phase::ReadData;
      return 0;
    case OwScan::Phase::ReadData: {
      size_t rem = 128u - ow_.off;
      size_t n = rem < OW_READ_CHUNK ? rem : OW_READ_CHUNK;
      bool ok = hal_.ow_read_chunk(ow_.bus_port, ow_.buf + ow_.off, n);
      if (!ok) return next_chip();
      ow_.off = static_cast<uint8_t>(ow_.off + n);
      if (ow_.off < 128) return 0;
      bool crc_ok = crc16_ccitt_false(ow_.buf, 0x5E) == rd16(ow_.buf + 0x5E);
      if (!crc_ok && ow_.retries < OW_CRC_MAX_RETRIES) {
        ++ow_.retries;
        ow_.phase = OwScan::Phase::ReadBegin;
        return 0;
      }
      if (ow_.buf[4] != 0x04) {                              // 延长线芯片（class 0x04）跳过
        ++ow_.count;
        if (ow_.buf[0x42] == 4) {
          if (!ow_.has_wrist) { std::memcpy(ow_.wrist_rec, ow_.buf, 128); ow_.has_wrist = true; }
        } else if (!ow_.has_main) {
          std::memcpy(ow_.main_rec, ow_.buf, 128);
          ow_.has_main = true;
        }
      }
      return next_chip();
    }
  }
  return -1;
}

void Core::power(int port, bool on5, bool on12) {
  if (port < 4) {
    hal_.power_5v(port, on5);
    hal_.power_12v(port, on12);
    hal_.usb(port, on5 && on12);
    return;
  }
  // 臂板 TCA9534：P0 开腕口 5 V，P4 开腕口 12 V（各自有 eFuse），其余输入
  if (ports_[PARENT[port]].st != PState::Ready) return;
  if (on12 && !wrist_needs_12v(ports_[port])) on12 = false;
  tca_write(PARENT[port], 0x01, static_cast<uint8_t>((on5 ? 0x01 : 0x00) | (on12 ? 0x10 : 0x00)));
}

bool Core::fault(int port) {
  if (port < 4) return hal_.efuse_fault(port);
  uint8_t v;
  if (!tca_read(PARENT[port], v)) return true;
  return !(v & 0x08);                                        // P3 低 = 腕口 eFuse 故障
}

bool Core::identify(Port& p) {
  auto fail = [&](PState s, const char* why) {
    p.st = s;
    sfmt(p.detail, sizeof(p.detail), "%s", why);
    return false;
  };
  uint8_t* r = p.rec;
  p.rec_ok = false;
  p.spec = nullptr;
  if (r[0] != 'R' || r[1] != 'W' || (r[2] != 0x20 && r[2] != 0x21) || r[3] != 96) return fail(PState::Fault, "E_ID_INVALID：格式");
  if (crc16_ccitt_false(r, 0x5E) != rd16(r + 0x5E)) return fail(PState::Fault, "E_ID_INVALID：CRC");
  if (r[4] < 1 || r[4] > 6 || rd16(r + 6) == 0) return fail(PState::Fault, "E_ID_INVALID：类或厂商号");
  uint16_t v5 = rd16(r + 0x10), v5p = rd16(r + 0x12);
  if (v5 > (r[2] == 0x21 ? 1200 : 700) || v5p > (r[2] == 0x21 ? 1500 : 750)) return fail(PState::Fault, "E_ID_INVALID：电流字段");
  p.rec_ok = true;
  const ModuleSpec* spec = nullptr;
  bool vp = false;
  for (int k = 0; k < N_MODULES; ++k) {
    if (MODULES[k].vendor != rd16(r + 6) || MODULES[k].product != rd16(r + 8)) continue;
    vp = true;
    if (std::memcmp(MODULES[k].digest, r + 0x30, 8) == 0) spec = &MODULES[k];
  }
  if (!vp) return fail(PState::Unknown, "E_MANIFEST_MISSING");
  if (!spec) return fail(PState::Mismatch, "E_MANIFEST_MISMATCH");
  if (spec->port_kind != KIND[p.id] || (r[2] == 0x21 && r[0x42] != KIND[p.id]))
    return fail(PState::Fault, "模块不该插在这个口（口位编码不符）");
  if (PARENT[p.id] >= 0 && ports_[PARENT[p.id]].st != PState::Ready) return fail(PState::Fault, "上级口没就绪");
  // 标定区 0x60–0x7F（CRC-16 在 0x7E）：称重梁系数、各舵机零位
  p.cal = Calib();
  if (crc16_ccitt_false(r + 0x60, 0x1E) == rd16(r + 0x7E)) {
    std::memcpy(&p.cal.load_scale, r + 0x60, 4);
    std::memcpy(&p.cal.load_offset, r + 0x64, 4);
    for (int k = 0; k < MAXJ; ++k) p.cal.zero[k] = static_cast<int16_t>(rd16(r + 0x68 + 2 * k));
    p.cal.grip_cap = rd16(r + 0x72);
    p.cal.valid = true;
    p.cal.load_ok = std::isfinite(p.cal.load_scale) && p.cal.load_scale != 0.0f;
  }
  p.spec = spec;
  p.detail[0] = 0;
  return true;
}

void Core::cap_gripper(Port& p) {
  // 硬件夹持力上限：舵机自己的 EEPROM 最大力矩。软件全坏了，夹爪也夹不出更大的力。
  // 标定区给了这只夹爪自己的上限（出厂用测力计标出来的）就用它，但只能比固件默认低。
  int bus = bus_of(p.id);
  uint8_t id = p.spec->servos[0].id, b[2];
  p.cap_ok = false;
  const uint16_t lim = (p.cal.valid && p.cal.grip_cap > 0 && p.cal.grip_cap < GRIP_TORQUE_CAP) ? p.cal.grip_cap : GRIP_TORQUE_CAP;
  if (!servo_read(bus, id, sts::MAX_TORQUE, 2, b)) return;
  const uint8_t cap[2] = {static_cast<uint8_t>(lim & 0xFF), static_cast<uint8_t>(lim >> 8)};
  if (rd16(b) > lim) {
    uint8_t zero = 0, one = 1;
    servo_write(bus, id, sts::LOCK, &zero, 1);
    servo_write(bus, id, sts::MAX_TORQUE, cap, 2);
    servo_write(bus, id, sts::LOCK, &one, 1);
    if (!servo_read(bus, id, sts::MAX_TORQUE, 2, b) || rd16(b) > lim) return;
  }
  servo_write(bus, id, sts::TORQUE_LIMIT, cap, 2);
  p.cap_ok = true;
}

void Core::attach_ready(Port& p) {
  p.st = PState::Ready;
  p.output = safe_ == 0;
  p.run = Run();
  std::memset(p.over, 0, sizeof(p.over));
  std::memset(p.low, 0, sizeof(p.low));
  p.hot = false;
  p.teach_on = p.teach_btn = false;
  p.holding = false;
  p.force = 0;
  p.t_over_force = 0;
  p.nau_err = 0;
  p.smart_last_ev = -1;
  std::memset(p.sp, 0, sizeof(p.sp));
  p.kit = 0;                                                 // 指尖套件每次插上都回到硬指：换了另一只夹爪也不沿用旧设置，要人重新设（rwc fingertip）
  p.nj = key_is(p, "head-h1a") ? 2 : key_is(p, "arm-h1a") ? 5 : key_is(p, "hand-p1") ? 1 : 0;
  int bus = bus_of(p.id);
  auto fail_attach = [&]() {
    p.st = PState::Fault;
    p.output = false;
    p.moving = false;
    p.gmode = 0;
    servos_torque(p, false);
    char fm[17] = {0};
    std::memcpy(fm, p.rec + 0x20, 16);
    Kv fkv[2] = {ks("state", "fault"), ks("model", fm)};
    sys_event(p.id, "port_attached", fkv, 2);
  };
  if (key_is(p, "base-h1a")) {
    for (int k = 0; k < p.spec->nservos; ++k) {
      uint8_t sid = p.spec->servos[k].id, cur = 0;
      bool ok = servo_read(bus, sid, sts::MODE, 1, &cur);
      if (ok && cur != 1) {
        uint8_t zero = 0, one = 1;
        servo_write(bus, sid, sts::LOCK, &zero, 1);
        servo_write(bus, sid, sts::MODE, &one, 1);
        servo_write(bus, sid, sts::LOCK, &one, 1);
        ok = servo_read(bus, sid, sts::MODE, 1, &cur) && cur == 1;
      }
      if (!ok) {
        sfmt(p.detail, sizeof(p.detail), "轮舵机 %u 切轮式模式失败", sid);
        return fail_attach();
      }
    }
    uint8_t who = 0;
    p.imu = hal_.i2c_read(p.id, IMU, 0x0F, &who, 1) && (who == 0x6A || who == 0x6C || who == 0x69);
    if (p.imu) imu_init(p.id);
    p.up.reset();
    p.t_imu = 0;
    p.ring = Ring();
    p.ring.fitted = (p.rec[0x43] & HF_GUARD) != 0;
    ring_powered(p);
    p.braked = true;
    for (int k = 0; k < 3; ++k) { p.v[k] = p.cmd[k] = 0; }
    p.goal = Goal();
  }
  if (key_is(p, "arm-h1a")) {
    tca_write(p.id, 0x03, 0xEE);                             // P0、P4 输出，其余输入
    tca_write(p.id, 0x01, 0x00);
  }
  if (key_is(p, "hand-p1")) {
    if (!nau_init(p)) sfmt(p.detail, sizeof(p.detail), "称重芯片没起来（NAU7802 初始化失败），只能按宽度夹");
    cap_gripper(p);
    if (!p.cap_ok && !p.detail[0]) sfmt(p.detail, sizeof(p.detail), "夹爪舵机力矩上限没核实，不能合拢");
  }
  if (p.spec->smart) {
    uint8_t wdt = 50;                                        // 模块看门狗 500 ms
    hal_.i2c_write(p.id, SMART, 0x07, &wdt, 1);
  }
  int bad = -1;
  if (!sync_pose(p, bad)) {                                  // 读当前位置，原地上力
    sfmt(p.detail, sizeof(p.detail), "舵机 %u 读位置失败，禁止上力", p.spec->servos[bad].id);
    return fail_attach();
  }
  p.moving = false;
  p.gmode = 0;
  reset_watch(p);
  if (p.output) servos_hold(p);
  else servos_torque(p, false);
  char model[17] = {0};
  std::memcpy(model, p.rec + 0x20, 16);
  Kv kv[2] = {ks("state", "ready"), ks("model", model)};
  sys_event(p.id, "port_attached", kv, 2);
}

// 每只舵机都应答了吗：上电后舵机要先启动
bool Core::servos_awake(const Port& p) {
  if (!p.spec) return true;
  for (int k = 0; k < p.spec->nservos; ++k) {
    uint8_t b;
    if (!servo_read(bus_of(p.id), p.spec->servos[k].id, sts::ID, 1, &b)) return false;
  }
  return true;
}

// 读各舵机现在的位置，规划从这里接着走。刚上电、急停后恢复都要先做：断力时手臂会垂下来，也可能被人掰动过，
// 按旧角度上力会猛地弹回去。
bool Core::sync_pose(Port& p, int& bad) {
  for (int k = 0; k < p.spec->nservos; ++k) {
    uint8_t b[2];
    const ServoSpec& s = p.spec->servos[k];
    if (!servo_read(bus_of(p.id), s.id, sts::PRESENT_POS, 2, b)) { bad = k; return false; }
    if (k >= p.nj) continue;                                 // 轮子只看应不应答
    float deg = sts::steps_to_deg(rd16(b), left(p.id) ? s.sign_l : s.sign_r, p.cal.zero[k]);
    if (key_is(p, "hand-p1")) p.width = p.wm = p.wtarget = grip_mm(p, deg);
    else p.q[k] = p.q1[k] = p.qm[k] = deg;
    p.dq[k] = 0;
  }
  return true;
}

void Core::reset_watch(Port& p) {
  uint32_t now = hal_.millis();
  p.lost = p.rebooted = p.fresh = p.settle = 0;
  p.t_drive = 0;
  p.wref = 0;
  p.fold = 0;
  for (int k = 0; k < 4; ++k) { p.rim[k] = 0; p.t_stall[k] = 0; }
  for (float& g : p.sag) g = 0;
  for (int k = 0; k < MAXJ; ++k) { p.miss[k] = 0; p.t_ok[k] = now; }
}

void Core::detach(Port& p, const char* why) {
  if (p.run.active) finish(p, "aborted", E_NO_MODULE, why);
  for (int c = 4; c < NPORT; ++c)                            // 臂拔了，腕上的手跟着走
    if (PARENT[c] == p.id && ports_[c].st != PState::Empty) detach(ports_[c], "上级口断开");
  ow_abort(p.id);
  rearm_pending_[p.id] = false;
  power(p.id, false, false);
  for (auto& s : subs_) if (s.used && s.port == p.id) s.used = false;
  if (p.st == PState::Ready && has_event(p, "disconnected")) {   // 清单 255 号事件：由核心代模块发
    Kv kv[1] = {ks("reason", why)};
    emit(p.id, "disconnected", "core", "warning", kv, 1);
  }
  p.st = PState::Empty;
  p.spec = nullptr;
  p.rec_ok = false;
  p.nau_err = 0;
  p.smart_last_ev = -1;
  p.detail[0] = 0;
  sys_event(p.id, "port_detached");
}

void Core::abort_rearm(const char* why, bool disarm_hw) {
  bool was_ack = rearm_.active && rearm_.send_resume_ack;
  uint16_t ack_ref = rearm_.resume_ref;
  rearm_ = Rearm();
  for (int i = 0; i < NPORT; ++i) rearm_pending_[i] = false;
  if (disarm_hw) {
    disarmed_ = true;
    hal_.set_sys_arm(false);
    for (int i = 0; i < 4; ++i) power(i, false, false);
  }
  if (was_ack) send_err(ack_ref, E_SAFE_STOP, why);
}

void Core::rearm_ports(bool send_ack, uint16_t ref) {
  if (estop_ || safe_ != 0) return;
  for (int i = 0; i < 4; ++i) power(i, false, false);        // 确保所有口 EN_5V_MCU=0，不被 U52 封锁
  hal_.set_sys_arm(true);
  disarmed_ = false;
  for (int i = 0; i < NPORT; ++i) rearm_pending_[i] = false;
  bool any_main = false, any_pending = false;
  for (int i = 0; i < 4; ++i) {
    if (ports_[i].st != PState::Ready) continue;
    if (!hal_.det(i)) { detach(ports_[i], "模块被拔出"); continue; }
    rearm_pending_[i] = true;
    any_main = true;
    any_pending = true;
  }
  for (int c = 4; c < NPORT; ++c) {
    if (ports_[c].st == PState::Ready && ports_[PARENT[c]].st == PState::Ready) {
      rearm_pending_[c] = true;
      any_pending = true;
    }
  }
  if (any_main) hal_.pulse_latch_rst();                      // 所有在位就绪主口在 EN_5V_MCU=0 下一次脉冲布防，逐口错峰上电
  if (!any_pending) {
    for (auto& p : ports_) {
      p.output = (safe_ == 0);
      if (p.st == PState::Ready) halt(p);
    }
    if (send_ack) {
      sys_event(-1, "resumed");
      mp::Writer w(tx_, sizeof(tx_));
      w.map(2); w.kv("op", "resume"); w.kvi("code", OK);
      send(PORT_CTRL, w, ref);
    }
    return;
  }
  rearm_ = Rearm();
  rearm_.active = true;
  rearm_.phase = Rearm::Phase::Idle;
  rearm_.port = 0;
  rearm_.send_resume_ack = send_ack;
  rearm_.resume_ref = ref;
}

void Core::rearm_step(uint32_t now) {
  if (!rearm_.active) return;
  poll_ina219(now, true);
  watch_power_current(now);
  if (disarmed_ || estop_ || (safe_ & (S_ESTOP | S_BATT | S_OVERCURRENT))) {
    abort_rearm("恢复过程中触发保护停止", !disarmed_);
    return;
  }
  auto fail_port = [&](Port& p) {
    if (p.run.active) finish(p, "aborted", E_OVERCURRENT, "过流");
    for (int c = 4; c < NPORT; ++c)
      if (PARENT[c] == p.id && ports_[c].st != PState::Empty) detach(ports_[c], "上级口断开");
    power(p.id, false, false);
    p.st = PState::Fault;
    p.output = false;
    sfmt(p.detail, sizeof(p.detail), "%s", "E_OVERCURRENT：eFuse 断开");
    sys_event(p.id, "overcurrent");
  };
  // 逐口错峰：每口 5 V 开 -> 等 20 ms -> 查故障/配 5 V 器件 -> 12 V 开（腕口按 wrist_needs_12v）-> 等 20 ms -> 查故障/配 12 V 器件与上力
  while (rearm_.port < NPORT) {
    int pid = rearm_.port;
    Port& p = ports_[pid];
    if (!rearm_pending_[pid] || p.st != PState::Ready) {
      rearm_pending_[pid] = false;
      rearm_.phase = Rearm::Phase::Idle;
      ++rearm_.port;
      continue;
    }
    if (rearm_.phase == Rearm::Phase::Idle) {
      if (pid >= 4) {
        int par = PARENT[pid];
        if (ports_[par].st != PState::Ready || fault(par)) {
          rearm_pending_[pid] = false;
          ++rearm_.port;
          continue;
        }
      }
      if (!det(pid)) {
        detach(p, "模块被拔出");
        rearm_pending_[pid] = false;
        ++rearm_.port;
        continue;
      }
      power(pid, true, false);
      rearm_.phase = Rearm::Phase::Power5;
      rearm_.t = now;
      return;
    }
    if (rearm_.phase == Rearm::Phase::Power5) {
      if (!det(pid)) {
        detach(p, "模块被拔出");
        rearm_pending_[pid] = false;
        rearm_.phase = Rearm::Phase::Idle;
        ++rearm_.port;
        continue;
      }
      if (now - rearm_.t < REARM_STEP_MS) return;
      if (fault(pid)) {
        fail_port(p);
        rearm_pending_[pid] = false;
        rearm_.phase = Rearm::Phase::Idle;
        ++rearm_.port;
        continue;
      }
      if (key_is(p, "arm-h1a")) {
        tca_write(pid, 0x03, 0xEE);                          // 臂板 5 V 稳压 20 ms 后恢复 TCA9534 P0/P4 输出配置
        tca_write(pid, 0x01, 0x00);
      }
      if (key_is(p, "base-h1a")) {                           // 底盘 5 V 稳压 20 ms 后：IMU 重新配置，感知系统重新启动
        if (p.imu) imu_init(pid);
        p.up.reset();
        ring_powered(p);
      }
      bool need12 = pid < 4 || wrist_needs_12v(p);
      if (need12) {
        power(pid, true, true);
        rearm_.phase = Rearm::Phase::Power12;
        rearm_.t = now;
        return;
      }
      // 无源工具（T1/G1）或 v12_max_ma == 0：仅保持 5 V，12 V 保持断开
      power(pid, true, false);
      rearm_pending_[pid] = false;
      p.output = (safe_ == 0);
      rearm_.phase = Rearm::Phase::Idle;
      ++rearm_.port;
      continue;
    }
    if (rearm_.phase == Rearm::Phase::Power12) {
      if (!det(pid)) {
        detach(p, "模块被拔出");
        rearm_pending_[pid] = false;
        rearm_.phase = Rearm::Phase::Idle;
        ++rearm_.port;
        continue;
      }
      if (now - rearm_.t < REARM_STEP_MS) return;
      if (fault(pid)) {
        fail_port(p);
        rearm_pending_[pid] = false;
        rearm_.phase = Rearm::Phase::Idle;
        ++rearm_.port;
        continue;
      }
      if (now - rearm_.t < SERVO_BOOT_MS && !servos_awake(p)) return;
      int bad = -1;
      if (!sync_pose(p, bad)) {                              // 断电期间手臂会垂下：不知道现在在哪，就不上力
        char why[64], jn[8];
        lost_text(p, bad, why, sizeof(why));
        joint_name(p, bad, jn);
        Kv kv[4] = {ki("servo", p.spec->servos[bad].id), ks("joint", jn), ks("cause", "no_reply"), kb("power_off", true)};
        sys_event(pid, "servo_lost", kv, 4);
        cut_port(p, why);
        rearm_pending_[pid] = false;
        rearm_.phase = Rearm::Phase::Idle;
        ++rearm_.port;
        continue;
      }
      forget_lost(p);                                        // 每只舵机都应答了：之前失联的算回来了
      for (int k = 0; k < p.spec->nservos; ++k)
        if (p.lost & (1u << k)) tell_back(p, k);
      if (key_is(p, "hand-p1")) {
        p.nau_err = 0;
        if (!nau_init(p)) sfmt(p.detail, sizeof(p.detail), "称重芯片没起来（NAU7802 初始化失败），只能按宽度夹");
        cap_gripper(p);
        if (!p.cap_ok && !p.detail[0]) sfmt(p.detail, sizeof(p.detail), "夹爪舵机力矩上限没核实，不能合拢");
      }
      if (p.spec && p.spec->smart) {
        uint8_t wdt = 50;
        hal_.i2c_write(pid, SMART, 0x07, &wdt, 1);
      }
      rearm_pending_[pid] = false;
      p.output = (safe_ == 0);
      reset_watch(p);
      halt(p);
      rearm_.phase = Rearm::Phase::Idle;
      ++rearm_.port;
    }
  }
  bool ack = rearm_.send_resume_ack;
  uint16_t ack_ref = rearm_.resume_ref;
  rearm_ = Rearm();
  for (auto& p : ports_) {
    if (p.st == PState::Ready) p.output = (safe_ == 0);
  }
  if (ack) {
    sys_event(-1, "resumed");
    mp::Writer w(tx_, sizeof(tx_));
    w.map(2); w.kv("op", "resume"); w.kvi("code", OK);
    send(PORT_CTRL, w, ack_ref);
  }
}

void Core::port_fsm(Port& p, uint32_t now, bool& can_id) {
  if (rearm_pending_[p.id]) return;                          // 逐口错峰复电中，交由 rearm_step 管理
  if (p.id >= 4 && (disarmed_ || rearm_pending_[PARENT[p.id]])) return;  // 父口断电或复电中，不轮询腕口以免误判拔出
  bool present = det(p.id);
  switch (p.st) {
    case PState::Empty:
      if (present) { p.st = PState::Detect; p.t = now; }
      break;
    case PState::Detect:
      if (!present) { ow_abort(p.id); p.st = PState::Empty; break; }
      if (disarmed_ || rearm_.active) { ow_abort(p.id); break; }  // 急停或错峰复电期间不识别、不并发上电
      if (ow_.port != p.id && now - p.t < 50) break;         // 插拔消抖 50 ms
      if (ow_.port >= 0 && ow_.port != p.id) break;          // 另一口正在分片扫描，待其完成
      if (!can_id) break;                                    // 每拍最多 1 口推进 1 步 1-Wire 分片（单拍 ≤ 8.96 ms）
      can_id = false;
      {
        int sr = ow_step(p, now);
        if (sr == 0) break;                                  // 本拍分片完成，下拍继续
        bool ok = false;
        if (sr > 0) {
          ok = identify(p);
        } else {
          p.st = PState::Fault;
          p.rec_ok = false;
          p.spec = nullptr;
          sfmt(p.detail, sizeof(p.detail), "%s", sr == -2 ? "E_ID_INVALID：识别芯片读取超时" : "E_ID_INVALID：读不到识别芯片");
        }
        if (!ok) {
          char model[17] = "?";
          if (p.rec_ok) std::memcpy(model, p.rec + 0x20, 16);
          Kv kv[2] = {ks("state", pstate_name(p.st)), ks("model", model)};
          sys_event(p.id, "port_attached", kv, 2);
          break;
        }
      }
      if (p.id < 4) {
        poll_estop();                                        // 本拍读 ID 期间若按下急停：立即撤防且不发脉冲
        if (disarmed_) { p.rec_ok = false; p.spec = nullptr; break; }
        hal_.pulse_latch_rst();                              // EN_5V_MCU 此时为 0：脉冲布防该口（U52 屏蔽所有 EN_5V_MCU=1 的口）
      }
      power(p.id, true, false);                              // 先 5 V（逻辑），20 ms 后无故障再开 12 V（腕口无源工具仅开 5 V）
      p.st = PState::Power5;
      p.t = hal_.millis();                                   // 用识别完成后的时刻计时，保证 5 V 稳定等待足 20 ms
      break;
    case PState::Power5:
    case PState::Power12:
      if (!present) { detach(p, "模块被拔出"); break; }
      if (disarmed_) {
        power(p.id, false, false);
        p.st = PState::Detect;
        p.rec_ok = false;
        p.spec = nullptr;
        p.t = now;
        break;
      }
      if (now - p.t < (p.st == PState::Power5 ? 20u : 50u)) break;
      if (fault(p.id)) {
        power(p.id, false, false);
        p.st = PState::Fault;
        sfmt(p.detail, sizeof(p.detail), "%s", "E_OVERCURRENT：上电时过流");
        sys_event(p.id, "overcurrent");
        break;
      }
      if (p.st == PState::Power5) {
        power(p.id, true, p.id < 4 || wrist_needs_12v(p));
        p.st = PState::Power12;
        p.t = now;
      }
      else if (now - p.t < SERVO_BOOT_MS && !servos_awake(p)) break;
      else attach_ready(p);
      break;
    case PState::Ready:
      if (!present) { detach(p, "模块被拔出"); break; }
      if (disarmed_) break;                                  // 急停期间硬件已撤防并清零 EN_5V_MCU，忽略由此引起的 ~FLT
      if (fault(p.id)) {
        if (p.run.active) finish(p, "aborted", E_OVERCURRENT, "过流");
        for (int c = 4; c < NPORT; ++c)
          if (PARENT[c] == p.id && ports_[c].st != PState::Empty) detach(ports_[c], "上级口断开");
        power(p.id, false, false);
        p.st = PState::Fault;
        sfmt(p.detail, sizeof(p.detail), "%s", "E_OVERCURRENT：eFuse 断开");
        sys_event(p.id, "overcurrent");
      }
      break;
    case PState::Fault:
    case PState::Unknown:
    case PState::Mismatch:
      if (!present) {
        power(p.id, false, false);
        p.st = PState::Empty;
        p.rec_ok = false;
        p.spec = nullptr;
        p.detail[0] = 0;
        sys_event(p.id, "port_detached");
      }
      break;
  }
}

// ================================================================ 动作
int Core::begin(Port& p, int ai, const double* v) {
  const char* a = p.spec->actions[ai].id;
  auto f = [&](int k) { return static_cast<float>(v[k]); };
  if (key_is(p, "head-h1a") || key_is(p, "arm-h1a")) {
    if (eq(a, "look") || eq(a, "move_joints")) {
      bool head = eq(a, "look");
      float speed = head ? f(2) : f(5);
      float dmax = 0;
      if (!p.torque) servos_hold(p);                         // 先在现在的位置上力，再从这里规划
      for (int k = 0; k < p.nj; ++k) {
        p.q0[k] = p.q[k];
        p.q1[k] = f(k);
        float dd = std::fabs(p.q1[k] - p.q0[k]);
        if (dd > dmax) dmax = dd;
      }
      float T = 1.875f * dmax / (speed > 1.0f ? speed : 1.0f);   // 最小加加速度曲线：峰值速度 = 1.875 × 平均速度
      if (head) p.T = T > 0.15f ? T : 0.15f;
      else {
        float dur = f(6) / 1000.0f;
        p.T = T > dur ? T : dur;
        if (p.T < 0.2f) p.T = 0.2f;
      }
      p.tt = 0;
      p.settle = 0;
      p.fold = 0;
      p.moving = true;
      return 0;
    }
    if (eq(a, "relax")) { relax(p); finish(p, "done", OK, ""); return 0; }
    if (eq(a, "teach_mode")) { p.teach_on = v[0] != 0.0; finish(p, "done", OK, ""); return 0; }
  }
  if (key_is(p, "hand-p1")) {
    if (eq(a, "open")) {
      float w = f(0);
      if (w < p.width - 1e-4f && !p.cap_ok) {
        why_ = "夹爪舵机力矩上限没核实，不能合拢";
        return E_NOT_READY;
      }
      p.gmode = 1; p.wtarget = w; p.gspeed = f(1);
      p.widen = w >= p.width;
      return 0;
    }
    if (eq(a, "close_to_force")) {
      if (!p.cal.valid || !p.cal.load_ok) { why_ = "称重梁没标定，不能按力合拢；可以用 open 按宽度夹"; return E_NOT_READY; }
      if (p.nau != 3) { why_ = p.nau ? "称重芯片还在校准，稍等再试" : "称重芯片没起来，不能按力合拢"; return E_NOT_READY; }
      if (!p.cap_ok) { why_ = "夹爪舵机力矩上限没核实，不能按力合拢"; return E_NOT_READY; }
      p.gmode = 2; p.ftarget = f(0); p.gspeed = f(1);
      return 0;
    }
    if (eq(a, "set_fingertip_kit")) { p.kit = static_cast<uint8_t>(v[0]); finish(p, "done", OK, ""); return 0; }
  }
  if (key_is(p, "base-h1a")) {
    p.blocked_s = p.clear_s = 0;
    if (eq(a, "move_relative")) {
      float amax = 800.0f;
      for (int k = 0; p.spec->limits[k].id; ++k) {
        if (!eq(p.spec->limits[k].id, "accel_max")) continue;
        double lo, hi; bool hl, hh;
        effective_limit(p, k, lo, hi, hl, hh);
        if (hh && hi < amax) amax = static_cast<float>(hi);
      }
      const float yaw = p.odom[2] * PI_F / 180.0f, c = std::cos(yaw), s = std::sin(yaw);
      p.goal = Goal();
      p.goal.x = p.odom[0] + f(0) * c - f(1) * s;
      p.goal.y = p.odom[1] + f(0) * s + f(1) * c;
      p.goal.yaw = p.odom[2] + f(2);
      p.goal.v = f(3); p.goal.w = f(4);
      p.goal.acc = amax * 0.5f;                              // 加速度上限的一半：留余量
      p.goal.x0 = p.odom[0]; p.goal.y0 = p.odom[1];
      p.goal.on = true;
      for (float& c0 : p.cmd) c0 = 0;
      p.braked = false;
      return 0;
    }
    if (eq(a, "set_velocity")) {
      p.goal.on = false;
      p.cmd[0] = f(0); p.cmd[1] = f(1); p.cmd[2] = f(2);
      p.accel = f(3);
      p.ttl = f(4) / 1000.0f;
      p.braked = false;
      return 0;
    }
  }
  if (p.spec->smart) {                                       // v2 智能模块：动作寄存器 0x20 起（第 5 节）
    const ActionSpec& as = p.spec->actions[ai];
    uint8_t buf[28];
    int na = as.nargs < 7 ? as.nargs : 7;
    for (int k = 0; k < na; ++k) put_f32(buf + 4 * k, f(k));
    uint8_t idx = as.index, seq = ++p.smart_seq, go = 1;
    hal_.i2c_write(p.id, SMART, 0x21, &seq, 1);
    if (na) hal_.i2c_write(p.id, SMART, 0x22, buf, static_cast<size_t>(4 * na));
    hal_.i2c_write(p.id, SMART, 0x20, &idx, 1);
    hal_.i2c_write(p.id, SMART, 0x3E, &go, 1);
    return 0;
  }
  return E_UNSUPPORTED;
}

void Core::write_done_result(Port& p, mp::Writer& w) {
  const char* a = p.spec->actions[p.run.act].id;
  if (key_is(p, "head-h1a") && eq(a, "look")) { w.map(2); w.kv("yaw", p.qm[0]); w.kv("pitch", p.qm[1]); return; }
  if (key_is(p, "arm-h1a") && eq(a, "move_joints")) {
    w.map(1); w.str("q"); w.arr(static_cast<uint32_t>(p.nj)); for (int k = 0; k < p.nj; ++k) w.f64(p.qm[k]);
    return;
  }
  if (eq(a, "teach_mode")) { w.map(1); w.kvb("teach", p.teach_on); return; }
  if (key_is(p, "base-h1a") && eq(a, "move_relative")) { w.map(1); w.str("odom"); w.arr(3); for (float o : p.odom) w.f64(o); return; }
  if (key_is(p, "base-h1a") && eq(a, "set_velocity")) { w.map(1); w.kv("reason", "ttl"); return; }
  if (key_is(p, "hand-p1")) {
    if (eq(a, "open")) { w.map(1); w.kv("opening", p.wm); return; }
    if (eq(a, "set_fingertip_kit")) { w.map(1); w.kv("kit", p.kit ? "finray" : "hard"); return; }
    if (eq(a, "close_to_force")) {
      if (p.holding) { w.map(3); w.kvb("holding", true); w.kv("opening", p.wm); w.kv("force", p.force); }
      else { w.map(4); w.kvb("holding", false); w.kv("opening", p.wm); w.kv("force", p.force); w.kv("note", "合拢到底，没夹到东西"); }
      return;
    }
  }
  if (p.spec->smart) {                                       // 智能模块：带回全部属性
    int n = 0;
    while (p.spec->props[n].id && n < 8) ++n;
    w.map(static_cast<uint32_t>(n));
    for (int k = 0; k < n; ++k) { w.str(p.spec->props[k].id); prop_write(p, k, w); }
    return;
  }
  w.map(0);
}

void Core::finish(Port& p, const char* status, uint8_t code, const char* reason, const char* rkey) {
  if (!p.run.active) return;
  mp::Writer w(tx_, sizeof(tx_));
  w.map(5);
  w.kv("call_id", p.run.call_id);
  w.kvi("port", p.id);
  w.kv("status", status);
  w.kvi("code", code);
  w.str("result");
  if (eq(status, "done")) write_done_result(p, w);
  else { w.map(1); w.kv(rkey, reason ? reason : ""); }
  p.run.active = false;
  send(ACTION_DONE, w, p.run.ref, F_FINAL);
}

void Core::halt(Port& p) {
  p.moving = false;
  for (int k = 0; k < p.nj; ++k) { p.q1[k] = p.q[k]; p.dq[k] = 0; }
  p.gmode = 0;
  p.wtarget = p.width;
  p.fold = 0;
  p.goal.on = false;
  for (int k = 0; k < 3; ++k) { p.cmd[k] = 0; p.v[k] = 0; }   // 底盘：轮子上力刹住
  p.braked = true;
  if (p.spec && p.spec->smart) { uint8_t stop = 0x02; hal_.i2c_write(p.id, SMART, 0x05, &stop, 1); }
  if (p.output && p.spec && p.spec->nservos && !(p.teach_on && p.teach_btn)) {
    if (key_is(p, "base-h1a")) {                             // 先写减速度，再写轮速 0
      uint8_t ids[4], data[4], tx[32];
      uint8_t n = 0;
      for (int k = 0; k < 4 && k < p.spec->nservos; ++k) { ids[n] = p.spec->servos[k].id; data[n] = WHEEL_STOP_ACC; ++n; }
      size_t len = sts::sync_write(tx, sts::ACC, 1, ids, data, n);
      hal_.bus_txrx(bus_of(p.id), tx, len, nullptr, 0, 0);
    }
    servos_hold(p);
  }
  if (p.st == PState::Ready && p.torque && (key_is(p, "head-h1a") || key_is(p, "arm-h1a"))) start_settle(p, 2);
}

void Core::relax(Port& p) {
  p.moving = false;
  p.settle = 0;
  p.gmode = 0;
  p.fold = 0;
  p.goal.on = false;
  p.ring.bench_until = 0;
  for (int k = 0; k < 3; ++k) { p.cmd[k] = 0; p.v[k] = 0; }
  p.braked = false;                                          // 断力：轮子自由，靠滚动阻力停
  if (p.spec && p.spec->smart) { uint8_t stop = 0x02; hal_.i2c_write(p.id, SMART, 0x05, &stop, 1); }
  servos_torque(p, false);
  if (key_is(p, "hand-p1")) {
    p.force = 0;
    if (p.holding) { p.holding = false; Kv kv[1] = {kf("force", 0.0)}; mod_event(p, "grasp_lost", kv, 1); }
  }
}

void Core::safe_stop_all(uint8_t bit, uint8_t code, const char* reason, bool relax_all) {
  safe_ |= bit;
  for (auto& p : ports_) {
    if (p.st == PState::Ready) {
      if (p.run.active) finish(p, "aborted", code, reason);
      if (relax_all) {
        p.output = false;
        relax(p);
      } else {
        halt(p);   // 先按当前 p.output 发出 GOAL_SPEED=0 / GOAL_POS=当前，再关闭输出
        p.output = false;
      }
    } else {
      p.output = false;
    }
  }
}

// ================================================================ 驱动
int Core::joint_steps(const Port& p, int k, float deg) const {
  const ServoSpec& s = p.spec->servos[k];
  return sts::deg_to_steps(deg, left(p.id) ? s.sign_l : s.sign_r, p.cal.zero[k]);
}

void Core::servo_write(int bus, uint8_t id, uint8_t reg, const uint8_t* d, uint8_t n) {
  uint8_t tx[80], rx[16];
  size_t k = sts::write_reg(tx, id, reg, d, n);
  hal_.bus_txrx(bus, tx, k, rx, sizeof(rx), 1500);
}

bool Core::servo_read(int bus, uint8_t id, uint8_t reg, uint8_t n, uint8_t* out) {
  uint8_t tx[16], rx[64];
  size_t k = sts::read_reg(tx, id, reg, n);
  size_t m = hal_.bus_txrx(bus, tx, k, rx, sizeof(rx), 1500);
  uint8_t rid, err, np;
  const uint8_t* pr;
  if (!sts::parse_status(rx, m, rid, err, pr, np) || rid != id || np < n) return false;
  std::memcpy(out, pr, n);
  return true;
}

void Core::servos_torque(Port& p, bool on, uint8_t skip) {
  if (!p.spec) return;
  uint8_t v = on ? 1 : 0;
  for (int k = 0; k < p.spec->nservos; ++k)
    if (!(skip & (1u << k))) servo_write(bus_of(p.id), p.spec->servos[k].id, sts::TORQUE_ENABLE, &v, 1);
  p.torque = on;
}

// 上力并停住（轮子停住，夹爪停在 p.width）。先问每个关节现在有没有力、在哪：
//   有力：停在规划角 p.q；
//   没力（刚上电、跌压重启过、线松过）：手臂可能已经垂下，从实测角接着保持，不弹回旧角度；
//   没应答：不知道它在哪，这次不写，等它回来由 servo_back 处理。
// 先写目标再上力，免得舵机先往上次的旧目标冲一下；上力后再写一次，防舵机断力时不收目标。
void Core::servos_hold(Port& p) {
  uint8_t skip = 0;
  for (int k = 0; k < p.nj; ++k) {
    bool on;
    float goal, now;
    if (!joint_state(p, k, on, goal, now)) skip |= static_cast<uint8_t>(1u << k);
    else if (!on) set_joint(p, k, now);
  }
  p.torque = true;
  servos_goal(p, true, skip);
  servos_torque(p, true, skip);
  servos_goal(p, true, skip);
}

// 直接问一个关节：有没有力、它自己的目标、现在的位置（夹爪是开口，毫米）
bool Core::joint_state(Port& p, int k, bool& on, float& goal, float& now) {
  const ServoSpec& s = p.spec->servos[k];
  uint8_t r[sts::PRESENT_POS + 2 - sts::TORQUE_ENABLE];
  if (!servo_read(bus_of(p.id), s.id, sts::TORQUE_ENABLE, sizeof(r), r)) return false;
  auto conv = [&](int reg) {
    float deg = sts::steps_to_deg(rd16(r + (reg - sts::TORQUE_ENABLE)), left(p.id) ? s.sign_l : s.sign_r, p.cal.zero[k]);
    return key_is(p, "hand-p1") ? grip_mm(p, deg) : deg;
  };
  on = r[0] != 0;
  goal = conv(sts::GOAL_POS);
  now = conv(sts::PRESENT_POS);
  return true;
}

void Core::set_joint(Port& p, int k, float v) {
  if (key_is(p, "hand-p1")) p.width = p.wtarget = v;
  else p.q[k] = p.q1[k] = v;
}

// force：上位机失联时输出已关、力矩还在，这时只有“别再顶着”这一种写入要发
void Core::servos_goal(Port& p, bool force, uint8_t skip) {
  if (!p.spec || !p.torque || (!p.output && !force) || !p.spec->nservos) return;
  uint8_t ids[8], data[16];
  int n = 0;
  uint8_t tx[64];
  if (key_is(p, "base-h1a")) {
    if (p.v[0] != 0.0f || p.v[1] != 0.0f || p.v[2] != 0.0f) p.t_drive = hal_.millis() | 1u;
    for (int k = 0; k < 4 && k < p.spec->nservos; ++k) {
      const ServoSpec& s = p.spec->servos[k];
      const float rim = rim_cmd(p, k);
      int sps = static_cast<int>(std::lround(s.sign_r * rim / (2.0f * PI_F * WHEEL_R) * sts::STEPS_PER_REV));
      uint16_t e = sts::enc_signed(sps);
      ids[n] = s.id; data[2 * n] = static_cast<uint8_t>(e); data[2 * n + 1] = static_cast<uint8_t>(e >> 8); ++n;
    }
    size_t k = sts::sync_write(tx, sts::GOAL_SPEED, 2, ids, data, static_cast<uint8_t>(n));
    hal_.bus_txrx(bus_of(p.id), tx, k, nullptr, 0, 0);
    return;
  }
  for (int k = 0; k < p.nj; ++k) {
    if (skip & (1u << k)) continue;
    float deg = p.q[k];
    if (key_is(p, "hand-p1")) deg = (OPEN_MM - p.width) / p.spec->servos[0].mm_per_rad * 180.0f / PI_F;
    int st = joint_steps(p, k, deg);
    st = st < 0 ? 0 : (st > 4095 ? 4095 : st);
    ids[n] = p.spec->servos[k].id;
    data[2 * n] = static_cast<uint8_t>(st);
    data[2 * n + 1] = static_cast<uint8_t>(st >> 8);
    ++n;
  }
  if (!n) return;
  size_t k = sts::sync_write(tx, sts::GOAL_POS, 2, ids, data, static_cast<uint8_t>(n));
  hal_.bus_txrx(bus_of(p.id), tx, k, nullptr, 0, 0);
}

void Core::readback(Port& p) {
  if (!p.spec || !p.spec->nservos) return;
  int k = p.rr++ % p.spec->nservos;
  uint8_t r[24];                                             // 一包读完：力矩开关 0x28 … 位置 0x38 … 温度 0x3F
  if (!servo_read(bus_of(p.id), p.spec->servos[k].id, sts::TORQUE_ENABLE, sizeof(r), r)) return watch_servo(p, k, false);
  const uint8_t* b = r + (sts::PRESENT_POS - sts::TORQUE_ENABLE);
  // 舵机报的“负载”是输出占空比（0.1 %），满占空比约等于堵转扭矩。清单里负载按“额定扭矩的百分比”：
  // ST3215 额定 0.98 N·m（按堵转的 1/3 估）、堵转 2.94 N·m（×3）；臂 S1 的 STS3250 额定 1.57 N·m（16 kg·cm 标称）、堵转 4.9（×3.12）。
  // 和计算书 RWC-H1A 的额定取值一致。把满占空比当堵转力矩，是近似，运动时偏大。
  const float to_rated = (key_is(p, "arm-h1a") && k == 0) ? 3.12f : 3.0f;
  p.load[k] = sts::dec_signed(rd16(b + 4), 10) / 10.0f * to_rated;
  p.temp[k] = b[7];
  if (k < p.nj) {
    const ServoSpec& s = p.spec->servos[k];
    float deg = sts::steps_to_deg(rd16(b), left(p.id) ? s.sign_l : s.sign_r, p.cal.zero[k]);
    if (key_is(p, "hand-p1")) p.wm = grip_mm(p, deg);
    else p.qm[k] = deg;
    if (!p.torque) {                                         // 断力时（示教、保护停止）规划跟着实际位置走
      if (key_is(p, "hand-p1")) p.width = p.wtarget = p.wm;
      else p.q[k] = p.q1[k] = deg;
    }
  }
  if (key_is(p, "base-h1a") && k < 4) wheel_moved(p, k, rd16(b));
  p.fresh |= static_cast<uint8_t>(1u << k);
  // 应该上着力，舵机却说没上力：它因为跌压自己重启过（断得短，够不上失联）
  if (p.torque && !r[0] && !(p.lost & (1u << k))) return servo_lost(p, k, true);
  watch_servo(p, k, true);
}

// 舵机在线监视：每次轮询后调一次。偶尔丢一两包不算
void Core::watch_servo(Port& p, int k, bool answered) {
  if (p.lost & (1u << k)) {
    if (!answered) p.miss[k] = 0;
    else if (++p.miss[k] >= SERVO_BACK_N) servo_back(p, k);
    return;
  }
  if (answered) { p.miss[k] = 0; p.t_ok[k] = hal_.millis(); return; }
  if (p.miss[k] < 255) ++p.miss[k];
  if (p.miss[k] >= SERVO_MISS_MAX && hal_.millis() - p.t_ok[k] >= SERVO_LOST_MS) servo_lost(p, k, false);
}

// rebooted：舵机照样应答，只是重启过、力矩没了。按它现在的位置立刻重新上力，其余和失联一样处理
void Core::servo_lost(Port& p, int k, bool rebooted) {
  const uint8_t bit = static_cast<uint8_t>(1u << k);
  p.lost |= bit;
  p.rebooted = static_cast<uint8_t>(rebooted ? p.rebooted | bit : p.rebooted & ~bit);
  p.miss[k] = 0;
  char why[64], jn[8];
  lost_text(p, k, why, sizeof(why));
  joint_name(p, k, jn);
  if (p.run.active) finish(p, "failed", E_BUS, why, "detail");
  // 轮舵机断了通信，会按最后收到的速度一直转，发停也收不到。失联前后底盘还在走，就只能切掉这个口的电
  const bool runaway = !rebooted && key_is(p, "base-h1a") && p.t_drive && static_cast<int32_t>(p.t_drive + 100 - p.t_ok[k]) >= 0;
  if (rebooted && key_is(p, "hand-p1")) p.width = p.wm;
  else if (rebooted && k < p.nj) p.q[k] = p.qm[k];
  halt(p);
  Kv kv[4] = {ki("servo", p.spec->servos[k].id), ks("joint", jn), ks("cause", rebooted ? "reboot" : "no_reply"),
              kb("power_off", runaway)};
  sys_event(p.id, "servo_lost", kv, 4);
  if (runaway) cut_port(p, why);
  else if (!p.detail[0]) sfmt(p.detail, sizeof(p.detail), "%s", why);
}

// 舵机又应答了。一直有力的（只是线路断了一会儿）接着用它自己的目标：夹着东西的手不会松劲，规划多走的那一段也不会让它跳过去；
// 没力的（重启过，力矩上限也回到出厂值）由 servos_hold 按现在的位置重新上力。
void Core::servo_back(Port& p, int k) {
  p.lost &= static_cast<uint8_t>(~(1u << k));
  p.rebooted &= static_cast<uint8_t>(~(1u << k));
  p.miss[k] = 0;
  p.t_ok[k] = hal_.millis();
  p.wref &= static_cast<uint8_t>(~(1u << k));
  forget_lost(p);
  if (p.lost && !p.detail[0]) lost_text(p, first_bit(p.lost), p.detail, sizeof(p.detail));
  bool on = false;
  float goal = 0, now = 0;
  if (k < p.nj && joint_state(p, k, on, goal, now)) set_joint(p, k, on ? goal : now);
  if (key_is(p, "hand-p1")) {
    p.gmode = 0;
    cap_gripper(p);
    if (!p.cap_ok && !p.detail[0]) sfmt(p.detail, sizeof(p.detail), "夹爪舵机力矩上限没核实，不能合拢");
  }
  if (p.torque) servos_hold(p);
  tell_back(p, k);
}

void Core::tell_back(Port& p, int k) {
  char jn[8];
  joint_name(p, k, jn);
  Kv kv[2] = {ki("servo", p.spec->servos[k].id), ks("joint", jn)};
  sys_event(p.id, "servo_back", kv, 2);
}

// 口的 detail 里说舵机没应答、重启过的话已经过时
void Core::forget_lost(Port& p) {
  if (std::strstr(p.detail, "没有应答") || std::strstr(p.detail, "重启过")) p.detail[0] = 0;
}

// kind：1 动作走完，2 刚停住；0 只记开始时刻（夹爪用自己的 gmode 3、4）
void Core::start_settle(Port& p, uint8_t kind) {
  p.settle = kind;
  p.fresh = 0;
  p.t_settle = hal_.millis();
}

// 规划走完，只说明目标都发出去了。等每个关节都有新读数、实测在目标附近，才报 done。
// 0.8 s 后还差得多：停在实测位置，不再顶着障碍物或人；是动作的话报 failed，写明哪个关节差多少。
void Core::settle_step(Port& p) {
  const uint8_t need = static_cast<uint8_t>(((1u << p.nj) - 1u) & ~p.lost);
  int worst = -1;
  float dev = ARRIVE_TOL;
  for (int k = 0; k < p.nj; ++k) {
    float d = std::fabs(p.q[k] - p.qm[k]);
    if ((need & (1u << k)) && d > dev) { dev = d; worst = k; }
  }
  const uint8_t kind = p.settle;
  if (worst < 0 && (p.fresh & need) == need) {
    p.settle = 0;
    if (kind == 1) finish(p, "done", OK, "");
    return;
  }
  if (hal_.millis() - p.t_settle < ARRIVE_MS) return;
  p.settle = 0;
  if (worst < 0) return;                                     // 有舵机没应答：在线监视会处理
  char why[96], jn[8];
  joint_name(p, worst, jn);
  sfmt(why, sizeof(why), "%s 没到位：目标 %.1f°，实际 %.1f°", jn, static_cast<double>(p.q[worst]), static_cast<double>(p.qm[worst]));
  for (int k = 0; k < p.nj; ++k)
    if ((need & (1u << k)) && std::fabs(p.q[k] - p.qm[k]) > ARRIVE_TOL) p.q[k] = p.q1[k] = p.qm[k];
  servos_goal(p, true);
  if (kind == 1) finish(p, "failed", E_TIMEOUT, why, "detail");
}

void Core::drive_joints(Port& p, float dt) {
  if (p.settle) return settle_step(p);
  if (!p.moving) return;
  const float step_dt = (ibat_derate_ && !p.fold) ? (dt * IBAT_DERATE_SCALE) : dt;
  p.tt += step_dt;
  float s = min_jerk(p.tt / p.T);
  for (int k = 0; k < p.nj; ++k) {
    float qn = p.q0[k] + (p.q1[k] - p.q0[k]) * s;
    p.dq[k] = (qn - p.q[k]) / dt;
    p.q[k] = qn;
  }
  servos_goal(p, p.fold != 0);                               // 低电收臂时输出已经关了，力矩还在
  if (p.tt >= p.T) {
    p.moving = false;
    if (p.fold) p.fold = 2;
    for (int k = 0; k < p.nj; ++k) p.dq[k] = 0;
    start_settle(p, 1);
  }
}

// NAU7802 上电（数据手册 9.1 节）：复位 → 数字上电 → 等 PUR → 模拟上电、用内部 LDO、开始转换 →
// LDO 3.0 V、增益 128 → 80 次/秒 → 关斩波时钟 → 通道 2 去耦电容。内部偏移校准在 nau_step 里分步做，不卡主循环。
bool Core::nau_init(Port& p) {
  const int port = p.id;
  auto wr = [&](uint8_t reg, uint8_t v) { return hal_.i2c_write(port, NAU, reg, &v, 1); };
  p.nau = 0;
  p.nau_err = 0;
  if (!wr(0x00, 0x01) || !wr(0x00, 0x02)) return false;     // RR=1 复位；RR=0、PUD=1
  bool ready = false;
  for (int i = 0; i < 20 && !ready; ++i) {                   // PUR 约 200 µs 内置位；每次读 I²C 约 0.1 ms，20 次足够
    uint8_t v = 0;
    ready = hal_.i2c_read(port, NAU, 0x00, &v, 1) && (v & 0x08);
  }
  if (!ready) return false;
  if (!wr(0x00, 0x96)) return false;                         // AVDDS | CS | PUA | PUD
  if (!wr(0x01, 0x2F)) return false;                         // CTRL1：VLDO 3.0 V（板上 3.3 V 供电留压差）、增益 128
  if (!wr(0x02, 0x30)) return false;                         // CTRL2：80 次/秒
  if (!wr(0x15, 0x30)) return false;                         // ADC 寄存器：关斩波时钟（数据手册推荐）
  uint8_t pga = 0;
  if (!hal_.i2c_read(port, NAU, 0x1C, &pga, 1) || !wr(0x1C, static_cast<uint8_t>(pga | 0x80))) return false;   // PGA_CAP_EN
  p.nau = 1;
  p.nau_t = hal_.millis();
  return true;
}

// 上电 20 ms 后发起内部偏移校准（CALS），等 CALS 清零、看 CAL_ERR；1 s 没完成算失败
void Core::nau_step(Port& p) {
  if (p.nau == 1 && hal_.millis() - p.nau_t >= 20) {
    uint8_t c = 0x34;                                        // 80 次/秒 + CALS
    if (hal_.i2c_write(p.id, NAU, 0x02, &c, 1)) { p.nau = 2; p.nau_t = hal_.millis(); }
    else p.nau = 0;
  } else if (p.nau == 2) {
    uint8_t c = 0;
    if (!hal_.i2c_read(p.id, NAU, 0x02, &c, 1)) p.nau = 0;
    else if (!(c & 0x04)) { p.nau = (c & 0x08) ? 0 : 3; if (p.nau == 3) p.nau_err = 0; }       // CALS 清零：CAL_ERR 置位算失败
    else if (hal_.millis() - p.nau_t > 1000) p.nau = 0;
    if (p.nau == 0) sfmt(p.detail, sizeof(p.detail), "称重芯片校准失败，只能按宽度夹");
  }
}

bool Core::nau_read(int port, int32_t& raw) {
  uint8_t b[3];
  if (!hal_.i2c_read(port, NAU, 0x12, b, 3)) return false;
  int32_t v = (static_cast<int32_t>(b[0]) << 16) | (b[1] << 8) | b[2];
  if (v & 0x800000) v -= 0x1000000;
  raw = v;
  return true;
}

void Core::drive_gripper(Port& p, float dt) {
  int32_t raw;
  nau_step(p);
  if (p.nau == 3 && p.cal.load_ok) {
    if (nau_read(p.id, raw)) {
      p.nau_err = 0;
      float fz = (raw - p.cal.load_offset) * p.cal.load_scale;
      p.force = fz > 0 ? fz : 0;
    } else if (p.nau_err < 255 && ++p.nau_err >= NAU_ERR_MAX) {
      p.nau = 0;
      sfmt(p.detail, sizeof(p.detail), "称重芯片连续读失败，只能按宽度夹");
      if (p.gmode == 2) {
        p.gmode = 0;
        p.wtarget = p.width;
        if (p.run.active) finish(p, "failed", E_NOT_READY, "称重芯片读失败", "detail");
      }
    }
  }
  if (p.gmode == 1) {
    if (p.wtarget < p.width && p.kit == 1 && p.nau == 3 && p.cal.load_ok && p.force >= static_cast<float>(FINRAY_FORCE_MAX)) {
      p.gmode = 0;
      p.wtarget = p.width;
      if (p.run.active) finish(p, "aborted", E_LIMIT, "软指夹持力达到 8 N 上限");
    } else {
      float d = p.wtarget - p.width, st = p.gspeed * dt;
      p.width += clampf(d, -st, st);
      if (std::fabs(p.wtarget - p.width) < 1e-4f) { p.gmode = 3; start_settle(p, 0); }
    }
  } else if (p.gmode >= 3) {
    // 目标走完了，看实测：没张开就说没张开，免得以为东西已经放下；没合拢又没夹到力，就不能说“没夹到东西”。
    // 按宽度合拢（open 到更小的开口）碰到东西停住是正常的，不查，结果里报实测开口
    const bool shut = p.gmode == 4;
    const float want = shut ? 0.0f : p.wtarget;
    const bool there = shut ? (p.wm <= OPEN_TOL || p.force > 0.5f) : (!p.widen || p.wm >= want - OPEN_TOL);
    if (p.fresh && there) { p.gmode = 0; p.holding = p.force > 0.5f; finish(p, "done", OK, ""); }
    else if (hal_.millis() - p.t_settle >= ARRIVE_MS) {
      char why[96];
      sfmt(why, sizeof(why), "夹爪没%s到位：目标 %.1f mm，实际 %.1f mm", shut ? "合拢" : "张开", static_cast<double>(want),
           static_cast<double>(p.wm));
      p.gmode = 0;
      p.width = p.wtarget = p.wm;
      finish(p, "failed", E_TIMEOUT, why, "detail");
    }
  } else if (p.gmode == 2) {
    if (p.force >= p.ftarget) { p.gmode = 0; p.holding = true; finish(p, "done", OK, ""); }
    else if (p.width <= 0.0f) { p.gmode = 4; start_settle(p, 0); }
    else if (p.nau_err == 0) {
      float st = p.gspeed * dt;
      if (p.force > 0.3f && st > 3.0f * dt) st = 3.0f * dt;  // 碰到以后放慢到 3 mm/s
      p.width = p.width - st < 0 ? 0 : p.width - st;
    }
  }
  bool was = p.holding;
  p.holding = p.force > 0.5f;
  if (was && !p.holding && p.gmode != 1 && p.gmode != 3) { Kv kv[1] = {kf("force", p.force)}; mod_event(p, "grasp_lost", kv, 1); }
  servos_goal(p);
}

// ---------------------------------------------------------------- 底盘
// 停车规则在 guard.cpp；位置按实测轮速算，不按指令算（轮子打滑仍然看不出来）。
void Core::imu_init(int port) {
  const uint8_t c = 0x40;                                    // 104 Hz：加速度 ±2 g、陀螺仪 ±250 °/s
  hal_.i2c_write(port, IMU, 0x10, &c, 1);
  hal_.i2c_write(port, IMU, 0x11, &c, 1);
}

void Core::ring_powered(Port& p) {                           // 感知系统刚上电：测距芯片要重新装程序，约 3 s
  p.ring.seen = p.ring.was_ready = false;
  p.ring.t_on = p.ring.t_seq = hal_.millis();
  p.ring.t_poll = p.ring.t_on - 20;
  poll_ring(p, p.ring.t_on);
}

void Core::poll_ring(Port& p, uint32_t now) {
  Ring& r = p.ring;
  if (now - r.t_poll < 20) return;
  r.t_poll = now;
  uint8_t raw[GUARD_LEN];
  GuardBlock b;
  if (!hal_.i2c_read(p.id, GUARD_ADDR, 0x00, raw, sizeof(raw)) || !guard_parse(raw, b) || (r.seen && b.seq == r.b.seq)) return;
  r.b = b;
  r.seen = r.fitted = true;
  r.t_seq = now;
  r.was_ready = r.was_ready || b.usable();
}

// 0 没装 1 正在启动 2 正常 3 测距不能用 4 故障（和 GUARD_STATE 的顺序一致）
int Core::guard_state(const Port& p) const {
  const Ring& r = p.ring;
  const uint32_t now = hal_.millis();
  if (!r.fitted) return 0;
  if (!r.seen || now - r.t_seq > GUARD_STALE_MS || !r.b.usable()) return !r.was_ready && now - r.t_on < GUARD_BOOT_MS ? 1 : 4;
  return r.b.ranging() ? 2 : 3;
}

bool Core::guard_unready(const Port& p, uint8_t& code, char* why, size_t cap) const {
  const int st = guard_state(p);
  if (bench_on(p) || (st != 1 && st != 4)) return false;
  code = E_NOT_READY;
  if (st == 1) sfmt(why, cap, "感知系统还在启动（每次上电约 3 s），稍等再开");
  else if (!p.ring.seen || hal_.millis() - p.ring.t_seq > GUARD_STALE_MS) sfmt(why, cap, "感知系统没有应答，不能开车");
  else {
    char f[48];
    guard_fault_text(p.ring.b.fault, f, sizeof(f));
    sfmt(why, cap, "感知系统：%s，不能开车", f);
  }
  return true;
}

// 开车之前先问一次：感知系统好不好，那个方向现在能不能走
bool Core::base_refuse(const Port& p, const char* action, const double* v, bool human, uint8_t& code, char* why, size_t cap) const {
  double d[3] = {v[0], v[1], v[2]};
  if (eq(action, "move_relative")) {
    const double t = std::fmax(std::fmax(std::hypot(v[0], v[1]) / v[3], std::fabs(v[2]) / v[4]), 1e-3);
    for (double& x : d) x /= t;
  }
  if (std::fabs(d[0]) + std::fabs(d[1]) + std::fabs(d[2]) < 1e-9) return false;
  if (guard_unready(p, code, why, cap)) return true;
  const GuardLimit g = guard_limit(guard_seen(p), d[0], d[1], d[2], human);
  if (g.scale > 0.0) return false;
  code = E_BLOCKED;
  guard_text(g, why, cap);
  return true;
}

bool Core::base_moving() const {
  const Port& b = ports_[3];
  return b.st == PState::Ready && key_is(b, "base-h1a") &&
         (b.goal.on || std::fabs(b.v[0]) + std::fabs(b.v[1]) + std::fabs(b.v[2]) + std::fabs(b.cmd[0]) + std::fabs(b.cmd[1]) + std::fabs(b.cmd[2]) > 0.0f);
}

float Core::rim_cmd(const Port& p, int k) const {            // 第 k 只轮子该有的轮缘速度
  const float ph = p.spec->servos[k].phi_deg * PI_F / 180.0f;
  return -std::sin(ph) * p.v[0] + std::cos(ph) * p.v[1] + BASE_R * p.v[2] * PI_F / 180.0f;
}

// 读到一只轮子的新位置：把它转过的那一段记进里程计（四轮最小二乘，每只轮子各记自己的一份），再看它转不转得动
void Core::wheel_moved(Port& p, int k, uint16_t pos) {
  const uint32_t now = hal_.millis();
  const uint8_t bit = static_cast<uint8_t>(1u << k);
  int d = (static_cast<int>(pos) - p.wpos[k]) & 0xFFF;
  if (d >= 2048) d -= 4096;
  const float sec = (now - p.t_wpos[k]) / 1000.0f;
  const bool had = p.wref & bit;
  if (had && sec <= 0.0f) return;
  p.wpos[k] = pos;
  p.t_wpos[k] = now;
  p.wref |= bit;
  if (!had) { p.rim[k] = 0; return; }
  const ServoSpec& s = p.spec->servos[k];
  const float mm = s.sign_r * d * 2.0f * PI_F * WHEEL_R / sts::STEPS_PER_REV;
  const float ph = s.phi_deg * PI_F / 180.0f, yaw = p.odom[2] * PI_F / 180.0f;
  const float bx = -std::sin(ph) * mm / 2.0f, by = std::cos(ph) * mm / 2.0f;
  p.odom[0] += bx * std::cos(yaw) - by * std::sin(yaw);
  p.odom[1] += bx * std::sin(yaw) + by * std::cos(yaw);
  p.odom[2] += mm / 4.0f * YAW_K;
  p.rim[k] = mm / sec;
  const float want = rim_cmd(p, k);
  if (!p.torque || std::fabs(want) < STALL_RIM || p.rim[k] * (want > 0 ? 1.0f : -1.0f) >= 0.5f * std::fabs(want)) { p.t_stall[k] = 0; return; }
  if (!p.t_stall[k]) p.t_stall[k] = now | 1u;
  if (static_cast<int32_t>(now - p.t_stall[k]) < static_cast<int32_t>(STALL_MS)) return;
  for (uint32_t& t : p.t_stall) t = 0;
  char why[40];
  sfmt(why, sizeof(why), "轮子 w%d 转不动", k + 1);
  stop_base(p, "base_blocked", E_BLOCKED, why);
}

// 保护性停车：这次动作算失败，说明原因和走了多远，再发事件
void Core::stop_base(Port& p, const char* ev, uint8_t code, const char* why) {
  if (p.run.active) {
    char full[160];
    if (p.goal.on) sfmt(full, sizeof(full), "%s（已走 %.0f mm）", why, static_cast<double>(std::hypot(p.odom[0] - p.goal.x0, p.odom[1] - p.goal.y0)));
    else sfmt(full, sizeof(full), "%s", why);
    finish(p, "failed", code, full, "detail");
  }
  halt(p);
  if (ev) { Kv kv[1] = {ks("why", why)}; emit(p.id, ev, "core", "critical", kv, 1); }
}

// 离目标还差多少、这一拍想要的车体速度。到了、走不动了就收尾，返回 false
bool Core::toward_goal(Port& p, float dt, float want[3]) {
  Goal& g = p.goal;
  const float ex = g.x - p.odom[0], ey = g.y - p.odom[1], ew = g.yaw - p.odom[2];
  const float d = std::hypot(ex, ey), w = std::fabs(ew);
  if (d <= POS_TOL && w <= YAW_TOL) {
    halt(p);
    finish(p, "done", OK, "");
    return false;
  }
  const float left = d + w / YAW_K;
  g.idle = p.blocked_s > 0.0f ? 0.0f : g.idle + dt;
  if (left < g.best - 1.0f) { g.best = left; g.idle = 0; }
  if (g.idle >= IDLE_S) {
    char why[64];
    sfmt(why, sizeof(why), "没走到位：还差 %.0f mm、%.0f°", static_cast<double>(d), static_cast<double>(w));
    stop_base(p, nullptr, E_TIMEOUT, why);
    return false;
  }
  // 平移和转动同时到：谁慢就按谁的时间走
  const float tv = d > POS_TOL ? d / std::fmax(V_MIN, static_cast<float>(guard_approach(d, g.v, g.acc))) : 0.0f;
  const float tw = w > YAW_TOL ? w / std::fmax(W_MIN, static_cast<float>(guard_approach(w, g.w, g.acc * YAW_K))) : 0.0f;
  const float t = std::fmax(tv, tw), yaw = p.odom[2] * PI_F / 180.0f, c = std::cos(yaw), s = std::sin(yaw);
  want[0] = (ex * c + ey * s) / t;
  want[1] = (-ex * s + ey * c) / t;
  want[2] = ew / t;
  return true;
}

void Core::drive_base(Port& p, float dt) {
  auto still = [](const float* v) { return v[0] == 0.0f && v[1] == 0.0f && v[2] == 0.0f; };
  auto size = [](const float* v) { return std::hypot(v[0], v[1]) + std::fabs(v[2]) / YAW_K; };
  poll_ring(p, hal_.millis());
  float want[3], acc = p.accel;
  if (p.goal.on) {
    acc = p.goal.acc;
    if (!toward_goal(p, dt, want)) return;
  } else {
    if (p.run.active && eq(p.spec->actions[p.run.act].id, "set_velocity") && (p.ttl -= dt) <= 0.0f) {
      for (float& c : p.cmd) c = 0;                          // 没有新指令了：尽快停，不按人给的加速度慢慢停
      if (still(p.v)) finish(p, "done", OK, "");
    }
    std::memcpy(want, p.cmd, sizeof(want));
  }
  if (ibat_derate_) {
    for (float& x : want) x *= IBAT_DERATE_SCALE;
  }
  if (still(want) && still(p.v)) return servos_goal(p);
  char why[128];
  uint8_t code = OK;
  if (guard_unready(p, code, why, sizeof(why))) return stop_base(p, "guard_lost", code, why);
  const float brake = static_cast<float>(GUARD_STOP_ACC) * dt, was = size(p.v);
  float next[3];
  for (int k = 0; k < 3; ++k) {                              // 加速按给定的加速度，减速按刹车
    const float a = (std::fabs(want[k]) > std::fabs(p.v[k]) ? acc * dt : brake) * (k == 2 ? YAW_K : 1.0f);
    next[k] = p.v[k] + clampf(want[k] - p.v[k], -a, a);
  }
  const GuardLimit g = guard_limit(guard_seen(p), next[0], next[1], next[2], p.run.active && p.run.human);
  if (g.why == Way::Edge || g.why == Way::Bump || g.why == Way::Lifted) {
    guard_text(g, why, sizeof(why));
    return stop_base(p, g.why == Way::Bump ? "bump" : "edge", E_BLOCKED, why);
  }
  const float now = size(next);
  if (now > 1e-6f) {
    const float f = std::fmin(1.0f, std::fmax(static_cast<float>(g.scale), (was - brake) / now));
    for (float& v : next) v *= f;
  }
  for (int k = 0; k < 3; ++k) p.v[k] = std::fabs(next[k]) < 1e-6f ? 0.0f : next[k];
  if (g.why == Way::Blocked) {
    p.blocked_s += dt;
    p.clear_s = 0;
    if (p.goal.on && p.blocked_s >= BLOCK_S) {
      guard_text(g, why, sizeof(why));
      return stop_base(p, nullptr, E_BLOCKED, why);
    }
  } else if ((p.clear_s += dt) >= CLEAR_S) {
    p.blocked_s = 0;
  }
  servos_goal(p);
}

// 手臂碰到东西：动着时实测落后规划太多；停着、底盘在开时被顶偏了。停在实测位置，不再顶着；底盘开着就一起停
void Core::watch_touch(Port& p, float dt) {
  const bool base = base_moving();
  char why[96] = {0};
  for (int k = 0; k < p.nj && !why[0]; ++k) {
    if (p.lost & (1u << k)) continue;
    const float off = p.q[k] - p.qm[k];
    if (p.moving && std::fabs(off) > TOUCH_DEG + TOUCH_LAG * std::fabs(p.dq[k]))
      sfmt(why, sizeof(why), "s%d 碰到东西或卡住了：该到 %.1f°，实际 %.1f°", k + 1, static_cast<double>(p.q[k]), static_cast<double>(p.qm[k]));
    else if (!p.moving && base && std::fabs(off - p.sag[k]) > PUSH_DEG)
      sfmt(why, sizeof(why), "s%d 被顶偏了 %.1f°", k + 1, static_cast<double>(std::fabs(off - p.sag[k])));
  }
  if (!why[0]) {
    if (!p.moving && !base)
      for (int k = 0; k < p.nj; ++k) p.sag[k] += (p.q[k] - p.qm[k] - p.sag[k]) * std::fmin(1.0f, dt / 0.5f);
    return;
  }
  const bool was = p.moving;
  p.moving = false;
  p.settle = p.fold = 0;
  for (int k = 0; k < p.nj; ++k) {
    if (std::fabs(p.q[k] - p.qm[k]) > ARRIVE_TOL) p.q[k] = p.qm[k];
    p.q1[k] = p.q[k];
    p.dq[k] = 0;
    p.sag[k] = p.q[k] - p.qm[k];
  }
  servos_goal(p, true);
  if (was) finish(p, "failed", E_BLOCKED, why, "detail");
  if (base) {
    char full[128];
    sfmt(full, sizeof(full), "%s臂 %s", p.id == 1 ? "右" : "左", why);
    stop_base(ports_[3], "base_blocked", E_BLOCKED, full);
  }
}

void Core::drive_smart(Port& p) {
  uint32_t now = hal_.millis();
  if (now - p.t_hb >= 100) { uint8_t x = 1; hal_.i2c_write(p.id, SMART, 0x08, &x, 1); p.t_hb = now; }   // 喂模块看门狗
  if (now - p.t_slow < 100) return;
  p.t_slow = now;
  for (int k = 0; p.spec->props[k].id && k < 8; ++k) {     // 智能模块属性：0x80 起每个 4 字节浮点
    uint8_t b[4];
    if (hal_.i2c_read(p.id, SMART, static_cast<uint8_t>(0x80 + 4 * k), b, 4)) std::memcpy(&p.sp[k], b, 4);
  }
  uint8_t stt = 0;
  if (hal_.i2c_read(p.id, SMART, 0x03, &stt, 1)) {
    if (stt & 0x10) {                                        // STATUS.EVT：模块有事件，0x40 是事件序号
      uint8_t ev = 0;
      if (hal_.i2c_read(p.id, SMART, 0x40, &ev, 1) && static_cast<int16_t>(ev) != p.smart_last_ev) {
        p.smart_last_ev = static_cast<int16_t>(ev);
        int n = 0;
        while (p.spec->events[n].id) ++n;
        if (ev < n) {
          mod_event(p, p.spec->events[ev].id);
          if (p.st != PState::Ready) return;
        }
      }
    } else {
      p.smart_last_ev = -1;                                  // 模块清 STATUS.EVT 后重新允许上报同一事件
    }
  }
  if (p.run.active) {
    uint8_t st = 0;
    if (!hal_.i2c_read(p.id, SMART, 0x3F, &st, 1)) return;
    if (st == 2) finish(p, "done", OK, "");
    else if (st == 3) finish(p, "aborted", OK, "module");
    else if (st == 4) finish(p, "failed", E_LIMIT, "模块拒绝", "detail");
  }
}

void Core::drive(Port& p, float dt, uint32_t now) {
  if (key_is(p, "base-h1a")) drive_base(p, dt);
  else if (key_is(p, "hand-p1")) drive_gripper(p, dt);
  else if (p.nj) drive_joints(p, dt);
  if (p.spec->smart) drive_smart(p);
  readback(p);
  if (p.st != PState::Ready) return;                         // 轮舵机失联，已经切了这个口的电
  if (key_is(p, "arm-h1a") && p.torque) watch_touch(p, dt);
  if (key_is(p, "arm-h1a") && now - p.t_teach >= 50) {      // 20 Hz 读示教键
    p.t_teach = now;
    uint8_t v;
    if (tca_read(p.id, v)) {
      bool btn = !(v & 0x04);
      if (btn != p.teach_btn) {
        p.teach_btn = btn;
        mod_event(p, btn ? "teach_pressed" : "teach_released");
        if (p.teach_on && btn) { if (p.run.active) finish(p, "aborted", OK, "teach"); relax(p); }
        if (p.teach_on && !btn) halt(p);
      }
    }
  }
  if (key_is(p, "base-h1a") && p.imu && now - p.t_imu >= 20) {   // 50 Hz 读陀螺仪和加速度计
    const float step = p.t_imu ? (now - p.t_imu) / 1000.0f : 0.02f;
    p.t_imu = now;
    uint8_t b[12];
    if (hal_.i2c_read(p.id, IMU, 0x22, b, sizeof(b))) {
      float w[3], a[3];
      for (int k = 0; k < 3; ++k) {
        w[k] = static_cast<int16_t>(rd16(b + 2 * k)) * 0.00875f;       // ±250 °/s
        a[k] = static_cast<int16_t>(rd16(b + 6 + 2 * k)) * 0.000061f;  // ±2 g
      }
      p.up.step(a, w, !p.t_drive || now - p.t_drive > 500, step < 0.1f ? step : 0.1f);
      if (p.up.tilt > 5.0f && !p.tilt_warned) { p.tilt_warned = true; Kv kv[1] = {kf("tilt", p.up.tilt)}; mod_event(p, "tilt_warning", kv, 1); }
      if (p.up.tilt <= 4.0f) p.tilt_warned = false;
    }
  }
}

bool Core::prop_num(const Port& p, int pi, double& out) const {
  const char* id = p.spec->props[pi].id;
  if (p.spec->smart) { out = pi < 8 ? p.sp[pi] : 0; return true; }
  auto jidx = [&](const char* sfx) -> int {
    if (key_is(p, "head-h1a")) return eq(sfx, "yaw") ? 0 : (eq(sfx, "pitch") ? 1 : -1);
    if ((sfx[0] == 's' && sfx[1] >= '1' && sfx[1] <= '5') || (sfx[0] == 'w' && sfx[1] >= '1' && sfx[1] <= '4'))
      return sfx[2] ? -1 : sfx[1] - '1';
    return -1;
  };
  int k;
  if (key_is(p, "head-h1a") && (k = jidx(id)) >= 0) { out = p.qm[k]; return true; }
  if (!std::strncmp(id, "q_", 2) && (k = jidx(id + 2)) >= 0) { out = p.qm[k]; return true; }
  if (!std::strncmp(id, "dq_", 3) && (k = jidx(id + 3)) >= 0) { out = p.dq[k]; return true; }
  if (!std::strncmp(id, "load_", 5) && (k = jidx(id + 5)) >= 0) { out = p.load[k]; return true; }
  if (!std::strncmp(id, "temp_", 5) && (k = jidx(id + 5)) >= 0) { out = p.temp[k]; return true; }
  if (eq(id, "temp")) { out = p.temp[0]; return true; }
  if (eq(id, "load")) { out = p.load[0]; return true; }
  if (eq(id, "teach_button")) { out = p.teach_btn; return true; }
  if (eq(id, "busy")) { out = p.run.active; return true; }
  if (eq(id, "odom_x")) { out = p.odom[0]; return true; }
  if (eq(id, "odom_y")) { out = p.odom[1]; return true; }
  if (eq(id, "odom_yaw")) { out = p.odom[2]; return true; }
  if (eq(id, "vx") || eq(id, "vy") || eq(id, "wz")) {       // 实测：四个轮速的最小二乘
    out = 0;
    for (int w = 0; w < 4; ++w) {
      const float ph = p.spec->servos[w].phi_deg * PI_F / 180.0f;
      out += static_cast<double>(p.rim[w] * (id[0] == 'w' ? YAW_K / 4.0f : id[1] == 'x' ? -std::sin(ph) / 2.0f : std::cos(ph) / 2.0f));
    }
    return true;
  }
  if (eq(id, "tilt")) { out = p.up.tilt; return true; }
  if (eq(id, "tilt_dir")) { out = p.up.dir; return true; }
  if (eq(id, "guard")) { out = guard_state(p); return true; }
  if (eq(id, "edge") || eq(id, "bump") || !std::strncmp(id, "free_", 5)) {
    static const char* const AT[8] = {"r", "fr", "f", "fl", "l", "bl", "b", "br"};
    const int st = guard_state(p);
    if (st != 2 && st != 3) return false;                    // 没有有效数据：上报空值
    if (eq(id, "edge")) { out = p.ring.b.edge; return true; }
    if (eq(id, "bump")) { out = p.ring.b.bump; return true; }
    if (st != 2) return false;
    for (int d = 0; d < 8; ++d) if (eq(id + 5, AT[d])) { out = p.ring.b.free[2 * d] * GUARD_UNIT_MM; return true; }
    return false;
  }
  if (eq(id, "imu_present")) { out = p.imu; return true; }
  if (eq(id, "opening")) { out = p.wm; return true; }
  if (eq(id, "grip_force")) { out = p.force; return true; }
  if (eq(id, "holding")) { out = p.holding; return true; }
  if (eq(id, "fingertip_kit")) { out = p.kit; return true; }
  out = 0;
  return false;
}

void Core::prop_write(const Port& p, int pi, mp::Writer& w) const {
  double v = 0;
  if (!prop_num(p, pi, v)) { w.nil(); return; }
  switch (p.spec->props[pi].type) {
    case T_BOOL: w.boolean(v != 0.0); break;
    case T_ENUM:
      if (eq(p.spec->props[pi].id, "guard")) w.str(GUARD_STATE[static_cast<int>(v)]);
      else w.str(eq(p.spec->props[pi].id, "fingertip_kit") ? (v != 0.0 ? "finray" : "hard") : "?");
      break;
    case T_INTEGER: w.i64(static_cast<int64_t>(v)); break;
    default: w.f64(v);
  }
}

// 按清单监测带上限的属性（R-C24），和上位机参考模拟器 _monitor 一样。
void Core::monitor(Port& p) {
  bool warm = false;
  double worst = -1e9;
  for (int pi = 0; p.spec->props[pi].id && pi < 32; ++pi) {
    int li = p.spec->props[pi].limit;
    if (li < 0 || p.spec->props[pi].type == T_BOOL || p.spec->props[pi].type == T_ENUM) continue;
    double v;
    if (!prop_num(p, pi, v)) continue;
    double lo, hi;
    bool hl, hh;
    effective_limit(p, li, lo, hi, hl, hh);
    const double mg = p.spec->limits[li].margin + 1e-6;       // 关节角：命令可到上限，读回超过上限 + 余量才算越限
    const bool over_hi = hh && v > hi + mg;
    const bool over_lo = hl && v < lo - mg;
    const bool over = over_hi || over_lo;
    const char* id = p.spec->props[pi].id;
    const bool is_gf = eq(id, "grip_force");
    if (hh && !std::strncmp(id, "temp", 4)) {                // 过热锁定：越限起，直到所有温度都降到上限以下 10 °C
      if (over_hi) p.hot = true;
      if (v > hi - HOT_RELEASE) warm = true;
      if (v - hi > worst) {                                  // 报错时说最热的那个
        worst = v - hi;
        sfmt(p.hot_prop, sizeof(p.hot_prop), "%s", id);
        p.hot_val = static_cast<float>(v);
        p.hot_max = static_cast<float>(hi);
      }
    }
    if (over && !p.over[pi]) {
      p.over[pi] = true;
      char why[40];
      sfmt(why, sizeof(why), "%s 越限", id);
      if (p.run.active) finish(p, "aborted", E_LIMIT, why);
      halt(p);
      const bool cut = p.spec->limits[li].on_prop == P_POWER_OFF;
      if (cut) cut_port(p, why);                             // power_off：不仅发 STOP/断力，还切断该口 5 V 与 12 V
      if (is_gf && p.torque && p.output) {                   // 夹爪过力：除了停，再松 2 mm 卸力
        p.width = clampf(p.width + 2.0f, 0.0f, OPEN_MM);
        p.wtarget = p.width;
        p.t_over_force = hal_.millis();
        servos_goal(p);
      }
      const char* ev = is_gf ? "over_force" : eq(id, "tilt") ? "tilt_stop"
                     : !std::strncmp(id, "temp", 4) ? "overheat" : "";
      if (!has_event(p, ev)) ev = "limit_exceeded";
      Kv kv[3] = {ks("property", id), kf("value", v), kf("limit", over_lo ? lo : hi)};
      emit(p.id, ev, "core", "critical", kv, 3);
      if (cut) return;
    } else if (over && is_gf && p.torque && p.output && p.width < OPEN_MM - 1e-4f) {
      uint32_t now = hal_.millis();
      if (now - p.t_over_force >= OVER_FORCE_BACKOFF_MS) {   // 持续过力：每 200 ms 再松 2 mm，直到全开或力回落
        p.width = clampf(p.width + 2.0f, 0.0f, OPEN_MM);
        p.wtarget = p.width;
        p.t_over_force = now;
        servos_goal(p);
      }
    } else if (!over) {
      p.over[pi] = false;
      if (is_gf) p.t_over_force = 0;
    }
  }
  if (!warm) p.hot = false;
}

// 电压低要持续一段时间才算数：停机会放掉所有力矩、手臂会垂下来，不能因为起动时瞬间跌压就触发
void Core::watch_battery(uint32_t now) {
  const float vb = read_vbat_v();
  const bool live = vb > 1.0f;                               // ≤ 1 V：没接电池，或采样断线
  if (live) batt_seen_ = true;
  if (!batt_seen_) return;
  auto since = [now](bool low, bool& on, uint32_t& t0) -> uint32_t {   // 已经连续低了多久（毫秒）
    if (low && !on) t0 = now;
    on = low;
    return low ? now - t0 : 0;
  };
  const uint32_t w = since(live && vb < BATT_WARN, warn_low_, t_warn_);
  const uint32_t c = since(vb < BATT_CUT, cut_low_, t_cut_);
  const uint32_t f = since(vb < BATT_FLOOR, floor_low_, t_floor_);
  if (w >= BATT_HOLD_MS && !batt_warned_) {
    batt_warned_ = true;
    Kv kv[1] = {kf("vbat", vb)};
    sys_event(-1, "battery_low", kv, 1);
  }
  if (vb > BATT_WARN + 0.2f) batt_warned_ = false;
  const bool floor = f >= BATT_FLOOR_MS;
  if ((c >= BATT_HOLD_MS || floor) && !(safe_ & S_BATT)) {
    safe_stop_all(S_BATT, E_SAFE_STOP, live ? "battery" : "battery_sensor", false);
    folding_ = true;
    t_fold_ = now;
    for (auto& p : ports_)
      if (p.st == PState::Ready && key_is(p, "arm-h1a") && p.torque && !p.teach_btn) start_fold(p);
    Kv kv[2] = {ks("cause", "battery"), kf("vbat", vb)};
    sys_event(-1, "safe_stop", kv, 2);
  }
  if (!folding_) return;
  // 先把手臂慢慢垂到身侧再断力：断了力手臂会自己掉下来。电压跌穿底线就不等了；
  // 读数 ≤ 1 V 不算跌穿：核心板和电机用同一块电池，板子还活着就是采样断线，照样先收臂
  bool folded = true;
  for (const auto& p : ports_)
    if (p.st == PState::Ready && key_is(p, "arm-h1a") && p.torque && (p.fold != 2 || p.settle)) folded = false;
  if (!folded && !(floor && live) && now - t_fold_ < FOLD_MS) return;
  folding_ = false;
  for (auto& p : ports_) if (p.st == PState::Ready) relax(p);
}

// RWC-H1A-POWER-001 整机母线电流两级保护（依赖电源板 INA219 0x45，2 mΩ，10 Hz 轮询；INA219 离线时不误报）：
//   L1 热稳态上限：持续 >= 15,000 mA（15 A）达 5 s -> 热降速（50% 运动速度）并报 power_thermal_warn；回落至 <= 13,000 mA 解除。
//   L2 峰值防掉电上限：>= 25,000 mA（25 A）-> 立即停住运动（safe_stop: overcurrent，保持力矩不坠臂），防 9.9 V 末期拉穿 Pi 5 8.51 V UVLO；
//      须电流回落至 < 20,000 mA 后由人工 resume + 确认键恢复。
void Core::watch_power_current(uint32_t now) {
  if (!ina_ok_) {
    ibat_therm_high_ = false;
    ibat_derate_ = false;
    return;
  }
  const int32_t ima = ina_current_ma_;
  if (ima >= IBAT_THERM_MA) {
    if (!ibat_therm_high_) {
      ibat_therm_high_ = true;
      t_ibat_therm_ = now;
    }
    if (!ibat_derate_ && (now - t_ibat_therm_) >= IBAT_THERM_HOLD_MS) {
      ibat_derate_ = true;
      Kv kv[2] = {ki("ibat_ma", ima), kf("scale", static_cast<double>(IBAT_DERATE_SCALE))};
      sys_event(-1, "power_thermal_warn", kv, 2);
    }
  } else {
    ibat_therm_high_ = false;
    if (ibat_derate_ && ima <= IBAT_THERM_CLEAR_MA) {
      ibat_derate_ = false;
      Kv kv[1] = {ki("ibat_ma", ima)};
      sys_event(-1, "power_thermal_clear", kv, 1);
    }
  }
  if (ima >= IBAT_PEAK_MA && !(safe_ & S_OVERCURRENT)) {
    safe_stop_all(S_OVERCURRENT, E_OVERCURRENT, "bus_overcurrent", false);
    Kv kv_oc[1] = {ki("ibat_ma", ima)};
    sys_event(-1, "overcurrent", kv_oc, 1);
    Kv kv_ss[2] = {ks("cause", "overcurrent"), ki("ibat_ma", ima)};
    sys_event(-1, "safe_stop", kv_ss, 2);
  }
}

void Core::start_fold(Port& p) {
  static const float DOWN[4] = {0.0f, -6.0f, 0.0f, 0.0f};     // 上位机 kin.POSES["down"]；腕转 s5 不用动
  float dmax = 0;
  for (int k = 0; k < p.nj; ++k) {
    p.q0[k] = p.q[k];
    p.q1[k] = k < 4 ? DOWN[k] : p.q[k];
    dmax = std::fmax(dmax, std::fabs(p.q1[k] - p.q0[k]));
  }
  p.T = std::fmax(1.875f * dmax / FOLD_DEG_S, 0.2f);
  p.tt = 0;
  p.settle = 0;
  p.moving = true;
  p.fold = 1;
}

// ================================================================ 100 Hz
// 急停：硬件已经直接切了 12 V，这里把软件状态跟上（断力、要人工 resume）。
// 每 10 ms 的 tick 调一次；处理恢复请求和确认键之前也先调一次，免得刚松开急停（还没到下一个 tick）就被当成“还按着”。
const char* Core::power_bad() {
  static char why[160];
  poll_estop();
  if (estop_) return es_line_ ? "急停还按着" : "急停后面的 12 V 没有电，检查急停按钮、接线和电源板";
  if (estop_fault_[0]) {
    sfmt(why, sizeof(why), "急停要检修：%s。查好后按一次急停再旋开", estop_fault_);
    return why;
  }
  poll_ina219(hal_.millis(), true);
  if (batt_bad(read_vbat_v())) return "电量太低或采样异常，先检查电源";
  if (ina_ok_ && ina_current_ma_ >= IBAT_PEAK_CLEAR_MA) return "母线电流过高，先检查负载和电源";
  return nullptr;
}

void Core::estop_broken(const char* why) {
  if (estop_fault_[0]) return;
  sfmt(estop_fault_, sizeof(estop_fault_), "%s", why);
  Kv kv[1] = {ks("why", why)};
  sys_event(-1, "estop_fault", kv, 1);
}

// 两条路互相核对：检测线断了，或 12 V 没了，都停；说法不一致就记故障，要完整地按一次、旋开一次才清。
void Core::poll_estop() {
  const uint32_t t = hal_.millis();
  const int rail = hal_.rail12();
  if (rail != 0) t_rail_ = t;
  if (rail == 1) rail_seen_ = true;
  es_line_ = hal_.estop();
  const bool es = es_line_ || (rail_seen_ && t - t_rail_ >= RAIL_GONE_MS);
  if (es && !estop_) {
    estop_ = true;
    es_opened_ = false;
    folding_ = false;
    disarmed_ = true;
    abort_rearm("恢复过程中触发急停");
    ow_abort();
    hal_.set_sys_arm(false);                                 // 同步撤防全部 4 口硬件锁存并复位 TCA9546A
    uint32_t now = hal_.millis();
    for (int i = 0; i < 4; ++i) {
      power(i, false, false);                                // 清零 EN_5V_MCU / EN_12V_MCU（避免 LATCH_TRIP 假报过流）
      if (ports_[i].st == PState::Power5 || ports_[i].st == PState::Power12) {
        ports_[i].st = PState::Detect;
        ports_[i].rec_ok = false;
        ports_[i].spec = nullptr;
        ports_[i].t = now;
      }
    }
    for (int c = 4; c < NPORT; ++c) {
      if (ports_[c].st == PState::Power5 || ports_[c].st == PState::Power12) {
        ports_[c].st = PState::Empty;
        ports_[c].rec_ok = false;
        ports_[c].spec = nullptr;
      }
    }
    safe_stop_all(S_ESTOP, E_SAFE_STOP, "急停", true);
    sys_event(-1, "estop_pressed");
    Kv kv[1] = {ks("cause", es_line_ ? "estop" : "rail_off")};
    sys_event(-1, "safe_stop", kv, 1);
    if (!es_line_) estop_broken("检测线说没按，12 V 却断了");
  } else if (!es && estop_) {
    estop_ = false;
    if (es_opened_) estop_fault_[0] = 0;                     // 这次两条路都断开过，又都接通了
    Kv kv[1] = {ks("note", "要人工 resume 才能恢复")};
    sys_event(-1, "estop_released", kv, 1);
  }
  if (!es_line_) t_line_ = t;
  else if (t - t_line_ < RAIL_OFF_MS) es_opened_ = es_opened_ || rail == 0;
  else if (!es_opened_ && rail == 1) estop_broken("急停按下了，12 V 却没断");
}

void Core::tick() {
  uint32_t now = hal_.millis();
  float dt = (now - last_tick_) / 1000.0f;
  last_tick_ = now;
  if (dt <= 0.0f) dt = 0.01f;
  if (dt > 0.05f) dt = 0.05f;
  hal_.watchdog_kick();
  // 上位机心跳（R-C25）：1 s 没收到任何帧 → 保护停止（保持力矩，不断电）
  if (hello_ && now - last_rx_ > host_timeout_ms) {
    safe_stop_all(S_HOST, E_TIMEOUT, "host_timeout", false);
    hello_ = false;
    Kv kv1[1] = {kf("seconds", host_timeout_ms / 1000.0)};
    sys_event(-1, "host_timeout", kv1, 1);
    Kv kv2[1] = {ks("cause", "host_timeout")};
    sys_event(-1, "safe_stop", kv2, 1);
  }
  poll_estop();
  // 电池与电源板 INA219（0x45，2 mΩ，10 Hz 轮询；NACK 自动回退至核心板 ADC）
  poll_ina219(now);
  watch_battery(now);
  watch_power_current(now);
  // 确认键：短按确认待办；长按 3 s 开配对窗口（上位机收到事件后在脸上显示配对码）
  bool cb = hal_.confirm_button();
  if (cb && !confirm_prev_) { confirm_down_ = now; long_sent_ = false; }
  if (cb && !long_sent_ && now - confirm_down_ >= 3000) { long_sent_ = true; sys_event(-1, "confirm_long_press"); }
  if (!cb && confirm_prev_ && !long_sent_ && pending_.used && static_cast<int32_t>(pending_.expires - now) >= 0) {
    Pending pd = pending_;
    pending_.used = false;
    if (pd.kind == 1) {
      Port& p = ports_[pd.port];
      int li = pd.limit;
      if (p.st == PState::Ready && li >= 0) {
        if (pd.restore) p.low[li] = false;
        else {
          p.low[li] = true;
          p.low_max[li] = pd.has_max ? pd.vmax : p.spec->limits[li].hi;
          p.low_min[li] = pd.has_min ? pd.vmin : p.spec->limits[li].lo;
        }
        write_limits(p, pd.ref);
      }
    } else if (pd.kind == 2) {
      host_timeout_ms = static_cast<uint32_t>(pd.vmax * 1000.0 + 0.5);
      mp::Writer w(tx_, sizeof(tx_));
      w.map(3); w.kv("op", "set_host_timeout"); w.kvi("code", OK); w.kv("seconds", pd.vmax);
      send(PORT_CTRL, w, pd.ref);
    } else if (pd.kind == 3) {
      Port& p = ports_[pd.port];
      if (p.st == PState::Ready && pinv_.ai >= 0)
        start_invoke(p, pinv_.ai, pinv_.v, pinv_.clamped, pd.ref, pinv_.call_id, pinv_.timeout, "", pinv_.human);
    } else if (pd.kind == 6) {
      Port& p = ports_[3];
      if (p.st != PState::Ready || !key_is(p, "base-h1a")) send_err(pd.ref, E_NO_MODULE, "");
      else {
        p.ring.bench_until = (now + static_cast<uint32_t>(pd.vmax * 1000.0)) | 1u;
        mp::Writer w(tx_, sizeof(tx_));
        w.map(3); w.kv("op", "bench"); w.kvi("code", OK); w.kv("seconds", pd.vmax);
        send(PORT_CTRL, w, pd.ref);
      }
    } else if (pd.kind == 5) {
      mp::Writer w(tx_, sizeof(tx_));
      w.map(2); w.kv("op", "confirm"); w.kvi("code", OK);
      send(PORT_CTRL, w, pd.ref);
    } else if (pd.kind == 4) {
      if (const char* bad = power_bad()) send_err(pd.ref, E_SAFE_STOP, bad);       // 等按键的这 10 s 里可能又按了急停或电流飙升
      else {
        folding_ = false;
        safe_ &= static_cast<uint8_t>(~(S_ESTOP | S_BATT | S_OVERCURRENT));
        if (ina_ok_ && ina_current_ma_ <= IBAT_THERM_CLEAR_MA) {
          ibat_therm_high_ = false;
          ibat_derate_ = false;
        }
        if (safe_ != 0) {
          send_err(pd.ref, E_SAFE_STOP, "仍有其他保护停止未解除，请重新握手");
        } else if (disarmed_) {
          rearm_ports(true, pd.ref);
        } else {
          for (auto& p : ports_) {
            p.output = true;
            if (p.st == PState::Ready) halt(p);
          }
          sys_event(-1, "resumed");
          mp::Writer w(tx_, sizeof(tx_));
          w.map(2); w.kv("op", "resume"); w.kvi("code", OK);
          send(PORT_CTRL, w, pd.ref);
        }
      }
    }
  }
  if (pending_.used && static_cast<int32_t>(now - pending_.expires) > 0) {   // 没人按：回 E_CONFIRM，不让上位机干等
    pending_.used = false;
    send_err(pending_.ref, E_CONFIRM, "10 s 内没有按确认键");
  }
  confirm_prev_ = cb;
  // 确认键灯环（位：1 红、2 绿、4 蓝）：红 = 急停或保护停止；黄闪 = 有事等你按；蓝 = 正在长按；
  // 绿闪 = 上位机没连上；黄 = 检修模式（感知系统不参与）；绿 = 正常
  uint8_t led = 2;
  if (estop_ || safe_) led = 1;
  else if (pending_.used) led = ((now / 250) & 1) ? 3 : 0;
  else if (cb && now - confirm_down_ >= 1000) led = 4;
  else if (!hello_) led = ((now / 500) & 1) ? 2 : 0;
  else if (bench_on(ports_[3])) led = 3;
  if (led != led_) { led_ = led; hal_.led(led); }
  rearm_step(now);
  // 口和模块（每拍最多允许 1 个口推进 1 步 1-Wire 分片扫描；优先完成当前在扫口，完成后游标轮转防饥饿）
  bool can_id = true;
  int start = ow_.port >= 0 ? ow_.port : id_cursor_;
  for (int off = 0; off < NPORT; ++off) {
    int i = (start + off) % NPORT;
    port_fsm(ports_[i], now, can_id);
  }
  for (auto& p : ports_) {
    if (p.st != PState::Ready || disarmed_ || rearm_pending_[p.id]) continue;  // 急停撤防或错峰复电中，不轮询总线以免误判失联
    drive(p, dt, now);
    if (p.st != PState::Ready) continue;
    if (p.run.active && static_cast<int32_t>(now - p.run.deadline) > 0) { finish(p, "aborted", E_TIMEOUT, "deadline"); halt(p); }
    monitor(p);
  }
  // 订阅
  for (int k = 0; k < MAX_SUBS; ++k) {
    Sub& s = subs_[k];
    if (!s.used || static_cast<int32_t>(now - s.next) < 0) continue;
    s.next = now + s.period;
    Port& p = ports_[s.port];
    if (p.st != PState::Ready || disarmed_ || rearm_pending_[p.id]) continue;
    mp::Writer w(tx_, sizeof(tx_));
    w.map(4);
    w.kvi("sub_id", sub_ids_[k]);
    w.kvi("port", p.id);
    w.kvi("t_us", static_cast<int64_t>(t_us()));
    w.str("values");
    w.map(s.n);
    for (int j = 0; j < s.n; ++j) { w.str(p.spec->props[s.props[j]].id); prop_write(p, s.props[j], w); }
    send(TELEMETRY, w, 0);
  }
}
}  // namespace rwc
