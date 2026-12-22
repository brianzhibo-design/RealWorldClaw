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


def mixed_temp(t_src, t_air, dilution):
    """混匀那一刻的气温（还没碰到滤头的热壁）。水汽的比热比空气大一成半。"""
    x = min(1.0, psat(t_src) / 101325)
    hot, cold = 29.1 * (1 - x) + 33.6 * x, (dilution - 1) * 29.2
    return (hot * t_src + cold * t_air) / (hot + cold)


def ethanol(vol, t):
    """酒精体积分数 vol 的酒在 t °C 时液面上的酒精气，体积百分比（van Laar，系数为常用值，未核）。"""
    x = vol * 0.789 / 46.07 / (vol * 0.789 / 46.07 + (1 - vol) * 0.998 / 18.015)
    a, b = 1.6798, 0.9227
    act = math.exp(a * (b * (1 - x) / (a * x + b * (1 - x))) ** 2)
    return 100 * x * act * 10 ** (8.20417 - 1642.89 / (t + 230.3)) * 133.322 / 101325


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
    print("六、45 °C 时捕集膜留住的比例（都取 3 mL 真气味，稀释 20 倍，共 60 mL；吸附强度只有估计值，括号里是吸附剂弱到五分之一时）")
    for label, cap in (("0.5 mg", 1), ("2 mg（采用）", 4), ("4 mg", 8)):
        print("  %-10s" % label + "  ".join("%s %.0f %%（%.0f %%）" % (names[n], 100 * held(tr, b, 45, 60, cap), 100 * held(tr, b, 45, 60, cap / 5))
                                          for n, b in tr.ODOR))


def main():
    print("一、热汤上方的水汽（取样口处气温，按饱和算）")
    for t in (40, 60, 80):
        print("  %d °C：每立方米 %.0f 克水；抽 5 mL 带进 %.2f 毫克水" % (t, gm3(psat(t), t), gm3(psat(t), t) * 5e-3))
    print("二、和房间空气混合后的露点（房间 28 °C、相对湿度 70 %%，露点 %.0f °C）" % dew(0.7 * psat(28)))
    for t in (40, 60, 80):
        print("  取样口 %d °C：" % t + "  ".join("稀释 %d 倍 → %.0f °C" % (d, mixed_dew(t, 0.7, 28, d)) for d in (1, 5, 10, 20)))
    print("  滤头保温 45 °C，要求露点 ≤ 41 °C（留 4 °C 余量）")
    for t in (60, 80, 90, 100):
        d = 1.0
        while mixed_dew(t, 0.7, 28, d) > 41:
            d += 0.1
        print("    取样口 %d °C：至少稀释 %.1f 倍" % (t, d))
    print("  夏天厨房 35 °C、湿度 80 %%：取样口 100 °C、稀释 20 倍，露点 %.0f °C；80 °C 时 %.0f °C" % (mixed_dew(100, 0.8, 35, 20), mixed_dew(80, 0.8, 35, 20)))
    print("  混匀那一刻的气温（低于露点就会先起雾，雾滴会把水和味带走）")
    for t, d in ((80, 10), (80, 20), (100, 20)):
        print("    取样口 %d °C、稀释 %d 倍：露点 %.0f °C；掺 28 °C 的空气，混后 %.0f °C；空气先加热到 60 °C，混后 %.0f °C" % (
            t, d, mixed_dew(t, 0.7, 28, d), mixed_temp(t, 28, d), mixed_temp(t, 60, d)))
    flow_air = 114e-6 / 60                          # 每分钟 120 mL 里有 114 mL 是空气，m3/s
    print("  把空气从 28 加热到 60 °C 要 %.2f W；进气嘴（约 0.5 cm2）保持 105 °C 约 %.2f W" % (flow_air * 1.17 * 1005 * 32, 0.5e-4 * 25 * 80))
    print("三、加热片用电")
    area = 2 * 30e-3 * 3e-3                         # 两面
    for name, heat, loss in (("金属箔加热片 30×3 mm", 0.07, 25.0 * area + 0.006), ("以后的硅片微热板 3×3 mm", 0.004, 40.0 * 2 * 9e-6 + 0.0004)):
        top, ramp = 240.0, 4.0
        p = heat * ramp + loss * (top - 45)
        e = heat * (top - 45) + loss * (top - 45) / 2 * (top - 45) / ramp
        print("  %s：峰值 %.2f W，升温一次 %.0f J，断电后约 %.0f 秒降到 60 °C 以下" % (name, p, e, heat / loss * math.log((top - 45) / 15)))
    print("四、比较“现在和刚才”：只算传感器慢慢老化（按天数直线折算；温度、湿度和噪声不在内，要实测）")
    for day in (0.5, 1.0, 2.0):
        print("  增益每天变 %.1f %%，两次相隔 5 分钟：误差 %.4f %%；和 30 天前的记录比：%.0f %%" % (day, day * 5 / 1440, day * 30))
    print("五、酒精气（爆炸下限按常用值 3.3 %，未核）：液面上方饱和气稀释 20 倍后，占爆炸下限的比例")
    for name, vol in (("含酒 3 % 的汤", 0.03), ("料酒 15 %", 0.15), ("白酒 52 %", 0.52)):
        print("  %s，80 °C：%.0f %%" % (name, 100 * ethanol(vol, 80) / 20 / 3.3))
    trap()


if __name__ == "__main__":
    main()
