# RWC-H1A-BRINGUP-001 首机上电与装调指南（草案）

> **DRAFT — 设计阶段（2026-12 设计快照）：从未打印、从未制作物理样机、从未通电实测；全部 10 个 KiCad 10+ 原理图工程已通过 ERC、`TBD-PINOUT` 已清零，其中 `2/11`（`passive-id-board` 2 层 PoC + `port-board-a` 4 层 `1.6 mm` 2 oz PoC）已通过 `kicad-cli 10.0.9` DRC `0e/0w/0u`（均标 `UNFABRICATED PROTOTYPE — NOT YET BUILT`，`0` Gerber/`0` PnP），其余 `9/11` 块 `.kicad_pcb`（含 `port-board-b`）仍为未布线机械起点模板（0 走线/0 过孔/无 Gerber/无 PnP）；严禁在未完成第 2 阶段门禁前直接制板或通电。**

本手册提供 RWC-H1A（人形机器人 A 工程版）首台样机从 3D 打印试件校准、制板前硬门禁、分板限流上电、逐口联调到下地前物理边界验证的完整装调顺序。凡标注“未实测”或“首台实测”的项目均为设计计算值或软件仿真行为，必须以首机实测结果为准。

- **文档号**：RWC-H1A-BRINGUP-001（草案 0.5，2026-12-24）
- **适用前置文档**：[`RWC-H1A-STATUS-001`](RWC-H1A-STATUS-001_模块成熟度与待设计清单.md)、[`RWC-H1A-SENSE-001`](RWC-H1A-SENSE-001_避障与安全停机设计.md)、[`RWC-H1A-TRADEOFF-001`](RWC-H1A-TRADEOFF-001_手臂载荷与断电制动取舍.md)、[`RWC-H1A-POWER-001`](RWC-H1A-POWER-001_电池选型与整机功率预算.md)、[`RWC-H1A-CONVENTIONS-001`](RWC-H1A-CONVENTIONS-001_坐标系与正方向和线色规范.md)、[`../bench-stage0/`](../bench-stage0/README.md)（含 [`STAGE0A_SHOPPING_AND_TEST_PACK`](../bench-stage0/STAGE0A_SHOPPING_AND_TEST_PACK.md)）、[`../calib-jig/`](../calib-jig/README.md)、[`../bumper-ring/`](../bumper-ring/README.md)、[`../description/`](../description/README.md)、[`../electronics/README.md`](../electronics/README.md)、[`DFM-READINESS-001`](../electronics/DFM-READINESS-001.md)、[`RWC-H1A-HARNESS-001`](../electronics/RWC-H1A-HARNESS-001_针到针线束总表.md)、[`RWC-H1A-SC-001`](../../../software/humanoid-a/docs/RWC-H1A-SC-001_使用手册.md)、[`RWC-H1A-PR-001`](../../../software/humanoid-a/docs/RWC-H1A-PR-001_接口与通信协议.md)、[`../calc/calc-report.md`](../calc/calc-report.md)

---

## Stage 0 — 试印校准与来料复测（零大件浪费）

1. **先打 `K1` 打印校准套件（`RWC-H1A-04-500`）**：3 件零支撑同盘约 **`15.3 g` / `1.45 h`**（估价约 `¥1.15`，见 [`../bom/bom.md`](../bom/bom.md) 与 `../drawings/` 对应图纸）：
   - `04-501` 轴承规：验证 `6806-2RS` 轴承座配合目标 **`Φ30.00 ± 0.02 mm`**（微调切片 XY 孔径补偿直至手压顺滑无松旷）。
   - `04-502` 底孔试片：实测 8 孔热熔铜螺母底孔与自攻导向孔（含 M2/M2.5/M3 热熔螺母压入温度约 `230 °C`）。
   - `04-503` 指尖口测试座：先直立试打单件 `RWC-FT1` 硬指尖（`04-011` r2），做 **20–50 次**插拔并测拔出力（目标 **≥ 15 N**、检查根部是否发白/层间开裂）；软指尖（TPU 95A，`04-021`）倒刺拔出力未计算，首件必须实测 **≥ 10 N**。
2. **来料先行复测，再打 `W-SHIM`**：
   - **切勿打印全部 5 种 `W-SHIM`（`05-201..205`，`RWC-H1A-05-200`）**。先采购 **1 只** `Φ100` 全向轮实物，测绘实际轮宽 `W`（对应 `16–35 mm`，整机轮舱包络 `40 mm` / 两轮板 `38 mm`）、螺栓压紧宽 `W_seat` 与螺栓分布圆（`3 × M3 @ R10`）。
   - 仅打印匹配的 **1 种 `W-SHIM ×4`**，按 `S = 5.1 + t + W_seat` 选配标准 **`M3×40`** 或 **`M3×45`** 螺钉（`16 mm` 轮严禁用 `M3×35`，拧入深度仅 `2.9 mm`）。
3. **补齐待测紧固件孔位**：确认 [`../bom/hardware.csv`](../bom/hardware.csv) 当前仍余 **2 行 / 12 件**“待补”项：
   - `F24`（8 颗 `M2×8 PA`：敞口腔 `S2 ×4`、`S7 ×2`、`S8 ×2`，待对照 `ST3215` 官方 STEP 补孔）；
   - `F33`（4 颗 `M2×5 PA`：腕部 `OV2735` 摄像头每臂 2 颗，待先购 1 只实物核对板孔距并修腕法兰槽）。
