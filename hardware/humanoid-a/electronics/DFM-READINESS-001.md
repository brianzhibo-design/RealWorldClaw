# RWC-H1A 电路板 DFM 与投板前就绪度核查清单（`DFM-READINESS-001`）

> **SCHEMATIC ONLY — NOT FOR FABRICATION / 严禁直接投板制造或通电**
> 本目录全部 **10/10 个 KiCad 10 工程**均已清零 `TBD-PINOUT` 并通过实机 `kicad-cli 10.0.9` ERC（`0 errors, 0 warnings`），但**目前全部处于未布线原理图阶段（`0/10` 具备可制造 Gerber / 钻孔 / 贴片坐标 CPL / LCSC 料号表）**。**严禁直接下单制板、贴片或通电。**
>
> 本文全部定量统计由纯标准库脚本 [`check_dfm_bom.py`](check_dfm_bom.py) 实时解析 10 个工程的 `exports/bom-draft.csv` 与 `exports/pinout.csv` 生成。

---

## 1. 10/10 电路板 DFM 与 BOM 就绪度总表

实时核查汇总（`check_dfm_bom.py`）：**`10/10` 板** | **`457` 行 BOM / `928` 件**（含 **`18` 行 `DNP`**）| **`3,404` 行 Pinout** | **`0 / 0 TBD-PINOUT`** | **`0/10` LCSC 料号列就绪** | **`0/10` 可投板**。

| 工程目录 | BOM 行 / 件 | `DNP` 行 | 铜厚 / 表面处理要求 | 缺封装 | 未选型 | 临时机械封装 | 特殊封装项 | LCSC 列 | 可投板 |
|---|---:|---:|---|---:|---:|---:|---:|---|---|
| [`core-board-h/`](core-board-h/README.md) | `74 / 420` | `0` | **4L ≥ 2 oz**（4×8 A eFuse + 30 A 母线） | `0` | `0` | `0` | `2`（`TPS259824`×4、`USB2514B`） | 未补 | 否（未布线） |
| [`power-board/`](power-board/README.md) | `71 / 98` | `1` | **2/4L ≥ 2 oz**（30 A `SQJ409EP` + 双 8 A 降压） | `0` | `0` | `0` | `4`（`SQJ409EP`×3、`TPS568230`×2） | 未补 | 否（未布线） |
| [`port-boards-ab/`](port-boards-ab/README.md) | `15 / 21` | `2` | **A 面 4L 2 oz 沉金 + B 面电源 1.6 mm 2 oz 沉金** | `0` | `0` | **`2`**（`PA1`, `PB1`） | `2`（临时 15 针封装） | 未补 | **否（首板最高优先级）** |
| [`arm-board/`](arm-board/README.md) | `69 / 99` | `3` | **2/4L ≥ 2 oz**（8 A 肩口 + 4 A 腕口） | `0` | `0` | `0` | `2`（`TPS259824`、`USB2514B`） | 未补 | 否（未布线） |
| [`head-board/`](head-board/README.md) | `41 / 50` | `5` | 2L 1 oz 常规 | `0` | `0` | `0` | `1`（`USB2514B`） | 未补 | 否（未布线） |
| [`base-board-a/`](base-board-a/README.md) | `28 / 30` | `2` | **2/4L ≥ 2 oz**（8 A 四轮星形总线） | `0` | `0` | `0` | `1`（`LSM6DSLTR` LGA-14） | 未补 | 否（未布线） |
| [`hand-p1-board/`](hand-p1-board/README.md) | `29 / 34` | `0` | 2L 1 oz 常规 | `0` | `0` | `0` | `0` | 未补 | 否（未布线） |
| [`hand-v1-board/`](hand-v1-board/README.md) | `41 / 47` | `0` | 2L 1 oz 常规 | `0` | `0` | `0` | `0` | 未补 | 否（未布线） |
| [`passive-id-board/`](passive-id-board/README.md) | `7 / 7` | `4` | 2L 1 oz（`10×10 mm`） | `0` | `0` | `0` | `0` | 未补 | 否（未布线） |
| [`guard-board/`](guard-board/README.md) | `82 / 122` | `1` | 2L 1 oz（3 板合页） | **`3`**（`J351`, `SW351`, `SW352`） | **`2`**（`SW351`, `SW352`） | `0` | `3`（`RP2040`、`VL53L5CX`、`VL53L4CD`） | 未补 | 否（未布线） |

