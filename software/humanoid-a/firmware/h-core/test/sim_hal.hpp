// 主机上的“假硬件”：总线舵机、识别芯片、TCA9534、NAU7802 称重、IMU、智能模块寄存器、急停、确认键、电池。
// 让核心固件的真代码在电脑上跑，上位机的协议客户端和测试直接连它（tests/test_firmware.py）。
#pragma once
#include <cmath>
#include <cstdint>
#include <cstring>
#include <map>
#include <set>
#include <string>
#include <vector>

#include "../src/hal.hpp"
#include "sim_world.hpp"

struct SimServo {
  uint8_t reg[256];
  uint8_t eeprom[0x28];
  int owner = -1;          // 属于哪个口的模块
  bool was_powered = false;
  float wv = 0, wp = 2048;  // 轮式模式：转速（步/秒）、累计位置（步）
};

struct SimModule {
  bool present = false;
  std::string key;
  uint8_t img[128] = {0};
  // 夹爪上的物体
  bool obj = false;
  float obj_w = 0, obj_k = 4;
  // 夹爪称重芯片 NAU7802
  uint8_t nreg[32] = {0};
  bool nau_dead = false;      // 模拟芯片坏了（I²C 不应答）
  int nau_cals = 0;           // 收到几次校准命令
  // 智能模块（吸盘手）寄存器
  uint8_t sreg[256] = {0};
  float act_t = -1;
  uint32_t hb_ms = 0;
};

class SimHal : public rwc::Hal {
 public:
  SimHal();
  // ---- Hal
  uint32_t millis() override;
  uint64_t micros() override;
  size_t host_read(uint8_t* buf, size_t max) override;
  void host_write(const uint8_t* buf, size_t n) override;
  bool det(int port) override { return port >= 0 && port < 4 && mod[port].present && swap_ms[port] == 0; }
  bool ow_search_begin(int bus_port) override;
  rwc::OwSearch ow_search_step(uint8_t rom[8], uint8_t max_bits) override;
  bool ow_read_begin(int bus_port, const uint8_t rom[8], uint16_t addr) override;
  bool ow_read_chunk(int bus_port, uint8_t* out, size_t n) override;
  void ow_abort() override;
  void power_5v(int port, bool on) override;
  void power_12v(int port, bool on) override;
  bool efuse_fault(int port) override;
  void usb(int port, bool on) override { if (port >= 0 && port < 4) usbon[port] = on; }
  void set_sys_arm(bool on) override;
  void pulse_latch_rst() override;
  size_t bus_txrx(int bus, const uint8_t* tx, size_t n, uint8_t* rx, size_t rxmax, uint32_t timeout_us) override;
  bool i2c_read(int port, uint8_t addr, uint8_t reg, uint8_t* buf, size_t n) override;
  bool i2c_write(int port, uint8_t addr, uint8_t reg, const uint8_t* buf, size_t n) override;
  bool estop() override;
  bool confirm_button() override { return confirm_until > millis() || confirm_hold; }
  float vbat() override { return vb; }
  bool read_power_ina219(uint16_t& bus_mv, int32_t& current_ma) override;
  void led(uint8_t rgb) override { led_rgb = rgb; }
  void watchdog_kick() override { ++kicks; }

  // ---- 测试控制
  void attach(int port, const std::string& key, const uint8_t img[128]);
  void detach(int port);
  void bounce(int port);                     // 模拟两次轮询之间的瞬断弹回（< 10 ms）：不删除模块，仅触发硬件锁存异步清零
  void soft_reset();                         // 模拟 ESP32-S3 软复位/看门狗重启：SYS_ARM 回低，TCA9535 保留 p5/p12
  // 按下、旋开急停。fault = "rail"：12 V 没被切掉（MOS 管短路、第一对触点粘住）；"line"：检测线没断（第二对触点粘住）
  void set_estop(bool on, const std::string& fault = "");
  int rail12() override { return rail_on ? 1 : 0; }
  void set_prebreak(int port, bool open);
  void set_por(bool active);
  void update_latch();                       // 按 core-board-h 门级关系（U8–U10、U13、U51–U54）推进锁存与供电
  bool rst_sys() const;                      // ~RST_SYS = ~POR & SYS_ARM & ESTOP_OK
  bool eff_5v(int port) const;               // EN_5V_EFF = EN_5V_MCU & PORT_ARMED
  bool eff_12v(int port) const;              // EN_12V_EFF = EN_12V_MCU & PORT_ARMED
  bool eff_usb(int port) const;              // USB_OE_N = ~EN_5V_EFF
  bool latch_trip(int port) const;           // LATCH_TRIP = EN_5V_MCU & ~PORT_ARMED（经 Q01 线或拉低 ~FLT）
  void step(float dt);                       // 每拍物理推进
  void reboot(SimServo& s) const;            // 舵机重启：RAM 从 EEPROM 重新装载，力矩关闭，目标清零（按最坏情况）
  SimServo* servo(int bus, uint8_t id);
  float grip_width(int port);                // 夹爪实际开口（mm）

