// H 核心板固件的核心逻辑（与芯片无关）：口管理、清单检查、协议分发、模块驱动、保护。
// 行为以上位机的参考模拟器 rwc_h1a/sim/core_sim.py 为准；test/ 里的用例两边对齐。
#pragma once
#include <cstddef>
#include <cstdint>

#include "guard.hpp"
#include "hal.hpp"
#include "mpack.hpp"
#include "proto.hpp"
#include "tables.hpp"

namespace rwc {
constexpr int NPORT = 6;     // 0 颈、1 右肩、2 左肩、3 腰、4 右腕（挂在 1 下）、5 左腕（挂在 2 下）
constexpr int MAXJ = 5;
constexpr int MAXL = 16;
constexpr int MAX_SUBS = 16;   // 同时最多 16 个订阅（上位机每个模块 1 个）

// RWC-H1A-POWER-001 整机母线电流两级保护（依赖电源板 INA219 0x45，2 mΩ，10 Hz 轮询）
constexpr int32_t IBAT_THERM_MA = 15000;         // L1 热稳态持续上限（15.0 A）
constexpr int32_t IBAT_THERM_CLEAR_MA = 13000;   // L1 热降速解除滞回门槛（13.0 A）
constexpr uint32_t IBAT_THERM_HOLD_MS = 5000;    // L1 持续判定时长（5.0 s，防瞬态误报）
constexpr float IBAT_DERATE_SCALE = 0.5f;        // L1 热降速比例（50% 运动速度）
constexpr int32_t IBAT_PEAK_MA = 25000;          // L2 峰值防掉电上限（25.0 A，护 9.9 V 末期 Pi 5 8.51 V UVLO）
constexpr int32_t IBAT_PEAK_CLEAR_MA = 20000;    // L2 人工恢复前母线电流安全门槛（< 20.0 A）

enum class PState : uint8_t { Empty, Detect, Power5, Power12, Ready, Fault, Unknown, Mismatch };
const char* pstate_name(PState s);

struct Calib {                // 识别芯片 0x60–0x7F：H 档标定区（RWC-H1A-PR-001 第 9 节）
  float load_scale = 0.0f;    // N / 计数
  int32_t load_offset = 0;
  int16_t zero[MAXJ] = {2048, 2048, 2048, 2048, 2048};
  bool valid = false;           // CRC 对
  bool load_ok = false;         // 称重系数可用（有限、非零）：按力合拢要它
  uint16_t grip_cap = 0;        // 这只夹爪的舵机最大力矩（0.1 %）：0 = 用固件默认；只能比默认低，不能放宽
};

struct Run {
  bool active = false;
  char call_id[32] = {0};
  uint16_t ref = 0;
  int act = -1;
  uint32_t deadline = 0;
  bool human = false;          // 人在遥控
};

struct Goal {                  // move_relative：目标（里程计坐标，mm、度）和进度
  bool on = false;
  float x = 0, y = 0, yaw = 0, v = 0, w = 0, acc = 0, x0 = 0, y0 = 0, best = 1e9f, idle = 0;
};

struct Ring {                  // 感知系统（测距、边沿检测、防撞圈）
  bool fitted = false, seen = false, was_ready = false;
  GuardBlock b;                // 最近读到的一轮
  uint32_t t_on = 0, t_seq = 0, t_poll = 0;
  uint32_t bench_until = 0;    // 检修模式到什么时候；0 = 没开
};

struct Port {
  int id = 0;
  PState st = PState::Empty;
  uint32_t t = 0;
  const ModuleSpec* spec = nullptr;
  uint8_t rec[128] = {0};
  Calib cal;
  char detail[96] = {0};
  Run run;
  double low_max[MAXL] = {0};
  double low_min[MAXL] = {0};
  bool low[MAXL] = {false};
  bool output = true;
  bool over[32] = {false};
  // 关节类（头 2、臂 5、夹爪 1）。q 是发给舵机的规划角，qm 是舵机读回的实测角；对外上报的都是 qm
  int nj = 0;
  float q[MAXJ] = {0}, q0[MAXJ] = {0}, q1[MAXJ] = {0}, dq[MAXJ] = {0}, load[MAXJ] = {0}, temp[MAXJ] = {0};
  float qm[MAXJ] = {0};
  float T = 0, tt = 0;
  bool moving = false, torque = true;
  float sag[MAXJ] = {0};      // 停稳时规划和实测差多少（自重下垂）；底盘开着时不更新
  uint8_t fold = 0;           // 低电收臂：1 正在收，2 收好了
  int rr = 0;
  uint8_t settle = 0;         // 1 规划走完，等实测到位；2 刚停住，等着看有没有顶着东西
  uint8_t fresh = 0;          // 从开始等到现在，哪些关节有了新读数（位）
  uint32_t t_settle = 0;
  // 舵机在线监视（RWC-H1A-PR-001 第 9.4 节）
  uint8_t miss[MAXJ] = {0};   // 连续没应答的次数（丢了以后改数连续应答的次数）
  uint8_t lost = 0;           // 失联的舵机（位）
  uint8_t rebooted = 0;       // 其中是自己重启过的（位）：照样应答，但力矩没了
  uint32_t t_ok[MAXJ] = {0};  // 上次有应答的时刻
  uint32_t t_drive = 0;       // 底盘：上次发出非零轮速的时刻
  // 过热锁定：从越限到所有温度都降到上限以下 10 °C，不接受 agent 的动作
  bool hot = false;
  char hot_prop[12] = {0};
  float hot_val = 0, hot_max = 0;
  // 夹爪：width 是规划开口，wm 是实测开口
  float width = 56, wm = 56, wtarget = 56, force = 0, ftarget = 0, gspeed = 20;
  uint8_t gmode = 0;          // 0 空闲 1 按宽度动 2 合拢到力 3 按宽度走完、等实测 4 合拢到底、等实测
  bool widen = false;         // 这次按宽度动是张开
  bool holding = false;
  uint8_t kit = 0;            // 0 hard 1 finray
  uint32_t t_over_force = 0;  // 上次过力回退 2 mm 的时刻（持续过力按冷却间隔继续退）
  // 底盘
  float v[3] = {0, 0, 0}, cmd[3] = {0, 0, 0}, accel = 400, ttl = 0, odom[3] = {0, 0, 0};
  bool braked = true;
  Goal goal;
  float rim[4] = {0};         // 实测轮缘速度（mm/s，逆时针切向为正），由舵机读回的位置算
  uint16_t wpos[4] = {0};     // 上次读到的位置
  uint32_t t_wpos[4] = {0}, t_stall[4] = {0};
  uint8_t wref = 0;           // 哪些轮子有了位置基准（位）
  float blocked_s = 0, clear_s = 0;
  Ring ring;
  TiltFilter up;
  bool imu = false, tilt_warned = false;
  // 示教
  bool teach_on = false, teach_btn = false;
  uint32_t t_teach = 0, t_imu = 0;
  bool rec_ok = false;        // 身份记录已通过格式和 CRC 校验
  bool cap_ok = false;        // 夹爪舵机 EEPROM 力矩上限已核实（RWC-H1A-PR-001 第 9.3 节）
  uint8_t nau = 0;            // 称重芯片 NAU7802：0 没起来 1 已上电等稳定 2 校准中 3 在转换
  uint8_t nau_err = 0;        // NAU7802 连续读失败计数（达到阈值停按力合拢）
  uint32_t nau_t = 0;
  // 智能模块
  uint8_t smart_seq = 0;
  int16_t smart_last_ev = -1; // 上次在 STATUS.EVT 置位期间已上报的事件序号（去重；清零后复位为 -1）
  float sp[8] = {0};          // 智能模块属性（按清单属性序号，0x80 起每个 4 字节浮点）
  uint32_t t_hb = 0, t_slow = 0;
};

struct Kv {                   // 事件 data 的一项
  const char* k;
  char t;                     // 'f' 数 'i' 整数 's' 字符串 'b' 布尔
  double f;
  const char* s;
};
inline Kv kf(const char* k, double v) { return {k, 'f', v, nullptr}; }
inline Kv ki(const char* k, int64_t v) { return {k, 'i', static_cast<double>(v), nullptr}; }
inline Kv ks(const char* k, const char* v) { return {k, 's', 0.0, v}; }
inline Kv kb(const char* k, bool v) { return {k, 'b', v ? 1.0 : 0.0, nullptr}; }

class Core {
  friend struct CoreTest;

