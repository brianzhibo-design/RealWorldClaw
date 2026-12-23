# RWC-H1A 感知板参考固件（`RP2040`）

> **仅主机仿真测试（Host-Tested Reference Firmware Only）**
> 本目录为 RWC-H1A 感知板（[`guard-board`](../../../../hardware/humanoid-a/electronics/guard-board/README.md)，原理图版 `G-draft-0.1`）的最小 C++17 参考固件。当前仅在电脑端通过单元测试、`-Wall -Wextra -Werror -Wshadow` + ASan/UBSan 检查，以及与真实核心板解码器 `firmware/h-core/src/guard.cpp` 的端到端 32 字节线协议验证；**尚未接入 Raspberry Pi Pico SDK 或 ST `VL53L5CX`/`VL53L4CD` ULD，未用 `arm-none-eabi` 交叉编译，亦未在真实 RP2040 芯片、PCB 或实体传感器上验证**。

## 硬件引脚与总线锁定（1:1 对齐 `guard-board` `G-draft-0.1`）

| RP2040 GPIO | 信号 / 外设 | 说明 |
|---|---|---|
| `GPIO 0 / 1` | `WAIST_SDA` / `WAIST_SCL`（I²C0 从机 **`0x30`**） | 接底盘板 A `J5`（`W54`）；上拉在核心板 H，本板无上拉；读开始锁存 32 B 原子快照，受理可写 `0x20 MASK` |
| `GPIO 2 / 3` | `EDGE_SDA` / `EDGE_SCL`（I²C1 主机，400 kHz） | 接 `U4` `TCA9548A`（`0x70`）→ 8× `VL53L4CD`（`0x29`，通道 `0–7` = 右前 a/b、左前 a/b、左后 a/b、右后 a/b） |
| `GPIO 4 / 5`、`6 / 7` | `FRONT` / `REAR` PIO I²C（400 kHz） | 各接一只 `U201` `TCA9548A`（`0x71`，通道 `0–5`）→ 各 6× `VL53L5CX`（`0x29`） |
| `GPIO 8` | `MUX_RST_N` | `U4` 低有效复位（10 kΩ 上拉） |
| `GPIO 9 / 10` | `EN_COLLAR_N` / `EN_EDGE_N` | 领圈 / 边沿 3.3 V P-MOS 电源开关（低 = 开，复位时靠 10 kΩ 上拉关断） |
| `GPIO 16 / 17`、`25` | `DBG_TX` / `DBG_RX`、`LED_STAT` | UART0 调试串口、蓝色状态灯 `D3` |
| `GPIO 26–29` | `ADC_FR` / `FL` / `RL` / `RR`（ADC0–3） | 4 段防撞圈窗口比较器（正常 `1.665 V ± 0.40 V`，按下/断线 `~3.33 V`，短路 `~0 V`） |

## 强制实现的硬件安全约束（对齐 `guard-board/设计说明.md` 第 6 节与 `SENSE-001` 第 10 节）

1. **上电错峰与零倒灌断电重启**：边沿与领圈电源开启至少错开 `≥ 1 ms`（固件取 `2 ms`）；单路断电重启时先释放总线引脚为高阻态再关 P-MOS，并强制保持关断 `≥ 300 ms`（`5τ` = `5 × 59 µF × 1 kΩ`）。
2. **6 通道并行广播启动（`< 6 s`）与运行态单通道约束**：启动时将领圈 PIO I²C 驱动设为 `12 mA`，同时打开 `U201` 全部 6 通道（`0x3F`），前后半环并行各写一次 `86,016` 字节 `VL53L5CX` 固件，随后回落 `4 mA` 逐只单通道核对全部 12 只传感器；运行态仅允许单通道选通。
3. **前后半环严格非重叠交替测距**：先读完并显式停止当前半环，再启动另一半环，确保任意时刻至多 6 只 `VL53L5CX` 同时测距（5 V 最大 `0.93 A` < 1.20 A 腰口 eFuse，禁止 12 只同测的 `1.35 A`）。
4. **边沿防跌落与防撞圈窗口比较**：边沿读数 `> 114 mm` 或无效即置悬空位（通信失败置 `FAULT 1..8` 并清 `EDGE_OK`）；防撞圈仅 `1.265–2.065 V` 为正常，按下/断线置 `BUMP` 位，短路/偏低另报 `FAULT 9..12` 并清 `BUMP_OK`。
5. **3D 点云投影、八边形外框扫掠与 `0x20 MASK`**：将 8 只下排（`r = 60 mm, z = 236 mm, −20°`）与 4 只上排（`z = 240 mm, +52°`）4×4 测距格投影至车体坐标系，滤除地面、天花板、自身机身与 `0x20 MASK` 抬臂扇区，按 `rwc_h1a/sim/world.py` 同款八边形外形（`225 / 245 mm`）扫掠输出 `FREE[16]`（`4 mm/格`）、`FREE_CCW`/`FREE_CW`、`HARD`（`z > 150 mm` 头顶障碍）与 `NEAR`，整帧按 `PR-001 §9.7` 附 `CRC-16/CCITT-FALSE`。
6. **原子快照与 `SEQ`**：`i2c_slave_begin_read()` 锁存完整 32 字节快照，防止核心板跨拍读到撕裂帧。

## 编译与主机测试

```sh
sh software/humanoid-a/firmware/guard-board/build.sh
```

`build.sh` 自动在临时目录编译并退出清理，同时把 `test_guard_fw` 链接到真实 `firmware/h-core/src/{guard.cpp,proto.cpp}` 做端到端解码与停车规则对接测试。
