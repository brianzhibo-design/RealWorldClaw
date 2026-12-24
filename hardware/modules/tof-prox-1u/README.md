# RWC-MOD-TOF-1U：第二款 1U 磁吸短距 ToF 测距与手势传感参考模块（`VL53L4CD`）

> **设计阶段声明（Design Draft · Maturity Level 2）**：本目录是按 [`../_template/README.md`](../_template/README.md)、[`../../../AGENTS.md`](../../../AGENTS.md) 与 [RWC 模块标准 v2.0 草案](../../../docs/specs/rwc-module-standard-v2-draft.zh.md)（`2.0-draft.3`）构建的第二款非模板 1U 磁吸外挂参考模块（`template_only: false`）。当前已完成清单、`96 B` EEPROM 身份记录（含 `AUX1 = IRQ` 标志位）校验、光锥避让 CAD 与零支撑切片验证，**尚未打板、尚未打印、尚未开展实机测距或光学串扰实测**；所有价格、功耗上限与质量均为数据手册/切片计算值。依据 [`../../../LICENSING.md`](../../../LICENSING.md)，硬件设计按 **CERN-OHL-W-2.0** 开源。

---

## 1. 模块定位与核心规格

`RWC-MOD-TOF-1U` 采用与 [`../env-sense-1u/README.md`](../env-sense-1u/README.md) 相同的 **`1U`（`20.0 × 20.0 × 15.0 mm`）** 磁吸外形，搭载 ST **`VL53L4CDV0DH/1`**（ST `DS13812` Rev 8，940 nm Class 1 激光，单区 `1–1300 mm` 短距高精度测距与手势接近感知，`18°` 全视场角，I²C `0x29` / `400 kHz`），属于 v2 §5.2 **`sense` / `direct`** 模块（`actions: []`），并通过 `AUX1` 提供开漏测距就绪中断（`IRQ`）。

- **身份与 EEPROM（`R-M10` / `R-M11`）**：
  - `vendor_id`: `0xFFF0`（`65520`，DIY/实验参考段），`product_id`: `0x0102`（`258`，与 `_template` `0x0001` 及 `env-sense-1u` `0x0101` 互不冲突），`model`: `RWC-MOD-TOF-1U`（`14 B ≤ 16 B`）。
  - 芯片候选：`DS28E07+`（`128 B` 标准速率 `15.4 kbit/s` 1-Wire EEPROM = `96 B` `RW` 写保护记录 + `32 B` 校准区；排除 `DS28E05`），打包记录的 `flags` 第 4 位（`0x10` `IRQ`）及 `CRC-16/CCITT-FALSE` 已通过 [`../../../software/humanoid-a/rwc_h1a/ident.py`](../../../software/humanoid-a/rwc_h1a/ident.py) `parse_record()` 实测解码校验。

---

## 2. 8 触点磁吸接口定义与电气预算（v2.0 草案）

B 面焊盘坐标与电气保护按 [`../_template/README.md`](../_template/README.md) §2–§3 设计（B 面正视，标记朝 `+Y`）；`VL53L4CD` 12 脚定义对齐仓库已核验的 [`../../humanoid-a/electronics/guard-board/设计说明.md`](../../humanoid-a/electronics/guard-board/设计说明.md)：

