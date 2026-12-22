"""G1 气味滤头：水汽会不会凝在里面、先稀释要多少倍、加热片要多少电、气味留不留得住。

第五步借用论文仿真 docs/research/robot-smell-and-taste/code/trap_release.py 的吸附估算，需要 numpy。
"""
import math
import os
import sys

R = 8.314


def psat(t):
    """饱和水汽压，Pa（Magnus 公式，0–100 °C 误差约 1 % 以内）。"""
    return 610.94 * math.exp(17.625 * t / (t + 243.04))


def dew(p):
    x = math.log(p / 610.94)
    return 243.04 * x / (17.625 - x)


def gm3(p, t):
    return p * 18.015 / (R * (t + 273.15))


def mixed_dew(t_src, rh_room, t_room, dilution):
    """1 份饱和热气加 (dilution−1) 份房间空气后的露点。"""
    p = (psat(t_src) + (dilution - 1) * rh_room * psat(t_room)) / dilution
    return dew(p)


def held(tr, boil, t, volume, cap):
    """气体流过捕集膜后留下的比例：10 级平衡模型，cap = 吸附剂用量（1 = 0.5 mg）。"""
    n = 10
    cv = (0.4 + 0.6 * tr.partition(t + 273.15, boil, cap)) * tr.V_BED / n * 1e3
    x = volume / cv
    term, done, total = math.exp(-x), 0.0, 0.0
    for j in range(n):
        done += term
        total += (1 - done) / x
        term *= x / (j + 1)
    return total


def trap():
    here = os.path.dirname(os.path.abspath(__file__))
    sys.dont_write_bytecode = True
    sys.path.insert(0, os.path.join(here, "..", "..", "..", "docs", "research", "robot-smell-and-taste", "code"))
    import trap_release as tr
    names = {"diacetyl": "丁二酮（奶油味）", "hexanal": "己醛（青草、哈喇味）", "2-acetyl-1-pyrroline": "饭香", "2,4-decadienal": "油炸香", "vanillin": "香草"}
    print("五、45 °C 时捕集膜留住的比例（同样取 5 mL 或 10 mL 真气味；吸附强度只有估计值，括号里是吸附剂弱到五分之一时）")
    for label, vol, cap in (("0.5 mg，共 100 mL", 100, 1), ("0.5 mg，共 50 mL", 50, 1), ("2 mg，共 50 mL", 50, 4)):
        print("  %-16s" % label + "  ".join("%s %.0f %%（%.0f %%）" % (names[n], 100 * held(tr, b, 45, vol, cap), 100 * held(tr, b, 45, vol, cap / 5))
                                          for n, b in tr.ODOR))


def main():
    print("一、热汤上方的水汽（取样口处气温，按饱和算）")
    for t in (40, 60, 80):
        print("  %d °C：每立方米 %.0f 克水；抽 5 mL 带进 %.2f 毫克水" % (t, gm3(psat(t), t), gm3(psat(t), t) * 5e-3))
    print("二、和房间空气混合后的露点（房间 28 °C、相对湿度 70 %%，露点 %.0f °C）" % dew(0.7 * psat(28)))
    for t in (40, 60, 80):
        print("  取样口 %d °C：" % t + "  ".join("稀释 %d 倍 → %.0f °C" % (d, mixed_dew(t, 0.7, 28, d)) for d in (1, 5, 10, 20)))
    print("  滤头保温 45 °C 时，要求露点 ≤ 40 °C（留 5 °C 余量）")
    for t in (60, 80):
        d = 1.0
        while mixed_dew(t, 0.7, 28, d) > 40:
            d += 0.1
        print("    取样口 %d °C：至少稀释 %.1f 倍" % (t, d))
    print("三、加热片用电")
    area = 2 * 30e-3 * 3e-3                         # 两面
    for name, heat, loss in (("金属箔加热片 30×3 mm", 0.07, 25.0 * area + 0.006), ("以后的硅片微热板 3×3 mm", 0.004, 40.0 * 2 * 9e-6 + 0.0004)):
        top, ramp = 240.0, 4.0
        p = heat * ramp + loss * (top - 45)
        e = heat * (top - 45) + loss * (top - 45) / 2 * (top - 45) / ramp
        print("  %s：峰值 %.2f W，升温一次 %.0f J，断电后约 %.0f 秒降到 60 °C 以下" % (name, p, e, heat / loss * math.log((top - 45) / 15)))
    print("四、比较“现在和刚才”：传感器增益慢慢变时的误差")
    for day in (0.5, 1.0, 2.0):
        print("  增益每天变 %.1f %%，两次相隔 5 分钟：误差 %.4f %%；和 30 天前的记录比：%.0f %%" % (day, day * 5 / 1440, day * 30))
    trap()


if __name__ == "__main__":
    main()
