// RWC-H1A V1 吸盘手控制板（hand-v1-board，原理图版 V1-draft-0.2）板级定义。
// 严格 1:1 锁定硬件引脚与外设参数（STM32G030F6P6, TSSOP-20, ST DS12991）。
// 重要声明：本固件仅在主机端编译与仿真测试，尚未在真实 STM32G030 芯片上编译或上电实测。
#pragma once
#include <cstdint>

namespace hand_v1::board {

// ---- MCU: U4 ST STM32G030F6P6 (TSSOP-20, 32 KB Flash, 8 KB RAM, 3.33 V VDD/VDDA)
constexpr uint16_t VDD_MV = 3327;           // U3 TLV62569DBVR: 0.6 V * (1 + 100k / 22k) = 3.327 V
constexpr uint16_t ADC_MAX = 4095;          // STM32G030 12-bit ADC

// ---- 主机 I2C1 从机接口（接腕口 J1B.6-7 -> core-board-h I2C 通道，400 kHz）
constexpr uint8_t HOST_I2C_ADDR = 0x40;     // manifests/hand-v1.json: interface.i2c_address = 64
constexpr uint8_t PIN_I2C1_SCL_TSSOP20 = 20;  // PB6 (AF6: I2C1_SCL, net I2C_SCL)
constexpr uint8_t PIN_I2C1_SDA_TSSOP20 = 1;   // PB7 (AF6: I2C1_SDA, net I2C_SDA)
constexpr uint8_t I2C1_AF = 6;

// ---- 私有 I2C2 主机接口（仅挂本地 U5 INA219AIDCNR，R4/R5 = 4.7 kΩ 上拉至 +3V3）
constexpr uint8_t INA219_I2C_ADDR = 0x45;   // A0 = +3V3, A1 = +3V3
constexpr uint8_t PIN_I2C2_SCL_TSSOP20 = 16;  // PA11[PA9] (AF6: I2C2_SCL, net LOC_SCL)
constexpr uint8_t PIN_I2C2_SDA_TSSOP20 = 17;  // PA12[PA10] (AF6: I2C2_SDA, net LOC_SDA)
constexpr uint8_t I2C2_AF = 6;

// ---- 本地 INA219（U5，仅测 J2 370 泵高边电流；J3 电磁阀接在 R7 上游不计入泵电流）
constexpr uint8_t INA219_REG_CFG = 0x00;
constexpr uint8_t INA219_REG_SHUNT = 0x01;
constexpr uint8_t INA219_REG_BUS = 0x02;
// TI SBOS448: BRNG=1 (32 V), PG=11 (±320 mV -> ±3200 mA @ 0.1 Ω), 12-bit shunt+bus continuous
constexpr uint16_t INA219_CFG_DEFAULT = 0x399F;
constexpr float INA219_SHUNT_OHM = 0.100f;   // R7 = 0.1 Ω 1% 1 W (2512) -> 10 µV/LSB / 0.1 Ω = 0.1 mA/LSB

// ---- 模拟输入（U6 XGZP6847A 真空表压 + J4 泵体 10 kΩ NTC）
constexpr uint8_t PIN_ADC_VAC_TSSOP20 = 7;  // PA0 (ADC_IN0, net ADC_VAC, C11 = 100 nF)
constexpr uint8_t PIN_ADC_NTC_TSSOP20 = 8;  // PA1 (ADC_IN1, net ADC_NTC, R6 = 10 kΩ 1% PU, C12 = 100 nF)
constexpr uint8_t ADC_CH_VAC = 0;
constexpr uint8_t ADC_CH_NTC = 1;

// U6 CFSensor XGZP6847A (-100..0 kPa, 3.3 V, 0.2–2.7 V 线性模拟输出；首台须复核实测零点与极性)
constexpr float VAC_V_MIN = 0.20f;          // -100 kPa
constexpr float VAC_V_MAX = 2.70f;          // 0 kPa（大气压）
constexpr float VAC_V_FAULT_LO = 0.10f;     // < 0.10 V 判传感器对地短路/断线
constexpr float VAC_V_FAULT_HI = 3.00f;     // > 3.00 V 判传感器对电源短路/开路
constexpr float VAC_PA_MIN = -100000.0f;
constexpr float VAC_PA_MAX = 0.0f;

// J4 泵体 NTC（10 kΩ @ 25 °C，B = 3950 K；R6 = 10 kΩ 1% 上拉至 +3V3，比率式分压）
constexpr float NTC_R_PULLUP_OHM = 10000.0f;
constexpr float NTC_R0_OHM = 10000.0f;
constexpr float NTC_T0_K = 298.15f;         // 25.0 °C
constexpr float NTC_BETA_K = 3950.0f;
constexpr uint16_t NTC_ADC_FAULT_LO = 40;   // 短路（< ~100 Ω）
constexpr uint16_t NTC_ADC_FAULT_HI = 4055; // 开路/未插 J4（> ~1 MΩ）

// ---- 低边 AO3400A N-MOSFET 驱动（高有效；R9/R11 = 100 kΩ 下拉确保复位/断电时关断）
constexpr uint8_t PIN_PUMP_EN_TSSOP20 = 9;   // PA2 (TIM2_CH3 PWM / GPIO, Q1 AO3400A, D5 SS34 -> J2 370 泵)
constexpr uint8_t PIN_VALVE_EN_TSSOP20 = 10; // PA3 (GPIO, Q2 AO3400A, D6 SS34 -> J3 常开二位三通阀)

// ---- 调试与复位引脚（供板级初始化核对）
constexpr uint8_t PIN_NRST_TSSOP20 = 6;      // R3 = 10 kΩ PU + C10 = 100 nF
constexpr uint8_t PIN_SWDIO_TSSOP20 = 18;    // PA13
constexpr uint8_t PIN_SWCLK_TSSOP20 = 19;    // PA14-BOOT0 (R12 = 100 kΩ PD)

// ---- 安全与工艺阈值（严格对齐 manifests/hand-v1.json 与 PR-001 §6.4）
constexpr float LIMIT_VACUUM_MIN_PA = -70000.0f;  // vacuum_min
constexpr float LIMIT_VACUUM_MAX_PA = -10000.0f;  // grip.target 上限
constexpr float HOLD_THRESHOLD_PA = -15000.0f;    // holding 判据：<= -15 kPa 持续 0.3 s
constexpr float SEAL_LOST_PA = -10000.0f;         // 保持期间回升至 > -10 kPa 判掉件/漏气
constexpr float RE_PUMP_HYST_PA = 5000.0f;        // 间歇补气滞回（目标 + 5 kPa）
constexpr float VENT_DONE_PA = -3000.0f;          // release 泄压完成阈值
constexpr uint32_t HOLD_CONFIRM_MS = 300;         // holding 确认持续时间（0.3 s）
constexpr uint32_t NO_SEAL_TIMEOUT_MS = 2000;     // 2 s 内未达 -15 kPa 发 no_seal
constexpr uint32_t VENT_TIMEOUT_MS = 500;         // release 最长等待泄压时间
constexpr float LIMIT_HOLD_MIN_S = 1.0f;
constexpr float LIMIT_HOLD_MAX_S = 120.0f;        // pump_time_max
constexpr float LIMIT_TEMP_CUTOFF_C = 60.0f;      // pump_temp_max（硬切断）
constexpr float LIMIT_TEMP_RECOVER_C = 55.0f;     // 过温解除滞回（须冷却至 < 55 °C 并显式清故障）
constexpr float LIMIT_CURRENT_MAX_MA = 900.0f;    // pump_current_max（过流锁存）
constexpr uint16_t BUS_UV_CUTOFF_MV = 9000;       // 泵/阀动作期间 12 V 欠压保护
constexpr uint16_t BUS_UV_RECOVER_MV = 9500;      // 欠压解除滞回
constexpr uint8_t INA219_IDLE_NACK_MAX = 3;       // 空闲连续 NACK 容忍次数（动作中 1 次即切断）
constexpr uint32_t WDT_DEFAULT_MS = 500;          // 50 * 10 ms（对齐 h-core 写 0x07 = 50）
constexpr uint8_t WDT_MIN_10MS = 10;              // 100 ms
constexpr uint8_t WDT_MAX_10MS = 250;             // 2500 ms

// ---- I2C1 从机寄存器地址（0x40，与 firmware/h-core/src/core.cpp 及 PR-001 §6.4 逐字节对齐）
namespace reg {
constexpr uint8_t MAGIC = 0x00;          // R  1B: 0x52 ('R')
constexpr uint8_t REGMAP_VER = 0x01;     // R  1B: 0x01
constexpr uint8_t FW_VERSION = 0x02;     // R  1B: 0x01
constexpr uint8_t STATUS = 0x03;         // R  1B: bit0 READY, bit1 BUSY, bit2 FAULT, bit3 WDT, bit4 EVT
constexpr uint8_t FAULT_BITS = 0x04;     // R  1B: 详细锁存故障位图
constexpr uint8_t CONTROL = 0x05;        // W  1B: 0x02=STOP(急停/卸压), 0x04=CLEAR_FAULT
constexpr uint8_t PUMP_DUTY = 0x06;      // RW 1B: 泵 PWM 占空比上限 (0..100%，默认 100)
constexpr uint8_t WDT_TIMEOUT = 0x07;    // RW 1B: 主机看门狗超时（10 ms 单位，h-core 写 50）
constexpr uint8_t HEARTBEAT = 0x08;      // W  1B: 主机心跳喂狗（h-core 每 100 ms 写 1）
constexpr uint8_t ACT_INDEX = 0x20;      // W  1B: 0=grip, 1=release, 2=stop
constexpr uint8_t ACT_SEQ = 0x21;        // W  1B: 调用流水号
constexpr uint8_t ACT_ARGS = 0x22;       // W 28B: 最多 7 个 IEEE-754 float32 LE 参数
constexpr uint8_t ACT_GO = 0x3E;         // W  1B: 写 1 启动动作
constexpr uint8_t ACT_STATE = 0x3F;      // R  1B: 0=idle, 1=running, 2=done, 3=aborted, 4=failed
constexpr uint8_t EVT_INDEX = 0x40;      // R  1B: 事件数组下标 (0=no_seal, 1=seal_lost)；读后清 STATUS.EVT
constexpr uint8_t PROP_BASE = 0x80;      // R 20B: 5 个清单属性 float32 LE（每项 4 字节）
constexpr uint8_t PROP_VACUUM = 0x80;    // prop[0]: vacuum (Pa)
constexpr uint8_t PROP_HOLDING = 0x84;   // prop[1]: holding (0.0 / 1.0)
constexpr uint8_t PROP_PUMP_ON = 0x88;   // prop[2]: pump_on (0.0 / 1.0)
constexpr uint8_t PROP_TEMP = 0x8C;      // prop[3]: temp (°C)
constexpr uint8_t PROP_CURRENT = 0x90;   // prop[4]: pump_current (mA)
// 扩展只读诊断寄存器（位于 h-core 5 属性读区 0x80..0x93 之外，保持 100% 向后兼容）
constexpr uint8_t DIAG_VAC_KPA = 0x94;   // R  4B float32 LE: vacuum (kPa)
constexpr uint8_t DIAG_BUS_MV = 0x98;    // R  4B float32 LE: INA219 12 V 母线电压 (mV)
constexpr uint8_t DIAG_TARGET_PA = 0x9C; // R  4B float32 LE: 当前钳位后目标表压 (Pa)
constexpr uint8_t DIAG_HB_COUNT = 0xA0;  // R  4B uint32 LE: 累计收到主机心跳次数
constexpr uint8_t DIAG_UPTIME_MS = 0xA4; // R  4B uint32 LE: 运行时长 (ms)
}  // namespace reg

constexpr uint8_t MAGIC_VALUE = 0x52;
constexpr uint8_t REGMAP_VERSION_VALUE = 0x01;
constexpr uint8_t FW_VERSION_VALUE = 0x01;

// STATUS (0x03) 位定义
constexpr uint8_t ST_READY = 0x01;
constexpr uint8_t ST_BUSY = 0x02;
constexpr uint8_t ST_FAULT = 0x04;
constexpr uint8_t ST_WDT = 0x08;
constexpr uint8_t ST_EVT = 0x10;

// FAULT_BITS (0x04) 位定义
constexpr uint8_t FLT_WDT = 0x01;
constexpr uint8_t FLT_OVERTEMP = 0x02;
constexpr uint8_t FLT_OVERCURRENT = 0x04;
constexpr uint8_t FLT_VAC_SENSOR = 0x08;
constexpr uint8_t FLT_NTC_SENSOR = 0x10;
constexpr uint8_t FLT_INA219 = 0x20;
constexpr uint8_t FLT_BUS_UV = 0x40;

// CONTROL (0x05) 命令值
constexpr uint8_t CTRL_STOP = 0x02;
constexpr uint8_t CTRL_CLEAR_FAULT = 0x04;

// ACT_INDEX (0x20) 动作索引（对齐 manifests/hand-v1.json）
constexpr uint8_t ACT_GRIP = 0;
constexpr uint8_t ACT_RELEASE = 1;
constexpr uint8_t ACT_STOP = 2;

// ACT_STATE (0x3F) 状态值（对齐 firmware/h-core/src/core.cpp drive_smart）
constexpr uint8_t ACT_ST_IDLE = 0;
constexpr uint8_t ACT_ST_RUNNING = 1;
constexpr uint8_t ACT_ST_DONE = 2;
constexpr uint8_t ACT_ST_ABORTED = 3;
constexpr uint8_t ACT_ST_FAILED = 4;

// EVT_INDEX (0x40) 模块事件下标（对齐 manifests/hand-v1.json events 数组位置）
constexpr uint8_t EVT_NO_SEAL = 0;
constexpr uint8_t EVT_SEAL_LOST = 1;

}  // namespace hand_v1::board