4. **低成本零 PCB 单舵机前置台架（推荐先跑，[`../bench-stage0/`](../bench-stage0/README.md)）**：
   - 在投入任何自研 PCB 或整机 `~507 h` 打印前，直接按 **[`STAGE0A_SHOPPING_AND_TEST_PACK.md`](../bench-stage0/STAGE0A_SHOPPING_AND_TEST_PACK.md)**（**Stage-0A 估价约 `¥450`**）采购 1 只 `ST3215`/`STS3250` + USB-TTL 舵机板 + `12 V 5 A` 电源 + 先断后合 `ON-OFF-ON` `SPDT` 制动开关，打印免支撑 **`04-504` 舵机槽宽量规**（`7.21 g`，锁定切片补偿）与 **`05-401` 单关节落臂测试架**（`44.68 g`），按 10 分钟桌面刹车规程完成 **Stage 7.4** 的 `0x28=0 → 0x2A` 复电行为与 [`RWC-H1A-TRADEOFF-001`](RWC-H1A-TRADEOFF-001_手臂载荷与断电制动取舍.md) 的断电反拖摩擦 / 12 V 短接发电刹车实测，再将 240 fps 慢动作帧数与测力计读数填入 [`bench_log_template.json`](../bench-stage0/bench_log_template.json) 并运行 [`analyze_drop_test.py`](../bench-stage0/analyze_drop_test.py) 自动拟合输出 `B2 / B3` 判定（未打印/未实测）。
   - 手臂装调归零前，可一并打印 **`04-505`（`K2`）免支撑手臂机械归零夹具**（[`../calib-jig/README.md`](../calib-jig/README.md)，`39.2–43.5 g` PETG，`0.00 g` 支撑），配合 `4–5 × Φ4×30 mm` 销轴将肩/肘硬锁于 `0°`（综合 RSS 角误差 `0.407° < 0.50°`）并支持 `+90°` 屈肘复核，避免肉眼对零导致的 `24.5–49.0 mm` TCP 偏置（未打印/未实测）；各关节/轮系正方向与线色定义统一对照 [`RWC-H1A-CONVENTIONS-001`](RWC-H1A-CONVENTIONS-001_坐标系与正方向和线色规范.md)。
   - 无硬件时可先加载统一单一数据源 URDF / MuJoCo MJCF 模型（[`../description/`](../description/README.md)）完成运动学与控制预演。

---

## Stage 1 — 抬升装调架（底盘上电前必放）

1. **打印 `M1` 抬升维护支架（`RWC-H1A-05-300`，`05-301 ×4`）**：4 件同款可 2×2 单盘排入 `220 × 220 mm` 热床，零支撑合计 **`184.5 g` / `16.6 h`**（`4p / 30%` 螺旋填充，估价约 `¥13.8`）。
2. **上电前固定就位**：将 4 只 `M1` 垫于四个轮舱 `Φ60` 轴承座圆柱底部（水平桌面静态维护专用，光滑桌面建议底面贴薄硅胶防滑垫）。
3. **离地核对**：确认 4 只全向轮悬空 **`32.0 mm`**（后桥摆梁 `±2°` 晃动下仍 **≥ 26.8 mm**，距 `5 mm` 压脚 **≥ 22.8 mm**），满足 `rwc base-test --wheels-lifted` 安全离地要求。**未架起离地前严禁给底盘舵机上电。**

---

## Stage 2 — 制板前硬门禁（未过全部门禁严禁投板）

1. **运行统一工程、PCB 模板/布局、功率预算与 DFM 校验**：
   ```sh
   python3 -B hardware/humanoid-a/electronics/verify_all.py
   python3 -B hardware/humanoid-a/electronics/verify_pcb_templates.py
   python3 -B hardware/humanoid-a/electronics/pcb_placement_check.py --check
   python3 -B hardware/humanoid-a/electronics/check_dfm_bom.py --check
   python3 -B hardware/humanoid-a/calc/power_budget.py --check
   python3 -B hardware/humanoid-a/description/verify_conventions.py --check
   ```
   确认全部 **10/10 工程原理图 + 22 页 PDF PASS**、`2/11`（`passive-id-board` 2L + `port-board-a` 4L 2 oz）确定性布线 PoC 布局/网表连通 PASS（`UNFABRICATED PROTOTYPE — NOT YET BUILT`，`0` Gerber/PnP）+ `9/11` 未布线机械起点 `.kicad_pcb` 模板 PASS、`10/10` DFM/BOM 审计开放项见 [`DFM-READINESS-001`](../electronics/DFM-READINESS-001.md)（投板前须清零 `part-not-selected`、`provisional-mech-interface`、缺封装、`XT30` 跨压防呆与 `LCSC` 料号；`--strict-fab` 在未布线前强制阻断）、整机电池与四轨功率预算 [`RWC-H1A-POWER-001`](RWC-H1A-POWER-001_电池选型与整机功率预算.md) 校验 PASS、坐标系与线色 `18/18` 跨源一致、以及 `HARNESS-001` 覆盖 `cables.csv` 全部 `41/41` 有效线束。
