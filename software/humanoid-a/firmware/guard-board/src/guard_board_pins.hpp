// RWC-H1A 感知板（guard-board，原理图版 G-draft-0.1）板级与协议常量。
// 严格 1:1 锁定硬件引脚、I²C 地址、供电时序、防撞圈分压、传感器几何与 PR-001 第 9.7 节 32 字节寄存器块。
// 重要声明：本固件仅在电脑端编译与仿真测试，未用 Pico SDK 交叉编译，未在真实 RP2040 芯片或实体传感器上验证。
#pragma once
#include <cstdint>

namespace guard_fw::board {

// ---- MCU: U2 Raspberry Pi RP2040（3.33 V 由 U1 TLV62569 供电）
constexpr uint16_t VDD_MV = 3330;           // U1 TLV62569DBVR (100k/22k -> 3.33 V)
constexpr uint16_t ADC_MAX = 4095;          // RP2040 12-bit ADC

// ---- 腰口 I²C0 从机（J1 / W54 -> 底盘板 A J5；上拉在核心板 H，本板无上拉）
constexpr uint8_t WAIST_I2C_ADDR = 0x30;
constexpr uint8_t PIN_WAIST_SDA = 0;        // GPIO0 (WAIST_SDA)
constexpr uint8_t PIN_WAIST_SCL = 1;        // GPIO1 (WAIST_SCL)

// ---- 边沿 I²C1 主机（400 kHz -> U4 TCA9548A 0x70 -> 8× VL53L4CD 0x29）
constexpr uint8_t PIN_EDGE_SDA = 2;         // GPIO2 (EDGE_SDA, 2.2 kΩ PU -> +3V3)
constexpr uint8_t PIN_EDGE_SCL = 3;         // GPIO3 (EDGE_SCL, 2.2 kΩ PU -> +3V3)
constexpr uint8_t EDGE_MUX_ADDR = 0x70;     // U4 TCA9548APWR (ch 0..7 = FR a/b, FL a/b, RL a/b, RR a/b)
constexpr uint8_t PIN_EDGE_MUX_RST_N = 8;   // GPIO8 (MUX_RST_N, 低有效，10 kΩ PU -> +3V3)

// ---- 领圈前/后半环 PIO I²C 主机（400 kHz -> U201 TCA9548A 0x71 -> 各 6× VL53L5CX 0x29）
constexpr uint8_t PIN_FRONT_SDA = 4;        // GPIO4 (FRONT_SDA, 2.2 kΩ PU -> +3V3_C)
constexpr uint8_t PIN_FRONT_SCL = 5;        // GPIO5 (FRONT_SCL, 2.2 kΩ PU -> +3V3_C)
constexpr uint8_t PIN_REAR_SDA = 6;         // GPIO6 (REAR_SDA, 2.2 kΩ PU -> +3V3_C)
constexpr uint8_t PIN_REAR_SCL = 7;         // GPIO7 (REAR_SCL, 2.2 kΩ PU -> +3V3_C)
constexpr uint8_t COLLAR_MUX_ADDR = 0x71;   // U201 TCA9548APWR (ch 0..5; ch 6..7 NC)
constexpr uint8_t TOF_SENSOR_ADDR = 0x29;   // 全部 20 只 VL53L4CD / VL53L5CX 上电默认 7 位地址

// ---- 两路 3.3 V 传感器电源开关（Q1/Q2 AO3401A P-MOS，低有效 = 开，复位时靠 10 kΩ 上拉保持关断）
constexpr uint8_t PIN_EN_COLLAR_N = 9;      // GPIO9  (EN_COLLAR_N -> +3V3_C)
constexpr uint8_t PIN_EN_EDGE_N = 10;       // GPIO10 (EN_EDGE_N   -> +3V3_E)

// ---- 调试串口、状态灯、4 路防撞圈 ADC（FR, FL, RL, RR）
constexpr uint8_t PIN_DBG_TX = 16;          // GPIO16 (UART0 TX)
constexpr uint8_t PIN_DBG_RX = 17;          // GPIO17 (UART0 RX)
constexpr uint8_t PIN_LED_STAT = 25;        // GPIO25 (LED_STAT 蓝灯 D3)
constexpr uint8_t PIN_ADC_BUMP[4] = {26, 27, 28, 29};  // ADC0..3: FR, FL, RL, RR

// ---- 硬件数量与驱动电流
constexpr int N_EDGE = 8;
constexpr int N_BUMP = 4;
constexpr int N_COLLAR_HALF = 2;
constexpr int N_COLLAR_PER_HALF = 6;
constexpr int N_COLLAR = N_COLLAR_HALF * N_COLLAR_PER_HALF;  // 12
constexpr int N_ZONES_SIDE = 4;
constexpr int N_ZONES = N_ZONES_SIDE * N_ZONES_SIDE;         // 16 (4x4)
constexpr uint8_t COLLAR_BROADCAST_MASK = 0x3F;              // 6 通道同时打开（仅启动广播写固件用）
constexpr uint8_t COLLAR_DRIVE_BOOT_MA = 12;                 // 6 通道并联上拉 0.58 kΩ -> 5.8 mA，须设 12 mA 驱动
constexpr uint8_t COLLAR_DRIVE_RUN_MA = 4;                   // 运行态单通道，恢复常规 4 mA 驱动

// ---- 硬件安全时序硬要求（guard-board/设计说明.md §6、SENSE-001 §10）
constexpr uint32_t POWER_STAGGER_MS = 2;        // 边沿与领圈两路电源上电错开 >= 1 ms
constexpr uint32_t RAIL_SETTLE_MS = 2;          // 上电后等待 3.3 V 稳定再启用总线
constexpr uint32_t RAIL_DISCHARGE_MS = 300;     // 断电重启关够 >= 300 ms（5τ = 5 × 59 µF × 1 kΩ）
constexpr uint32_t VL53L5CX_FW_BYTES = 86016;   // ST vl53l5cx_buffers.h 固件大小（86,016 字节）
constexpr uint32_t BOOT_DEADLINE_MS = 6000;     // 核心板等待上电就绪上限 6 s（GUARD_BOOT_MS）
constexpr uint32_t EDGE_POLL_MS = 20;           // 边沿轮询周期（目标 20–33 ms）
constexpr uint32_t COLLAR_HALF_CYCLE_MS = 33;   // 半环单轮测距周期（前后严格交替，绝不重叠）
constexpr uint32_t SEQ_MAX_PERIOD_MS = 200;     // 核心板失联判定 200 ms（GUARD_STALE_MS）

// ---- 边沿防跌落阈值（SENSE-001 §10.1）
constexpr uint16_t EDGE_CLIFF_MM = 114;         // > 114 mm 或无效/超时 => 悬空（平地约 91 mm）
constexpr uint16_t EDGE_MAX_VALID_MM = 1300;    // VL53L4CD 有效读数上限

// ---- 防撞圈窗口比较器（guard-board/设计说明.md §5，正常 = VDD/2 = 1.665 V）
// 仅 1.665 V ± 0.40 V（1.265..2.065 V）视为正常未碰；
// > 2.065 V（压下/断线/未插 ≈ 3.33 V）-> 置 BUMP 位；
// < 1.265 V（短路到地 ≈ 0 V 或低侧漏电）-> 置 BUMP 位 + 报 FAULT 9..12 并清 G_BUMP_OK。
constexpr uint16_t BUMP_NORMAL_LO_MV = 1265;
constexpr uint16_t BUMP_NORMAL_HI_MV = 2065;

// ---- 机器人底盘八边形外形与传感器几何（1:1 对齐 rwc_h1a/sim/world.py 与 calc/sense_a.py）
constexpr float BASE_AXIS_MM = 225.0f;          // 前后左右半宽（含防撞圈）
constexpr float BASE_DIAG_MM = 245.0f;          // 45° 斜角半宽（含防撞圈）
constexpr float TURN_CHECK_R_MM = 256.0f;       // 旋转扫掠最大检查半径（world.py:111）
constexpr int TURN_CHECK_MAX_DEG = 60;          // 旋转扫掠最大角度（world.py:113）
constexpr float COLLAR_RADIUS_MM = 60.0f;       // 领圈安装半径（sense_a.py:399）
constexpr float COLLAR_LOWER_Z_MM = 236.0f;     // 下排 8 只高度（俯 20°）
constexpr float COLLAR_LOWER_EL_DEG = -20.0f;
constexpr float COLLAR_UPPER_Z_MM = 240.0f;     // 上排 4 只高度（仰 52°）
constexpr float COLLAR_UPPER_EL_DEG = 52.0f;
constexpr float VL53L5CX_HALF_FOV_DEG = 22.5f;  // 45° × 45° 视场角半角
constexpr uint16_t TOF_MIN_VALID_MM = 20;
constexpr uint16_t TOF_MAX_VALID_MM = 3000;

// 过滤与头顶障碍判据（SENSE-001 §10.3）
constexpr float FLOOR_FILTER_Z_MM = 30.0f;      // <= 30 mm 视为地面与噪声，过滤
constexpr float CEILING_FILTER_Z_MM = 1250.0f;  // > 1250 mm 高于机器人头顶，过滤
constexpr float SELF_TORSO_R_MM = 135.0f;       // z >= 200 mm 机身躯干/腰柱半径过滤
constexpr float BUMPER_TOP_Z_MM = 150.0f;       // 高于防撞圈上沿的障碍物标 HARD（桌沿等防撞圈碰不到）

// ---- PR-001 第 9.7 节：腰口 I²C 0x30 32 字节寄存器块 + 0x20 MASK
constexpr uint8_t REG_BLOCK_LEN = 32;
constexpr uint8_t REG_ID = 0x00;
constexpr uint8_t REG_VER = 0x01;
constexpr uint8_t REG_STATUS = 0x02;
constexpr uint8_t REG_FAULT = 0x03;
constexpr uint8_t REG_SEQ = 0x04;
constexpr uint8_t REG_EDGE = 0x05;
constexpr uint8_t REG_BUMP = 0x06;
constexpr uint8_t REG_FREE_BASE = 0x08;         // 0x08..0x17: FREE[16], 4 mm/格, 255 = 无障碍
constexpr uint8_t REG_FREE_CCW = 0x18;
constexpr uint8_t REG_FREE_CW = 0x19;
constexpr uint8_t REG_HARD_LO = 0x1A;           // uint16 LE
constexpr uint8_t REG_HARD_HI = 0x1B;
constexpr uint8_t REG_NEAR = 0x1C;
constexpr uint8_t REG_CRC_LO = 0x1E;            // CRC-16/CCITT-FALSE over 0x00..0x1D
constexpr uint8_t REG_CRC_HI = 0x1F;
constexpr uint8_t REG_MASK = 0x20;              // 可写：bit0 右臂抬起，bit1 左臂抬起

constexpr uint8_t GUARD_ID_VAL = 0x47;
constexpr uint8_t GUARD_VER_VAL = 1;
constexpr float GUARD_UNIT_MM = 4.0f;
constexpr uint8_t GUARD_CLEAR = 255;

// STATUS (0x02) 位（与 firmware/h-core/src/guard.hpp 一一对应）
constexpr uint8_t ST_READY = 0x01;
constexpr uint8_t ST_EDGE_OK = 0x02;
constexpr uint8_t ST_BUMP_OK = 0x04;
constexpr uint8_t ST_RANGE_OK = 0x08;
constexpr uint8_t ST_RANGE_FITTED = 0x10;
constexpr uint8_t ST_FAULT = 0x80;

// FAULT (0x03) 编码（与 firmware/h-core/src/guard.cpp guard_fault_text 一一对应）
constexpr uint8_t FAULT_NONE = 0;
constexpr uint8_t FAULT_EDGE_BASE = 1;          // 1..8: 第 1..8 只边沿传感器
constexpr uint8_t FAULT_BUMP_BASE = 9;          // 9..12: 第 1..4 段防撞圈
constexpr uint8_t FAULT_RANGE_BASE = 17;        // 17..28: 第 1..12 只领圈测距传感器（前半 17..22，后半 23..28）
constexpr uint8_t FAULT_SELF_TEST = 255;        // 供电/多路开关/启动自检失败

// MASK (0x20) 位
constexpr uint8_t MASK_RIGHT_ARM = 0x01;
constexpr uint8_t MASK_LEFT_ARM = 0x02;

// 12 只领圈传感器布置表（前半 half=0 ch 0..5，后半 half=1 ch 0..5；0° = +X 右，逆时针）
struct CollarMount {
  uint8_t half;      // 0 = 前半环 (JC1 / GPIO4-5), 1 = 后半环 (JC2 / GPIO6-7)
  uint8_t ch;        // U201 通道 0..5
  float yaw_deg;     // 水平朝向（度，0 = +X 右，90 = +Y 前）
  float pitch_deg;   // 俯仰角（度，下排 -20°，上排 +52°）
  float z_mm;        // 安装高度（mm）
};

constexpr CollarMount COLLAR_MOUNTS[N_COLLAR] = {
    // 前半环（FAULT 17..22）：4 只下排（右/右前/前/左前）+ 2 只上排（右/前）
    {0, 0, 0.0f, COLLAR_LOWER_EL_DEG, COLLAR_LOWER_Z_MM},
    {0, 1, 45.0f, COLLAR_LOWER_EL_DEG, COLLAR_LOWER_Z_MM},
    {0, 2, 90.0f, COLLAR_LOWER_EL_DEG, COLLAR_LOWER_Z_MM},
    {0, 3, 135.0f, COLLAR_LOWER_EL_DEG, COLLAR_LOWER_Z_MM},
    {0, 4, 0.0f, COLLAR_UPPER_EL_DEG, COLLAR_UPPER_Z_MM},
    {0, 5, 90.0f, COLLAR_UPPER_EL_DEG, COLLAR_UPPER_Z_MM},
    // 后半环（FAULT 23..28）：4 只下排（左/左后/后/右后）+ 2 只上排（左/后）
    {1, 0, 180.0f, COLLAR_LOWER_EL_DEG, COLLAR_LOWER_Z_MM},
    {1, 1, 225.0f, COLLAR_LOWER_EL_DEG, COLLAR_LOWER_Z_MM},
    {1, 2, 270.0f, COLLAR_LOWER_EL_DEG, COLLAR_LOWER_Z_MM},
    {1, 3, 315.0f, COLLAR_LOWER_EL_DEG, COLLAR_LOWER_Z_MM},
    {1, 4, 180.0f, COLLAR_UPPER_EL_DEG, COLLAR_UPPER_Z_MM},
    {1, 5, 270.0f, COLLAR_UPPER_EL_DEG, COLLAR_UPPER_Z_MM},
};

}  // namespace guard_fw::board
