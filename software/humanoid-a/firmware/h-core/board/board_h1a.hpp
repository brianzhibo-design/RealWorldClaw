// RWC-H1A 核心板（H Core）引脚表。模组：ESP32-S3-WROOM-1-N8（8 MB 闪存，无 PSRAM）。
// 以核心板原理图为准；改板只改这一个文件。
// 固定用途：GPIO 19/20 = 原生 USB（直连树莓派，产品名 "RWC H Core"）；43/44 = UART0（J3 管理口：日志、烧录）。
// 不用的脚：0、3、45、46（上电采样脚），26–32（闪存），33–37（留给带 PSRAM 的模组）。空闲：2、48。
#pragma once
#include <cstdint>

namespace board {
// ---- 舵机总线：两路 UART，各带两个口。每口一组半双工缓冲器（74LVC1G125/126），SEL 高 = 该口接到总线。
// DIR 接 UART 的 RTS（RS485 半双工模式，驱动在发送期间自动拉高）。1 Mbps，8N1。
constexpr int BUS_A_UART = 1, BUS_A_TX = 17, BUS_A_RX = 18, BUS_A_DIR = 16;   // 颈口 0、腰口 3
constexpr int BUS_B_UART = 2, BUS_B_TX = 4, BUS_B_RX = 5, BUS_B_DIR = 6;      // 右肩 1、左肩 2
constexpr int SEL[4] = {15, 13, 14, 7};                                       // 口 0..3 的总线选择
constexpr int BUS_UART[4] = {BUS_A_UART, BUS_B_UART, BUS_B_UART, BUS_A_UART};
constexpr uint32_t BUS_BAUD = 1000000;

// ---- I²C：主侧挂 TCA9546A（0x70，通道 0..3 = 口 0..3）和 TCA9535（0x21）。模块侧不得用 0x21、0x70。
// 400 kHz，板上 2.2 kΩ 上拉。腕口 4、5 的器件在臂板上，走父口（1、2）的通道。
constexpr int I2C_SDA = 8, I2C_SCL = 9;
constexpr uint32_t I2C_HZ = 400000;
constexpr uint8_t MUX_ADDR = 0x70, EXP_ADDR = 0x21;
// TCA9535：
//   P0.0–0.3 口 0..3 的 5 V 使能（TPS2557 EN，高有效）；USB 开关 TS3USB221 的 /OE 由同一根线经 74LVC04 反相驱动，
//            所以 5 V 一开 USB 就接通（核心的 usb() 在这块板上不单独控制）；
//   P0.4–0.7 口 0..3 的 12 V 使能（TPS25982 EN，高有效）；
//   P1.0–1.3 口 0..3 的故障输入（两只 eFuse 的 FLT 线或，低 = 故障）；
//   P1.4–1.6 确认键灯环 红/绿/蓝（高 = 亮）；P1.7 空。
// 上电复位期间扩展口全是输入，EN 线靠板上 100 kΩ 下拉保持断电。
constexpr uint8_t EXP_IN1 = 0x01, EXP_OUT0 = 0x02, EXP_OUT1 = 0x03, EXP_CFG0 = 0x06, EXP_CFG1 = 0x07;
constexpr uint8_t EXP_CFG0_VAL = 0x00, EXP_CFG1_VAL = 0x0F;

// ---- 识别芯片单线：每口一根，2.2 kΩ 上拉到 3.3 V，开漏，标准速度。臂的 ID 线上同时挂着腕部模块的芯片。
constexpr int ID_PIN[4] = {10, 11, 12, 21};
// ---- 在位检测：DET 低 = 模块在位（板上 10 kΩ 上拉）。
constexpr int DET_PIN[4] = {38, 39, 40, 41};

// ---- 机身
constexpr int ESTOP_SENSE = 42;   // 急停按下 = 高。急停本身直接断 12 V 继电器线圈；这里只读状态。
constexpr int CONFIRM_BTN = 47;   // 背部确认键，按下 = 低（内部上拉 + 板上 100 nF）
constexpr int VBAT_ADC = 1;       // GPIO1 = ADC1 通道 0。分压 100 kΩ / 22 kΩ：12.6 V → 2.27 V
constexpr float VBAT_RATIO = (100.0f + 22.0f) / 22.0f;
}  // namespace board