2. **复核引脚**：`TBD-PINOUT` 占位已于 2026-12-18 全部清零；制板前由另一个人对照原厂 PDF 数据手册再核一遍引脚与封装（重点核对 `TPS25982` 24 脚、`USB2514B` 36 脚散热焊盘、`NAU7802`、`TCA9534`、`DS28E07` 封装、`LSM6DSLTR` 与 `V1` 控制板各料号）。
3. **完成 PCB**：全部 10 个工程的 `kicad-cli sch erc --severity-all` 已为零错误，改动后重跑仍须为零；完成 2/4 层 PCB 布线、DRC、Gerber、钻孔与 PnP 坐标输出。
4. **清零 `HARNESS-001` 第 4 节全部 13 项已知缺口**（见 [`HARNESS-001`](../electronics/RWC-H1A-HARNESS-001_针到针线束总表.md)）：重点包括补录 `W25b`、`hand-v1` 内部 4 根线束与 MCU 固件、`passive-id-board` 飞线或改 `B1 UB2` 直贴、将 3× `USB2514B` 计入主 BOM、冻结 `hand-p1`/`hand-v1` 板外形与固定螺钉、以及将 `base-board-a` `C1`（`100u/25V`）由无极性 `Device:C` 改为极性电容符号。
5. **冻结前拍板 `TRADEOFF-001`、`STATUS-001` 冲突与防撞/确认键机械包**：
   ```sh
   python3 -B hardware/humanoid-a/calc/arm_tradeoff.py --check
   python3 -B hardware/humanoid-a/calc/status_conflicts.py --check
   python3 -B hardware/humanoid-a/bumper-ring/verify_bumper.py
   ```
   投板前须按 [`RWC-H1A-TRADEOFF-001`](RWC-H1A-TRADEOFF-001_手臂载荷与断电制动取舍.md) 拍板 4 项跨文档冲突（`s1` 行程、`T1` 笔尖 ESD/限流电阻、散热电流与风扇标配、`A1+A2` vs 持续 `≤ 40 g` 口径），并核定 [`../bumper-ring/`](../bumper-ring/README.md) 中 `Omron D2F-01F` 四象限防撞圈（`+10 mm` 包络外扩决策）及 `05-412` 背部确认键与 RGB 灯环护圈（对齐 `core-board-h J8`/`W09b`）。

---

## Stage 3 — 首块优先试制：`port-boards-ab`（1 对）

在整机投板前，**最高优先级**先试制 1 对 [`port-boards-ab`](../electronics/port-boards-ab/设计说明.md)（A 面 4 层 2 oz 沉金口板 + B 面三件套：信号焊盘板、2 oz 电源焊盘板、0.4 mm 凸边板）：

1. 装配 `PA1` 弹簧顶针、`P07` 常闭预断微动开关、`P08` 铜靶与磁铁，实测机械吸合对中、无卡滞。
2. 用示波器与万用表实测插拔过程：**预断开关先于主电源针断开、后于主电源针闭合**；验证悬空止位柱与相邻触点绝缘。
3. 通入 **`8 A` 持续直流负载**，热像仪/热电偶监测接触压降与温升（验证 2 针 `12 V` + 3 针 `GND` 并联裕量）。
4. 注入单线 **`1 Mbps` 半双工 TTL** 与 **USB 2.0** 信号，示波器核对波形振铃与眼图；确认 6 V 级 ESD 对 12 V 短接故障的处理方案。

---

## Stage 4 — 电源板限流上电（严禁先接电池！）

依据 [`power-board/设计说明.md`](../electronics/power-board/设计说明.md)，首次通电**必须使用台式可调限流电源**（建议设定 **`11.5 V`、限流 `0.5 A`** 接 `J1`，空载不接核心板与树莓派 5）：

1. **反接测试**：先以低电压小限流（如 `5 V / 50 mA`）验证 `Q1` 防反接 P-MOSFET 截止无电流，再恢复正接并升至 `11.5 V`。
2. **基础检查**：核对 `F1`（`30 A`）与输入静态电流，测量 `VBAT_PRE`、`+5V_PI`（`J6`）、`+5V_CORE`（`J8`）均稳定在 `5.0 V ± 2%`。
3. **急停两组触点与 `ESTOP_OK` 逻辑**（先给 `J7.1` 供 `3.3 V`，`J9.1` 接 `100 kΩ` 下拉模拟核心板；`ESTOP_OK` 高 = 松开，低 = 按下或断线）：
   - 松开（`J3.1–2` 与 `J3.3–4` 都闭合）：`+12V_SW`（`J5`）导通至 `11.5 V`，`J9.1`（`ESTOP_OK`）≈ **`3.00 V`**。
   - 拍下急停或拔掉 `W03`：`Q3` 切断 `J5` `+12V_SW`（经 `R6` 泄放，空载约 1 s 内降到 `2.8 V` 以下），`J9.1` 变为 `0 V`；**同时 `J9.2`（`VBAT_IN`）必须仍保持电池电压在线**（避免误报低电）。
   - 只断开 `J3.3–4`：`+12V_SW` 仍在，`J9.1` = `0 V`。只断开 `J3.1–2`：`+12V_SW` 断开，`J9.1` 仍 ≈ `3.00 V`。两条路应互不影响。
   - 按下时短接 `J3.1` 与 `J3.4`：`+12V_SW` 仍在，但 `J9.1` 必须为 `0 V`（`Q4` 栅极约 `0.56 V`，不得超过 `0.7 V`）。测完拆掉短接线。
   - 带载关断：`+12V_SW` 接假负载，用示波器看 `Q3`。按下后电流应在 `0.4 ms` 内降到 1%；松开时充电尖峰不超过 `30 A`，`+5V_PI` 不掉电。
   - 断开 `W07` 或 `W07b`：核心侧读到低电平，即“按下”，4 个端口不得上电。