 public:
  explicit Core(Hal& hal);
  void poll();                       // 尽量常调：读上位机字节、处理帧
  void tick();
  void poll_estop();                // 急停脚的软件状态跟上硬件（tick 和恢复前都调）                       // 100 Hz
  Port& port(int i) { return ports_[i]; }
  uint8_t safe_bits() const { return safe_; }
  bool hello() const { return hello_; }
  uint32_t frame_errors() const { return dfr_.errors; }
  bool rearming() const { return rearm_.active; }
  bool ina219_ok() const { return ina_ok_; }
  uint16_t ina219_bus_mv() const { return ina_bus_mv_; }
  int32_t ina219_current_ma() const { return ina_current_ma_; }
  bool power_derated() const { return ibat_derate_; }
  uint32_t host_timeout_ms = 1000;

 private:
  Hal& hal_;
  Port ports_[NPORT];
  Deframer dfr_;
  bool hello_ = false;
  uint32_t last_rx_ = 0;
  uint8_t safe_ = 0;                 // bit0 上位机超时，bit1 急停，bit2 电池过低，bit3 母线过流
  bool estop_ = false;
  // 急停的两条路：检测线（第二对触点）和急停后面的 12 V（第一对触点）互相核对
  bool es_line_ = false, es_opened_ = false, rail_seen_ = false;
  uint32_t t_line_ = 0, t_rail_ = 0;
  char estop_fault_[64] = {0};       // 两条路说法不一致：完整地按一次、旋开一次才清
  bool folding_ = false;             // 低电：正在收臂，收完断力
  uint32_t t_fold_ = 0;
  bool disarmed_ = false;            // 硬件 DET 锁存总使能（SYS_ARM）已拉低（启动期间或急停待恢复）
  uint16_t seq_ = 0;
  uint32_t last_tick_ = 0;
  uint32_t confirm_down_ = 0;
  bool confirm_prev_ = false, long_sent_ = false, batt_warned_ = false, batt_seen_ = false;
  bool warn_low_ = false, cut_low_ = false, floor_low_ = false;   // 电压正低于：提醒线、停机线、极低线
  uint32_t t_warn_ = 0, t_cut_ = 0, t_floor_ = 0;                 // 各自从什么时候开始低的
  uint32_t last_ina_ms_ = 0;
  bool ina_polled_ = false, ina_ok_ = false;
  uint16_t ina_bus_mv_ = 0;
  int32_t ina_current_ma_ = 0;
  bool ibat_therm_high_ = false, ibat_derate_ = false;
  uint32_t t_ibat_therm_ = 0;
  struct Rearm {
    enum class Phase : uint8_t { Idle, Power5, Power12 };
    bool active = false;
    Phase phase = Phase::Idle;
    int port = 0;
    uint32_t t = 0;
    bool send_resume_ack = false;
    uint16_t resume_ref = 0;
  } rearm_;
  bool rearm_pending_[NPORT] = {false};
  struct Sub { bool used = false; uint8_t port = 0; uint32_t period = 100, next = 0; uint8_t n = 0; uint8_t props[32] = {0}; };
  Sub subs_[MAX_SUBS];
  uint16_t next_sub_ = 1;
  uint8_t led_ = 0xFF;
  int id_cursor_ = 0;                // 每拍最多 1 口推进单线分片扫描的轮询游标（防饥饿）
  struct OwScan {
    enum class Phase : uint8_t { Idle, Search, ReadBegin, ReadData };
    Phase phase = Phase::Idle;
    int port = -1;                   // 正在识别的逻辑口 0..5（-1 = 空闲）
    int bus_port = -1;               // 对应的主口 ID 线 0..3
    uint32_t started_ms = 0;
    uint8_t roms[OW_MAX_CHIPS][8] = {{0}};
    uint8_t nchips = 0;
    uint8_t chip = 0;
    uint8_t off = 0;
    uint8_t retries = 0;
    uint8_t buf[128] = {0};
    uint8_t main_rec[128] = {0};
    uint8_t wrist_rec[128] = {0};
    bool has_main = false;
    bool has_wrist = false;
    uint8_t count = 0;               // 有效非线缆芯片数
  } ow_;
  uint16_t sub_ids_[MAX_SUBS] = {0};
  struct Pending {
    bool used = false;
    uint32_t expires = 0;
    uint8_t kind = 0;               // 1 调低上限 2 设上位机超时 3 需要确认的动作 4 恢复保护停止 5 上位机请人确认 6 检修模式
    uint8_t port = 0;
    int8_t limit = -1;
    bool has_max = false, has_min = false, restore = false;
    double vmax = 0, vmin = 0;
    uint16_t ref = 0;
  } pending_;
  struct QKv { char k[16]; char t; double f; char s[48]; };
  struct QEvent { bool used = false; uint64_t t = 0; int8_t port = -1; char ev[24]; char src[8]; char sev[10]; uint8_t n = 0; QKv kv[3]; };
  QEvent q_[16];
  const char* why_ = nullptr;      // begin() 拒绝动作时的原因（中文），写进 ACTION_DONE 的 detail
  struct PendInvoke { int ai = -1; bool human = false; double v[8] = {0}; bool clamped = false; char call_id[32] = {0}; uint32_t timeout = 0; } pinv_;
  mp::Doc doc_;
  uint8_t tx_[MAX_FRAME];
  uint8_t wire_[MAX_FRAME + MAX_FRAME / 254 + 8];

