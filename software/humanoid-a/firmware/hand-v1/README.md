# RWC-H1A V1 吸盘手参考固件（`STM32G030F6P6`）

> **仅主机仿真测试（Host-Tested Reference Firmware Only）**
> 本目录为 RWC-H1A 选配 V1 吸盘手控制板（[`hand-v1-board`](../../../../hardware/humanoid-a/electronics/hand-v1-board/README.md)，原理图版 `V1-draft-0.2`）的最小 C++17 参考固件。当前仅在电脑端通过单元测试与 `-Wall -Wextra -Werror -Wshadow` + ASan/UBSan 检查，**尚未接入 STM32CubeG0 / CMSIS，未用 `arm-none-eabi-gcc` 交叉编译，亦未在真实 `STM32G030F6P6` 芯片或实体气路上验证**。首台点亮前须按原理图与数据手册实测 I²C1 时钟延展、I²C2 `PA11/PA12` 重映射、`XGZP6847A` 零点极性及 370 泵启动浪涌电流。

## 硬件引脚与外设锁定（1:1 对齐 `hand-v1-board` `V1-draft-0.2`）

| 信号 | `U4` `STM32G030F6P6`（TSSOP-20） | 原理图网络 / 器件 | 说明 |
|---|---|---|---|
| 主机 I²C1 从机 SCL / SDA | Pin 20 (`PB6`, AF6) / Pin 1 (`PB7`, AF6) | `I2C_SCL` / `I2C_SDA`（`J1B.6–7`） | 7 位从机地址 **`0x40`**，400 kHz，对接 `h-core` |
| 私有 I²C2 主机 SCL / SDA | Pin 16 (`PA11[PA9]`, AF6) / Pin 17 (`PA12[PA10]`, AF6) | `LOC_SCL` / `LOC_SDA`（`R4`/`R5` 4.7 kΩ） | 仅挂本地 `U5` `INA219AIDCNR`（**`0x45`**，`R7 = 0.1 Ω` 仅测泵电流） |
| 真空表压 ADC | Pin 7 (`PA0`, `ADC_IN0`) | `ADC_VAC` ← `U6` `XGZP6847A` | `-100..0 kPa`，`3.33 V` 供电，`0.2–2.7 V` 输出；`< 0.10 V` 或 `> 3.00 V` 判传感器故障 |
| 泵体温度 NTC ADC | Pin 8 (`PA1`, `ADC_IN1`) | `ADC_NTC` ← `J4` `10 kΩ` NTC（`B = 3950 K`） | `R6 = 10 kΩ 1%` 上拉至 `+3V3`（比率式）；`≥ 60 °C` 硬切断，`< 55 °C` 滞回 + 显式清故障 |
| 真空泵低边驱动 | Pin 9 (`PA2`, `TIM2_CH3` PWM) | `PUMP_EN` → `Q1` `AO3400A` / `D5` `SS34` → `J2` | `R9 = 100 kΩ` 下拉；复位/故障默认 `0%`（关） |
| 常开电磁阀低边驱动 | Pin 10 (`PA3`, GPIO) | `VALVE_EN` → `Q2` `AO3400A` / `D6` `SS34` → `J3` | `R11 = 100 kΩ` 下拉；**常开（NO）阀失电立即通大气泄压** |
| 调试与供电 | Pin 4/5 (`VDD/VSS` `3.33 V`), Pin 6 (`NRST`), Pin 18/19 (`SWDIO/SWCLK-BOOT0`) | `U3` `TLV62569DBVR` / `J5` SWD / `R12 = 100 kΩ` | 未用引脚 2、3、11–15 在原理图中显式标 `NC` |

## 主机 I²C1 从机寄存器表（`0x40`，小端，与 `h-core` & `PR-001 §6.4` 逐字节兼容）