4. **互连前强防呆与电池选型核对**：**在接插 `W05`（`12 V`，`J5 → 核心板 J1`）、`W06`（`5 V`，`J6 → Pi 5`）、`W06b`（`5 V`，`J8 → 核心板 J6`）前，逐根万用表复测极性与电压并做好醒目色标防呆**——现行草案三者均为 `XT30`，误将 `12 V` 插入 `5 V` 口会立即损坏后级！电池选型与限流要求详见 **[`RWC-H1A-POWER-001`](RWC-H1A-POWER-001_电池选型与整机功率预算.md)**：推荐主选 **`P1_3S2P_21700`**（`10.8 V / 10.0 Ah / 108 Wh`，`≥ 25 A/节` 动力电芯 + `3S 30 A` BMS，直接适配现行抽屉），配合已写入 `h-core` 固件与 `rwc-pilot` 的 `INA219` **`15 A` 持续（`5 s` / `50%` 降额 / `13 A` 恢复）与 `25 A` 瞬时（立即 `overcurrent` 停机 / `< 20 A` 恢复）双层软件电流守卫**（防 `9.9 V` 低电下 `VBAT_5V_IN` 跌破 `8.51 V` UVLO 致 Pi 5 掉电，仅主机仿真测试通过，首机须实测压降），正式改版须将 `W05/J5` 升级为 **`XT60`** 以机械根除 `12 V / 5 V` 混插并标配 `J10` 排气扇。确认无误后再接入电池包（`W01`）。

---

## Stage 5 — 核心板 H 限流上电

依据 [`core-board-h/设计说明.md`](../electronics/core-board-h/设计说明.md)，先由台式电源限流供 `5 V`（`J6`，限流 `0.5 A`）与 `12 V`（`J1`，限流 `0.5 A`），暂不接任何外设模块：

1. **上电默认安全态**：烧录 ESP-IDF 固件前先确认 **`GPIO2`（`LATCH_RST`）与 `GPIO48`（`SYS_ARM`）下拉为低**，4 个端口的 `5 V` 与 `12 V` 输出均为 `0 V`。
2. **原生 USB 与管理口**：插入 `W08b`（`J5` USB-C），确认树莓派端枚举出 `/dev/rwc-core`（产品名 `RWC H Core`）且 `VBUS` 未倒灌核心 `+5V`；核对 `J3`（`W09`）UART0 交叉接线与启动日志，`TCA9535`（`0x21`）与 `TCA9546A`（`0x70`）I²C 应答正常。
3. **示波器验证 `DET` 硬件锁存**（用 1 对 `port-boards-ab` 测试）：
   - 带模块冷启动 100 次，未发 `LATCH_RST` 脉冲前各口 `0` 次误上电；
   - 拔出或断开预断开关，测 `DET`/`PREBREAK` 到 `5 V`/`12 V` 关断延迟，并验证 **未发 `LATCH_RST` 前重新插回仍保持断电**；
   - 验证 `U52` 跨口隔离：一故障口掉电后，另一正常口触发 `LATCH_RST` 不得误复归故障口。
4. **`1-Wire` 分片占线实测**：逻辑分析仪/示波器核对单线分片状态机在真实 ESP32-S3 + `DS28E07` 上跨 `10 ms` 节拍保持高电平空闲稳定，单拍占线 **≤ 8.96 ms**（`< 15 ms` 上限）。
5. **主 I²C `INA219`（`0x45`）**：经 `W07`（`J2 ↔ 电源板 J7`）用 I²C 扫描确认 `0x45` 应答；固件已按 10 Hz 轮询它（`hal_esp32.cpp` 的 `read_power_ina219`）并驱动 `15 A / 25 A` 电流守卫（`power_derated` / `overcurrent`），`rwc status` 里出现 `battery_current_ma` 就是通了，再拿钳形表校核读数并确认正常工况不误触发。

---

## Stage 6 — 各模块子板逐口联调（每次只接 1 口，逐步放开限流）

每接入一个子板前，先确认其 `DS28E07` 已烧录对应清单的 96 B 身份记录且对应 B 面口板 `UB2` 保持 **`DNP`**：

1. **颈口 → [`head-board`](../electronics/head-board/设计说明.md)（`W11` + `W20`）**：
   - 验证 `S7`（偏航，ID 7）与 `S8`（俯仰，ID 8）总线通信（注意非 `S6/S7`）；
   - 验证 `USB2514B` `DN1` 固定接头部 `OV2735`（匹配 `/dev/rwc-cam-head`），`DN2` 接外购成品面部屏 `ESP32-S3-Touch-LCD-2.8`（`/dev/rwc-face`），`DN3` 接外购微雪 `USB TO AUDIO` 声卡；
   - **必测项**：满亮背光 + 喇叭最大音量下测颈口 `5 V` 峰值电流（预算 `900/1100 mA` 逼近 `1.2 A` `TPS2557` 限流）。
