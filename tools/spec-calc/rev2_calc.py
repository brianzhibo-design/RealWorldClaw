# RWC 模块标准 2.0 草案用算式。运行：python3 -I rev2_calc.py
# 依赖同目录 geom_core.py（坐标与焊盘尺寸与规范 2.2 节一致）。
import math, os, sys, itertools
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from geom_core import POS, NAMES, xf, contacts, det_seated, wrong, MOD_GND_NET, PAD_R, C

nm = lambda k: NAMES[k]
SHORT = {1, 2}           # VBUS、DET 用短针
LONG = set(POS) - SHORT  # 其余 6 根用长针

print("== R1 剥离顺序（短针 VBUS/DET，长针其余）==")
# 长针 0907-1（最大工作高度 6.99）、短针 0907-0（6.48），止位 6.0 → 名义 c_L 0.99、c_S 0.48；共模 ±0.15，长短差 0.51±0.05
worst = {}
edges = [("左边 x=0", lambda p: p[0]), ("右边 x=20", lambda p: 20 - p[0]),
         ("上边 y=0", lambda p: p[1]), ("下边 y=20", lambda p: 20 - p[1])]
for cS in (0.33, 0.48, 0.63):
    for dl in (0.46, 0.51, 0.56):
        cL = cS + dl
        for name, dist in edges:
            ang = {k: (cS if k in SHORT else cL) / dist(POS[k]) for k in POS}
            margin = ang[5] - ang[1]  # GND 断开角 − VBUS 断开角，>0 表示 GND 后断
            key = name
            if key not in worst or margin < worst[key][0]:
                worst[key] = (margin, cS, cL, ang[1], ang[5], ang[2])
for k, (m, cS, cL, av, ag, ad) in worst.items():
    print("%s：最坏 c_S=%.2f c_L=%.2f，VBUS 断 %.4f rad，GND 断 %.4f rad，DET 断 %.4f rad，GND 晚断 %.4f rad（按 20 rad/s 为 %.2f ms）%s" % (
        k, cS, cL, av, ag, ad, m, m / 20 * 1000, "OK" if m > 0 else "不满足"))
print("条件：c_L/c_S > max(d_GND/d_VBUS) = %.3f（上边）" % (11.27 / 8.73))

print("\n== R2 定位间隙内的接触（定位销完好，偏移量为顶针相对焊盘）==")
def check_play(dx_max, th_deg, rt, det_r):
    PAD_R[2] = det_r
    bad_wrong, lost = set(), set()
    for k in range(-10, 11):
        th = math.radians(th_deg * k / 10)
        for a in range(0, 360, 10):
            t = (dx_max * math.cos(math.radians(a)), dx_max * math.sin(math.radians(a)))
            cs = contacts(th, t, rt)
            for i in POS:
                if (i, i) not in cs: lost.add(nm(i))
            for w in wrong(cs): bad_wrong.add((nm(w[0]), nm(w[1])))
    PAD_R[2] = 0.5
    return lost, bad_wrong
# 公差（假设，见正文 2.5）：B 孔径 +0.08/-0.08 → 小孔 Ø2.15 最大 Ø2.23，径向余隙 ≤0.115；
# 孔位 ±0.075（板厂公布值）两块板各一次；A 面销在 A 板孔中的余隙 ≤0.09；顶针贴片偏移 ±0.05（假设）
terms = [0.115, 0.075, 0.075, 0.09, 0.05]
wc = sum(terms); rss = math.sqrt(sum(x * x for x in terms))
th_wc = math.degrees((0.25 + 0.075 + 0.075 + 0.09) / 14.0)  # 长孔宽 3.30±0.2 → 最窄 3.10（> 销最大 3.008），最宽 3.50，余隙 0.25
print("平移：最坏累加 %.3f mm，平方和根 %.3f mm；转角（大销在长孔宽度方向的余隙 / 销距 14 mm）最坏 %.2f°" % (wc, rss, th_wc))
for det_r in (0.5, 0.6):
    for dx, lab in ((rss, "平方和根"), (wc, "最坏累加")):
        lost, bw = check_play(dx, th_wc, 0.25, det_r)
        print("  DET 焊盘 Ø%.1f，%s 偏移 %.3f + 转 ±%.2f°，顶针头 Ø0.5：失去接触 %s；错接 %s" % (
            2 * det_r, lab, dx, th_wc, sorted(lost) or "无", sorted(bw) or "无"))

print("\n== R3 并接门槛（DET 焊盘 Ø1.2 时）==")
print("普通-普通焊盘边距 %.2f；DET(Ø1.2)-普通 %.2f；顶针头有效接触直径上限 0.5 mm → 无并接" % (2.54 - 1.6, 2.54 - 0.8 - 0.6))

print("\n== R4 单个定位销进错孔时各列间隙（销高出止位面 h_p=2.5，另一销顶在对面板面）==")
hp = 2.5
for name, xin, xout in (("小销进 M3 过孔/大孔，大销顶面", 3.0, 17.0), ("大销进孔，小销顶面", 17.0, 3.0)):
    for x in (6.19, 8.73, 11.27, 13.81):
        g = hp * abs(x - xin) / abs(xout - xin)
        print("  %s：x=%.2f 列两板间隙 %.2f mm（长针伸出 0.99、短针伸出 0.48，间隙小于伸出量即接触）" % (name, x, g))
