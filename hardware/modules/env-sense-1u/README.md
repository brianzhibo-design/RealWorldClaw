# RWC-MOD-ENV-1U：首款 1U 磁吸环境与空气质量传感参考模块（`BME688`）

> **设计阶段声明（Design Draft · Maturity Level 2）**：本目录是严格遵循 [`../_template/README.md`](../_template/README.md) 与 [RWC 模块标准 v2.0 草案](../../../docs/specs/rwc-module-standard-v2-draft.zh.md)（`2.0-draft.3`）构建的首款非模板参考外挂模块（`template_only: false`）。当前仅完成清单、`96 B` EEPROM 身份记录校验、BOM 估算与可打印 1U 外壳 CAD/切片验证，**尚未打板、尚未打印、尚未进行实机通电或标定测试**；所有成本与质量均为工程估算或切片计算值。依据 [`../../../LICENSING.md`](../../../LICENSING.md)，硬件设计按 **CERN-OHL-W-2.0** 开源。

---

## 1. 模块定位与核心指标

`RWC-MOD-ENV-1U` 占用标准 **`1U`（`20.0 × 20.0 × 15.0 mm`）** 磁吸口位（可多颗按 `20 mm` 节距紧贴并排），采用单颗 Bosch Sensortec **`BME688`**（I²C `0x76` / `400 kHz`）提供环境温度（`°C`）、相对湿度（`%`）、大气压强（`Pa`）与金属氧化物气体原始 10 位 ADC 读数（`count`，`0..1023`，未做实机 IAQ 标定），属于 v2 §5.2 **`sense` / `direct`** 被动传感模块（`actions: []`）。

- **身份与 EEPROM（`R-M10` / `R-M11`）**：
  - `vendor_id`: `0xFFF0`（`65520`，按 [`../_template/README.md`](../_template/README.md) 使用 DIY/实验参考厂商段，正式商业化前由模块库分配）
  - `product_id`: `0x0101`（`257`），`model`: `RWC-MOD-ENV-1U`（`14 B ≤ 16 B`）
  - 芯片候选：`DS28E07+`（`128 B` 标准速率 `15.4 kbit/s` 1-Wire EEPROM = `96 B` `RW` 写保护身份记录 + `32 B` 校准区；排除 `DS28E05`），打包记录已通过 [`../../../software/humanoid-a/rwc_h1a/ident.py`](../../../software/humanoid-a/rwc_h1a/ident.py) `parse_record()` 实测解码校验。

---

## 2. 8 触点磁吸接口定义与电气预算（v2.0 草案）

B 面焊盘坐标与电气保护严格按 [`../_template/README.md`](../_template/README.md) §2–§3 设计（B 面正视，标记朝 `+Y`）：

| 脚号 | 名称 | B 面坐标 `(x, y)` mm | 模块侧连接与保护 |
|---:|---|---|---|
| 1 | `VBUS` | `(13.81, 8.73)` | `4.3–5.5 V` 输入 → `C1 0.47 µF`（`≤ 1.0 µF`）→ `D2 SMF6V0A` 单向 TVS → `D1 MBR0520LT1G` 防反灌肖特基 → `12 µF`（`≤ 47 µF`）→ `U1 LP2985-33DBVR`（`3.3 V`） |
| 2 | `DET` | `(11.27, 8.73)` | `Φ1.0 mm` 焊盘直接接 `GND`（`≤ 1 Ω`，无串联元件） |
| 3 | `SDA` | `(8.73, 8.73)` | 经 `D3 TPD4E05U06` ESD 接 `BME688 SDA`，`4.7 kΩ` 上拉至模块 `3.3 V`（电容 `< 50 pF`） |
| 4 | `SCL` | `(6.19, 8.73)` | 经 `D3 TPD4E05U06` ESD 接 `BME688 SCL`，`4.7 kΩ` 上拉至模块 `3.3 V` |
| 5 | `GND` | `(13.81, 11.27)` | 公共回流地 |
| 6 | `AUX1` | `(11.27, 11.27)` | `NC`（悬空，未使用） |
| 7 | `AUX2` | `(8.73, 11.27)` | `NC`（悬空，严禁 `ANALOG_IN`） |
| 8 | `ID` | `(6.19, 11.27)` | 仅接 `U2 DS28E07P+` 1-Wire IO + `D3` ESD（模块侧不上拉，由主机 `2.2 kΩ` 上拉） |

### 电流预算（全部为数据手册上限/保守设计值，未实测）

| 支路 | 典型值 | 最坏上限 | 说明与合规裕度 |
|---|---:|---:|---|
| `BME688` T/RH/P + 320 °C MOX 加热步进 | `12 mA` | `18 mA` | Bosch `BST-BME688-DS000` 气体测量峰值 |
| `LP2985-33` 静态 + `2× 4.7 kΩ` 上拉 + LED + `DS28E07+` | `3.5 mA` | `6.5 mA` | 含 `0603` 电源指示灯 `~2 mA` |
| **清单声明额定稳态 / 峰值（`module.json`）** | — | **`35 mA` / `55 mA`** | 远低于 `R-C21` `700 mA`、`R-C22` `750 mA` 与 `R-M16` `200 mA` 上限 |