2. **左右肩口 → [`arm-board`](../electronics/arm-board/设计说明.md)（`W13` + `W30`）**：
   - 验证 `TCA9534`（`0x20`，配置 `0xEE`、上电复位经 `R17 100 kΩ` 下拉保持 `P4` 断开）、`DN1` 固定接腕部 `OV2735`、示教键（`J4`/`W38`）20 Hz 读回；
   - 接入 `T1`/`G1`（`passive-id-board`）到腕口时，实测固件 `wrist_needs_12v()`（`core.cpp:75,960,1171,1248`）保持腕口 `12 V`（`P4`）断开、仅开 `5 V`（`P0`），**且组装时仍对插头 B 面 `B2` `12 V` 焊盘做物理绝缘**。
3. **腰口 → [`base-board-a`](../electronics/base-board-a/设计说明.md)（`W12` + `W50`）**（确认整机已架在 `M1` 上悬空！）：
   - 验证 `W51`/`W52` 4 路星形并联单线 `1 Mbps` TTL 接通 `S11–S14`（轮模式），确认固件上电对 `0x21`（`MODE`）执行 **`0x37=0` 解锁 → 写 `1` → `0x37=1` 上锁 → 读回核对**（失败则口置 `fault` 不上力）；
   - 验证底盘 I²C IMU（`0x6A`，`WHO_AM_I ∈ {0x6A, 0x6C, 0x69}`，`0x10 = 0x40`）读数与 `> 5°` 告警 / `> 6°` 停机动作。
4. **腕口 → [`hand-p1-board`](../electronics/hand-p1-board/设计说明.md)（`W40`）**：
   - 验证 `S6` 夹爪舵机 `0x10`（`MAX_TORQUE`）EEPROM 上限锁定 `≤ 150`（15%）；
   - 验证 `NAU7802`（`0x2A`）接 **2 kg 称重梁**（严禁 1 kg）的初始化、内部偏移校准与 24 位零点噪声；换装软指尖后执行 `rwc fingertip ... finray` 并用测力计验证 **`8 N` 软指限力**生效。
5. **选配腕口 → [`hand-v1-board`](../electronics/hand-v1-board/设计说明.md)**（待 V1 固件入库后）：
   - 验证 I²C `0x40` `500 ms` 看门狗、`INA219` `0x45` 仅测 370 泵电流（`900 mA` 断电）与泵体 NTC `60 °C` 停机；
   - **失效安全必测**：满真空吸附状态下分别触发软件 `STOP`（`0x05=0x02`）、MCU 复位、拔掉通信线（看门狗超时）与拍下急停，确认**常开电磁阀在全部场景下立即失电通大气泄压**。

---

## Stage 7 — 软件自检与离地试转

在树莓派 5（或主机开发机）依次执行以下软件检查（全部未连接实物时也可先在仿真端跑通）：

1. **离线自检（不联网、不碰硬件）**：
   ```sh
   cd software/humanoid-a
   python3 -B -m rwc_h1a.cli doctor
   ```
   核对 Python 版本、零第三方依赖、`7/7` 清单摘要、`BASE_R = 194.0 mm` 三端一致性及内存安全烟测全部 `PASS`。
2. **USB 端口映射核对**：运行 [`software/humanoid-a/deploy/probe-usb.sh`](../../../software/humanoid-a/deploy/probe-usb.sh)，确认 `DN1–DN4` 对应的 `/dev/rwc-core`、`/dev/rwc-face`、`/dev/rwc-cam-head`、`/dev/rwc-cam-left`、`/dev/rwc-cam-right` 路径与 `99-rwc.rules` 一致。
3. **底盘抬升点动自检**（确认整机稳固架在 `M1` 支架上、四轮悬空 ≥ 20 mm）：
   ```sh
   python3 -B -m rwc_h1a.cli base-test --wheels-lifted --dry-run
   ```
   先干跑核对 6 步运动学序列（含 `BASE_R = 194.0 mm` 方向与限速钳位），再去掉 `--dry-run` 接真机逐轮/全向低速实转，核对各轮转向与急停响应。
   底盘装了感知系统时，命令会先开 60 秒检修模式，10 秒内按一下背部确认键（要 operator 令牌）；不按就退出，轮子不转。
   轮子慢转时拔掉一只轮舵机的信号线：核心板应在约 0.3 s 内切掉腰口的电，四轮都停。
