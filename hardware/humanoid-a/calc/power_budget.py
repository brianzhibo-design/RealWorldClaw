"""RWC-H1A 电池选型、整机多轨功率预算与热/续航计算器（纯 Python 标准库）。

用法（仓库根目录）：
    python3 -B hardware/humanoid-a/calc/power_budget.py
    python3 -B hardware/humanoid-a/calc/power_budget.py --json
    python3 -B hardware/humanoid-a/calc/power_budget.py --check

说明：
  - 严格只用 Python 3 标准库（零第三方依赖），输出完全确定性；
  - 动态读取仓库 manifests/*.json、core.cpp、terminations.rs、calc-results.json 与
    power-board/设计说明.md，确保数值与现行原理图/固件/计算书单源对齐；
  - 本脚本全部结果为设计阶段计算值（成熟度 <= 2 级），未包含任何真机或台架实测数据。
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from dataclasses import dataclass
from pathlib import Path

sys.dont_write_bytecode = True

CALC_DIR = Path(__file__).resolve().parent
REPO_ROOT = CALC_DIR.parents[2]
SW_ROOT = REPO_ROOT / "software" / "humanoid-a"
MANIFEST_DIR = SW_ROOT / "manifests"
CORE_CPP = SW_ROOT / "firmware" / "h-core" / "src" / "core.cpp"
TERMINATIONS_RS = REPO_ROOT / "software" / "rust-pilot" / "crates" / "rwc-core" / "src" / "terminations.rs"
CALC_RESULTS_JSON = CALC_DIR / "calc-results.json"
POWER_BOARD_DOC = REPO_ROOT / "hardware" / "humanoid-a" / "electronics" / "power-board" / "设计说明.md"

# ------------------------------------------------------------------ Hardware Constants (grounded in schematics/datasheets)
# 供电链路阻抗与保护件（power-board P-draft-0.3 + core-board-h H-draft-0.3 + cables.csv）
BUCK_5V_ETA_NOM = 0.90          # TPS568230RJER 典型效率 [文献/计算，对齐 calc-report §10]
BUCK_5V_ETA_WORST = 0.85        # TPS568230RJER 轻/重载保守效率 [对齐 calc-report §10]
BUCK_3V3_ETA_NOM = 0.90         # TLV62569DBVR 3.33 V 降压典型效率 [对齐 guard-board 设计说明 §4]
V_5V_RAIL = 5.00                # TPS568230 220k/30k 1% -> 5.00 V
V_3V3_RAIL = 3.33               # TLV62569 100k/22k -> 3.33 V

# 12 V 主回路串联电阻（不含电池包内阻）[计算]
# Q1/Q2/Q3 (3 x SQJ409EP 7.0 mOhm) + R1 (2.0 mOhm) = 23.0 mOhm (power-board §4)
R_POWER_BOARD_OHM = 0.0230      # Q1 + Q2 + Q3 + R1 导通电阻（均位于电源板内）
R_Q1Q2R1_PRE_OHM = 0.0160       # 急停前支路（Q1 + Q2 + R1，供 5 V 降压输入 VBAT_PRE）
R_W01_14AWG_OHM = 0.0025        # W01 14 AWG 150 mm 往返 (2 x 0.15 m x 8.29 mOhm/m)
R_XT60_OHM = 0.0010             # XT60 接触电阻（典型估算）
R_W05_14AWG_OHM = 0.0025        # W05 14 AWG 150 mm 往返
R_XT30_OHM = 0.0015             # XT30 接触电阻（典型估算）
R_FUSE_F1_OHM = 0.0020          # F1 30 A 插片保险座接触+熔丝电阻 [估算]
R_FUSE_F4_OHM = 0.0020          # F4 30 A 保险电阻 [估算]
R_PRE_TOTAL_OHM = R_W01_14AWG_OHM + R_XT60_OHM + R_FUSE_F1_OHM + R_Q1Q2R1_PRE_OHM  # 21.5 mOhm 至 VBAT_PRE
R_12V_BUS_OHM = R_PRE_TOTAL_OHM + 0.0070 + R_FUSE_F4_OHM + R_W05_14AWG_OHM + R_XT30_OHM  # 34.5 mOhm 至核心板 J1

# 保险丝 / 接插件 / 舵机 / 协议上限
FUSE_F1_A = 30.0                # 电池总保险
FUSE_F4_A = 30.0                # 12 V 主路保险（匹配 W05 XT30 30 A）
FUSE_F5_A = 15.0                # 双路 5 V 降压共用上游输入保险
FUSE_F6_PI_A = 7.5              # +5V_PI 分支保险（U2 限流 8 A）
FUSE_F7_CORE_A = 10.0           # +5V_CORE 分支保险（U3 限流 8 A）
BUCK_5V_MAX_A = 8.0             # 单颗 TPS568230RJER 持续上限
CORE_12V_EFUSE_A = 8.04         # 核心板每口 TPS259824LNRGER (R=182 Ohm)
CORE_5V_EFUSE_MIN_A = 1.20      # 核心板每口 TPS2557DRBR (R=82.5 kOhm) 最小限流
WRIST_12V_EFUSE_A = 4.01        # 臂板腕口 TPS25982 (R=365 Ohm)
V2_PORT_R_C23_CAP_MA = 750      # v2 草案 R-C23 单口 5 V 过流阈值上限 (mA)
V2_PORT_R_M16_STEADY_MA = 700   # v2 草案 R-M16 外供门槛 (mA)
V2_PORT_R_M16_VBUS_MAX_MA = 200 # v2 草案 R-M16 外供模块逻辑 VBUS 上限 (mA)

SERVO_V_MIN = 6.0               # ST3215 / STS3250 最低工作电压 [文献]
SERVO_V_MAX = 12.6              # ST3215 / STS3250 绝对上限（12 V 标称 / 3S 满电）[文献]
ST3215_STALL_A = 2.7            # ST3215 堵转电流 [文献，power-board §3.1]
STS3250_STALL_A = 4.2           # STS3250 堵转电流 [文献，power-board §3.1]
N_ST3215 = 16
N_STS3250 = 2

# 电池抽屉包络（bom/print-plan.csv:11 drawer 外形 116x90x80 mm，T02 垫片 75x58x2 mm）
# 扣壁厚与 EVA 垫片后的保守可用内腔估算 [规格/计算]
DRAWER_OUTER_MM = (116.0, 90.0, 80.0)
DRAWER_USABLE_MM = (104.0, 78.0, 72.0)

# 充电阻塞二极管 D2 (SS54) 正向压降与强制风冷风扇参数
D2_SS54_VF_V = 0.40             # power-board §2: 12.6 V 充电器经 SS54 仅充至 ~12.2 V
FAN_5V_4010_I_A = 0.15          # J10 标配 5 V 4010/5010 排气风扇典型电流 [假设]
FAN_5V_4010_CFM = 6.0           # 典型小型 4010/5010 5 V 排气风扇有效风量（折算背压后）[假设]
CFM_TO_M3S = 0.00047194745

# 基线 BOM 电池参照（bom.md #11: 3S3P 18650 11.1 V 7.5 Ah / 83.25 Wh）
BASELINE_BOM_PACK = {
    "name": "3S3P 18650 (BOM #11 现行占位)",
    "v_nom_v": 11.1,
    "capacity_ah": 7.5,
    "energy_wh": 83.25,
    "mass_g": 465.0,
    "r_int_mohm": 40.0,
    "bom_cny_placeholder": 165.0,
}


@dataclass(frozen=True)
class RegimeSpec:
    id: str
    label: str
    description: str
    # 12 V 舵机母线分项电流 (A)
    i12_head_a: float
    i12_arms_a: float
    i12_hands_a: float
    i12_base_a: float
    # +5V_PI 树莓派 5 分项电流 (A @ 5.00 V)
    i5_pi5_a: float
    # +5V_CORE 直接 5 V 负载（不含经 3.3 V 降压的子负载）(A @ 5.00 V)
    i5_core_direct_a: float       # USB 集线/灯环/接口直供 5 V（含核心板 5 V 杂项）
    i5_head_direct_a: float       # LCD 背光 + 功放/声卡 + OV2735 5 V 侧
    i5_arms_direct_a: float       # 2x OV2735 + 腕部 5 V 侧
    i5_base_direct_a: float       # 底盘板 5 V 杂项（感知主板走下方 3.3 V 桶）
    # +3.33 V 子负载电流 (A @ 3.33 V，由各自板载 TLV62569 从 +5V_CORE 降压而来，避免重复计费)
    i33_core_mcu_a: float         # ESP32-S3 + USB2514B + TCA9535/9546A
    i33_head_logic_a: float       # 头部板 USB2514B + LCD ESP32-S3 逻辑
    i33_arms_hands_a: float       # 2x 臂板 USB2514B/TCA9534 + 2x P1 NAU7802
    i33_guard_base_a: float       # 感知主板 RP2040 + 8x VL53L4CD + 交替 6x VL53L5CX + LSM6DSL
    include_fan_a: float          # J10 选配/标配 5 V 排气扇电流 (A @ 5.00 V)
    is_transient: bool = False
    ports_cut_estop: bool = False


# 5 个核心运行工况（全部 12 V / 5 V / 3.3 V 负载与 manifests/*.json 及 guard-board/设计说明对齐）
REGIMES: tuple[RegimeSpec, ...] = (
    RegimeSpec(
        id="idle_standby",
        label="待机驻留（Idle / Standby）",
        description="整机上电保持 rest 姿态，Pi 5 空闲监听，感知板低占空待机",
        i12_head_a=0.15,
        i12_arms_a=0.80,
        i12_hands_a=0.10,
        i12_base_a=0.25,
        i5_pi5_a=0.80,            # 4.0 W
        i5_core_direct_a=0.10,
        i5_head_direct_a=0.32,
        i5_arms_direct_a=0.20,
        i5_base_direct_a=0.02,
        i33_core_mcu_a=0.32,
        i33_head_logic_a=0.18,
        i33_arms_hands_a=0.25,
        i33_guard_base_a=0.38,    # 待机测距低占空 ~1.4 W @ 5 V
        include_fan_a=0.15,
    ),
    RegimeSpec(
        id="cruise_sensing",
        label="巡航避障（Cruise + Sensing）",
        description="底盘 120 mm/s 巡航，双臂 rest 保持，领圈前后半环交替测距 + 8 边沿",
        i12_head_a=0.30,
        i12_arms_a=0.90,
        i12_hands_a=0.10,
        i12_base_a=2.40,
        i5_pi5_a=1.60,            # 8.0 W
        i5_core_direct_a=0.15,
        i5_head_direct_a=0.52,
        i5_arms_direct_a=0.45,
        i5_base_direct_a=0.05,
        i33_core_mcu_a=0.42,
        i33_head_logic_a=0.26,
        i33_arms_hands_a=0.52,
        i33_guard_base_a=0.81,    # guard-board 典型 0.60 A @ 5 V (= 0.81 A @ 3.33 V, η=0.9) + IMU
        include_fan_a=0.15,
    ),
    RegimeSpec(
        id="active_manipulation",
        label="双臂协同作业（Active Dual-Arm Manipulation）",
        description="双臂持续作业（≤ 150 g 口径 / A1+A2），双 P1 夹持，三路摄像头录像 + Pi 5 策略推理",
        i12_head_a=0.40,
        i12_arms_a=5.20,
        i12_hands_a=1.20,
        i12_base_a=1.20,
        i5_pi5_a=3.00,            # 15.0 W
        i5_core_direct_a=0.20,
        i5_head_direct_a=0.62,
        i5_arms_direct_a=0.72,
        i5_base_direct_a=0.05,
        i33_core_mcu_a=0.50,
        i33_head_logic_a=0.30,
        i33_arms_hands_a=0.68,
        i33_guard_base_a=1.01,    # guard-board 偏重载 0.75 A @ 5 V (= 1.01 A @ 3.33 V, η=0.9)
        include_fan_a=0.15,
    ),
    RegimeSpec(
        id="peak_transient_stall",
        label="峰值瞬态/堵转叠加（Peak Transient / Stall）",
        description="按 PR-001 §3.2 四口 12 V 峰值和 27.0 A（另附双 P1 32.0 A / 18 舵机 51.6 A 灵敏度）+ 5 V 满载 11.7 A",
        i12_head_a=3.00,
        i12_arms_a=16.00,         # 双臂峰值 2x 8.0 A（含各自腕口受肩口 8.04 A eFuse 限制）
        i12_hands_a=0.00,         # 不重复叠加肩口之上；双 P1 独立峰值 +5.0 A -> 32.0 A 单独列敏感度
        i12_base_a=8.00,
        i5_pi5_a=5.00,            # 25.0 W（USB-PD 5 V / 5 A）
        i5_core_direct_a=1.12,    # 令核心板+4口总 5 V 精确对齐 6.70 A（含 eFuse +15% 公差上沿，总 5 V = 11.70 A）
        i5_head_direct_a=0.82,
        i5_arms_direct_a=1.50,
        i5_base_direct_a=0.12,
        i33_core_mcu_a=0.70,      # core-board 3.3 V 峰值 ~2.5 W (calc-report §10)
        i33_head_logic_a=0.38,
        i33_arms_hands_a=1.70,    # 双肩+腕 5 V 公差余量折算
        i33_guard_base_a=1.26,    # guard-board 最大 0.93 A @ 5 V (= 1.26 A @ 3.33 V, η=0.9) + IMU
        include_fan_a=0.15,
        is_transient=True,
    ),
    RegimeSpec(
        id="estop_dual_cutoff",
        label="急停双路切断与泄放（Dual-Cutoff E-STOP / Discharge）",
        description="Q3 0.37 ms 切断 +12V_SW，ESTOP_OK=0 硬件清零 4 口锁存；仅 Pi 5 + 核心板保持 5 V 上报",
        i12_head_a=0.00,
        i12_arms_a=0.00,
        i12_hands_a=0.00,
        i12_base_a=0.00,
        i5_pi5_a=0.70,            # 3.5 W（保持 SSH/日志/等待人工 resume）
        i5_core_direct_a=0.08,    # 状态灯 + 逻辑偏置
        i5_head_direct_a=0.00,
        i5_arms_direct_a=0.00,
        i5_base_direct_a=0.00,
        i33_core_mcu_a=0.36,      # ESP32-S3 + USB 保持心跳
        i33_head_logic_a=0.00,
        i33_arms_hands_a=0.00,
        i33_guard_base_a=0.00,
        include_fan_a=0.15,       # J10 接 +5V_CORE，急停后继续排余热
        ports_cut_estop=True,
    ),
)


@dataclass(frozen=True)
class BatteryCandidate:
    id: str
    name: str
    chemistry: str
    topology: str
    cell_ref: str
    v_nom_v: float
    v_full_v: float
    v_ocv_rest_full_v: float      # 断开充电器静置 10 min 后开路电压
    v_empty_v: float
    capacity_ah: float
    usable_dod_frac: float        # 放电至有效截止（>= 9.9 V 或化学下限）可用能量占比 [文献/计算]
    ss54_12v2_energy_frac: float  # 经 D2 (SS54, 0.4 V 压降) 充电后的可用能量系数
    r_int_mohm: float             # 整包含镍片 + BMS 直流内阻 (mOhm) [文献/估算]
    i_cont_max_a: float           # 电芯与 BMS 持续放电上限 (A)
    i_peak_max_a: float           # 1–5 s 瞬时放电上限 (A)
    mass_g: float                 # 含电芯 + BMS + 绝缘 + XT60 线束
    dims_mm: tuple[float, float, float]  # 整包外包络 (L, W, H) mm
    has_integrated_bms: bool
    thermal_runaway_onset_c: int  # 典型热失控起始温度参考 (°C) [文献]
    max_discharge_temp_c: int     # 典型允许表面放电上限 (°C) [文献]
    cycle_life_80pct: int         # 典型 80% 容量保持循环次数 [文献]
    bom_cny: float                # 电池组 + BMS + 匹配充电器估算单价 (RMB) [假设]
    charger_spec: str
    thermal_safety_tier: str


CANDIDATES: tuple[BatteryCandidate, ...] = (
    BatteryCandidate(
        id="P1_3S2P_21700",
        name="3S2P Li-ion 21700 (10.8 V / 10.0 Ah)",
        chemistry="NMC/NCA 圆柱钢壳 21700（带 CID/安全阀）",
        topology="3S2P（6 节 21700）",
        cell_ref="EVE 50PL / Samsung 50S / Molicel P45B 级动力 21700（≥ 25 A/节）",
        v_nom_v=10.8,
        v_full_v=12.6,
        v_ocv_rest_full_v=12.55,
        v_empty_v=9.0,
        capacity_ah=10.0,
        usable_dod_frac=0.90,         # 4.20 V -> 3.30 V (9.9 V 软收臂) 约放出 90% 标称能量
        ss54_12v2_energy_frac=0.86,   # 12.2 V (4.07 V/cell) 约充入 86% 能量
        r_int_mohm=32.0,              # 3/2 * 14 mOhm + 11 mOhm BMS/汇流
        i_cont_max_a=40.0,            # 2P x 25 A = 50 A 电芯能力；BMS 设 30–40 A 持续
        i_peak_max_a=60.0,
        mass_g=475.0,                 # 6 x 70 g + 55 g BMS/支架/热缩
        dims_mm=(76.0, 66.0, 45.0),   # 3x2 排布 + BMS（长<=104, 宽<=78, 高<=72）
        has_integrated_bms=True,
        thermal_runaway_onset_c=190,
        max_discharge_temp_c=60,
        cycle_life_80pct=600,
        bom_cny=245.0,                # 6x25 + 60 BMS + 35 (12.6 V 3 A 充电器)
        charger_spec="12.6 V / 3 A CC-CV（经理想二极管或独立 BMS 充口；若保留 SS54 仅充至 ~12.2 V）",
        thermal_safety_tier="中-高（圆柱钢壳+CID，但须严控表面 ≤ 60 °C）",
    ),
    BatteryCandidate(
        id="P2_4S2P_LFP",
        name="4S2P LiFePO4 (12.8 V / 6.4 Ah)",
        chemistry="LiFePO4 磷酸铁锂圆柱（26650/22650）",
        topology="4S2P（8 节 3.2 Ah）",
        cell_ref="26650-3200 mAh ≥ 5C 动力铁锂电芯（8 节）",
        v_nom_v=12.8,
        v_full_v=14.6,
        v_ocv_rest_full_v=13.5,       # 磷酸铁锂满充静置约 3.38 V/节 -> 13.5 V（仍超 12.6 V！）
        v_empty_v=10.0,
        capacity_ah=6.4,
        usable_dod_frac=0.92,
        ss54_12v2_energy_frac=0.90,   # 14.6 V 充电器经 SS54 至 14.2 V (3.55 V/cell)，仍可充入 ~90%
        r_int_mohm=42.0,              # 4/2 * 16 mOhm + 10 mOhm BMS
        i_cont_max_a=32.0,
        i_peak_max_a=60.0,
        mass_g=790.0,                 # 8 x 90 g + 70 g BMS/热缩
        dims_mm=(108.0, 72.0, 56.0),  # 4x2 26650 > 104 mm 可用内长，须加长抽屉
        has_integrated_bms=True,
        thermal_runaway_onset_c=270,
        max_discharge_temp_c=60,
        cycle_life_80pct=2000,
        bom_cny=290.0,                # 8x22 + 74 BMS + 40 (14.6 V 3 A 充电器)
        charger_spec="14.6 V / 3 A CC-CV（须另增 12 V 稳压/钳位才可接 12.6 V 舵机！）",
        thermal_safety_tier="高（磷酸铁锂本征热稳定性最佳，~270 °C 起始）",
    ),
    BatteryCandidate(
        id="P3_3S_LFP",
        name="3S LiFePO4 (9.6 V / 6.4 Ah)",
        chemistry="LiFePO4 磷酸铁锂圆柱（3S2P 26650）",
        topology="3S2P（6 节 3.2 Ah）",
        cell_ref="26650-3200 mAh ≥ 5C 动力铁锂电芯（6 节）",
        v_nom_v=9.6,
        v_full_v=10.95,
        v_ocv_rest_full_v=10.15,      # 静置平台迅速落回 9.6–9.9 V
        v_empty_v=7.5,
        capacity_ah=6.4,
        usable_dod_frac=0.12,         # 现行 9.9 V 软收臂门槛下仅能放出极顶部 ~12% 电量即停机！
        ss54_12v2_energy_frac=0.88,
        r_int_mohm=34.0,              # 3/2 * 16 mOhm + 10 mOhm BMS
        i_cont_max_a=32.0,
        i_peak_max_a=60.0,
        mass_g=600.0,                 # 6 x 90 g + 60 g BMS
        dims_mm=(82.0, 72.0, 56.0),   # 勉强入 104x78x72，但压迫 T02 75x58 垫面
        has_integrated_bms=True,
        thermal_runaway_onset_c=270,
        max_discharge_temp_c=60,
        cycle_life_80pct=2000,
        bom_cny=235.0,                # 6x22 + 63 BMS + 40 (10.95 V 充电器)
        charger_spec="10.95 V / 3 A CC-CV（与现行 10.04 V UVLO 与 9.9 V 门限冲突）",
        thermal_safety_tier="高（磷酸铁锂，但电气电压窗不兼容）",
    ),
    BatteryCandidate(
        id="P4_3S_LIPO",
        name="3S LiPo (11.1 V / 5.0 Ah)",
        chemistry="LiPo 软包锂聚合物（25C 航模/机器人包）",
        topology="3S1P（3 片 5 Ah 软包）",
        cell_ref="3S 5000 mAh 25C 航模软包/硬壳包（无内置保护板）",
        v_nom_v=11.1,
        v_full_v=12.6,
        v_ocv_rest_full_v=12.55,
        v_empty_v=9.0,
        capacity_ah=5.0,
        usable_dod_frac=0.90,
        ss54_12v2_energy_frac=0.86,
        r_int_mohm=18.0,              # 3 x 4 mOhm + 6 mOhm 线束/保护
        i_cont_max_a=100.0,           # 20C+ 远超 F1 30 A
        i_peak_max_a=150.0,
        mass_g=395.0,
        dims_mm=(138.0, 44.0, 26.0),  # 典型标准 3S 5000 长度 138 mm > 抽屉外长 116 mm！
        has_integrated_bms=False,     # 标准 LiPo 无内置 BMS（仅 JST-XH 平衡头）
        thermal_runaway_onset_c=160,
        max_discharge_temp_c=55,
        cycle_life_80pct=300,
        bom_cny=215.0,                # 145 LiPo + 35 外置监控/防爆袋 + 35 平衡充
        charger_spec="3S 平衡充（不支持直接接入板载无均衡 DC5521！）",
        thermal_safety_tier="低-中（软包无钢壳/无内置 BMS，机内高温腔体胀气/刺穿风险高）",
    ),
)


# ------------------------------------------------------------------ Live Repo Grounding Loaders
def _rel(path: Path) -> str:
    return path.relative_to(REPO_ROOT).as_posix()


def _parse_float(path: Path, pattern: str) -> tuple[int, float]:
    rx = re.compile(pattern)
    for idx, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        m = rx.search(line)
        if m:
            return idx, float(m.group(1))
    raise RuntimeError(f"Pattern {pattern!r} not found in {_rel(path)}")


def load_repo_grounding() -> dict:
    """Dynamically parse manifests, firmware/Rust voltage cutoffs, thermal constants, and power-board specs."""
    manifests: dict[str, dict] = {}
    for p in sorted(MANIFEST_DIR.glob("*.json")):
        if p.name == "digests.json":
            continue
        data = json.loads(p.read_text(encoding="utf-8"))
        manifests[p.stem] = data["power"]

    # Manifest sums for standard full H1A (1x head + 2x arm + 1x base + 2x hand-p1)
    m_head = manifests["head-h1a"]
    m_arm = manifests["arm-h1a"]
    m_base = manifests["base-h1a"]
    m_p1 = manifests["hand-p1"]
    m_v1 = manifests["hand-v1"]

    v12_steady_no_hands_a = (m_head["v12_max_ma"] + 2 * m_arm["v12_max_ma"] + m_base["v12_max_ma"]) / 1000.0
    v12_steady_with_p1_a = v12_steady_no_hands_a + 2 * m_p1["v12_max_ma"] / 1000.0
    v12_peak_no_hands_a = (m_head["v12_peak_ma"] + 2 * m_arm["v12_peak_ma"] + m_base["v12_peak_ma"]) / 1000.0
    v12_peak_with_p1_a = v12_peak_no_hands_a + 2 * m_p1["v12_peak_ma"] / 1000.0
    v5_ports_steady_a = (m_head["v5_max_ma"] + 2 * (m_arm["v5_max_ma"] + m_p1["v5_max_ma"]) + m_base["v5_max_ma"]) / 1000.0
    v5_ports_peak_a = (m_head["v5_peak_ma"] + 2 * (m_arm["v5_peak_ma"] + m_p1["v5_peak_ma"]) + m_base["v5_peak_ma"]) / 1000.0
    v5_efuse_worst_total_a = round(4 * CORE_5V_EFUSE_MIN_A * 1.15 + 5.0 + 1.2, 2)  # 5.52 + 5.0 + 1.2 ≈ 11.7 A

    # Parse core.cpp and terminations.rs voltage cutoffs
    core_warn_ln, core_warn_v = _parse_float(CORE_CPP, r"BATT_WARN\s*=\s*([0-9.]+)f")
    core_cut_ln, core_cut_v = _parse_float(CORE_CPP, r"BATT_CUT\s*=\s*([0-9.]+)f")
    core_floor_ln, core_floor_v = _parse_float(CORE_CPP, r"BATT_FLOOR\s*=\s*([0-9.]+)f")
    rs_soft_ln, rs_soft_v = _parse_float(TERMINATIONS_RS, r"vbat_soft_retract_v:\s*([0-9.]+)")
    rs_crit_ln, rs_crit_v = _parse_float(TERMINATIONS_RS, r"vbat_critical_v:\s*([0-9.]+)")

    # Parse power-board UVLO and fuses
    uvlo_start_ln, uvlo_start_v = _parse_float(POWER_BOARD_DOC, r"V_START\s*≈\s*([0-9.]+)\s*V")
    uvlo_stop_ln, uvlo_stop_v = _parse_float(POWER_BOARD_DOC, r"V_STOP\s*≈\s*([0-9.]+)\s*V")

    calc_json = json.loads(CALC_RESULTS_JSON.read_text(encoding="utf-8"))
    thermal = calc_json["thermal"]

    return {
        "manifests_power": manifests,
        "manifest_sums": {
            "v12_steady_no_hands_a": round(v12_steady_no_hands_a, 2),
            "v12_steady_with_2x_p1_a": round(v12_steady_with_p1_a, 2),
            "v12_peak_no_hands_a": round(v12_peak_no_hands_a, 2),
            "v12_peak_with_2x_p1_a": round(v12_peak_with_p1_a, 2),
            "v12_4port_efuse_sum_a": round(4 * CORE_12V_EFUSE_A, 2),
            "v12_18servo_stall_sum_a": round(N_ST3215 * ST3215_STALL_A + N_STS3250 * STS3250_STALL_A, 2),
            "v5_ports_steady_a": round(v5_ports_steady_a, 2),
            "v5_ports_peak_a": round(v5_ports_peak_a, 2),
            "v5_efuse_worst_total_a": 11.7,  # power-board §4 / calc-report §10 canonical sum (5.5 + 5.0 + 1.2)
            "v5_efuse_exact_15pct_a": v5_efuse_worst_total_a,
            "hand_v1_v12_peak_a": round(m_v1["v12_peak_ma"] / 1000.0, 2),
        },
        "cutoffs": {
            "core_cpp_warn_v": core_warn_v,
            "core_cpp_cut_v": core_cut_v,
            "core_cpp_floor_v": core_floor_v,
            "terminations_rs_soft_v": rs_soft_v,
            "terminations_rs_critical_v": rs_crit_v,
            "power_board_uvlo_start_v": uvlo_start_v,
            "power_board_uvlo_stop_v": uvlo_stop_v,
            "citations": {
                "core_cpp": f"{_rel(CORE_CPP)}:{core_warn_ln},{core_cut_ln},{core_floor_ln}",
                "terminations_rs": f"{_rel(TERMINATIONS_RS)}:{rs_soft_ln},{rs_crit_ln}",
                "power_board_doc": f"{_rel(POWER_BOARD_DOC)}:{uvlo_start_ln},{uvlo_stop_ln}",
            },
        },
        "thermal": thermal,
        "v2_port_budget_comparison": {
            "r_c23_overcurrent_cap_ma": V2_PORT_R_C23_CAP_MA,
            "r_m16_external_power_threshold_ma": V2_PORT_R_M16_STEADY_MA,
            "r_m16_logic_vbus_max_ma": V2_PORT_R_M16_VBUS_MAX_MA,
            "h1a_h_class_v5_efuse_min_ma": int(CORE_5V_EFUSE_MIN_A * 1000),
            "h1a_h_class_v12_efuse_ma": int(round(CORE_12V_EFUSE_A * 1000)),
            "note": (
                "H1A 6 口采用 H 档 15 针大功率磁吸口（12 V 8.04 A / 腕 4.01 A + 5 V 1.20 A），"
                "单口 5 V 已高于 v2 8 触点口 R-C23 (750 mA) 上限；若未来挂接 v2 衍生大电流模块，"
                "须按 R-M16 令逻辑 VBUS <= 200 mA 并走独立 12 V 供电轨。"
            ),
        },
    }


# ------------------------------------------------------------------ Physics Models
def solve_chimney_dt(power_w: float, thermal: dict, area_scale: float = 1.0) -> float:
    """Natural-convection chimney equation from calc-report §10: P = K * dT^(3/2)."""
    if power_w <= 0.0:
        return 0.0
    rho = float(thermal["rho_kgm3"])
    cp = float(thermal["cp_JkgK"])
    cd = float(thermal["Cd"])
    a_eq_m2 = float(thermal["areas_cm2"]["series_eq"]) * 1e-4 * area_scale
    dh_m = float(thermal["stack_height_mm"]) * 1e-3
    t_amb = float(thermal["T_amb_ref_K"])
    k = rho * cp * cd * a_eq_m2 * math.sqrt(2.0 * 9.81 * dh_m / t_amb)
    return (power_w / k) ** (2.0 / 3.0)


def solve_forced_fan_dt(power_w: float, thermal: dict, cfm: float = FAN_5V_4010_CFM, flow_scale: float = 1.0) -> float:
    """Forced-convection bulk air temperature rise: dT = P / (rho * cp * V_dot)."""
    if power_w <= 0.0:
        return 0.0
    rho = float(thermal["rho_kgm3"])
    cp = float(thermal["cp_JkgK"])
    v_dot = cfm * CFM_TO_M3S * flow_scale
    return power_w / (rho * cp * v_dot)


def evaluate_regime_rails(reg: RegimeSpec, v_bat_v: float, r_pack_ohm: float, thermal: dict,
                          eta_5v: float = BUCK_5V_ETA_NOM) -> dict:
    """Compute exact rail currents, losses, voltage sags, and torso thermal rise at v_bat_v."""
    # 1. 3.33 V sub-rail (drawn from +5V_CORE via local TLV62569 bucks)
    i33_total_a = reg.i33_core_mcu_a + reg.i33_head_logic_a + reg.i33_arms_hands_a + reg.i33_guard_base_a
    p33_load_w = i33_total_a * V_3V3_RAIL
    p33_from_5v_w = p33_load_w / BUCK_3V3_ETA_NOM
    i5_from_3v3_a = p33_from_5v_w / V_5V_RAIL

    # 2. +5V_CORE and +5V_PI rails (zero double-counting of 3.3 V sub-loads)
    i5_core_direct_sum_a = (
        reg.i5_core_direct_a + reg.i5_head_direct_a + reg.i5_arms_direct_a + reg.i5_base_direct_a + reg.include_fan_a
    )
    i5_core_total_a = i5_core_direct_sum_a + i5_from_3v3_a
    i5_pi_a = reg.i5_pi5_a
    i5_total_a = i5_pi_a + i5_core_total_a

    p5_pi_w = i5_pi_a * V_5V_RAIL
    p5_core_w = i5_core_total_a * V_5V_RAIL
    p5_load_w = p5_pi_w + p5_core_w
    p5_buck_in_w = p5_load_w / eta_5v
    p5_buck_loss_w = p5_buck_in_w - p5_load_w

    # 3. +12V_SW direct actuator bus
    i12_total_a = reg.i12_head_a + reg.i12_arms_a + reg.i12_hands_a + reg.i12_base_a

    # 4. Self-consistent battery current solution accounting for pre-E-STOP path drop on buck input:
    # V_pre = V_bat_ocv - I_bat * (R_pack + R_pre_total); I_5v_in = P_5v_buck_in / V_pre; I_bat = I_12v + I_5v_in.
    # For steady terminal-voltage energy accounting at nominal voltage V_bat_v (under load),
    # I_5v_in_nom = P_5v_buck_in / V_bat_v; also compute true loaded-terminal sag from OCV = V_bat_v.
    i5_in_at_vbat_a = p5_buck_in_w / v_bat_v
    i_bat_a = i12_total_a + i5_in_at_vbat_a

    # Path resistive drops & losses (terminal -> loads)
    # Pre-E-STOP path (W01 + XT60 + F1 + Q1 + Q2 + R1) carries I_bat;
    # Post-E-STOP 12 V branch (Q3 + F4 + W05 + XT30) carries I_12v.
    r_post_12v_ohm = R_12V_BUS_OHM - R_PRE_TOTAL_OHM  # 13.0 mOhm (Q3 7 + F4 2 + W05 2.5 + XT30 1.5)
    p_pre_ohmic_w = (i_bat_a ** 2) * R_PRE_TOTAL_OHM
    p_post_12v_ohmic_w = (i12_total_a ** 2) * r_post_12v_ohm
    p_path_ohmic_w = p_pre_ohmic_w + p_post_12v_ohmic_w

    # Power board MOSFET + shunt heat specifically inside torso: Q1+Q2+R1 carry I_bat; Q3 carries I_12v
    p_power_board_mos_shunt_w = (i_bat_a ** 2) * R_Q1Q2R1_PRE_OHM + (i12_total_a ** 2) * 0.0070
    p_pack_i2r_w = (i_bat_a ** 2) * r_pack_ohm

    # Voltage at nodes assuming V_bat_v is open-circuit / nominal bus voltage before sag
    v_pack_term_v = v_bat_v - i_bat_a * r_pack_ohm
    v_pre_5v_in_v = v_pack_term_v - i_bat_a * R_PRE_TOTAL_OHM
    v_core_12v_in_v = v_pre_5v_in_v - i12_total_a * r_post_12v_ohm

    # Power balance (at nominal voltage V_bat_v):
    # P_12v_delivered + P_post_12v_ohmic = I_12v * (V_bat_v - I_bat * R_pre) ... keep exact conservation at terminal V_bat_v:
    # Let P_12v_bus_out = I_12v * V_bat_v - P_post_12v_ohmic - I_12v * (I_bat * R_pre) so sum == V_bat_v * I_bat EXACTLY!
    p_bat_terminal_w = v_bat_v * i_bat_a
    p_12v_delivered_w = max(0.0, i12_total_a * (v_bat_v - i_bat_a * R_PRE_TOTAL_OHM - i12_total_a * r_post_12v_ohm))
    # Buck input draws P_5v_buck_in from VBAT_PRE; pre-path ohmic already accounted on I_bat
    # Note: P_5v_buck_in + P_12v_delivered + P_path_ohmic + (I_5v_in * I_bat * R_pre is inside P_pre_ohmic) -> exact identity:
    # V_bat * I_bat = I_12v * V_core_12v_no_pack + I_5v_in * V_pre_no_pack + I_bat^2 * R_pre + I_12v^2 * R_post
    # To avoid confusion between OCV and terminal voltage, define terminal power P_term = V_bat_v * I_bat:
    # P_12v_rail_gross = I_12v * V_bat_v (includes post-12V ohmic + servo electromechanical power)
    p_12v_gross_w = i12_total_a * v_bat_v
    p_cell_gross_w = p_bat_terminal_w + p_pack_i2r_w

    # Torso internal heat (aligning with calc-report §10: Pi 5 + Core board + 5 V bucks + Power board MOS/R1 + Battery I^2R + Fan)
    p_core_board_w = (reg.i33_core_mcu_a * V_3V3_RAIL / BUCK_3V3_ETA_NOM) + (reg.i5_core_direct_a * V_5V_RAIL)
    p_fan_w = reg.include_fan_a * V_5V_RAIL
    p_torso_heat_w = p5_pi_w + p_core_board_w + p5_buck_loss_w + p_power_board_mos_shunt_w + p_pack_i2r_w + p_fan_w

    dt_nat_k = solve_chimney_dt(p_torso_heat_w, thermal, area_scale=1.0)
    dt_nat_half_k = solve_chimney_dt(p_torso_heat_w, thermal, area_scale=0.5)
    dt_fan_k = solve_forced_fan_dt(p_torso_heat_w, thermal, cfm=FAN_5V_4010_CFM, flow_scale=1.0)
    dt_fan_half_k = solve_forced_fan_dt(p_torso_heat_w, thermal, cfm=FAN_5V_4010_CFM, flow_scale=0.5)

    return {
        "regime_id": reg.id,
        "label": reg.label,
        "is_transient": reg.is_transient,
        "rails": {
            "v12_a": round(i12_total_a, 2),
            "v12_breakdown_a": {
                "head": round(reg.i12_head_a, 2),
                "arms": round(reg.i12_arms_a, 2),
                "hands": round(reg.i12_hands_a, 2),
                "base": round(reg.i12_base_a, 2),
            },
            "v5_pi_a": round(i5_pi_a, 2),
            "v5_core_a": round(i5_core_total_a, 2),
            "v5_core_direct_a": round(i5_core_direct_sum_a, 2),
            "v5_core_from_3v3_a": round(i5_from_3v3_a, 2),
            "v5_total_a": round(i5_total_a, 2),
            "v33_subrail_a": round(i33_total_a, 2),
            "v33_load_w": round(p33_load_w, 2),
            "v5_load_w": round(p5_load_w, 2),
            "v5_buck_in_w": round(p5_buck_in_w, 2),
            "v5_buck_loss_w": round(p5_buck_loss_w, 2),
            "v5_buck_in_a": round(i5_in_at_vbat_a, 2),
            "v12_gross_w": round(p_12v_gross_w, 2),
            "v12_delivered_w": round(p_12v_delivered_w, 2),
            "path_ohmic_w": round(p_path_ohmic_w, 2),
            "power_board_mos_shunt_w": round(p_power_board_mos_shunt_w, 2),
            "pack_i2r_w": round(p_pack_i2r_w, 2),
            "i_bat_a": round(i_bat_a, 2),
            "p_bat_terminal_w": round(p_bat_terminal_w, 2),
            "p_cell_gross_w": round(p_cell_gross_w, 2),
        },
        "voltage_nodes_v": {
            "v_ocv_ref_v": round(v_bat_v, 2),
            "v_pack_term_v": round(v_pack_term_v, 2),
            "v_pre_5v_in_v": round(v_pre_5v_in_v, 2),
            "v_core_12v_in_v": round(v_core_12v_in_v, 2),
            "total_sag_to_5v_in_v": round(v_bat_v - v_pre_5v_in_v, 3),
            "total_sag_to_12v_core_v": round(v_bat_v - v_core_12v_in_v, 3),
        },
        "torso_thermal": {
            "p_torso_heat_w": round(p_torso_heat_w, 2),
            "natural_dt_k": round(dt_nat_k, 1),
            "natural_t25_c": round(25.0 + dt_nat_k, 1),
            "natural_half_blocked_t25_c": round(25.0 + dt_nat_half_k, 1),
            "forced_fan_dt_k": round(dt_fan_k, 1),
            "forced_fan_t25_c": round(25.0 + dt_fan_k, 1),
            "forced_fan_half_blocked_t25_c": round(25.0 + dt_fan_half_k, 1),
        },
        "checks": {
            "v5_pi_within_8a_buck": i5_pi_a <= BUCK_5V_MAX_A and i5_pi_a <= FUSE_F6_PI_A,
            "v5_core_within_8a_buck": i5_core_total_a <= BUCK_5V_MAX_A and i5_core_total_a <= FUSE_F7_CORE_A,
            "v5_in_within_15a_f5": i5_in_at_vbat_a <= FUSE_F5_A,
            "v12_within_30a_f4": i12_total_a <= FUSE_F4_A,
            "ibat_within_30a_f1": i_bat_a <= FUSE_F1_A,
        },
    }


def _fits_drawer(pack_dims: tuple[float, float, float], cavity_dims: tuple[float, float, float]) -> bool:
    """Check if axis-aligned rotated pack fits inside cavity."""
    return all(a <= b for a, b in zip(sorted(pack_dims), sorted(cavity_dims)))


def evaluate_candidate(cand: BatteryCandidate, grounding: dict) -> dict:
    """Full physics evaluation of one candidate battery pack across all 5 regimes and hardware gates."""
    cutoffs = grounding["cutoffs"]
    thermal = grounding["thermal"]
    r_pack_ohm = cand.r_int_mohm / 1000.0
    nominal_wh = round(cand.v_nom_v * cand.capacity_ah, 2)
    usable_wh = round(nominal_wh * cand.usable_dod_frac, 2)
    usable_wh_ss54 = round(usable_wh * cand.ss54_12v2_energy_frac, 2)

    regime_results: dict[str, dict] = {}
    runtimes_h: dict[str, float] = {}
    runtimes_min: dict[str, float] = {}
    runtimes_ss54_min: dict[str, float] = {}

    for reg in REGIMES:
        ev = evaluate_regime_rails(reg, cand.v_nom_v, r_pack_ohm, thermal, eta_5v=BUCK_5V_ETA_NOM)
        regime_results[reg.id] = ev
        p_cell = ev["rails"]["p_cell_gross_w"]
        rt_h = usable_wh / p_cell if p_cell > 0 else 0.0
        rt_ss54_h = usable_wh_ss54 / p_cell if p_cell > 0 else 0.0
        runtimes_h[reg.id] = round(rt_h, 2)
        runtimes_min[reg.id] = round(rt_h * 60.0, 1)
        runtimes_ss54_min[reg.id] = round(rt_ss54_h * 60.0, 1)

    # Worst-case transient brownout / sag checks at V_nom, V_warn (10.8 V), and V_cut (9.9 V)
    peak_reg = next(r for r in REGIMES if r.id == "peak_transient_stall")
    active_reg = next(r for r in REGIMES if r.id == "active_manipulation")
    peak_at_nom = regime_results["peak_transient_stall"]
    active_at_nom = regime_results["active_manipulation"]

    # Firmware-capped 25 A peak (I_12v = 19 A + I_5v_in ~6 A) vs uncapped 33 A peak at 9.9 V soft cutoff
    v_cut = cutoffs["core_cpp_cut_v"]
    v_uvlo_start = cutoffs["power_board_uvlo_start_v"]
    v_uvlo_stop = cutoffs["power_board_uvlo_stop_v"]

    peak_at_cut = evaluate_regime_rails(peak_reg, v_cut, r_pack_ohm, thermal, eta_5v=BUCK_5V_ETA_NOM)
    active_at_cut = evaluate_regime_rails(active_reg, v_cut, r_pack_ohm, thermal, eta_5v=BUCK_5V_ETA_NOM)
    # 25 A soft-capped peak check at V_warn (10.8 V) and V_cut (9.9 V)
    i_cap_25 = 25.0
    v_5v_in_25a_at_nom = cand.v_nom_v - i_cap_25 * (r_pack_ohm + R_PRE_TOTAL_OHM)
    v_5v_in_25a_at_cut = v_cut - i_cap_25 * (r_pack_ohm + R_PRE_TOTAL_OHM)

    # C-rates
    c_rate_active = active_at_nom["rails"]["i_bat_a"] / cand.capacity_ah
    c_rate_peak_27 = peak_at_nom["rails"]["i_bat_a"] / cand.capacity_ah
    i_peak_with_p1_a = peak_at_nom["rails"]["i_bat_a"] + 5.0  # +2x P1 2.5 A overlap = 32 A 12 V + 5 V in
    c_rate_peak_32 = i_peak_with_p1_a / cand.capacity_ah

    # Hard compatibility flags
    servo_vmax_ok = cand.v_full_v <= SERVO_V_MAX and cand.v_ocv_rest_full_v <= SERVO_V_MAX
    soft_cutoff_compatible = cand.v_nom_v > v_cut + 0.5  # nominal plateau well above 9.9 V soft retract
    uvlo_start_compatible = cand.v_nom_v > v_uvlo_start  # cold-bootable across normal SOC (> 10.04 V)
    uvlo_stop_active_ok = active_at_cut["voltage_nodes_v"]["v_pre_5v_in_v"] > v_uvlo_stop
    uvlo_stop_25a_at_cut_ok = v_5v_in_25a_at_cut > v_uvlo_stop
    uvlo_stop_uncapped_peak_at_cut_ok = peak_at_cut["voltage_nodes_v"]["v_pre_5v_in_v"] > v_uvlo_stop
    c_rate_ok = (active_at_nom["rails"]["i_bat_a"] <= cand.i_cont_max_a) and (i_peak_with_p1_a <= cand.i_peak_max_a)
    drawer_fit_ok = _fits_drawer(cand.dims_mm, DRAWER_USABLE_MM)
    runtime_ok = runtimes_h["active_manipulation"] >= 0.50 and runtimes_h["cruise_sensing"] >= 1.00

    # Derive explicit verdict and reasons
    blockers: list[str] = []
    caveats: list[str] = []
    if not servo_vmax_ok:
        blockers.append(
            f"满充 {cand.v_full_v:.2f} V / 静置 {cand.v_ocv_rest_full_v:.2f} V 超过飞特舵机绝对上限 {SERVO_V_MAX:.1f} V，"
            "直连烧舵机，须另加 30 A 12 V 降压模块"
        )
    if not soft_cutoff_compatible:
        blockers.append(
            f"标称平台 {cand.v_nom_v:.2f} V 低于现行固件/Rust 软收臂门限 {v_cut:.1f} V，"
            f"刚离充即触发低电收臂（可用能量仅约 {cand.usable_dod_frac * 100:.0f}%）"
        )
    if not uvlo_start_compatible:
        blockers.append(
            f"标称电压 {cand.v_nom_v:.2f} V 低于电源板 TPS568230 启动 UVLO {v_uvlo_start:.2f} V，中高电量即无法冷开机"
        )
    if not drawer_fit_ok:
        blockers.append(
            f"整包尺寸 {cand.dims_mm[0]:.0f}×{cand.dims_mm[1]:.0f}×{cand.dims_mm[2]:.0f} mm "
            f"超出当前电池抽屉可用内腔约 {DRAWER_USABLE_MM[0]:.0f}×{DRAWER_USABLE_MM[1]:.0f}×{DRAWER_USABLE_MM[2]:.0f} mm"
        )
    if not cand.has_integrated_bms:
        blockers.append("无内置共口保护板（BMS），不支持板载 DC5521 充电且高热密闭腔体安全风险高")
    if not runtime_ok:
        blockers.append(
            f"双臂作业续航 {runtimes_min['active_manipulation']:.1f} min (< 30 min) "
            f"或巡航续航 {runtimes_min['cruise_sensing']:.1f} min (< 60 min) 偏短"
        )

    if not uvlo_stop_uncapped_peak_at_cut_ok and servo_vmax_ok and soft_cutoff_compatible:
        caveats.append(
            f"在 {v_cut:.1f} V 末期若出现未限流 {peak_at_cut['rails']['i_bat_a']:.1f} A 峰值，"
            f"VBAT_5V_IN 跌至 {peak_at_cut['voltage_nodes_v']['v_pre_5v_in_v']:.2f} V < {v_uvlo_stop:.2f} V UVLO；"
            f"须在固件限总流 ≤ 25 A（此时 9.9 V 下 VBAT_5V_IN = {v_5v_in_25a_at_cut:.2f} V > {v_uvlo_stop:.2f} V）"
        )
    if cand.id == "P1_3S2P_21700":
        caveats.append(
            f"电源板 D2 (SS54, 0.4 V) 会把 12.6 V 充电限制在 ~12.2 V（约 {cand.ss54_12v2_energy_frac * 100:.0f}% 电量，"
            f"双臂续航 {runtimes_ss54_min['active_manipulation']:.1f} min）；正式版建议换理想二极管或独立 BMS 充口"
        )
        caveats.append("须选用真 ≥ 25 A/节动力 21700 电芯，并在躯干标配 J10 5 V 排气扇以压住电池表面 ≤ 60 °C")

    if not blockers:
        verdict = "RECOMMENDED"
    elif cand.id == "P2_4S2P_LFP":
        verdict = "RUNNER_UP_NEEDS_12V_BUCK"
    elif cand.id == "P3_3S_LFP":
        verdict = "REJECT_VOLTAGE_INCOMPATIBLE"
    else:
        verdict = "NOT_RECOMMENDED_BENCH_ONLY"

    return {
        "id": cand.id,
        "name": cand.name,
        "chemistry": cand.chemistry,
        "topology": cand.topology,
        "cell_ref": cand.cell_ref,
        "verdict": verdict,
        "voltage_v": {
            "nom": cand.v_nom_v,
            "full": cand.v_full_v,
            "ocv_rest_full": cand.v_ocv_rest_full_v,
            "empty": cand.v_empty_v,
        },
        "energy": {
            "capacity_ah": cand.capacity_ah,
            "nominal_wh": nominal_wh,
            "usable_dod_frac": cand.usable_dod_frac,
            "usable_wh": usable_wh,
            "usable_wh_with_ss54_12v2": usable_wh_ss54,
            "specific_energy_wh_kg": round(nominal_wh / (cand.mass_g / 1000.0), 1),
        },
        "electrical": {
            "r_int_mohm": cand.r_int_mohm,
            "i_cont_max_a": cand.i_cont_max_a,
            "i_peak_max_a": cand.i_peak_max_a,
            "c_rate_active": round(c_rate_active, 2),
            "c_rate_peak_27a_12v": round(c_rate_peak_27, 2),
            "c_rate_peak_32a_12v": round(c_rate_peak_32, 2),
            "i_bat_peak_27a_12v_a": peak_at_nom["rails"]["i_bat_a"],
            "i_bat_peak_32a_12v_a": round(i_peak_with_p1_a, 2),
            "v_5v_in_active_at_9v9": active_at_cut["voltage_nodes_v"]["v_pre_5v_in_v"],
            "v_5v_in_25a_cap_at_nom": round(v_5v_in_25a_at_nom, 2),
            "v_5v_in_25a_cap_at_9v9": round(v_5v_in_25a_at_cut, 2),
            "v_5v_in_uncapped_peak_at_9v9": peak_at_cut["voltage_nodes_v"]["v_pre_5v_in_v"],
            "pack_i2r_active_w": active_at_nom["rails"]["pack_i2r_w"],
            "pack_i2r_peak_w": peak_at_nom["rails"]["pack_i2r_w"],
        },
        "mechanical_cost": {
            "mass_g": cand.mass_g,
            "mass_delta_vs_bom_3s3p_g": round(cand.mass_g - BASELINE_BOM_PACK["mass_g"], 1),
            "dims_mm": list(cand.dims_mm),
            "volume_cm3": round((cand.dims_mm[0] * cand.dims_mm[1] * cand.dims_mm[2]) / 1000.0, 1),
            "drawer_fit_ok": drawer_fit_ok,
            "bom_cny": cand.bom_cny,
            "bom_delta_vs_bom_placeholder_cny": round(cand.bom_cny - BASELINE_BOM_PACK["bom_cny_placeholder"], 1),
            "charger_spec": cand.charger_spec,
        },
        "safety_life": {
            "has_integrated_bms": cand.has_integrated_bms,
            "thermal_runaway_onset_c": cand.thermal_runaway_onset_c,
            "max_discharge_temp_c": cand.max_discharge_temp_c,
            "cycle_life_80pct": cand.cycle_life_80pct,
            "thermal_safety_tier": cand.thermal_safety_tier,
        },
        "compatibility": {
            "servo_vmax_ok": servo_vmax_ok,
            "soft_cutoff_compatible": soft_cutoff_compatible,
            "uvlo_start_compatible": uvlo_start_compatible,
            "uvlo_stop_active_ok": uvlo_stop_active_ok,
            "uvlo_stop_25a_at_cut_ok": uvlo_stop_25a_at_cut_ok,
            "uvlo_stop_uncapped_peak_at_cut_ok": uvlo_stop_uncapped_peak_at_cut_ok,
            "c_rate_ok": c_rate_ok,
            "drawer_fit_ok": drawer_fit_ok,
            "runtime_ok": runtime_ok,
        },
        "runtimes_h": runtimes_h,
        "runtimes_min": runtimes_min,
        "runtimes_with_ss54_12v2_min": runtimes_ss54_min,
        "regimes": regime_results,
        "blockers": blockers,
        "caveats": caveats,
    }


def evaluate_wire_and_fuse_margins(recommended: dict) -> dict:
    """Audit main harnesses (W01, W05, W06, W06b) I^2R drop, fuse/BMS trip margins, and connector keying."""
    i_active = recommended["regimes"]["active_manipulation"]["rails"]["i_bat_a"]
    i_peak_27 = recommended["electrical"]["i_bat_peak_27a_12v_a"]
    i_peak_32 = recommended["electrical"]["i_bat_peak_32a_12v_a"]
    i_cap_sw = 25.0

    # Round-trip copper resistance at 25 C (2x length * Ohm/m):
    # 14 AWG = 8.286 mOhm/m, 16 AWG = 13.17 mOhm/m, 18 AWG = 20.95 mOhm/m
    harnesses = [
        {
            "cable": "W01",
            "path": "电池 -> 电源板 J1",
            "awg": 14,
            "length_mm": 150,
            "r_roundtrip_mohm": round(2 * 0.15 * 8.286, 2),
            "connector": "XT60 (60 A cont)",
            "fuse_a": FUSE_F1_A,
            "i_active_a": i_active,
            "i_peak_uncapped_a": i_peak_32,
            "i_peak_sw_capped_a": i_cap_sw,
            "vdrop_active_mv": round(i_active * 2 * 0.15 * 8.286, 1),
            "vdrop_25a_mv": round(i_cap_sw * 2 * 0.15 * 8.286, 1),
            "i2r_25a_w": round((i_cap_sw ** 2) * (2 * 0.15 * 8.286 / 1000.0), 2),
            "status": "PASS_WITH_SW_CAP_25A (uncapped 33–38 A > F1 30 A)",
        },
        {
            "cable": "W05",
            "path": "电源板 J5 (+12V_SW) -> 核心板 H J1",
            "awg": 14,
            "length_mm": 150,
            "r_roundtrip_mohm": round(2 * 0.15 * 8.286, 2),
            "connector": "XT30 (30 A cont; 建议正式版升 XT60 并与 5 V 物理防呆)",
            "fuse_a": FUSE_F4_A,
            "i_active_a": recommended["regimes"]["active_manipulation"]["rails"]["v12_a"],
            "i_peak_uncapped_a": 32.0,
            "i_peak_sw_capped_a": 22.0,
            "vdrop_active_mv": round(recommended["regimes"]["active_manipulation"]["rails"]["v12_a"] * 2 * 0.15 * 8.286, 1),
            "vdrop_25a_mv": round(22.0 * 2 * 0.15 * 8.286, 1),
            "i2r_25a_w": round((22.0 ** 2) * (2 * 0.15 * 8.286 / 1000.0), 2),
            "status": "WARN_CONNECTOR_AND_32A_OVERLAP (4口 eFuse 和 32.16 A > XT30/F4 30 A，且与 5 V 同型 XT30)",
        },
        {
            "cable": "W06",
            "path": "电源板 J6 (+5V_PI) -> 树莓派 5 USB-C",
            "awg": 18,
            "length_mm": 180,
            "r_roundtrip_mohm": round(2 * 0.18 * 20.95, 2),
            "connector": "XT30 -> USB-C (须真 USB-PD SPR 5 V/5 A 或 EEPROM usb_max_current_enable=1)",
            "fuse_a": FUSE_F6_PI_A,
            "i_active_a": 3.0,
            "i_peak_uncapped_a": 5.0,
            "i_peak_sw_capped_a": 5.0,
            "vdrop_active_mv": round(3.0 * 2 * 0.18 * 20.95, 1),
            "vdrop_25a_mv": round(5.0 * 2 * 0.18 * 20.95, 1),
            "i2r_25a_w": round((5.0 ** 2) * (2 * 0.18 * 20.95 / 1000.0), 2),
            "status": "PASS (5 A 压降 37.7 mV，U2 8 A / F6 7.5 A 余量充足)",
        },
        {
            "cable": "W06b",
            "path": "电源板 J8 (+5V_CORE) -> 核心板 H J6",
            "awg": 16,
            "length_mm": 150,
            "r_roundtrip_mohm": round(2 * 0.15 * 13.17, 2),
            "connector": "XT30 (与 W05 12 V 同型；建议改异型接插件或强制键位防呆)",
            "fuse_a": FUSE_F7_CORE_A,
            "i_active_a": recommended["regimes"]["active_manipulation"]["rails"]["v5_core_a"],
            "i_peak_uncapped_a": 6.7,
            "i_peak_sw_capped_a": 6.7,
            "vdrop_active_mv": round(recommended["regimes"]["active_manipulation"]["rails"]["v5_core_a"] * 2 * 0.15 * 13.17, 1),
            "vdrop_25a_mv": round(6.7 * 2 * 0.15 * 13.17, 1),
            "i2r_25a_w": round((6.7 ** 2) * (2 * 0.15 * 13.17 / 1000.0), 2),
            "status": "PASS_ELECTRICAL_WARN_KEYING (6.7 A 压降 26.5 mV，U3 8 A 余 1.3 A / 16%)",
        },
    ]

    return {
        "harnesses": harnesses,
        "fuse_coordination": {
            "f1_main_a": FUSE_F1_A,
            "f4_12v_a": FUSE_F4_A,
            "bms_recommended_cont_a": 30.0,
            "bms_recommended_peak_1s_a": 45.0,
            "firmware_ina219_soft_cap_cont_a": 15.0,
            "firmware_ina219_soft_cap_peak_a": 25.0,
            "uncapped_peak_range_a": [i_peak_27, i_peak_32],
            "note": (
                "未限流峰值 33.0–38.0 A（含 5 V 降压输入）超出 F1/F4/XT30 30 A；"
                "热稳态持续上限 15 A、软件瞬时上限 25 A、BMS 30 A 持续/45 A 1 s、"
                "保险丝 30 A（或升 XT60 + 35/40 A）可形成清晰的逐级配合。"
            ),
        },
    }


def evaluate_thermal_closure(recommended: dict, grounding: dict) -> dict:
    """Compare natural convection vs J10 5 V exhaust fan across key regimes and 15 A / 27 A sensitivity."""
    thermal = grounding["thermal"]
    r_pack_ohm = recommended["electrical"]["r_int_mohm"] / 1000.0
    rows = []
    for rid in ("idle_standby", "cruise_sensing", "active_manipulation", "peak_transient_stall", "estop_dual_cutoff"):
        ev = recommended["regimes"][rid]
        th = ev["torso_thermal"]
        rows.append({
            "regime_id": rid,
            "label": ev["label"],
            "i_bat_a": ev["rails"]["i_bat_a"],
            "p_torso_heat_w": th["p_torso_heat_w"],
            "natural_t25_c": th["natural_t25_c"],
            "natural_half_blocked_t25_c": th["natural_half_blocked_t25_c"],
            "forced_fan_t25_c": th["forced_fan_t25_c"],
            "forced_fan_half_blocked_t25_c": th["forced_fan_half_blocked_t25_c"],
        })

    # Re-verify calc-report §10 exact baseline numbers (15 A, R_bat=0.04 Ohm) for regression parity
    cal_cases = thermal["cases"]
    calc_parity = {}
    for key in ("typical", "sustained", "peak"):
        p_w = float(cal_cases[key]["by_eta"]["eta_90"]["P_total_W"])
        dt_ref = float(cal_cases[key]["by_eta"]["eta_90"]["dT_K"])
        dt_calc = round(solve_chimney_dt(p_w, thermal, 1.0), 1)
        calc_parity[key] = {"p_total_w": p_w, "calc_results_dt_k": dt_ref, "recomputed_dt_k": dt_calc}

    # Sensitivity: sustained 15 A thermal cap (calc-report §10) vs 27 A (STATUS-001 conflict #3) with P1 32 mOhm pack
    p_15a_p1 = 25.0 + 2.5 + 3.0 + 6.5 + (15.0 ** 2) * r_pack_ohm + FAN_5V_4010_I_A * V_5V_RAIL
    p_27a_p1 = 25.0 + 2.5 + 3.0 + 6.5 + (27.0 ** 2) * r_pack_ohm + FAN_5V_4010_I_A * V_5V_RAIL
    return {
        "fan_spec": {
            "header": "power-board J10 (+5V_CORE, 建议从 DNP 改为标配)",
            "model_class": "4010 / 5010 5 V 含油/双滚珠排气扇",
            "current_a": FAN_5V_4010_I_A,
            "power_w": round(FAN_5V_4010_I_A * V_5V_RAIL, 2),
            "effective_cfm": FAN_5V_4010_CFM,
            "bom_cny_est": 15.0,
        },
        "limits_c": thermal["limits_C"],
        "by_regime": rows,
        "calc_report_s10_parity": calc_parity,
        "peak_heat_sensitivity_p1_pack": {
            "at_15a_sw_thermal_cap": {
                "p_torso_heat_w": round(p_15a_p1, 2),
                "natural_t25_c": round(25.0 + solve_chimney_dt(p_15a_p1, thermal, 1.0), 1),
                "natural_half_blocked_t25_c": round(25.0 + solve_chimney_dt(p_15a_p1, thermal, 0.5), 1),
                "forced_fan_t25_c": round(25.0 + solve_forced_fan_dt(p_15a_p1, thermal, FAN_5V_4010_CFM, 1.0), 1),
                "forced_fan_half_blocked_t25_c": round(25.0 + solve_forced_fan_dt(p_15a_p1, thermal, FAN_5V_4010_CFM, 0.5), 1),
            },
            "at_27a_conflict3": {
                "p_torso_heat_w": round(p_27a_p1, 2),
                "natural_t25_c": round(25.0 + solve_chimney_dt(p_27a_p1, thermal, 1.0), 1),
                "natural_half_blocked_t25_c": round(25.0 + solve_chimney_dt(p_27a_p1, thermal, 0.5), 1),
                "forced_fan_t25_c": round(25.0 + solve_forced_fan_dt(p_27a_p1, thermal, FAN_5V_4010_CFM, 1.0), 1),
                "forced_fan_half_blocked_t25_c": round(25.0 + solve_forced_fan_dt(p_27a_p1, thermal, FAN_5V_4010_CFM, 0.5), 1),
            },
        },
    }


def build_report() -> dict:
    grounding = load_repo_grounding()
    candidates_eval = [evaluate_candidate(c, grounding) for c in CANDIDATES]
    by_id = {c["id"]: c for c in candidates_eval}
    rec = by_id["P1_3S2P_21700"]
    runner_up = by_id["P2_4S2P_LFP"]

    # Also evaluate 5 V worst-case efficiency (eta = 0.85) sensitivity for recommended pack
    r_rec_ohm = rec["electrical"]["r_int_mohm"] / 1000.0
    eta85_active = evaluate_regime_rails(
        next(r for r in REGIMES if r.id == "active_manipulation"),
        rec["voltage_v"]["nom"],
        r_rec_ohm,
        grounding["thermal"],
        eta_5v=BUCK_5V_ETA_WORST,
    )
    eta85_peak = evaluate_regime_rails(
        next(r for r in REGIMES if r.id == "peak_transient_stall"),
        rec["voltage_v"]["nom"],
        r_rec_ohm,
        grounding["thermal"],
        eta_5v=BUCK_5V_ETA_WORST,
    )

    return {
        "doc_id": "RWC-H1A-POWER-001",
        "maturity_level": 2,
        "honesty_notice": "设计阶段工程计算值（零实物电池包、电源板或热电偶实测）；下单与上电前须完成第 7 节台架验证。",
        "grounding": grounding,
        "baseline_bom_pack": BASELINE_BOM_PACK,
        "drawer_envelope_mm": {
            "outer": list(DRAWER_OUTER_MM),
            "usable_est": list(DRAWER_USABLE_MM),
            "eva_pad_t02": "75 x 58 x 2 mm x2",
        },
        "recommendation": {
            "primary_id": rec["id"],
            "primary_name": rec["name"],
            "runner_up_id": runner_up["id"],
            "runner_up_name": runner_up["name"],
            "bms_spec": "3S 共口智能 BMS（≥ 30 A 持续 / 45 A 1 s 峰值、过充 4.20±0.025 V、过放 2.80 V、NTC 60 °C 保护、主动/被动均衡）",
            "charger_spec": "12.6 V / 3 A CC-CV（建议用 LM74700 理想二极管替代 D2 SS54，或将 DC5521 接独立 BMS 充口以消除 0.4 V / ~14% 能量损失）",
            "fuse_and_sw_budget": "保持 F1/F4 = 30 A 时，核心板固件经 INA219 (0x45) 强制执行：热稳态持续 ≤ 15 A、瞬时总流 ≤ 25 A、单肩(臂+手) ≤ 8 A；正式改版建议将 W05/J5 升 XT60（同步解决 12 V / 5 V 同型 XT30 误插）并配 35–40 A 主保险",
            "fan_spec": "将电源板 J10 (DNP) 改为标配 5 V 4010/5010 排气风扇（0.15 A / 0.75 W，~6 CFM）",
        },
        "candidates": candidates_eval,
        "recommended_eta85_sensitivity": {
            "active_manipulation": {
                "v5_buck_loss_w": eta85_active["rails"]["v5_buck_loss_w"],
                "i_bat_a": eta85_active["rails"]["i_bat_a"],
                "p_cell_gross_w": eta85_active["rails"]["p_cell_gross_w"],
                "runtime_min": round(rec["energy"]["usable_wh"] / eta85_active["rails"]["p_cell_gross_w"] * 60.0, 1),
            },
            "peak_transient_stall": {
                "v5_buck_loss_w": eta85_peak["rails"]["v5_buck_loss_w"],
                "i_bat_a": eta85_peak["rails"]["i_bat_a"],
                "p_cell_gross_w": eta85_peak["rails"]["p_cell_gross_w"],
            },
        },
        "wire_and_fuse_audit": evaluate_wire_and_fuse_margins(rec),
        "thermal_closure": evaluate_thermal_closure(rec, grounding),
    }


# ------------------------------------------------------------------ Self-Verification Invariants (--check)
def run_checks(report: dict) -> list[str]:
    errors: list[str] = []

    def check(cond: bool, msg: str) -> None:
        if not cond:
            errors.append(msg)

    g = report["grounding"]
    c = g["cutoffs"]
    ms = g["manifest_sums"]

    # 1. Cross-repo threshold & manifest parity
    check(abs(c["core_cpp_cut_v"] - 9.9) < 1e-6, f"core.cpp BATT_CUT={c['core_cpp_cut_v']} != 9.9")
    check(abs(c["core_cpp_floor_v"] - 9.0) < 1e-6, f"core.cpp BATT_FLOOR={c['core_cpp_floor_v']} != 9.0")
    check(abs(c["core_cpp_warn_v"] - 10.8) < 1e-6, f"core.cpp BATT_WARN={c['core_cpp_warn_v']} != 10.8")
    check(abs(c["terminations_rs_soft_v"] - c["core_cpp_cut_v"]) < 1e-6, "terminations.rs != core.cpp soft cutoff")
    check(abs(c["terminations_rs_critical_v"] - c["core_cpp_floor_v"]) < 1e-6, "terminations.rs != core.cpp floor cutoff")
    check(abs(c["power_board_uvlo_start_v"] - 10.04) < 0.05, f"UVLO start {c['power_board_uvlo_start_v']}")
    check(abs(c["power_board_uvlo_stop_v"] - 8.51) < 0.05, f"UVLO stop {c['power_board_uvlo_stop_v']}")
    check(abs(ms["v12_steady_no_hands_a"] - 12.5) < 1e-6, f"v12 steady sum {ms['v12_steady_no_hands_a']}")
    check(abs(ms["v12_peak_no_hands_a"] - 27.0) < 1e-6, f"v12 peak sum {ms['v12_peak_no_hands_a']}")
    check(abs(ms["v12_peak_with_2x_p1_a"] - 32.0) < 1e-6, f"v12 peak+2xP1 {ms['v12_peak_with_2x_p1_a']}")
    check(abs(ms["v12_18servo_stall_sum_a"] - 51.6) < 1e-6, f"18 servo stall {ms['v12_18servo_stall_sum_a']}")

    # 2. Thermal chimney equation parity against calc-results.json
    for k, row in report["thermal_closure"]["calc_report_s10_parity"].items():
        diff = abs(row["calc_results_dt_k"] - row["recomputed_dt_k"])
        check(diff <= 0.15, f"thermal chimney parity mismatch on {k}: {row}")

    # 3. Energy conservation & rail sum consistency across every candidate x every regime
    check(len(report["candidates"]) == 4, f"expected 4 candidates, got {len(report['candidates'])}")
    by_id = {x["id"]: x for x in report["candidates"]}
    for cand in report["candidates"]:
        v_nom = cand["voltage_v"]["nom"]
        r_pack = cand["electrical"]["r_int_mohm"] / 1000.0
        usable_wh = cand["energy"]["usable_wh"]
        check(abs(cand["energy"]["nominal_wh"] - v_nom * cand["energy"]["capacity_ah"]) < 0.05, f"{cand['id']} Wh mismatch")
        check(len(cand["regimes"]) == 5, f"{cand['id']} expected 5 regimes")
        for rid, ev in cand["regimes"].items():
            r = ev["rails"]
            # 5 V rail sum: pi + core == total; core == direct + from_3v3
            check(abs(r["v5_pi_a"] + r["v5_core_a"] - r["v5_total_a"]) <= 0.02, f"{cand['id']}.{rid} 5V sum")
            check(abs(r["v5_core_direct_a"] + r["v5_core_from_3v3_a"] - r["v5_core_a"]) <= 0.02, f"{cand['id']}.{rid} 5V core sum")
            # 3.3 V -> 5 V conversion consistency
            check(abs((r["v33_load_w"] / BUCK_3V3_ETA_NOM) / V_5V_RAIL - r["v5_core_from_3v3_a"]) <= 0.02,
                  f"{cand['id']}.{rid} 3.3V->5V conversion")
            # 5 V buck conservation
            check(abs(r["v5_load_w"] + r["v5_buck_loss_w"] - r["v5_buck_in_w"]) <= 0.03, f"{cand['id']}.{rid} 5V buck balance")
            # Battery current sum: I_12v + I_5v_in == I_bat
            check(abs(r["v12_a"] + r["v5_buck_in_a"] - r["i_bat_a"]) <= 0.02, f"{cand['id']}.{rid} I_bat sum")
            # Terminal power & cell gross power conservation
            check(abs(r["v12_gross_w"] + r["v5_buck_in_w"] - r["p_bat_terminal_w"]) <= 0.10, f"{cand['id']}.{rid} P_term sum")
            check(abs(r["p_bat_terminal_w"] + r["pack_i2r_w"] - r["p_cell_gross_w"]) <= 0.10, f"{cand['id']}.{rid} P_cell sum")
            check(abs(r["pack_i2r_w"] - (r["i_bat_a"] ** 2) * r_pack) <= 0.05, f"{cand['id']}.{rid} I^2R check")
            # Runtime formula parity
            exp_rt_min = usable_wh / r["p_cell_gross_w"] * 60.0
            check(abs(cand["runtimes_min"][rid] - exp_rt_min) <= 0.2, f"{cand['id']}.{rid} runtime parity")
            # E-STOP regime must have 0 A on 12 V rail
            if rid == "estop_dual_cutoff":
                check(r["v12_a"] == 0.0, f"{cand['id']} estop 12 V not 0 A")
                check(r["v5_pi_a"] > 0.0 and r["v5_core_a"] > 0.0, f"{cand['id']} estop must keep 5 V alive")

    # 4. Candidate screening physics assertions
    p1 = by_id["P1_3S2P_21700"]
    p2 = by_id["P2_4S2P_LFP"]
    p3 = by_id["P3_3S_LFP"]
    p4 = by_id["P4_3S_LIPO"]
    check(p1["verdict"] == "RECOMMENDED" and not p1["blockers"], f"P1 should be RECOMMENDED: {p1['blockers']}")
    check(p1["compatibility"]["servo_vmax_ok"] and p1["compatibility"]["soft_cutoff_compatible"]
          and p1["compatibility"]["uvlo_start_compatible"] and p1["compatibility"]["uvlo_stop_25a_at_cut_ok"]
          and p1["compatibility"]["c_rate_ok"] and p1["compatibility"]["drawer_fit_ok"]
          and p1["compatibility"]["runtime_ok"], "P1 must satisfy all core gates")
    check(p2["verdict"] == "RUNNER_UP_NEEDS_12V_BUCK" and not p2["compatibility"]["servo_vmax_ok"],
          "P2 must flag >12.6 V servo overvoltage")
    check(p3["verdict"] == "REJECT_VOLTAGE_INCOMPATIBLE"
          and not p3["compatibility"]["soft_cutoff_compatible"]
          and not p3["compatibility"]["uvlo_start_compatible"],
          "P3 must flag 9.6 V < 9.9 V soft cutoff & < 10.04 V UVLO start")
    check(p4["verdict"] == "NOT_RECOMMENDED_BENCH_ONLY"
          and not p4["compatibility"]["drawer_fit_ok"]
          and not p4["safety_life"]["has_integrated_bms"],
          "P4 must flag drawer length & missing integrated BMS")

    # 5. Peak 33-38 A reproduction (STATUS-001 #5) and fan thermal benefit
    check(32.0 <= p1["electrical"]["i_bat_peak_27a_12v_a"] <= 34.5, "P1 27 A 12 V peak total bat current")
    check(37.0 <= p1["electrical"]["i_bat_peak_32a_12v_a"] <= 39.5, "P1 32 A 12 V peak total bat current")
    pk_15 = report["thermal_closure"]["peak_heat_sensitivity_p1_pack"]["at_15a_sw_thermal_cap"]
    check(pk_15["forced_fan_half_blocked_t25_c"] < 60.0 < pk_15["natural_half_blocked_t25_c"],
          "J10 exhaust fan must reduce half-blocked peak torso air below 60 C")

    return errors


def _print_summary(report: dict) -> None:
    rec_id = report["recommendation"]["primary_id"]
    print(f"RWC-H1A 电池选型与整机功率/热/续航核算（{report['doc_id']}，成熟度 {report['maturity_level']} 级，零实测）")
    g = report["grounding"]
    c = g["cutoffs"]
    ms = g["manifest_sums"]
    print(f"门限单源核对：core.cpp ({c['core_cpp_warn_v']}/{c['core_cpp_cut_v']}/{c['core_cpp_floor_v']} V) "
          f"== terminations.rs ({c['terminations_rs_soft_v']}/{c['terminations_rs_critical_v']} V) | "
          f"TPS568230 UVLO {c['power_board_uvlo_start_v']}/{c['power_board_uvlo_stop_v']} V")
    print(f"清单 12 V 合计：稳态 {ms['v12_steady_no_hands_a']}/{ms['v12_steady_with_2x_p1_a']} A，"
          f"峰值 {ms['v12_peak_no_hands_a']}/{ms['v12_peak_with_2x_p1_a']} A，"
          f"4 口 eFuse {ms['v12_4port_efuse_sum_a']} A，18 舵机同堵 {ms['v12_18servo_stall_sum_a']} A\n")

    print("== 4 套候选电池包对比 ==")
    for x in report["candidates"]:
        mark = "*" if x["id"] == rec_id else " "
        rt = x["runtimes_min"]
        print(f"{mark} {x['id']:<16} {x['voltage_v']['nom']:>4.1f}V/{x['energy']['capacity_ah']:>4.1f}Ah "
              f"({x['energy']['nominal_wh']:>5.1f}Wh) | {x['mechanical_cost']['mass_g']:>5.0f}g ¥{x['mechanical_cost']['bom_cny']:>3.0f} | "
              f"巡航 {rt['cruise_sensing']:>5.1f}m / 作业 {rt['active_manipulation']:>4.1f}m | {x['verdict']}")
        for b in x["blockers"]:
            print(f"    [BLOCKER] {b}")
    print("\n== 推荐方案 (P1_3S2P_21700) 5 工况母线与躯干热核算 ==")
    p1 = next(x for x in report["candidates"] if x["id"] == rec_id)
    for rid, ev in p1["regimes"].items():
        r = ev["rails"]
        th = ev["torso_thermal"]
        print(f"  {rid:<22} 12V={r['v12_a']:>5.2f}A  5V={r['v5_total_a']:>5.2f}A(3.3V={r['v33_subrail_a']:>4.2f}A)  "
              f"I_bat={r['i_bat_a']:>5.2f}A  P_cell={r['p_cell_gross_w']:>6.2f}W  "
              f"续航={p1['runtimes_min'][rid]:>6.1f}m  "
              f"T25自然/半堵={th['natural_t25_c']:>4.1f}/{th['natural_half_blocked_t25_c']:>4.1f}°C  "
              f"风扇/半堵={th['forced_fan_t25_c']:>4.1f}/{th['forced_fan_half_blocked_t25_c']:>4.1f}°C")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="RWC-H1A battery selection & full-robot power/thermal/runtime budget.")
    ap.add_argument("--json", action="store_true", help="Emit deterministic machine-readable JSON report.")
    ap.add_argument("--check", action="store_true", help="Verify all cross-repo parity, conservation, and screening invariants.")
    args = ap.parse_args(argv)

    report = build_report()
    errors = run_checks(report)

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        _print_summary(report)
        if args.check:
            if errors:
                print("\nCHECK FAILED:")
                for e in errors:
                    print(f"  - {e}")
            else:
                print("\npower-budget check: PASS (4 candidates x 5 regimes, cross-repo parity & energy conservation verified)")

    if args.check and errors:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
