// 硬件抽象：核心逻辑只通过这里碰硬件。ESP32-S3 上的实现在 board/hal_esp32.cpp；电脑上的假硬件在 test/sim_hal.cpp。
#pragma once
#include <cstddef>
#include <cstdint>

namespace rwc {
constexpr uint8_t OW_SEARCH_BITS = 32;  // 每拍 ROM 搜索最多推进位数（首拍 reset+0xF0+32 位 ≈ 8.24 ms，次拍 ≈ 6.72 ms）
constexpr size_t OW_READ_CHUNK = 16;    // 每拍读存储器最多字节数（16 B × 8 × 70 µs = 8.96 ms）
constexpr int OW_MAX_CHIPS = 4;         // 单根 ID 线上最多枚举芯片数
enum class OwSearch : uint8_t { Busy, Found, FoundLast, Done, Err };

// 电源板 INA219AxDCN（0x45，经核心板 J2/W07 挂主 I²C 总线，R1 = 2 mΩ 开尔文分流电阻，TI SBOS448）
constexpr uint8_t INA219_ADDR = 0x45;
constexpr uint8_t INA219_REG_CFG = 0x00;
constexpr uint8_t INA219_REG_SHUNT = 0x01;
constexpr uint8_t INA219_REG_BUS = 0x02;
constexpr uint16_t INA219_CFG_DEFAULT = 0x399F;  // 32 V BRNG，±320 mV PGA（±160 A @ 2 mΩ），12 位连续采样
constexpr uint16_t INA219_SHUNT_MOHM = 2;        // 10 µV/LSB / 2 mΩ = 5 mA/LSB

inline uint16_t ina219_decode_bus_mv(uint16_t bus_reg) {
  return static_cast<uint16_t>((bus_reg >> 3) * 4u);
}

inline int32_t ina219_decode_current_ma(int16_t shunt_reg, uint16_t shunt_mohm = INA219_SHUNT_MOHM) {
  return shunt_mohm ? (static_cast<int32_t>(shunt_reg) * 10) / static_cast<int32_t>(shunt_mohm) : 0;
}

struct Hal {
  virtual ~Hal() = default;
  virtual uint32_t millis() = 0;
  virtual uint64_t micros() = 0;
  // 上位机链路（ESP32-S3 原生 USB 虚拟串口，产品名 "RWC H Core"，树莓派上是 /dev/rwc-core）
  virtual size_t host_read(uint8_t* buf, size_t max) = 0;
  virtual void host_write(const uint8_t* buf, size_t n) = 0;
  // 颈 0、右肩 1、左肩 2、腰 3 四个口的硬件（腕口 4、5 在臂板上，核心经肩口的 I²C 扩展口操作）
  virtual bool det(int port) = 0;                                                    // 模块在位（DET 拉低，已消抖）
  // 单线识别芯片非阻塞分片原语（同时最多 1 个主口 0..3 在扫；单拍占线 ≤ 8.96 ms < 15 ms，标准速度 70 µs/bit、reset 960 µs）
  virtual bool ow_search_begin(int bus_port) = 0;                                    // 准备枚举主口 bus_port (0..3) 的 ROM（无总线 I/O）
  virtual OwSearch ow_search_step(uint8_t rom[8], uint8_t max_bits) = 0;             // 推进 ≤ max_bits 位 ROM 搜索
  virtual bool ow_read_begin(int bus_port, const uint8_t rom[8], uint16_t addr) = 0; // reset + Match ROM + Read Memory(addr)（≈ 7.68 ms）
  virtual bool ow_read_chunk(int bus_port, uint8_t* out, size_t n) = 0;              // 连续读 n 字节（n ≤ OW_READ_CHUNK，≈ 8.96 ms）
  virtual void ow_abort() = 0;                                                       // 中止当前扫描（开漏总线空闲为高，下次由 reset 重起）
  virtual void power_5v(int port, bool on) = 0;
  virtual void power_12v(int port, bool on) = 0;
  virtual bool efuse_fault(int port) = 0;
  virtual void usb(int port, bool on) = 0;
  virtual void set_sys_arm(bool on) = 0;   // 全板 DET 硬件锁存总使能（低 = 异步清零 4 口锁存并复位 TCA9546A）
  virtual void pulse_latch_rst() = 0;      // LATCH_RST 短脉冲（0 → 1 → 0），仅布防 EN_5V_MCU=0 且在位的口；常态保持低
  virtual size_t bus_txrx(int bus, const uint8_t* tx, size_t n, uint8_t* rx, size_t rxmax, uint32_t timeout_us) = 0;
  virtual bool i2c_read(int port, uint8_t addr, uint8_t reg, uint8_t* buf, size_t n) = 0;
  virtual bool i2c_write(int port, uint8_t addr, uint8_t reg, const uint8_t* buf, size_t n) = 0;
  // 机身
  virtual bool estop() = 0;            // 急停检测线：按下或断线（急停本身直接切 12 V；这里读第二对触点）
  virtual int rail12() { return -1; }  // 急停后面的 12 V 母线：1 有电，0 没电，-1 不知道（没有回读或读不到）
  virtual bool confirm_button() = 0;   // 背部确认键按住
  virtual float vbat() = 0;
  // 读取电源板 INA219（0x45，2 mΩ）；未接或 NACK 返回 false，调用方回退到 ADC vbat()
  virtual bool read_power_ina219(uint16_t& /*bus_mv*/, int32_t& /*current_ma*/) { return false; }
  virtual void led(uint8_t rgb) = 0;    // 确认键灯环：位 1 红、2 绿、4 蓝
  virtual void watchdog_kick() = 0;
};
}  // namespace rwc