4. **舵机掉线、到位与复电检查**（手臂下方留空，手离开活动范围；规则和常量见 [`RWC-H1A-PR-001`](../../../software/humanoid-a/docs/RWC-H1A-PR-001_接口与通信协议.md) 第 9.4 节）：
   - **到位容差**：手臂空载和持 150 g（每次伸出不超过 5 s）各走一遍常用姿态，记下每个关节停稳后的目标与实测之差。`ARRIVE_TOL` 建议取最大差的 1.5 倍（现在 5° 是估计）；夹爪同样量 `OPEN_TOL`（现在 3 mm）。
   - **掉线**：手臂静止时拔掉 `S3` 的信号线，应在约 0.3 s 内收到 `servo_lost`，此后动作回 `E_BUS`；插回后收到 `servo_back`，手臂不跳。
   - **松插头**：手臂抬到水平、不动，拔掉 `S2`→`S3` 之间的菊花链插头（后面几只一起断电垂下），再插回：手臂应停在垂下的位置，不弹回水平。
   - **舵机会不会自己上力**（单只在台架上做，手里不夹东西）：力矩开关 `0x28` 写 0 后，只写一次目标位置 `0x2A`，再读 `0x28`。应该还是 0。若变成 1，说明舵机收到目标就会自己上力，那么它在动作途中重启时固件看不出来，要改固件的判断办法，先别往下做。
   - **被挡住**：慢速动作时用泡沫挡住前臂，应在落后规划约 8° + 0.2 s × 角速度时整条臂停下，回 `E_BLOCKED`，并松到当前位置不再顶；差得不到 8° 的，走完后回 `E_TIMEOUT`“没到位”。空载和持 150 g 各记一次跟随误差：正常动作的误差若接近 8°，`TOUCH_DEG` 要放大，否则会误停。
   - **急停复电**：手臂抬到水平，拍急停（会垂下），旋开、`rwc resume`、按确认键：应停在垂下的位置上力，不弹回。记下舵机从上电到应答的时间，用来定 `SERVO_BOOT_MS`（现在 1 s 是估计）。
   - **起步跌压**：示波器看两臂加底盘同时起步时 `+12V` 的最低点和持续时间；低于 `9.0 V` 超过 0.2 s 就会保护停止，说明电芯或线束不够。
5. **避障、防跌落、碰撞停车**（底盘装了 `guard-board` 才做；规则见 [`RWC-H1A-PR-001`](../../../software/humanoid-a/docs/RWC-H1A-PR-001_接口与通信协议.md) 第 9.5–9.7 节。人站在侧面，手放在急停上，先用 60 mm/s，再逐步加到 120 mm/s）：
   - **状态**：上电约 3 s 后 `rwc status` 的 `base.sensing` 应从 `starting` 变成 `ok`。拔掉一只边沿传感器：应在 0.2 s 左右变成 `fault`，开着车就停，发 `guard_lost`；`warnings` 写的是第几只，和拔的那只对上。
   - **防撞圈**：四段各压一次，再各拔一次插头，都应报碰到，报的那一边和实际对上。行进中撞软泡沫，记下从碰到到停住走了多远。
   - **防跌落**：先把机器人架在 `M1` 上，用纸板当地面，一只一只抽掉，核对 `edge` 事件说的方向。再在一块至少 1 m 见方、高 20–30 mm 的平台上慢速开向边沿，平台外铺软垫，人扶着机器人：每个方向都要在轮子离开边沿之前停住，之后只能往回退。
   - **测距**：对着纸箱、黑布、透明亚克力板、桌腿、桌沿各开 5 次，记下停住时还剩多远。黑布和透明板看不见是预料之中的，要由防撞圈接住。
   - **急停两条路**：按下急停，看 `core.estop_fault` 没有出现；断电短接触点 1（`J3.1–2`）再上电，按下急停：应当立刻停，3 s 后报 `estop_fault`（12 V 没断）。改成短接触点 2（`J3.3–4`）：12 V 掉下去以后停下并报 `estop_fault`（检测线说没按）。两种情况 `resume` 都要被拒。测完断电拆掉短接线，再完整地按一次、旋开一次，故障应当清除。