---

## 3. 1U 免支撑外壳 CAD、PrusaSlicer `2.9.4` 切片与干涉验证

外壳由独立脚本 [`cad/env_sense_1u.py`](cad/env_sense_1u.py)（`manifold3d` + `trimesh`，零硬编码路径，确定性输出）生成，直接按**顶面朝下（`Z = 0.00 mm`）**导出为 [`stl/env_sense_1u_shell.stl`](stl/env_sense_1u_shell.stl)：

| 项目 | 实测 / 计算值 |
|---|---|
| STL 文件与拓扑 | [`stl/env_sense_1u_shell.stl`](stl/env_sense_1u_shell.stl)（`102,984 B`，单体水密 `bodies = 1`, `is_watertight = True`, `is_volume = True`, `2,058` 面，`0` 重复顶点面，`min_z = 0.00 mm`） |
| 尺寸与体积 | 打印件 **`20.00 × 20.00 × 13.40 mm`**（`V = 2.45 cm³`）；装配 `1.60 mm` 焊盘板后总外形 **`20.00 × 20.00 × 15.00 mm`**（标准 `1U`） |
| PrusaSlicer `2.9.4` 切片（PETG `1.27 g/cm³`，`0.2 mm` 层高，`0.4 mm` 喷嘴，`45°` 自动支撑检测） | **`3p / 20%` 螺旋**：**`3.08 g`**（**`0.00 g` 支撑**，`0` 支撑块），`26m 49s`<br>**`4p / 30%` 螺旋**：**`3.08 g`**（**`0.00 g` 支撑**，`0` 支撑块），`26m 31s` |
| 预估整机质量（`module.json`） | **`9.8 g`**（`3.08 g` PETG 壳 + `1.70 g` 2× N45 磁铁 + `~1.3 g` 1U PCB + `~1.0 g` BME688 载板与排针 + `~2.7 g` 器件/环氧胶估算） |
| `R-X20` 壳体缩进 | **`1.60 mm`**（壳体起于 `1.60 mm` 焊盘板背面，远满足 `≥ 0.10 mm` 且不作止位面 `R-X19`） |
| `R-X10` / `R-X15` / `R-X17` 对齐 | 2× `Φ6.30 mm` 磁铁 C 型托槽（`40.2°` 自承托斜撑 + 外侧点胶窗，配 `0.10 mm` 垫片夹具粘装上 `S` 下 `N`）；板后定位销净空 `7.20 mm`（大长孔侧壁做 `42°` 尖拱让位深 `3.10 mm ≥ 3.00 mm`）；两处 `M3` 锁孔全畅通 |
| 被动对流烟囱与热隔离 | `BME688` 载板（`12.0 × 9.6 mm`）架高至 `Z = 8.80 mm`（距底板 LDO 热隔离 `7.20 mm`），配合两侧 `40.9°` 菱形进风口与顶部 3 道 `35°` 斜百叶出风口（全部悬垂 `≤ 42.0° < 45°`） |
| 3D 布尔干涉校验 | **`0.000000 mm³`**（外壳 vs 1U 焊盘板、2× N45 磁铁、`R-X15` `3 mm` 定位销保持区、`R-X17` `M3` 通道、`BME688` 载板 5 组全检） |

---

## 4. BOM 成本估算（[`bom.csv`](bom.csv)）

完整物料清单见 [`bom.csv`](bom.csv)（12 项，小批量/样机估算合计 **`¥68.0` / 颗**，其中 `BME688` 占 `¥42.0`、`DS28E07P+` 占 `¥9.0`、1U 沉金小板摊销 `¥6.0`、3D 打印 PETG 耗材 `¥0.5`）。**重要提示**：粘接磁铁与外壳请使用**无硅氧烷环氧胶**，严禁使用含硅 RTV 硅胶，避免挥发性硅氧烷毒化 `BME688` 金属氧化物气体敏感层。

---

## 5. 本地复现与校验命令

```bash
# 1) 调用仓库统一模板校验器（验证 module.json + 96 B EEPROM 打包）
python3 -B hardware/modules/_template/verify_module.py hardware/modules/env-sense-1u

# 2) 纯标准库完整 CI 校验（verify_module + ident.py 解码 + STL 水密/尺寸 + BOM + 链接）
python3 -B hardware/modules/env-sense-1u/verify_env_sense.py

# 3) 附加确定性 STL 逐字节复现与 5 组 3D 布尔干涉核对（并支持 --json）
/opt/homebrew/bin/python3.12 -B hardware/modules/env-sense-1u/verify_env_sense.py --regen
```