  // 帧
  void on_frame(const uint8_t* raw, size_t n);
  void send(uint8_t type, const mp::Writer& w, uint16_t ref, uint8_t flags = 0, bool force = false);
  void send_err(uint16_t ref, uint8_t code, const char* detail);
  void emit(int port, const char* ev, const char* source, const char* severity, const Kv* kv, int n, uint64_t t = 0);
  void sys_event(int port, const char* ev, const Kv* kv = nullptr, int n = 0);
  void mod_event(Port& p, const char* ev, const Kv* kv = nullptr, int n = 0);
  bool has_event(const Port& p, const char* ev) const;
  void write_done_result(Port& p, mp::Writer& w);
  void cap_gripper(Port& p);
  void poll_ina219(uint32_t now, bool force = false);
  float read_vbat_v();
  bool batt_bad(float vb) const;
  void watch_battery(uint32_t now);
  void watch_power_current(uint32_t now);
  void start_fold(Port& p);
  void estop_broken(const char* why);
  const char* power_bad();           // 还不能恢复上力的原因；可以恢复返回 nullptr
  uint64_t t_us() { return hal_.micros(); }
  // 消息
  void h_hello(const mp::Doc& d, uint16_t ref);
  void h_list_ports(uint16_t ref);
  void h_identity(const mp::Doc& d, uint16_t ref);
  void h_read(const mp::Doc& d, uint16_t ref);
  void h_invoke(const mp::Doc& d, uint16_t ref);
  void h_subscribe(const mp::Doc& d, uint16_t ref);
  void h_unsubscribe(const mp::Doc& d, uint16_t ref);
  void h_stop_all(uint16_t ref);
  void h_limits_get(const mp::Doc& d, uint16_t ref);
  void h_limits_lower(const mp::Doc& d, uint16_t ref);
  void h_port_ctrl(const mp::Doc& d, uint16_t ref);
  Port* ready_port(const mp::Doc& d, uint16_t ref);
  int caller_of(const mp::Doc& d, uint16_t ref);
  void write_limits(Port& p, uint16_t ref);
  // 口
  void port_fsm(Port& p, uint32_t now, bool& can_id);
  bool det(int port);
  void ow_abort(int only_port = -1);
  int ow_step(Port& p, uint32_t now);
  int ow_finish_scan(Port& p);
  void power(int port, bool on5, bool on12);
  bool fault(int port);
  bool identify(Port& p);
  void attach_ready(Port& p);
  void detach(Port& p, const char* why);
  void cut_port(Port& p, const char* why);
  void rearm_ports(bool send_ack = false, uint16_t ref = 0);
  void rearm_step(uint32_t now);
  void abort_rearm(const char* why, bool disarm_hw = false);
  // 动作
  int check_invoke(Port& p, const ActionSpec& a, const mp::Doc& d, const mp::Val* args, int caller, double* applied,
                   bool& clamped, char* detail, size_t dcap);
  int effective_limit(const Port& p, int li, double& lo, double& hi, bool& has_lo, bool& has_hi) const;
  int begin(Port& p, int ai, const double* v);
  void finish(Port& p, const char* status, uint8_t code, const char* reason, const char* rkey = "reason");
  void halt(Port& p);
  void relax(Port& p);
  // 驱动
  void drive(Port& p, float dt, uint32_t now);
  void drive_joints(Port& p, float dt);
  void drive_gripper(Port& p, float dt);
  void drive_base(Port& p, float dt);
  bool toward_goal(Port& p, float dt, float want[3]);
  void stop_base(Port& p, const char* ev, uint8_t code, const char* why);
  void poll_ring(Port& p, uint32_t now);
  void ring_powered(Port& p);
  void imu_init(int port);
  int guard_state(const Port& p) const;
  bool bench_on(const Port& p) const { return p.ring.bench_until && static_cast<int32_t>(p.ring.bench_until - hal_.millis()) > 0; }
  const GuardBlock* guard_seen(const Port& p) const { return bench_on(p) || guard_state(p) == 0 ? nullptr : &p.ring.b; }
  bool guard_unready(const Port& p, uint8_t& code, char* why, size_t cap) const;
  bool base_refuse(const Port& p, const char* action, const double* v, bool human, uint8_t& code, char* why, size_t cap) const;
  bool base_moving() const;
  float rim_cmd(const Port& p, int k) const;
  void wheel_moved(Port& p, int k, uint16_t pos);
  void watch_touch(Port& p, float dt);
  void drive_smart(Port& p);
  void readback(Port& p);
  void start_settle(Port& p, uint8_t kind);
  void settle_step(Port& p);
  bool sync_pose(Port& p, int& bad);
  void watch_servo(Port& p, int k, bool answered);
  void servo_lost(Port& p, int k, bool rebooted);
  void servo_back(Port& p, int k);
  void tell_back(Port& p, int k);
  void forget_lost(Port& p);
  void reset_watch(Port& p);
  bool servos_awake(const Port& p);
  bool blocked(const Port& p, const ActionSpec& a, const double* v, int caller, uint8_t& code, char* detail, size_t dcap) const;
  void monitor(Port& p);
  bool prop_num(const Port& p, int pi, double& out) const;
  void prop_write(const Port& p, int pi, mp::Writer& w) const;
  int prop_index(const Port& p, const char* id) const;
  void start_invoke(Port& p, int ai, const double* v, bool clamped, uint16_t ref, const char* call_id, uint32_t timeout,
                    const char* detail, bool human);
  // 舵机和 I²C
  int bus_of(int port) const { return port < 4 ? port : (port == 4 ? 1 : 2); }
  bool left(int port) const { return port == 2 || port == 5; }
  int joint_steps(const Port& p, int k, float deg) const;
  void servo_write(int bus, uint8_t id, uint8_t reg, const uint8_t* d, uint8_t n);
  bool servo_read(int bus, uint8_t id, uint8_t reg, uint8_t n, uint8_t* out);
  void servos_goal(Port& p, bool force = false, uint8_t skip = 0);   // skip：这几个关节不写（位）
  void servos_torque(Port& p, bool on, uint8_t skip = 0);
  void servos_hold(Port& p);
  bool joint_state(Port& p, int k, bool& on, float& goal, float& now);
  void set_joint(Port& p, int k, float v);
  bool tca_read(int parent, uint8_t& v);
  void tca_write(int parent, uint8_t reg, uint8_t v);
  bool nau_init(Port& p);
  void nau_step(Port& p);
  void arm_pending(uint8_t kind, uint16_t ref, int port = 0);
  bool nau_read(int port, int32_t& raw);
  void flush_events();
  void safe_stop_all(uint8_t bit, uint8_t code, const char* reason, bool relax_all);
};
}  // namespace rwc