6. **可选 Rust 离线仿真与串口诊断 CLI（[`software/rust-pilot/`](../../../software/rust-pilot/README.md)）**：
   - 可从源码编译、直接下载四平台预编译预发布版（[`rust-pilot-v0.3.0`](https://github.com/brianzhibo-design/RealWorldClaw/releases/tag/rust-pilot-v0.3.0)，含 macOS arm64 / Linux x86_64 / Linux aarch64 Pi 5 / Windows x86_64 压缩包、`SHA256SUMS` 与 `release.json`），或使用一键校验安装脚本 [`install.sh`](../../../software/rust-pilot/scripts/install.sh) / [`install.ps1`](../../../software/rust-pilot/scripts/install.ps1)；**注意**：四平台 `v0.3.0` 预编译包均**未启用 `--features serial`**（仅虚拟总线验证与主机仿真）；`--profile so101` 仅用于 6 自由度虚拟飞特 `STS3215` 总线台架验证（交互状态/GUI 仍显示 `RWC-H1A`，MCP 仍暴露 H1A 底盘/头部工具），另含 `15 A / 25 A` 总线电流守卫、UDP 桥接、OpenPI WebSocket、MCAP + Foxglove WS、`ControlLease` / `SafetyRamp` 安全加固与 LeRobot v3.0 导出（独立 `dora-rs` / ROS 2 桥接包见 [`software/bridges/`](../../../software/bridges/README.md)）。
   - 无实物时可在宿主机零硬件跑通整套离线诊断与仿真烟测：`rwc-pilot --doctor --json`、`--sim-feetech-bench --json`、`--profile so101 --sim-so101-bench --json`、`--sim-calibrate-bench --json`、`--sim-policy-loopback --json`、`--sim-replay-check --json`（含 `--inspect-rwcrec` / `--export-jsonl`）、`--sim-bridge-loopback --json`、`--sim-openpi-loopback --policy-protocol openpi-ws --json`、`--sim-mcap-check --json`（含 `--export-mcap`）、`--sim-safety-bench --json` 以及 `--headless --sim` / `--bench` / `--mcp`；
   - 后续接真实串口做诊断与装调时，必须从源码加 `--features serial` 编译，当前实机串口能力**仅支持 `--find-port`（串口差集定位）、`--gen-id-blob`（生成 128 B `DS28E07` 镜像）、只读总线扫描/寄存器读取与 `--setup-motors` 舵机 ID 设置（须显式传 `--mode hardware-armed --feetech-port <DEV>`）**——**真机舵机运动与实机录制仍在开发中**，切勿拿 `v0.3.0` 预编译包直接驱动真实 SO-101 机械臂（**全部目前仅在宿主机与虚拟总线测通，尚未连接真实舵机、称重梁、SO-101 机械臂或核心板实测**）。手臂机械零位装调步骤见 [`../calib-jig/README.md`](../calib-jig/README.md) 与 [`RWC-H1A-CONVENTIONS-001`](RWC-H1A-CONVENTIONS-001_坐标系与正方向和线色规范.md)。

---

## Stage 8 — 下地运行前必测物理边界（未验证前禁止越界）

| 边界项 | 设计计算值 / 风险（未实测） | 首机下地前必做验证与限制 |
|---|---|---|
| **躯干机内温升** | 烟囱自然对流峰值 `46.0–49.8 W` 下半堵达 **`73.5–76.2 °C`**，逼近/进入 PETG `Tg`（`70–80 °C`） | 贴热电偶实测电源板与躯干腔峰值温度；超 `60 °C` 即启用 `power-board J10` 加装后背排气风扇或散热片 |
| **坡道自溜风险** | 按 `c_rr = 0.04` 不计齿轮阻尼，断电临界自溜坡度 **`2.29°`**（`5°` 坡加速度 `0.464 m/s²`） | 实测 `ST3215` 断电反拖力矩前，**严禁在任何坡道停放或运行** |
| **过坎高度上限** | 最低离地 `18.8 mm`，留 `3 mm` 余量最大过坎 **`15.8 mm`** | **不能越过 `20 mm` 门槛**；运行区域须保持平整无高坎 |
| **手臂与 `G1` 负载** | `G1` 持续挂载建议 **`≤ 150 g`**（`300 g` 水平直伸 `S1` 达 `1.60–1.69×` 额定，仅限短时）；`P1` 直臂 `S2 = −70°` 持 `300 g` **超 `ST3215` 堵转** | 严禁直臂 `S2 = −70°` 持重外展；`G1` 锁紧**必须使用 `Φ16–18` 螺钉头或加装 `1/4″` 平垫圈**（勿用无垫 `Φ12` 小头猛拧） |
| **急停复电浪涌** | `core.cpp` 已改为逐口错峰复电（每口 `5 V` → `20 ms` → `12 V` → `20 ms`，再到下一口），浪涌大小仍未实测 | 满挂全部模块执行急停 → `rwc resume` → 按确认键，用示波器实测总输入浪涌不误触发 `F1`/`F4` 或 `TPS25982` |
| **供电与线束热余量** | 单臂+P1 峰值 `10.5 A` > 肩口 `8 A` eFuse；4 口和 `32 A` > `F1`/`F4` `30 A`；`W31` 单根 `26 AWG`/`PH2.0` 承 `S1–S5` | 实测臂手联动电流、线束与 `PH2.0` 端子温升及 `W51`/`W52` 末端压降 |

---

## 附录 — 首机上电与装调核对清单

- [ ] **Stage 0**：已打印 `K1`（`04-500`）并通过 `6806-2RS` `Φ30.00 ± 0.02 mm`、热熔孔、`RWC-FT1`（硬 ≥ 15 N / 软 ≥ 10 N）复核
- [ ] **Stage 0**：已购 1 只全向轮实测宽与孔距，仅打印匹配 1 种 `W-SHIM ×4` 并配 `M3×40/45`；已复核 `F24`/`F33` 实物孔距
- [ ] **Stage 1**：已打印 `M1`（`05-300`）×4 并将底盘稳固架高（四轮离地 `32 mm`、`±2°` 仍 `≥ 26.8 mm`）
- [ ] **Stage 2**：`verify_all.py` `10/10 PASS`、`pcb_placement_check.py --check` 与 `power_budget.py --check` PASS、引脚已由第二人对照 PDF 复核、KiCad 10+ ERC 重跑仍为零、PCB/Gerber/PnP 与 `HARNESS-001` 13 项缺口已闭环
- [ ] **Stage 3**：1 对 `port-boards-ab` 试制完成，预断时序、`8 A` 温升与 `1 Mbps` TTL / USB 波形通过
- [ ] **Stage 4**：台式限流电源验证 `power-board` 防反接、急停切断 `+12V_SW`、`VBAT_IN` 保持、`ESTOP_OK`：松开 ≈ `3.00 V`、按下或断线 `0 V`；已完成 `W05`（`12 V`，正式版升 `XT60`）vs `W06`/`W06b`（`5 V` `XT30`）防混插核对，并核实 `RWC-H1A-POWER-001` `P1_3S2P_21700` 电芯、`15 A / 25 A` 固件电流守卫实测压降与 `J10` 排气扇配置
- [ ] **Stage 5**：限流验证 `core-board-h` 默认全口断电、`DET` 硬件锁存（100 次冷启动 0 误上电 + 跨口隔离）、`1-Wire` 分片 `≤ 8.96 ms`、`/dev/rwc-core` 与 `INA219` `0x45` 应答
- [ ] **Stage 6**：逐口联调 `head-board`、`arm-board`（含 `T1`/`G1` 腕口 `12 V` 断开与 `B2` 焊盘绝缘）、`base-board-a`（`MODE=1` 解锁回读 + IMU `0x6A`）、`hand-p1-board`（2 kg 称重梁 + `8 N` 软指限力）与选配 `hand-v1-board`（常开阀断电泄压）
- [ ] **Stage 7**：`rwc doctor` 全绿、`deploy/probe-usb.sh` 核对 `DN1–DN4`、`rwc base-test --wheels-lifted` 干跑及离地实转正常；舵机掉线、被挡住、急停复电不弹回、起步跌压四项已测，避障、防跌落、防撞圈和急停两条路已测（没装感知系统的写明没装），`ARRIVE_TOL`、`OPEN_TOL`、`SERVO_BOOT_MS` 已按实测改
- [ ] **Stage 8**：已完成躯干热电偶温升、断电反拖力矩、`rearm_ports()` 复电浪涌实测，并确认遵守 `15.8 mm` 过坎、平地运行与 `G1 ≤ 150 g` / `Φ16–18` 螺钉头限制

### 参考文档

- 模块成熟度、避障安全、坐标系约定、电池功率预算与手臂/制动取舍：[`RWC-H1A-STATUS-001`](RWC-H1A-STATUS-001_模块成熟度与待设计清单.md)、[`RWC-H1A-SENSE-001`](RWC-H1A-SENSE-001_避障与安全停机设计.md)、[`RWC-H1A-TRADEOFF-001`](RWC-H1A-TRADEOFF-001_手臂载荷与断电制动取舍.md)、[`RWC-H1A-POWER-001`](RWC-H1A-POWER-001_电池选型与整机功率预算.md)、[`RWC-H1A-CONVENTIONS-001`](RWC-H1A-CONVENTIONS-001_坐标系与正方向和线色规范.md)
- 零 PCB 单舵机台架（含 Stage-0A 采购与 10 分钟刹车实测包）、手臂归零夹具、防撞圈/确认键与 URDF/MuJoCo Menagerie 模型：[`../bench-stage0/README.md`](../bench-stage0/README.md)、[`../bench-stage0/STAGE0A_SHOPPING_AND_TEST_PACK.md`](../bench-stage0/STAGE0A_SHOPPING_AND_TEST_PACK.md)、[`../bench-stage0/analyze_drop_test.py`](../bench-stage0/analyze_drop_test.py)、[`../calib-jig/README.md`](../calib-jig/README.md)、[`../bumper-ring/README.md`](../bumper-ring/README.md)、[`../description/README.md`](../description/README.md)
- 自研电路板总索引、代码先行布局校验与 DFM 投板前自检：[`../electronics/README.md`](../electronics/README.md)、[`../electronics/pcb_placement_check.py`](../electronics/pcb_placement_check.py)、[`../electronics/DFM-READINESS-001.md`](../electronics/DFM-READINESS-001.md)
- 针到针线束总表：[`../electronics/RWC-H1A-HARNESS-001_针到针线束总表.md`](../electronics/RWC-H1A-HARNESS-001_针到针线束总表.md)
- 物料清单与线束表：[`../bom/bom.md`](../bom/bom.md)、[`../bom/cables.csv`](../bom/cables.csv)、[`../bom/hardware.csv`](../bom/hardware.csv)
- 工程计算书与核查脚本：[`../calc/calc-report.md`](../calc/calc-report.md)、[`../calc/arm_tradeoff.py`](../calc/arm_tradeoff.py)、[`../calc/power_budget.py`](../calc/power_budget.py)、[`../calc/status_conflicts.py`](../calc/status_conflicts.py)
- 软件使用与协议手册：[`RWC-H1A-SC-001`](../../../software/humanoid-a/docs/RWC-H1A-SC-001_使用手册.md)、[`RWC-H1A-PR-001`](../../../software/humanoid-a/docs/RWC-H1A-PR-001_接口与通信协议.md)、[`RWC-H1A-FH-001`](../../../software/humanoid-a/docs/RWC-H1A-FH-001_可换面部与手部.md)、[`software/humanoid-a/README.md`](../../../software/humanoid-a/README.md)
- 可选 Rust 控制栈与独立 `dora-rs` / ROS 2 桥接包：[`software/rust-pilot/README.md`](../../../software/rust-pilot/README.md)、[`software/bridges/README.md`](../../../software/bridges/README.md)