print("  DET 列（x=8.73 或其镜像 11.27）最小间隙 = %.2f mm > 短针伸出 0.63（最坏）→ DET 不接触" % (hp * (8.73 - 3.0) / 14.0))

print("\n== R5 电源开关限流（TPS2553 数据手册公式，R 单位 kΩ，I 单位 mA）==")
Imax = lambda R: 22980 / R ** 0.94
Inom = lambda R: 23950 / R ** 0.977
Imin = lambda R: 25230 / R ** 1.016
print("I_OS(max) ≤ 1000 mA 需 R ≥ %.2f kΩ" % ((22980 / 1000) ** (1 / 0.94)))
for R in (28.7, 30.1, 31.6):
    lo, hi = R * 0.99, R * 1.01
    print("R_ILIM %.1f kΩ ±1%%：I_OS min %.0f（取 R 上限）nom %.0f max %.0f（取 R 下限）" % (R, Imin(hi), Inom(R), Imax(lo)))

print("\n== R6 DET 分压、放电、滤波 ==")
for Vcc in (3.2, 3.3, 3.4):
    Rd, Rp = 2.2 * 0.99, 1.0 * 1.01
    print("VBUS 关断且 DET 与 VBUS 被桥接：3.3V=%.1f，放电 2.2k-1%%，上拉 1.0k+1%% → DET = %.2f V（≥2.0 判未到位）" % (Vcc, Vcc * Rd / (Rd + Rp)))
for Cc in (1e-6, 2e-6):
    print("放电 2.2 kΩ+1%%、电容 %.0f µF：5.25→0.8 V 用 %.2f ms（要求 ≤10）" % (Cc * 1e6, 2.222e3 * Cc * math.log(5.25 / 0.8) * 1e3))
tau = 1.0e3 * 10e-9
print("DET 滤波 1.0 kΩ×10 nF：τ=%.0f µs；从 0 升到 2.0 V（3.3 V）需 %.1f µs" % (tau * 1e6, tau * math.log(3.3 / 1.3) * 1e6))
print("DET 到位时上拉电流 %.1f mA；地偏移：1.0 A × (2×50 mΩ 触点) = 0.10 V，加 0.5 m 线 0.084 Ω → %.2f V（<0.5 V 门槛）" % (3.3 / 1.0, 1.0 * (0.1 + 0.084)))

print("\n== R7 有电无地时流入核心的电流上限（模块地浮到 VBUS 5.25 V）==")
for name, R in (("DET 上拉 1.0 kΩ 到 3.3 V", 1.0e3), ("ID 上拉 2.2 kΩ", 2.2e3)):
    print("  %s：≤ %.2f mA" % (name, (5.25 - 3.3) / R * 1e3))
print("  SDA/SCL 经 5.5 V 容限多路开关、AUX 经 5.5 V 容限隔离开关：≤ 漏电流（器件手册级 µA）")
print("  样机 AUX 用 1 kΩ 串联到主控脚：≤ %.2f mA（经主控内部钳位，器件未规定，列为偏离）" % ((5.25 - 3.3 - 0.3) / 1e3 * 1e3))

print("\n== R8 单线识别时间（标准速度，时隙 65 µs 最短 / 70 µs，复位 0.96 ms）==")
for slot in (65e-6, 70e-6):
    rst = 0.96e-3
    search = rst + 200 * slot
    read96 = rst + (8 + 64) * slot + (8 + 16) * slot + 96 * 8 * slot
    chk = rst + (8 + 64) * slot + (8 + 16) * slot + 8 * slot
    print("时隙 %.0f µs：每颗芯片 搜索+读 96 字节 %.1f ms；在位检查（匹配序号+读 1 字节）%.1f ms" % (slot * 1e6, (search + read96) * 1e3, chk * 1e3))

print("\n== R9 磁铁：见 magnet.py（贝塞尔积分模型求间隙衰减比例 × 供应商页面吸力）==")
print("\n== R10 电源预算例子（每口声明上限 700 mA）==")
print("50+50+300+650 = 1050 mA ≤ 2200；四口各 700 = 2800 mA > 2200 mA，第四口被拒")
print("延长线压降：0.7 A 时线可用 %.3f Ω → %.2f m；0.5 A → %.2f m" % (0.30 / 0.7 - 0.20, (0.30 / 0.7 - 0.20) / 0.168, (0.60 - 0.20) / 0.168))

print("\n== R11 顶针弹力（10 gf 起始、行程中点 0.70 mm 处 60 gf，线性外推，推断）==")
f=lambda c: 10+50*c/0.70
for c in (0.33,0.48,0.63,0.84,0.99,1.14):
    print("压缩 %.2f mm：%.0f gf = %.2f N" % (c, f(c), f(c)*0.00981))
need=3+8*0.9
print("磁铁需求：3 N + 8 × 0.9 N = %.1f N；1.5 倍 = %.1f N；估计 16.7 N，余量 %.2f 倍" % (need, 1.5*need, 16.7/need))
print("长针剩余行程：止位 6.00 − 最小工作高度 5.60 = 0.40 mm（共模 +0.15 时 0.25）")
print("长孔最窄 3.30−0.20 = 3.10 mm ≥ 销最大 3.008 mm，余量 %.3f mm" % (3.10-3.008))