| 脚号 | 名称 | B 面坐标 `(x, y)` mm | 模块侧连接与保护 |
|---:|---|---|---|
| 1 | `VBUS` | `(13.81, 8.73)` | `4.3–5.5 V` → `C1 0.47 µF`（`≤ 1.0 µF`）→ `D2 SMF6V0A` TVS → `D1 MBR0520LT1G` 防反灌肖特基 → `12 µF`（`≤ 47 µF`）→ `U1 LP2985-28DBVR`（`2.8 V`） |
| 2 | `DET` | `(11.27, 8.73)` | `Φ1.0 mm` 焊盘直接接 `GND`（`≤ 1 Ω`） |
| 3 | `SDA` | `(8.73, 8.73)` | 经 `D3 TPD4E05U06` ESD 接 `VL53L4CD SDA`（脚 9），`4.7 kΩ` 上拉至模块 `2.8 V`（满足主机 `3.3 V` CMOS `V_IH = 2.31 V` 且 `≤ 3.6 V`） |
| 4 | `SCL` | `(6.19, 8.73)` | 经 `D3 TPD4E05U06` ESD 接 `VL53L4CD SCL`（脚 10），`4.7 kΩ` 上拉至模块 `2.8 V` |
| 5 | `GND` | `(13.81, 11.27)` | 公共回流地（接 `AVSSVCSEL` / `GND1–4`） |
| 6 | `AUX1` | `(11.27, 11.27)` | **`IRQ`**：经 `100 Ω` 限流保护电阻（v2 §6.1 / `R-M3`）与 `D3` ESD 接 `VL53L4CD GPIO1`（脚 7，开漏低有效测距就绪中断） |
| 7 | `AUX2` | `(8.73, 11.27)` | `NC`（悬空；严禁 `ANALOG_IN`；`VL53L4CD XSHUT` 脚 5 由板内 `10 kΩ` 上拉至 `2.8 V`） |
| 8 | `ID` | `(6.19, 11.27)` | 仅接 `U2 DS28E07P+` 1-Wire IO + `D3` ESD（模块侧不上拉，由主机 `2.2 kΩ` 上拉） |

### 电流预算（全部为数据手册上限/保守设计值，未实测）

| 支路 | 典型值 | 最坏上限 | 依据与合规裕度 |
|---|---:|---:|---|
| `VL53L4CD` 连续测距 / VCSEL 脉冲峰值 | `22 mA` | `24 mA`（脉冲 `40 mA`） | ST `DS13812` Rev 8 表 14（见 `guard-board/设计说明.md`） |
| `LP2985-28` 静态 + `4.7 kΩ` 上拉 + `0603` LED + `DS28E07+` | `3.5 mA` | `6.5 mA` | 线性稳压由 `VBUS` 供入 |
| **清单声明额定稳态 / 峰值（`module.json`）** | — | **`40 mA` / `60 mA`** | 远低于 `R-C21` `700 mA`、`R-C22` `750 mA` 与 `R-M16` `200 mA` 上限 |

---

## 3. 1U 光学视窗 CAD、视场角避让计算与 PrusaSlicer `2.9.4` 零支撑切片

外壳由独立脚本 [`cad/tof_prox_1u.py`](cad/tof_prox_1u.py)（`manifold3d` + `trimesh`，零硬编码路径，确定性输出）生成，直接按**顶面朝下（`Z = 0.00 mm`）**导出为 [`stl/tof_prox_1u_shell.stl`](stl/tof_prox_1u_shell.stl)：

- **无盖板玻璃敞开式阶梯光窗（消除 940 nm 串扰）**：
  - `VL53L4CD`（`4.4 × 2.4 × 1.0 mm`）置于 `Z = 9.80 mm` 载板上，发射/接收光学顶面位于 **`Z_opt = 12.40 mm`**（距内顶面 `Z_ceil = 13.00 mm` 留 `0.60 mm` 气隙，距外顶面 `Z_top = 15.00 mm` 计 **`2.60 mm`**）。
  - 顶盖光窗采用等距偏置圆角喇叭口（内口 **`6.40 × 4.40 mm`** → 外口 **`9.00 × 7.00 mm`**，`r_out = r_in + 1.30 mm`），四周（含四个圆角）统一保持 **`33.0°`** 倾斜角（`< 45°` 零支撑）。
  - **视场角校验（从 `4.4 × 2.4 mm` 芯片外沿最保守起算）**：内口净半角 **`59.0°`**、外口净半角 **`41.5°`**（全锥 **`83.0°`**），远大于 `VL53L4CD` 名义 **`18°` 全视场角（`9°` 半角）** 及 **`≥ 25°` 半角安全裕度**，且在 `manifold3d` 中对 `25°` 半角排除光锥体做 3D 布尔求交确认 **`0.000000 mm³`** 零遮挡。**打印耗材建议选用哑光黑 PETG**，以抑制 940 nm 杂散光内壁反射（ST `AN5694` 建议）。

