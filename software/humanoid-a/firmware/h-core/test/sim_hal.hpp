// 主机上的“假硬件”：总线舵机、识别芯片、TCA9534、NAU7802 称重、IMU、智能模块寄存器、急停、确认键、电池。
// 让核心固件的真代码在电脑上跑，上位机的协议客户端和测试直接连它（tests/test_firmware.py）。
#pragma once
#include <cmath>
#include <cstdint>
#include <cstring>
#include <map>
#include <set>
#include <string>

#include "../src/hal.hpp"

struct SimServo {
  uint8_t reg[256];
  uint8_t eeprom[0x28];
  int owner = -1;          // 属于哪个口的模块
  bool was_powered = false;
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
  bool read_id(int port, int index, uint8_t out[128]) override;
  void power_5v(int port, bool on) override { p5[port] = on; }
  void power_12v(int port, bool on) override { p12[port] = on; }
  bool efuse_fault(int port) override { return efuse[port]; }
  void usb(int port, bool on) override { usbon[port] = on; }
  size_t bus_txrx(int bus, const uint8_t* tx, size_t n, uint8_t* rx, size_t rxmax, uint32_t timeout_us) override;
  bool i2c_read(int port, uint8_t addr, uint8_t reg, uint8_t* buf, size_t n) override;
  bool i2c_write(int port, uint8_t addr, uint8_t reg, const uint8_t* buf, size_t n) override;
  bool estop() override { return estop_on; }
  bool confirm_button() override { return confirm_until > millis() || confirm_hold; }
  float vbat() override { return vb; }
  void led(uint8_t rgb) override { led_rgb = rgb; }
  void watchdog_kick() override { ++kicks; }

  // ---- 测试控制
  void attach(int port, const std::string& key, const uint8_t img[128]);
  void detach(int port);
  void step(float dt);                       // 每拍物理推进
  SimServo* servo(int bus, uint8_t id);
  float grip_width(int port);                // 夹爪实际开口（mm）

  int fd = -1;
  SimModule mod[6];
  bool p5[4] = {false}, p12[4] = {false}, usbon[4] = {false}, efuse[4] = {false};
  uint32_t swap_ms[4] = {0};                 // 换模块：拔出状态持续到这个时刻
  std::string swap_key[4];
  uint8_t swap_img[4][128];
  uint8_t tca_out[3] = {0}, tca_cfg[3] = {0xFF, 0xFF, 0xFF};
  bool teach[3] = {false};
  bool estop_on = false, confirm_hold = false;
  uint32_t confirm_until = 0;
  float vb = 12.0f, tilt = 0, tilt_dir = 0;
  uint64_t kicks = 0;
  uint8_t led_rgb = 0;
  uint32_t id_reads_tick = 0, id_reads_max = 0, id_reads_total = 0;
  uint8_t init_wheel_mode = 1;
  std::set<int> dead_servos;                 // bus * 256 + id：不应答总线包
  std::set<int> lock_stuck;                  // bus * 256 + id：拒绝清零 LOCK (0x37)
  std::map<int, std::map<int, SimServo>> buses;   // 总线 → (所属口 × 256 + 舵机号) → 舵机

 private:
  bool powered(const SimServo& s) const;
  void make_devices(int port);
  uint64_t t0_;
};