  int fd = -1;
  SimModule mod[6];
  bool p5[4] = {false}, p12[4] = {false}, usbon[4] = {false}, efuse[4] = {false};
  bool por_n = true, sys_arm = false, latch_rst = false;
  bool prebreak[4] = {false}, armed[4] = {false}, prev_clk[4] = {false};
  bool mux_reset = true;                     // TCA9546A ~RESET：!rst_sys() 时置 true，恢复后首次 I²C 访问清零
  uint32_t latch_pulses = 0;
  bool use_fake_clock = false;
  uint32_t fake_ms = 0;
  uint32_t swap_ms[6] = {0};                 // 换模块：拔出状态持续到这个时刻
  uint8_t tca_out[3] = {0}, tca_cfg[3] = {0xFF, 0xFF, 0xFF};
  bool teach[3] = {false};
  bool estop_on = false, confirm_hold = false;   // estop_on：检测线断开
  bool rail_on = true;                       // 急停后面的 12 V 有电
  // 底盘周围的世界和感知系统
  SimWorld world;
  rwc::GuardBlock ring;
  bool ring_alive = true;
  uint8_t ring_status = 0x1F, ring_fault = 0;
  float ring_boot = 0, ring_on_s = 0;        // 上电后多久准备好（真机约 3 s；默认 0，让别的测试不用等）
  void step_base(float dt);
  void step_ring(float dt);
  uint32_t confirm_until = 0;
  float vb = 12.0f, tilt = 0, tilt_dir = 0;       // 倾角和哪边低（0 = 车头，左为正）：IMU 读数按 60 °/s 转过去
  bool ina219_present = false;               // 默认关闭，保持既有 ADC vbat 行为；开启后模拟电源板 0x45 遥测
  uint16_t ina219_bus_mv = 12000;            // 模拟 INA219 总线电压 (mV，4 mV/LSB)
  int32_t ina219_current_ma = 0;             // 模拟 INA219 电流 (mA，2 mΩ -> 5 mA/LSB)
  uint32_t ina219_reads = 0;
  uint64_t kicks = 0;
  uint8_t led_rgb = 0;
  uint32_t id_reads_tick = 0, id_reads_max = 0, id_reads_total = 0;
  uint32_t ow_bytes_tick = 0, ow_bytes_max = 0;
  uint32_t ow_bits_tick = 0, ow_bits_max = 0;
  uint32_t ow_us_tick = 0, ow_us_max = 0;
  uint32_t ow_reads_started = 0, ow_aborts = 0;
  bool ow_corrupt_crc_once = false;          // 下一次非线缆芯片完整读出时翻转第 0 字节，验证 CRC-16 重试恢复
  struct OwChip { uint8_t rom[8]; uint8_t img[128]; };
  std::vector<OwChip> extra_ow[4];           // 测试注入的附加单线芯片（如 class 0x04 延长线芯片，验证 4 芯上限）
  uint8_t init_wheel_mode = 1;
  std::set<int> dead_servos;                 // bus * 256 + id：不应答总线包
  std::set<int> stuck_servos;                // bus * 256 + id：有应答但转不动
  std::set<int> lock_stuck;                  // bus * 256 + id：拒绝清零 LOCK (0x37)
  uint32_t jumps = 0;                        // 上力时目标离实际位置超过 5°、或一次写入让目标跳开 5° 以上的次数（真机上就是猛地一甩）
  std::map<int, std::map<int, SimServo>> buses;   // 总线 → (所属口 × 256 + 舵机号) → 舵机

 private:
  float ring_t_ = 0.01f, range_t_ = 0, tilt_now_ = 0, tilt_imu_ = 0, acc_[2] = {0, 0}, vel_[2] = {0, 0};
  uint32_t imu_last_ms_ = 0;
  bool imu_seen_ = false;
  bool here(int port) const { return mod[port].present && swap_ms[port] == 0; }   // 插着，且不在换模块的空档里
  bool powered(const SimServo& s) const;
  void sync_power();
  void make_devices(int port);
  void ow_account(uint32_t bits, uint32_t bytes, uint32_t us);
  int ow_bus_ = -1;
  std::vector<OwChip> ow_chips_;
  size_t ow_idx_ = 0;
  uint8_t ow_bit_ = 0;
  bool ow_done_ = true;
  int ow_read_chip_ = -1;
  size_t ow_read_off_ = 0;
  bool ow_corrupt_this_ = false;
  uint64_t t0_;
};