| 项目 | 实测 / 计算值 |
|---|---|
| STL 文件与拓扑 | [`stl/tof_prox_1u_shell.stl`](stl/tof_prox_1u_shell.stl)（`126,584 B`，单体水密 `bodies = 1`, `is_watertight = True`, `is_volume = True`, `2,530` 面，`0` 重复顶点面，`min_z = 0.00 mm`） |
| 尺寸与体积 | 打印件 **`20.00 × 20.00 × 13.40 mm`**（`V = 2.48 cm³`）；装配 `1.60 mm` 焊盘板后总外形 **`20.00 × 20.00 × 15.00 mm`**（标准 `1U`） |
| PrusaSlicer `2.9.4` 切片（哑光黑 PETG `1.27 g/cm³`，`0.2 mm` 层高，`0.4 mm` 喷嘴，`45°` 自动支撑检测） | **`3p / 20%` 螺旋**：**`3.08 g`**（**`0.00 g` 支撑**，`0` 支撑块），`26m 34s`<br>**`4p / 30%` 螺旋**：**`3.10 g`**（**`0.00 g` 支撑**，`0` 支撑块），`26m 29s` |
| 预估整机质量（`module.json`） | **`9.6 g`**（`3.08 g` PETG 壳 + `1.70 g` 2× N45 磁铁 + `~1.3 g` 1U PCB + `~0.9 g` VL53L4CD 载板与 5 针排针 + `~2.6 g` 器件/环氧胶估算） |
| `R-X10` / `R-X15` / `R-X17` / `R-X20` | `R-X20` 壳体缩进 **`1.60 mm ≥ 0.10 mm`**；2× `Φ6.30 mm` 磁铁 C 型托槽（`40.2°` 自承托斜撑，上 `S` 下 `N`）；板后定位销净空 **`8.20 mm`**（`+X` 侧壁 `42°` 尖拱让位深 `3.10 mm ≥ 3.00 mm`，上方实壁加强筋 `2.14 mm`）；`R-X17` 两处 `M3` 锁孔全畅通 |
| 3D 布尔干涉校验 | **`0.000000 mm³`**（外壳 vs 1U 焊盘板、2× N45 磁铁、`R-X15` `3 mm` 定位销保持区、`R-X17` `M3` 通道、`VL53L4CD` 载板+封装、**`25°` 半角光锥** 6 组全检） |

> **强磁安全警示（`14+` 成人工程打样专用 · `16 CFR Part 1262`）**：本模块使用的 2 枚 `R-X10` `Ø6 × 4 mm` N45 钕铁硼磁铁单片磁通指数估算约 **`625 kG²·mm²`**（超过美国 CPSC `16 CFR Part 1262` `50 kG²·mm²` 限值 `12×` 以上），存在严重儿童与宠物误吞内伤风险。本设计**仅限 `14+` 成人工程台架打样使用**，请远离儿童；若用于运动末端或面向公众/消费场景，应改用打印暂停全包埋封装（防止壳体破裂后磁铁脱落）或改用零磁铁机械锁扣（如 [`hardware/organ-compiler/`](../../organ-compiler/README.md) 的纯 3D 打印燕尾槽 + XY 柔性卡扣腕座）。

---

## 4. BOM 成本估算（[`bom.csv`](bom.csv)）

完整物料清单见 [`bom.csv`](bom.csv)（12 项，样机估算合计 **`¥44.0` / 颗**，其中 `VL53L4CD` 载板约 `¥18.0`、`DS28E07P+` 约 `¥9.0`、1U 沉金小板摊销 `¥6.0`、3D 打印哑光黑 PETG 耗材 `¥0.5`）。

---

## 5. 本地复现与校验命令

```bash
# 1) 仓库统一模板校验器（验证 module.json + 96 B EEPROM 打包）
python3 -B hardware/modules/_template/verify_module.py hardware/modules/tof-prox-1u

# 2) 纯标准库完整 CI 校验（verify_module + ident.py IRQ 标志位解码 + STL 水密/光锥 + BOM + 链接）
python3 -B hardware/modules/tof-prox-1u/verify_tof_prox.py

# 3) 附加确定性 STL 逐字节复现与 6 组 3D 布尔干涉（含 25° 光锥）核对
/opt/homebrew/bin/python3.12 -B hardware/modules/tof-prox-1u/verify_tof_prox.py --regen

# 4) 仓库级 diff-aware PR 门禁
python3 -B scripts/agent_pr_gate.py --base origin/main --run
```