| 地址 | 名称 | 读写 | 格式与含义 |
|---|---|---|---|
| `0x00` / `0x01` / `0x02` | `MAGIC` / `REGMAP_VER` / `FW_VERSION` | R | `0x52` (`'R'`) / `0x01` / `0x01` |
| `0x03` | `STATUS` | R | `bit0` READY、`bit1` BUSY、`bit2` FAULT、`bit3` WDT、`bit4` EVT |
| `0x04` | `FAULT_BITS` | R | `0x01` WDT、`0x02` OVERTEMP、`0x04` OVERCURRENT、`0x08` VAC_SENSOR、`0x10` NTC_SENSOR、`0x20` INA219、`0x40` BUS_UV |
| `0x05` | `CONTROL` | W | `0x02` = STOP（立即停泵并失电泄压，对应 `hand-v1.json` `safe_state`）；`0x04` = CLEAR_FAULT（物理量回到滞回安全区后清锁存故障） |
| `0x06` | `PUMP_DUTY` | R/W | 泵 PWM 占空比上限 `0..100`（默认 `100`） |
| `0x07` | `WDT_TIMEOUT` | R/W | 主机看门狗超时，单位 `10 ms`（`h-core` 写 `50` = `500 ms`；钳位 `10..250`，写 `0` 回落 `50` 禁止关闭） |
| `0x08` | `HEARTBEAT` | W | 主机心跳喂狗（`h-core` 每 `100 ms` 写 `1`） |
| `0x20` / `0x21` / `0x22–0x3D` / `0x3E` | `ACT_INDEX` / `ACT_SEQ` / `ACT_ARGS` / `ACT_GO` | W | `0` = `grip(target_pa, hold_s)`、`1` = `release()`、`2` = `stop()`；`ACT_GO = 1` 启动 |
| `0x3F` | `ACT_STATE` | R | `0` idle、`1` running、`2` done、`3` aborted、`4` failed/rejected |
| `0x40` | `EVT_INDEX` | R | `0` = `no_seal`（2 s 未达 `-15 kPa`）、`1` = `seal_lost`（保持中升至 `> -10 kPa`）；读后清零 `STATUS.EVT` |
| `0x80` / `0x84` / `0x88` / `0x8C` / `0x90` | `PROP[0..4]` | R | `float32` LE：`vacuum` (`Pa`)、`holding` (`0/1`)、`pump_on` (`0/1`)、`temp` (`°C`)、`pump_current` (`mA`) |
| `0x94` / `0x98` / `0x9C` / `0xA0` / `0xA4` | 扩展诊断区 | R | `vacuum_kpa` (`f32`)、`bus_voltage_mv` (`f32`)、`target_vacuum_pa` (`f32`)、`heartbeat_count` (`u32`)、`uptime_ms` (`u32`) |

## 失效安全规则

上电复位、主机看门狗超时（`≥ 500 ms`）、收到 `CONTROL = 0x02`（STOP）、NTC 超温（`≥ 60 °C`）、INA219 过流（`> 900 mA`）、INA219 I²C2 通信失败、12 V 欠压（`< 9.0 V`）或真空/NTC 传感器开短路时，固件立即执行 `apply_safe_off()`：将 `PA2` 泵占空比置 `0`、将 `PA3` 常开阀失电使吸盘直接通大气泄压，并将运行中动作置 `aborted`。过温、过流与传感器故障保持锁存，须物理条件恢复到安全滞回区（如温度 `< 55 °C`）并由主机显式写 `CONTROL = 0x04` 方可恢复。

## 编译与主机测试

```sh
sh software/humanoid-a/firmware/hand-v1/build.sh
```

或使用 CMake（构建目录置于临时路径，不在仓库内遗留产物）：

```sh
cmake -S software/humanoid-a/firmware/hand-v1 -B /tmp/rwc-hand-v1-build
cmake --build /tmp/rwc-hand-v1-build
ctest --test-dir /tmp/rwc-hand-v1-build --output-on-failure
rm -rf /tmp/rwc-hand-v1-build
```
