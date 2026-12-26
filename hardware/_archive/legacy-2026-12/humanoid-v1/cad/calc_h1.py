"""RWC-H1 计算：质量、重心、倾覆角（三种工况）、各口电流与续航、锁扣/磁铁/触点受力、肩部力矩、越障。
    python calc_h1.py  -> ../calc/calc-results.json, ../calc/calc-report.md
打印件质量取 PrusaSlicer 切片净重（print-estimates.csv）；外购件取商品页或估计值（标“估”）。全部为设计计算，未实测。
"""
import csv, json, math, os
import numpy as np
import h1, h1_limbs as L
from h1_base import P, I, SV, ZE, ZWP, ZSP, XA, PX
ZS = P["ZS"] + P["ZL"]          # 抬高后的肩轴高度

HERE = os.path.dirname(os.path.abspath(__file__))
OUTD = os.path.join(HERE, "..", "calc"); os.makedirs(OUTD, exist_ok=True)
META = json.load(open(os.path.join(HERE, "build", "parts.json")))
G = 9.81

# ---- 质量 ----
SLICE = {}
for r in csv.DictReader(open(os.path.join(HERE, "print-estimates.csv"))):
    try: SLICE[r["part"]] = float(r["net_g"])
    except ValueError: pass
STEEL, ALU = 7.93, 2.70
BUY_G = {   # 外购/切割件单件质量 g，来源：页=商品页，估=估计/按体积×密度
    "servo": (69, "估：ST3215 未见官方净重，按同尺寸 30 kg 舵机"), "servo_horn": (3, "估"),
    "rail": (round(54.55 * ALU), "按体积×铝密度"), "estop": (40, "估"), "estop_ring": (3, "估"), "power_button": (12, "估"),
    "charge_port": (4, "估"), "battery": (400, "估：3S2P 18650 含 BMS"), "power_board": (55, "估"), "core_board": (45, "估"),
    "pi5": (95, "估：Pi 5 46 g + 主动散热 + 支架"), "latch_plate": (round(3.66 * STEEL), "按体积×不锈钢密度"), "latch_springs": (1, "估"),
    "predet_switch": (1, "估"), "pcb_a": (5, "估"), "pogo": (3, "估：15 根（大 6、信号 9），大针较重，按原值"), "stops": (2, "估"), "dowels": (1, "估"), "mags_a": (4, "按体积"),
    "pcb_b": (5, "估"), "pads_b": (0, "-"), "mags_b": (4, "按体积"), "face_plate": (28, "按体积×亚克力 1.19"),
    "head_camera": (30, "估"), "head_lens": (2, "估"), "head_display": (48, "估"), "head_screen": (0, "-"), "speaker": (25, "估"),
    "head_board": (12, "估"), "wrist_camera": (8, "估"), "wrist_lens": (1, "估"), "arm_board": (8, "估"), "rods": (13, "按体积"),
    "load_cell": (9, "按体积"), "gripper_pcb": (6, "估"), "pivot_shaft": (17, "按体积"), "pivot_bearings": (24, "估：608ZZ 12 g x2"),
    "dampers": (6, "估"), "chassis_board": (20, "估"), "torso_hw": (45, "估：铜柱 12 根 + M5 螺钉、T 型螺母"),
}
WIRING_G = 560   # 线束（37 种 50 根）、螺钉、热熔螺母、6800 x7、6806 x4 等未逐件建模的小件合计，估；逐件见 bom/hardware.csv、bom/cables.csv
def part_mass(p):
    d = META["parts"][p]
    if d["kind"] == "print":
        if p in SLICE: return SLICE[p], "切片净重"
        return d["volume_cm3"] * 1.27 * 0.6, "按体积估"
    m, src = BUY_G[p]; return m, src

def masses(pose, extra=()):
    rows = []
    for inst, part, m, mod, ex in META["instances"][pose]:
        mm, src = part_mass(part)
        c = np.array(m) @ np.array(META["parts"][part]["com"] + [1.0])
        rows.append((inst, part, mod, mm, c[:3]))
    for name, mod, mm, pos in extra: rows.append((name, name, mod, mm, np.array(pos, float)))
    # 线束等按模块分摊到模块重心
    return rows