---

## 2. 特殊封装与 SMT 装配工艺红线

投板布线与钢网制作时，必须针对以下 4 类器件设置专门工艺规则：

1. **双分离散热焊盘（Split-EP `VQFN-24-2EP`）**：
   - 涉及：`core-board-h` `U102/U202/U302/U402`（×4）与 `arm-board` `U14`（×1/臂），共 **`5` 颗 `TPS259824LNRGER`**。
   - 红线：IN 与 OUT 两块底部散热焊盘带不同电位，**严禁合并铺铜或连锡**；钢网必须按 TI `RGE0024` 推荐开窗减锡（约 `60–70%` 面积分格）并对过孔做阻焊塞孔，防止焊接短接 eFuse 输入输出。
2. **细间距无引脚 QFN / LGA（`≤ 0.5 mm`）**：
   - `RP2040`（`QFN-56 0.4 mm`，`guard-board`）、`TPS568230RJER`（`VQFN-20 0.45 mm`，`power-board` ×2）、`USB2514B-AEZC`（`QFN-36 0.5 mm`，`core-board-h` / `arm-board` / `head-board`）、`LSM6DSLTR`（`LGA-14 0.5 mm`，`base-board-a`）。
   - 红线：阻焊桥与焊盘尺寸须符合板厂 `0.4 mm` 细间距标准（建议沉金 ENIG 防焊盘不平），SMT 后须 X-Ray 或飞针抽检。
3. **光学 ToF LGA 模块（禁止水洗/超声波清洗）**：
   - `VL53L5CXV0GC/1`（`LGA-16` ×12）与 `VL53L4CDV0DH/1`（`LGA-12` ×8），位于 `guard-board` 领圈与边沿小板。
   - 红线：必须使用**免洗焊膏**，**严禁超声波清洗或助焊剂溅入光学窗口**；回流后撕除出厂保护膜并防尘。
4. **大电流功率 MOSFET 散热铺铜**：
   - `power-board` `Q1–Q3`（`SQJ409EP` `PowerPAK SO-8L` ×3）：按 [`power-board/设计说明.md`](power-board/设计说明.md) 第 3.1 节，`15 A` 持续电流下须将 `R_thJA` 压至 **`≤ 29 °C/W`**（手册最小焊盘为 `68 °C/W`），布线必须大面积 `2 oz` 铺铜加散热过孔阵列。

---

## 3. 跨板连接器防呆与原理图待清零门禁

由 [`check_dfm_bom.py`](check_dfm_bom.py) 实时核查出的跨板项：

| 核查项 | 当前状态 | 实测依据与处置要求 |
|---|---|---|
| **`DFM_KEY_W54_VS_W56`** | **PASS** | `W54`（`5 V`，`base-board-a J5 = 7P` ↔ `guard-board J1 = 7P`）与 `W56`（`3.3 V`，`guard-board JC1/JC2 = 6P`）针数不同，物理防插错已生效 |
| **`DFM_KEY_XT30_12V_5V`** | **WARN（开放门禁）** | `power-board` `J5`（`+12 V`）、`J6`（`+5 V Pi`）、`J8`（`+5 V Core`）同用 `XT30`；布线前建议将 5 V 口改为物理不兼容接插件，或至少在首版强制醒目色标与线长防呆（见 [`HARNESS-001`](RWC-H1A-HARNESS-001_针到针线束总表.md) 第 1.2 节） |
| **`DFM_POLARITY_BASE_C1`** | **WARN（开放门禁）** | `base-board-a` `C1`（`100 µF / 25 V`）原理图使用无极性 `Device:C` 搭配极性铝电解封装 `CP_Elec_6.3x7.7`；布线前须改为 `Device:C_Polarized` 并在丝印标明 `+` 极 |
| **`guard-board` 缺封装/未选型** | **开放门禁（3 行）** | `SW351`/`SW352` 仍标 `part-not-selected` 且缺封装，`J351` 为线间焊点缺封装；机械包 [`../bumper-ring/`](../bumper-ring/README.md) 已锁定镀金微动 **`Omron D2F-01F`**，需在下一版原理图同步填入料号与封装说明 |
| **`port-boards-ab` 临时封装** | **开放门禁（2 行）** | `PA1`（`H_Pogo_15P_A_Provisional`）与 `PB1`（`H_Pad_15P_B_Provisional`）的 1–15 脚位顺序与焊盘 XY 坐标须在布线前对照机械 CAD 冻结 |

