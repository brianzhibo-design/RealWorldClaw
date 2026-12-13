// 飞特 STS 系列总线舵机协议（ST3215 / STS3250）：半双工 UART 1 Mbps。
// 包：FF FF ID LEN INSTR PARAM… CHK，CHK = ~(ID + LEN + INSTR + ΣPARAM) & 0xFF；多字节寄存器低字节在前。
#pragma once
#include <cstddef>
#include <cstdint>

namespace sts {
enum Instr : uint8_t { PING = 0x01, READ = 0x02, WRITE = 0x03, SYNC_READ = 0x82, SYNC_WRITE = 0x83 };
enum Reg : uint8_t {
  ID = 0x05, MIN_ANGLE = 0x09, MAX_ANGLE = 0x0B, MAX_TORQUE = 0x10, OFFSET = 0x1F, MODE = 0x21, TORQUE_ENABLE = 0x28,
  ACC = 0x29, GOAL_POS = 0x2A, GOAL_TIME = 0x2C, GOAL_SPEED = 0x2E, TORQUE_LIMIT = 0x30, LOCK = 0x37,
  PRESENT_POS = 0x38, PRESENT_SPEED = 0x3A, PRESENT_LOAD = 0x3C, PRESENT_VOLT = 0x3E, PRESENT_TEMP = 0x3F,
  MOVING = 0x42, PRESENT_CURRENT = 0x45
};
constexpr int STEPS_PER_REV = 4096;
constexpr int CENTER = 2048;

uint8_t checksum(const uint8_t* from_id, size_t n);                 // 从 ID 到最后一个参数
size_t build(uint8_t* out, uint8_t id, uint8_t instr, const uint8_t* params, uint8_t np);
size_t write_reg(uint8_t* out, uint8_t id, uint8_t reg, const uint8_t* data, uint8_t n);
size_t read_reg(uint8_t* out, uint8_t id, uint8_t reg, uint8_t n);
size_t sync_write(uint8_t* out, uint8_t reg, uint8_t per, const uint8_t* ids, const uint8_t* data, uint8_t count);
bool parse_status(const uint8_t* in, size_t n, uint8_t& id, uint8_t& err, const uint8_t*& params, uint8_t& np);

inline uint16_t enc_signed(int v) { return v < 0 ? static_cast<uint16_t>((-v) | 0x8000) : static_cast<uint16_t>(v); }
inline int dec_signed(uint16_t r, int bit = 15) { return (r & (1u << bit)) ? -static_cast<int>(r & ((1u << bit) - 1)) : r; }
int deg_to_steps(float deg, int sign, int zero);
float steps_to_deg(int steps, int sign, int zero);
}  // namespace sts