def cog(rows):
    M = sum(r[3] for r in rows); c = sum(r[3] * r[4] for r in rows) / M
    return M, c

WHEEL_X = L.XWS + 4 + P["WHEEL_W"] / 2
CONTACT = [(sx * WHEEL_X, sy * 120.0) for sx in (1, -1) for sy in (1, -1)]   # 轮接地点 (x, y)

def tip_angles(c):
    """静态倾覆角：重心到支撑多边形各边水平距离 / 重心高度。"""
    x, y, z = c; xs, ys = WHEEL_X, 120.0
    d = {"前": ys - y, "后": ys + y, "右": xs - x, "左": xs + x}
    return {k: round(math.degrees(math.atan2(v, z)), 1) for k, v in d.items()}, d

def main():
    res = {}
    wiring = [("wiring_torso", "torso", WIRING_G * 0.5, (0, 0, 260)), ("wiring_arms", "arm_r", WIRING_G * 0.15, (150, 0, 300)),
              ("wiring_arml", "arm_l", WIRING_G * 0.15, (-150, 0, 300)), ("wiring_chassis", "chassis", WIRING_G * 0.15, (0, 0, 100)),
              ("wiring_head", "head", WIRING_G * 0.05, (0, 0, 560))]
    rows = masses("rest", wiring)
    M, c = cog(rows)
    mods = {}
    for r in rows:
        k = r[2].replace("grip_", "gripper_")
        mods.setdefault(k, 0.0); mods[k] += r[3]
    res["mass_total_g"] = round(M); res["cog_rest_mm"] = [round(v, 1) for v in c]
    res["mass_by_module_g"] = {k: round(v) for k, v in sorted(mods.items())}
    printed = sum(r[3] for r in rows if META["parts"].get(r[1], {}).get("kind") == "print")
    res["mass_printed_g"] = round(printed)
    # 整机尺寸
    hi = max(r[4][2] for r in rows)
    res["height_mm"] = 680 + int(P["ZL"]); res["fingertip_limp_z_mm"] = round(ZSP + P["ZL"] - 120.0, 1); res["track_mm"] = round(2 * WHEEL_X); res["wheelbase_mm"] = 240
    # 工况 0：静止（rest）
    a0, d0 = tip_angles(c); res["tip_rest_deg"] = a0
    # 工况 1：右臂前平举（hold）+ 300 g
    Tg = None
    for inst, part, m, mod, ex in META["instances"]["hold"]:
        if inst == "gripper_body_r": Tg = np.array(m)
    obj = Tg @ np.array([0, 0, 52 + 40, 1.0])        # 夹爪指尖中段（局部 z_l ≈ 92）
    rows1 = masses("hold", wiring + [("payload", "payload", 300.0, obj[:3])])
    M1, c1 = cog(rows1); a1, d1 = tip_angles(c1)
    res["case1_hold300"] = dict(payload_pos_mm=[round(v) for v in obj[:3]], mass_g=round(M1), cog_mm=[round(v, 1) for v in c1], tip_deg=a1,
                                min_tip_deg=min(a1.values()))
    # 工况 2：10° 坡（任一方向），裕量 = 倾覆角 - 10°
    res["case2_slope10"] = {k: round(v - 10.0, 1) for k, v in a0.items()}
    res["case2_slope10_with_hold"] = {k: round(v - 10.0, 1) for k, v in a1.items()}
    # 工况 3：急停减速。前倾临界减速度 a = g * (前边距 / 重心高)
    a_crit = G * d0["前"] / c[2]; a_crit1 = G * d1["前"] / c1[2]
    v = 45 / 60 * math.pi * P["WHEEL_D"] / 1000
    res["case3_estop"] = dict(speed_mps=round(v, 3), a_crit_rest=round(a_crit, 2), a_crit_hold=round(a_crit1, 2),
                              wheel_lock_decel_mu07=round(0.7 * G, 2), ramp_limit_recommend=round(min(a_crit, a_crit1) * 0.5, 2),
                              stop_dist_at_ramp_mm=round(v * v / (2 * min(a_crit, a_crit1) * 0.5) * 1000))
    # ---- 肩部受力：右臂前平举 + 300 g ----
    arm_rows = [r for r in rows1 if r[2] in ("arm_r", "grip_r", "payload") and not r[0].startswith(("socket", "latch", "predet", "btn", "pcb_a", "pogo", "stops", "dowels", "mags_a", "mag_posts"))]
    # 插座侧零件属于躯干，不计入；插头及之后的都算悬臂
    arm_rows = [r for r in arm_rows if not (r[0].endswith("_sr") and r[0].split("_sr")[0] in ("socket", "socket_cap", "mag_posts", "latch_plate", "latch_springs", "predet", "btn", "pcb_a", "pogo", "stops", "dowels", "mags_a"))]
    Ma, ca = cog(arm_rows)
    W = Ma / 1000 * G
    r = ca - np.array([PX, h1.Y_BODY, ZS])                  # 相对肩口中心
    Mvec = np.cross(r / 1000, np.array([0, 0, -W]))  # N·m，世界坐标
    # 接口局部：z_l = +X（轴向），u = +Y（按钮方向），v = +Z
    M_bend = math.hypot(Mvec[1], Mvec[2]); M_tor = abs(Mvec[0])
    lever = I["flange_r"] / 1000                     # 绕法兰下缘翻转，锁扣合力在轴线附近
    F_latch = M_bend / lever
    # S1 肩俯仰力矩（绕 X 轴，过 ZS）
    rS1 = ca - np.array([0, h1.Y_BODY, ZS]); T_S1 = abs(np.cross(rS1 / 1000, [0, 0, -W])[0])
    res["shoulder"] = dict(arm_mass_g=round(Ma), arm_cog_rel_port_mm=[round(v) for v in r], shear_N=round(W, 1), bend_Nm=round(M_bend, 2),
                           torsion_Nm=round(M_tor, 2), latch_force_N=round(F_latch), S1_torque_Nm=round(T_S1, 2),
                           S1_torque_kgcm=round(T_S1 / G * 100, 1), ST3215_stall_kgcm=30, ST3215_rated_kgcm=10,
                           S1_ratio_of_stall=round(T_S1 / G * 100 / 30, 2), S1_servo="STS3250（50 kg·cm 峰值 / 16 额定，同外形）",
                           S1_ratio_of_STS3250_stall=round(T_S1 / G * 100 / 50, 2), S1_ratio_of_STS3250_rated=round(T_S1 / G * 100 / 16, 2))
    # 同样 300 g，屈肘贴身端着（rest 姿态）时 S1 力矩
    Tr = None
    for inst, part, m, mod, ex in META["instances"]["rest"]:
        if inst == "gripper_body_r": Tr = np.array(m)
    objr = Tr @ np.array([0, 0, 92, 1.0])
    rows_r = masses("rest", wiring + [("payload", "payload", 300.0, objr[:3])])
    arm_r_rows = [x for x in rows_r if x[2] in ("arm_r", "grip_r", "payload")]
    Mar, car_ = cog(arm_r_rows)
    T_S1r = abs(np.cross((car_ - np.array([0, h1.Y_BODY, ZS])) / 1000, [0, 0, -Mar / 1000 * G])[0])
    res["shoulder"]["S1_torque_rest_carry_kgcm"] = round(T_S1r / G * 100, 1)
    res["shoulder"]["S1_torque_rest_carry_ratio_of_stall"] = round(T_S1r / G * 100 / 30, 2)
    res["shoulder"]["S1_torque_rest_carry_ratio_STS3250_rated"] = round(T_S1r / G * 100 / 16, 2)
    # 肘 S3：前臂 + 夹爪 + 300 g，前臂水平（hold 姿态）
    fa = [x for x in rows1 if x[2] in ("arm_r", "grip_r", "payload") and (x[0].split("_r")[0] in ("forearm", "grip_sleeve", "teach_button", "wrist", "wrist_flange", "wrist_camera", "wrist_lens", "S4", "S4_horn", "S5", "S5_horn", "S3_horn") or x[2] in ("grip_r", "payload") or x[0].endswith("_wr"))]
    Mf, cf = cog(fa)
    Thold = np.array(META["instances"]["hold"][0][2]) if False else None
    zE = None
    for inst, part, m, mod, ex in META["instances"]["hold"]:
        if inst == "forearm_r": TF = np.array(m)
    e_axis_pt = TF @ np.array([0, 0, ZE - 0 * 0 - 0 + 0, 1.0])   # 肘轴上一点（前臂零位坐标 (·,0,ZE)）
    T_S3 = abs(np.cross((cf - e_axis_pt[:3]) / 1000, [0, 0, -Mf / 1000 * G])[0])
    res["shoulder"]["S3_elbow_hold_kgcm"] = round(T_S3 / G * 100, 1); res["shoulder"]["S3_ratio_of_ST3215_stall"] = round(T_S3 / G * 100 / 30, 2)
    rows_e = masses("hold", wiring)
    arm_e = [x for x in rows_e if x[2] in ("arm_r", "grip_r")]
    Mae, cae = cog(arm_e)
    res["shoulder"]["S1_torque_hold_noload_kgcm"] = round(abs(np.cross((cae - np.array([0, h1.Y_BODY, ZS])) / 1000, [0, 0, -Mae / 1000 * G])[0]) / G * 100, 1)
    # 锁扣强度（PETG 锁槽台阶剪切 + 承压）：啮合弧 146°，半径 ~22 mm
    arc = math.radians(146) * 22.0
    shear_area = arc * (I["spig_len"] - abs(I["groove_z"][0]) )          # 锁槽下方台阶高 4.6 mm
    bear_area = arc * (I["spig_r"] - I["lock_r"])
    tau, sig = 15.0, 30.0                       # PETG 层间剪切、承压许用（估，MPa）
    res["latch"] = dict(engage_arc_deg=146, shear_area_mm2=round(shear_area), bear_area_mm2=round(bear_area),
                        shear_cap_N=round(shear_area * tau), bear_cap_N=round(bear_area * sig),
                        margin_vs_hold=round(min(shear_area * tau, bear_area * sig) / F_latch, 1),
                        key_force_N=round(M_tor / (I["key_r"] / 1000)), key_bear_area_mm2=round(2 * I["key_len"] * 2.5),
                        key_margin=round(2 * I["key_len"] * 2.5 * sig / max(M_tor / (I["key_r"] / 1000), 1e-6), 1))
    # 磁铁与触点力
    from h1_base import PINS, PIN_SPEC, pad_depth, pin_force
    nb = sum(1 for p in PINS if p[3] == "big"); ns = len(PINS) - nb
    H0, dH = I["stop_h"], 0.15                    # 止位面高度与共模误差（估）
    def tot(dh): return sum(pin_force(k, H0 + pad_depth(n, k) + dh) for n, x, y, k in PINS)
    tot_mid, tot_max = tot(0.0), tot(-dH)
    per = {f"{n}({k})": dict(h_mm=round(H0 + pad_depth(n, k), 2), compress_mm=round(PIN_SPEC[k]["h_max"] - H0 - pad_depth(n, k), 2),
                             left_to_min_mm=round(H0 + pad_depth(n, k) - dH - PIN_SPEC[k]["h_min"], 2),
                             force_N=round(pin_force(k, H0 + pad_depth(n, k)), 2)) for n, x, y, k in PINS}
    mag_pair = 8.0        # 估：Φ6x5 N42 磁铁对吸，磁铁面间隙 0.7 mm（含两片 0.1 盖片）；按 Φ6x4 N35 0.3 mm 时 8.3 N、0.7 mm 时约 6 N，乘 N42/N35 剩磁平方 1.2 和长度 5/4 约 1.1 推算，待测
    k_fs = 69000 * 0.4 ** 4 / (8 * 3.6 ** 3 * 6)          # 浮动压簧：304 G=69 GPa，线径 0.4，中径 3.6，有效 6 圈
    fs_seat, fs_free = k_fs * (8.0 - 4.6), k_fs * (8.0 - 5.6)          # 簧窝底到口板背面 4.9（插合）/ 5.9（未插合），减 0.3 垫片
    C = 3.6 / 0.4; Kw = (4 * C - 1) / (4 * C - 4) + 0.615 / C
    tau_fs = Kw * 8 * fs_seat * 3.6 / (math.pi * 0.4 ** 3)
    res["magnet_contact"] = dict(pins=len(PINS), pins_big=nb, pins_sig=ns, per_pin=per, pins_total_mid_N=round(tot_mid, 1),
                                 pins_total_max_N=round(tot_max, 1), magnet_pairs=4, magnet_pair_N_est=mag_pair,
                                 magnets_total_N=round(4 * mag_pair, 1),
                                 float_spring=dict(n=2, k_N_per_mm=round(k_fs, 2), free_mm=8.0, solid_mm=3.2, work_seated_mm=4.6, work_free_mm=5.6, solid_margin_mm=1.4, solid_margin_worst_mm=round(1.4 - 0.64, 2),
                                                   solid_stack="插头法兰到 B 面 ±0.15、插座深 ±0.15、簧窝深 ±0.1、铜柱 ±0.05、口板厚 ±0.16、垫片 ±0.03，全取最坏 0.64", washer="Φ6×Φ3.0×0.3 不锈钢垫片，垫片在口板上的支承环最少 0.7（口板横移 0.4、垫片游隙 0.1）",
                                                   F_seated_each_N=round(fs_seat, 2), F_unseated_each_N=round(fs_free, 2), tau_MPa=round(tau_fs), Wahl=round(Kw, 3)),
                                 seat_margin=round(4 * mag_pair / tot_max, 2), seat_margin_with_springs=round((4 * mag_pair + 2 * fs_seat) / tot_max, 2),
                                 stop_load_min_N=round(4 * mag_pair - tot_max, 1),
                                 pull_out_N_est=round(4 * mag_pair - tot_mid, 1),
                                 latch_cam=dict(nose="1.5×45°", nose_front_r=round(I["spig_r"] - 1.5, 2), lock_r=I["lock_r"], cam_margin_mm=round(I["lock_r"] - (I["spig_r"] - 1.5), 2),
                                                radial_play_mm=round(I["bore_r"] - I["spig_r"], 2), seat_bore_r=round(I["pcb_r"] + 0.25, 2), seat_lip_min_mm=round(I["spig_r"] - 1.5 - I["pcb_r"] - 0.25, 2),
                                                plate_edge="锁板朝对接面一侧孔沿倒角 C0.3，导入余量再加 0.3",
                                                note="推入时锥面要把锁板顶开 1.2；前端半径必须小于锁止圆弧半径。几何核对，未试插"),
                                 lip=dict(gap_above_seated_mm=I["lip_gap"], gap_worst_mm=round(I["lip_gap"] - 0.35 - 0.2, 2),
                                          gap_stack="插头法兰到 B 面 ±0.15、插座端面到台阶 ±0.15、铜柱 ±0.05，最坏 0.35；锁板轴向余隙 0.2",
                                          overlap_mm=round(I["pcb_a_r"] - I["lip_r"], 2), overlap_min_mm=round(I["pcb_a_r"] - I["lip_r"] - 0.4 - 0.1, 2),
                                          stop_to_lip_mm=round(I["lip_r"] - (16.0 ** 2 + 6.0 ** 2) ** 0.5 - 2.78, 2), guard_to_lip_mm=round(I["lip_r"] - I["guard_r"], 2), float_mm=0.4),
                                 force_path=f"磁铁装在 A 面护板（随浮动口板动），磁力、顶针反力都在两块板之间闭合；浮动压簧把口板推向 B 面，助力，不计入吸合系数；插座上限位台阶在插合位置上方 {I['lip_gap']:.1f}，不承力，只在拔出时挡住口板")
    # ---- 电：各口电流与续航 ----
    S_idle, S_typ, S_peak = 0.20, 0.55, 2.7          # ST3215：空载、带载平均（估）、堵转（页）
    ports = {
        "颈口（头）": dict(srv=2, v5=0.25 + 0.20 + 0.10 + 0.05, note="2 舵机 + 屏 + 摄像头 + 声卡 + 板"),
        "右肩口（右臂+夹爪）": dict(srv=6, v5=0.15 + 0.05, note="5 臂舵机 + 夹爪舵机 + 腕摄像头 + 称重"),
        "左肩口（左臂+夹爪）": dict(srv=6, v5=0.15 + 0.05, note="同右"),
        "腰口（底盘）": dict(srv=4, v5=0.10, note="4 轮舵机（轮式模式）+ 底盘板"),
    }
    lim = {"颈口（头）": 3.0, "右肩口（右臂+夹爪）": 8.0, "左肩口（左臂+夹爪）": 8.0, "腰口（底盘）": 8.0}
    pr = {}
    for k, v in ports.items():
        n = v["srv"]
        typ = n * S_typ if "腰" in k else (n * S_idle + 2 * S_typ)
        sp = 4.2 if "肩" in k else S_peak            # 肩口：S1/S2 为 STS3250，堵转 4.2 A
        peak2 = min(n, 2) * sp + max(0, n - 2) * S_typ
        allstall = (2 * 4.2 + (n - 2) * S_peak) if "肩" in k else n * S_peak
        pr[k] = dict(servos=n, i12_idle=round(n * S_idle, 2), i12_typ=round(typ, 2), i12_two_stall=round(peak2, 2), i12_all_stall=round(allstall, 1),
                     efuse_A=lim[k], i5=round(v["v5"], 2), note=v["note"],
                     per_pin_12V_A=round(lim[k] / 6, 2), per_pin_12V_with_share_A=round(lim[k] / 6 * 1.5, 2))
    res["ports"] = pr
    pin_rating = 3.0
    from h1_base import PINS as _P, PIN_SPEC as _S
    rb = _S["big"]["rated_A"]; n12 = sum(1 for p in _P if p[0] == "12V"); ng = sum(1 for p in _P if p[0] == "GND" and p[3] == "big"); n5 = sum(1 for p in _P if p[0] == "5V")
    i12 = 8.0 * 1.10; i5 = 1.2                    # 12 V 限流设 8 A，按限流精度 +10% 取 8.8 A（数据手册精度待核）；5 V 限流 1.2 A
    ig = i12 + i5
    res["pin_check"] = dict(pin_rating_A=rb, worst_port_A=i12, efuse_set_A=8.0, efuse_tol="+10%（估，待按 TPS25982 数据手册核）", v12_pins=n12,
                            per_pin_A=round(i12 / n12, 2), with_unequal_share_A=round(i12 / n12 * 1.5, 2),
                            margin=round(rb / (i12 / n12 * 1.5), 2), one_open_A=round(i12, 2) if n12 > 1 else None, one_open_margin=round(rb / i12, 2),
                            gnd_pins=ng, gnd_total_A=round(ig, 2), gnd_per_pin_A=round(ig / ng, 2), gnd_with_unequal_A=round(ig / ng * 1.5, 2),
                            gnd_margin=round(rb / (ig / ng * 1.5), 2), gnd_one_open_A=round(ig / (ng - 1) * 1.5, 2) if ng > 1 else None,
                            gnd_one_open_margin=round(rb / (ig / (ng - 1) * 1.5), 2),
                            v5_pins=n5, v5_limit_A=i5, v5_per_pin_A=round(i5 / n5, 2), v5_margin=round(rb / (i5 / n5), 1),
                            v5_budget_A=round(4 * i5 * 1.15 + 5.0 + 1.2, 1), v5_buck_A=12.0, v5_margin_buck=round(12.0 / (4 * i5 * 1.15 + 5.0 + 1.2), 2),
                            v5_budget_note="四口各 1.2 A（限流公差 +15%，估）+ 树莓派 5 A + 核心板自身约 1.2 A（ESP32-S3 0.35、USB2514B 0.1、胸前灯带约 0.6、其他 0.15，估），对 5 V 12 A 降压",
                            pcb_a=dict(layers="4 层，内外层 2 oz", v12_path="12 V 在 L1、L3 铺铜，经 u = −5.1、0、+5.1 三条针间缝（每条约 1.3 mm）到中心焊线点；地在 L2、L4 整面",
                                       ipc2221_2oz_1p3mm_ext_A=6.5, ipc2221_2oz_1p3mm_int_A=3.3, v12_capacity_A=round(3 * (6.5 + 3.3), 1), v12_need_A=round(i12, 1),
                                       note="IPC-2221 温升 20 ℃ 估算；单条缝 L1+L3 合 9.8 A，三条并联约 29 A，断一根 12 V 针时 8.8 A 全走一侧也够"),
                            usb_gnd_share_A=dict(direct=round(ig * 0.018 / (0.018 + 0.174), 2), with_1ohm=round(ig * 0.018 / (0.018 + 0.174 + 1.0), 3),
                                                 with_1ohm_one_gnd_open=round(ig * 0.027 / (0.027 + 0.174 + 1.0), 3),
                                                 note="大地路约 18 mΩ、USB 地路约 174 mΩ（复审粗估）；核心侧 USB 地经 1 Ω 并 100 nF 接地"),
                            harness="Mini-Fit Jr. 6P，每线一针：12 V 2、地 3、5 V 1；断一针时 12 V 单针 8.8 A、地单针约 5 A（均分，线束无 1.5 不均系数）；额定按 Molex 降额表待核")
    # 续航
    E = 3 * 3.6 * 2 * 2.5      # 3S2P，2500 mAh 电芯：Wh
    usable = E * 0.8
    pi = 6.5; core = 1.0; head5 = 0.6 * 5; conv = 0.88
    sc = {
        "待机陪伴（头动、臂静止保持、不行走）": (8 * S_idle * 12 + 2 * S_typ * 12 * 0.3 + 4 * 0 + 0) + (pi + core + head5) / conv,
        "桌面操作（单臂干活，不行走）": (16 * S_idle * 12 + 4 * S_typ * 12) + (pi + core + head5 + 1.5) / conv,
        "边走边看（底盘行驶 50%，臂静止）": (12 * S_idle * 12 + 4 * S_typ * 12 * 0.5) + (pi + core + head5) / conv,
    }
    res["battery"] = dict(config="3S2P 18650（2.5 Ah 电芯，估）", energy_Wh=round(E, 1), usable_Wh=round(usable, 1),
                          scenarios={k: dict(power_W=round(v, 1), runtime_h=round(usable / v, 1)) for k, v in sc.items()})
    # 越障（准静态，四驱）：前轮爬台阶需后轮推力 ≤ μ·后轮载荷
    r_w = P["WHEEL_D"] / 2
    climb = {}
    for mu in (0.5, 0.6, 0.7):
        phi = 2 * math.atan(mu)
        climb[str(mu)] = round(r_w * (1 - math.cos(phi)), 1)
    Wf = M / 1000 * G / 4
    phi6 = 2 * math.atan(0.6)
    N = Wf / (math.cos(phi6) + 0.6 * math.sin(phi6))
    res["climb"] = dict(wheel_r_mm=r_w, step_max_mm_by_mu=climb, wheel_torque_need_Nm_mu06=round(0.6 * N * r_w / 1000, 2),
                        ST3215_rated_Nm=round(10 * G / 100, 2), ST3215_stall_Nm=round(30 * G / 100, 2),
                        rocker_deg=6, rocker_wheel_dz_mm=round(2 * WHEEL_X * math.sin(math.radians(6))),
                        pod_bottom_z=40, beam_bottom_z=46, body_bottom_z=70, design_step_mm=25)
    json.dump(res, open(os.path.join(OUTD, "calc-results.json"), "w"), ensure_ascii=False, indent=1)
    print(json.dumps(res, ensure_ascii=False, indent=1))

if __name__ == "__main__":
    main()