---

## 4. 首块试制板（`port-boards-ab` 1 对）送厂 JLCPCB 前硬门禁清单

按 [`RWC-H1A-BRINGUP-001`](../docs/RWC-H1A-BRINGUP-001_首机上电与装调指南.md) Stage 2 & Stage 3，**最高优先级**先打 1 对 `port-boards-ab` 验证物理吸合、预断时序与 `8 A` 温升；在发单至 JLCPCB / 嘉立创前，须逐项勾销：

- [ ] **1. 冻结 15 针机械接口坐标**：对照 `RWC-H1A` 机械 CAD 锁定 `PA1`（Mill-Max 0853/0907 弹簧针）与 `PB1`（沉金焊盘与 0.5 mm 铜靶）的 1–15 编号与 XY 坐标，消除 `provisional-mech-interface` 标记。
- [ ] **2. 补齐 LCSC / JLCPCB 料号表**：为全部贴装器件（`SMF15A`、`SMF5.0A`、`ESD5Z6.0T1G`、`TPD4E05U06DQAR`、`Omron D2F-01F`、可选 `DS28E07P+`）在 `exports/bom-draft.csv` 增补 `LCSC` 列并确认库存与极性方向。
- [ ] **3. 完成 PCB 布线与叠层锁定**：A 面口板按 **4 层 `1.6 mm` `2 oz` ENIG 沉金**布线（12 V/GND 宽铜皮 + USB 90 Ω 差分对 + `USB_GND` 独立隔离），B 面三件套按 `1.0 mm` 信号 + `1.6 mm 2 oz` 电源 ENIG + `0.4 mm` 凸边（0 铜）输出；丝印加印 **Git 短提交号与修订日期**（防混板）。
- [ ] **4. 通过 KiCad 10 ERC + DRC 零错误门禁**：`verify_all.py --erc` 保持 `0e/0w`，且 `kicad-cli pcb drc --severity-all` 保持 `0` 错误。
- [ ] **5. 核对制板归档并跑通台架验证**：导出 Gerber + Excellon 钻孔 + CPL 贴片坐标 + 装配图 PDF，送厂前用独立 Gerber 查看器复核 `PA1`/`PB1` 阻焊开窗；回板后先完成 `BRINGUP-001` Stage 3（预断微动先断后合、`8 A` 持续温升、`1 Mbps` TTL / USB 眼图），确认通过后再放行核心板与电源板投板。

---

## 5. 自动核查命令与许可证

```sh
# 默认 / CI 核查（纯标准库，10/10 板静态 DFM 与 BOM 审计，开放制板门禁透明列出）
python3 -B hardware/humanoid-a/electronics/check_dfm_bom.py --check
python3 -B hardware/humanoid-a/electronics/check_dfm_bom.py --json

# 严格投板门禁（所有 10 板全部具备 PCB/Gerber/CPL/LCSC 且零缺封装时才返回 0）
python3 -B hardware/humanoid-a/electronics/check_dfm_bom.py --strict-fab
```

本文件位于 `hardware/` 下，遵循仓库根目录 [`LICENSING.md`](../../../LICENSING.md) 的 **`CERN-OHL-W-2.0`** 许可证按现状（AS IS）提供。
