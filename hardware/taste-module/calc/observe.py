"""C1 尝味胶囊的估算：每种观测方式信号多大、够不够；稀释、流路、保存、成本。

用法：python3 observe.py            只需要 numpy，几秒跑完。
全部是估算，没有一项实测。写着 [假设] 的数要靠试验换掉；没写的是教科书常数或由上面的数算出。
“比值”= 这个办法给出的信号 ÷ 扣完空白以后还剩的不确定。小于 3 不能用，3–10 勉强，大于 10 够用。
"""
import math
import numpy as np

F, R, T0 = 96485.0, 8.314, 298.15
D_WATER, D_ALC = 20.0, 10.0        # 水室、酒精室的设计稀释倍数
O2 = 0.21                          # mmol/L，37 °C 水里溶解的氧
SOUP = dict(                       # 一碗难伺候的原汤：有酱油、番茄、肉汤（全部 [假设]）
    vitc=0.5,                      # mmol/L，维生素 C，约 90 mg/L
    phenol=0.5,                    # mmol/L，其他容易被氧化的东西
    a270=20.0, a450=10.0, a525=5.0, a590=3.0,   # 每厘米光程的吸光度，已滤油
    glow=50.0,                     # µmol/L，自身荧光折合成多少 NADH
    solids=5.0)                    # g/L，除盐以外，说不清的溶解物有多少出入
BLANK = 0.05                       # [假设] 用同一颗胶囊里的空白室扣除后，还剩 5 %
rows = []


def add(target, how, signal, left, unit):
    rows.append((target, how, signal, left, unit))


# ---------------------------------------------------------------- 各种观测方式
def absorb(eps, c, dil, cm, bg):
    """吸光：eps L/(mmol·cm)，c 原汤 mmol/L，bg 原汤每厘米吸光度。"""
    return eps * c / dil * cm, math.hypot(BLANK * bg / dil * cm, 0.001)


def redox(electrons, dil=D_WATER, med=50.0):
    """铁氰化钾一类的媒介：电子当量 mmol/L。剩余 = 还原性物质扣不净 + 媒介自身本底的波动（[假设] 0.02 %）。"""
    return electrons / dil, math.hypot(2 * BLANK * (2 * SOUP["vitc"] + SOUP["phenol"]) / dil, 2e-4 * med)


def cottrell(n, c_mM, area_mm2, t, diff):
    """平面电极在 t 秒时的扩散电流，µA。"""
    return n * F * area_mm2 * 1e-2 * c_mM * 1e-6 * math.sqrt(diff / (math.pi * t)) * 1e6


def heat(kj, c, t_react, tau=60.0):
    """温升 mK：kj 每 mol 放热，c 反应掉的 mmol/L。tau：四周留空气隙的 10 µL 小室，热量漏掉的时间，秒。"""
    return kj * c / 4.18 * tau / (tau + t_react)


def bulk(g_per_l):
    """密度、声速、折光、质量：都只认“溶了多少”，不认是什么。返回 g/L 和扣掉盐以后的剩余不确定。"""
    return g_per_l, SOUP["solids"]


def mie_q(d_um, lam_um, m):
    """球形颗粒的消光效率（Mie 公式）；m 是颗粒和水的折射率之比。"""
    x = math.pi * d_um * 1.333 / lam_um
    nmax = int(x + 4 * x ** (1 / 3) + 2)
    down = np.zeros(nmax + 20)
    for n in range(nmax + 18, 0, -1):
        k = (n + 1) / (m * x)
        down[n] = k - 1 / (down[n + 1] + k)
    p0, p1, c0, c1, total = math.cos(x), math.sin(x), -math.sin(x), math.cos(x), 0.0
    for n in range(1, nmax + 1):
        psi = (2 * n - 1) * p1 / x - p0
        chi = (2 * n - 1) * c1 / x - c0
        a, b = down[n] / m + n / x, down[n] * m + n / x
        xi, xi1 = complex(psi, -chi), complex(p1, -c1)
        total += (2 * n + 1) * ((a * psi - p1) / (a * xi - xi1) + (b * psi - p1) / (b * xi - xi1)).real
        p0, p1, c0, c1 = p1, psi, c1, chi
    return 2 / x ** 2 * total


def haze(phi, d_um, lam_um, m):
    """体积分数 phi 的颗粒，每厘米吸光度。"""
    return 1.5 * phi * mie_q(d_um, lam_um, m) / (d_um * 1e-4) / math.log(10)


def methods():
    # 钠、钾：0.5 % 的盐，86 mmol/L；钾 10 mmol/L
    add("钠", "电位（钠膜对氯化银）", 2 * 59.2 * math.log10(1.5), 1.5, "mV，盐多一半时")
    add("钠", "电导", 0.5 * 8.6, 0.05 * 8.6, "mS/cm，盐多一半时；不分钠和钾")
    add("钾", "电位（钾膜对氯化银）", 59.2 * math.log10(1.5), 1.5, "mV，钾多一半时")
    add("钾", "电导", 0.5 * 10 * 0.13, 0.05 * 8.6, "mS/cm；淹没在钠里")
    # 总酸 20 mmol/L
    acid = 20.0
    _, noise, amino = acid_room(acid, 8.6)
    add("总酸", "干碱 + 指示剂变色", acid, math.hypot(noise, amino), "mmol/L；pH 读准到 0.02，汤里有 20 mmol/L 氨基酸")
    add("总酸", "电量滴定", acid, 0.05 * acid, "mmol/L；薄层厚度 ±5 %")
    add("总酸", "中和放热，不稀释", heat(47, acid, 5), 0.05 * 17 * 200 / 4.18, "mK；剩余来自干碱溶解吸热")
    add("总酸", "酸碱度电极单独用", 0.46, 0.54, "只能解释酸味差别的 46 %（论文仿真）")
    # 糖：1 % 蔗糖
    suc = 29.2
    add("蔗糖", "酶 + 媒介电流", *redox(2 * suc), "mmol/L 电子")
    add("蔗糖", "折光（扣盐）", *bulk(10.0), "g/L")
    add("蔗糖", "声速 / 密度（扣盐）", *bulk(10.0), "g/L；另外 1 K 温差约等于 8 g/L 糖")
    add("蔗糖", "氧化酶放热（氧气先用完）", heat(180, min(suc / D_WATER, O2), 60), 3.0, "mK；剩余 [假设] 3 mK")
    # 谷氨酸：0.1 % 味精
    glu = 5.9
    add("谷氨酸", "脱氢酶 + 显色，光程 0.25 mm", *absorb(19.0, glu, D_WATER, 0.025, SOUP["a450"]), "吸光度")
    add("谷氨酸", "氧化酶 + 普鲁士蓝电流", glu / D_WATER, 0.1 * SOUP["vitc"] / D_WATER + 0.002, "mmol/L；只能看前几秒，氧不够")
    add("谷氨酸", "荧光（NADH）", glu / D_WATER * 1e3, BLANK * SOUP["glow"] / D_WATER + 0.12 * glu / D_WATER * 1e3,
        "µmol/L；汤色会吃掉光，约 12 %")
    add("谷氨酸", "放热", heat(80, min(glu / D_WATER, O2), 60), 3.0, "mK")
    add("谷氨酸", "密度 / 折光 / 声速", *bulk(1.0), "g/L")
    # 核苷酸：0.01 % 肌苷酸二钠
    imp = 0.255
    add("核苷酸", "三种酶 + 普鲁士蓝电流", 2 * imp / D_WATER, 0.1 * SOUP["vitc"] / D_WATER + 0.002, "mmol/L 过氧化氢")
    add("核苷酸", "直接照紫外", *absorb(8.0, imp, D_WATER, 0.1, SOUP["a270"]), "吸光度")
    add("核苷酸", "鲁米诺发光", 2 * imp / D_WATER, 0.5 * SOUP["vitc"] / D_WATER, "mmol/L；维生素 C 直接吃掉过氧化氢")
    add("核苷酸", "放热", heat(150, min(2 * imp / D_WATER, O2), 60), 3.0, "mK；放热 [假设] 150 kJ/mol")
    # 辣椒素 10 mg/L
    cap = 10 / 305.4
    peak = cottrell(2, cap / D_ALC, 7, 0.05, 4e-6)
    add("辣椒素", "碳电极电流峰（没放姜）", peak * 1e3, 15.0, "nA；基线 [假设] ±15 nA")
    ginger = 10 * 1.24 / 294.4                      # 每升汤 10 g 鲜姜，姜酚 6.2 mg/g 干重、含水 80 %
    add("辣椒素", "碳电极电流峰（10 g/L 鲜姜）", cap, ginger, "mmol/L；姜酚和辣椒素同一个反应基团")
    add("辣椒素", "直接照紫外 280 nm", *absorb(3.6, cap, D_ALC, 0.1, SOUP["a270"]), "吸光度")
    add("辣椒素", "密度 / 折光 / 声速 / 放热", *bulk(0.01), "g/L")
    # 麻素 20 mg/L
    san = 20 / 263.4
    sig, left = absorb(40.0, san, D_ALC, 0.1, SOUP["a270"])
    add("花椒麻素", "照紫外 275 nm", sig, left, "吸光度；吸光系数 [假设] 4 万")
    add("花椒麻素", "紫外照两遍，看少了多少", 0.9 * sig, 0.02 * SOUP["a270"] / D_ALC * 0.1, "吸光度；[假设] 汤底只漂 2 %")
    # 涩：多酚 0.3 g/L
    phi = 0.3 / D_WATER * 2e-3 / 1.3 / 0.4          # 多酚:蛋白 = 1:1，颗粒里六成是水
    add("多酚（涩）", "加蛋白看浑浊 590 nm，清汤", haze(phi, 0.5, 0.59, 1.06) * 0.1, 0.1 * BLANK * SOUP["a590"] / D_WATER + 1e-3, "吸光度")
    milky = haze(0.01 / D_WATER, 1.0, 0.59, 1.10) * 0.1
    add("多酚（涩）", "同上，奶白汤（1 % 细油滴）", haze(phi, 0.5, 0.59, 1.06) * 0.1, BLANK * milky, "吸光度")
    add("多酚（涩）", "酒石酸铁显色 525 nm", 6.4 * 0.3 / D_WATER * 0.1, math.hypot(BLANK * SOUP["a525"] / D_WATER * 0.1, 1e-3), "吸光度")
    # 苦、油、稠
    add("苦味物质", "类脂膜电位（干存的膜）", 20.0, 15.0, "mV；两个数都是 [假设]，没泡透的膜会漂")
    add("苦味物质", "其他办法", *bulk(0.1), "g/L；苦味分子种类太多，没有共同反应")
    oil = 0.03
    add("含油量", "电导：滤油前后相比", 1 - (1 - oil) ** 1.5, 0.01, "比例；两对电极 ±1 %")
    add("含油量", "散射", 1.0, 0.7, "油滴大小差一倍，读数就差近一倍")
    add("稠度", "定压吸入的时间", 1.0, 0.10, "比例；流道高度 ±5 %")
    print("一、信号够不够（原汤里各量取偏低的常见值；水室稀释 20 倍，酒精室 10 倍）")
    for t, how, s, left, unit in rows:
        ratio = s / left
        mark = "够" if ratio > 10 else ("勉强" if ratio >= 3 else "不行")
        print(f"  {t:6s} {how:22s} 信号 {s:9.3g}  剩余 {left:8.2g}  比值 {ratio:7.2g}  {mark}   {unit}")


def heat_table():
    print("\n二、放热：同样 10 µL 小室")
    for name, kj, c, t in (("葡萄糖氧化 + 过氧化氢分解，稀释 20 倍，氧用完为止", 180, O2, 60),
                           ("同上，假如氧气无限、原汤 1 % 蔗糖不稀释", 180, 29.2, 60),
                           ("蔗糖水解，不稀释，1 %", 15, 29.2, 60),
                           ("酸碱中和，不稀释，20 mmol/L", 47, 20, 5)):
        print(f"  {name}：温升 {heat(kj, c, t):7.1f} mK")
    flat = 0.2 * 1e-5 / 1e-4                       # 贴着 0.1 mm 膜的一面导热，W/K
    print(f"  小室若直接贴着恒温板，热量 {10e-6 * 4180 / flat:.1f} 秒就漏光，慢反应完全看不到。厨房温度波动 ±5 K，是 180 mK 的几十倍。")


def light_table():
    print("\n三、发光：10 µL 里有 10 µmol/L 过氧化氢")
    photons = 10e-6 * 10e-6 * 6.022e23 * 0.01 * 0.1  # 量子产率 0.01，收光 10 %
    print(f"  收到 {photons:.1e} 个光子，30 秒内约 {photons / 30 * 0.6 * 1.6e-19 * 1e9:.2f} nA；灵敏度有余，败在维生素 C 和 pH 要 11。")
    dose, cm2 = 5e-3 * 60, 0.09                      # 5 mW、60 秒、照 0.09 cm²
    flux = dose / cm2 / (6.626e-34 * 3e8 / 275e-9)
    print(f"  麻素照两遍：5 mW 紫外照 60 秒，每个分子吸 {flux * 3.82e-21 * 4e4:.0f} 次光；每 100 次有 1 次变化就足够褪掉。")


def oil_table():
    print("\n四、辣椒素在哪里（油 : 水 分配 1000 倍、油 : 酒精 1 倍，都是 [假设]）")
    for name, k, phi in (("原汤，5 % 油", 1000, 0.05), ("加 9 倍酒精后，0.5 % 油", 1, 0.005)):
        print(f"  {name}：留在液体里（电极碰得到）的占 {100 / (1 + k * phi / (1 - phi)):.1f} %")
    print(f"  10 g/L 鲜姜 ≈ 姜酚 {10 * 1.24:.0f} mg/L，会被读成约 {10 * 1.24 / 294.4 * 305.4 * 16:.0f} 斯科维尔。")


def cond(c):
    """氯化钠电导率 mS/cm，c 单位 mol/L（Robinson–Stokes 公式，25 °C）。"""
    s = np.sqrt(c)
    return c * (126.5 - (0.23 * 126.5 + 60.65) * s / (1 + 1.32 * s))


def dilution(n=20000, seed=1):
    rng = np.random.default_rng(seed)
    parts = dict(计量段厚度=0.05, 计量段面积=0.02, 两头阀位=0.06, 混合室体积=0.03)
    raw = math.sqrt(sum(v * v for v in parts.values()))
    print("\n五、稀释倍数：几何给一个数，两处电导再核对")
    print("  几何误差：" + "，".join(f"{k} ±{100 * v:.0f} %" for k, v in parts.items()) + f"，合计 ±{100 * raw:.1f} %")
    print(f"  不修正“越浓电导越打折”，倍数会算错 {100 * (cond(0.171) / 20 / cond(0.171 / 20) - 1):.0f} %")
    base = 0.004                                     # 稀释液本身：氯化钠、氯化钾各 2 mmol/L
    for name, base_k in (("稀释液含 4 mmol/L 盐", base), ("稀释液里先放好缓冲盐 50 mmol/L", 0.05)):
        text = []
        for salt in (0.171, 0.086, 0.017, 0.0034):
            d = D_WATER * (1 + raw * rng.standard_normal(n))
            mix = cond(salt / d + base_k * (1 - 1 / d))
            m_raw = cond(salt) * (1 + 0.02 * rng.standard_normal(n))      # 电极常数、温度、离子组成
            m_mix = mix * (1 + 0.01 * rng.standard_normal(n))
            m_base = cond(base_k) * (1 + 0.01 * rng.standard_normal(n))
            grid = np.linspace(5e-5, 0.3, 40000)
            c_raw, c_mix, c_base = (np.interp(m, cond(grid), grid) for m in (m_raw, m_mix, m_base))
            est = (c_raw - c_base) / (c_mix - c_base)
            err = np.abs(est / d - 1)
            e = 100 * np.median(err) / 0.6745
            text.append(f"含盐 {salt * 5.844:.2f} %：" + (f"±{e:.1f} %" if e < 25 else "核对不了"))
        print(f"  {name}：" + "；".join(text))


def acid_room(meq, start, total=12.0, pka=8.07):
    """干碱是三羟甲基氨基甲烷，先调到 pH = start。返回终点 pH、读数误差、氨基酸造成的多报（都折回原汤 mmol/L）。"""
    base = total / (1 + 10 ** (pka - start))
    left = base - meq / D_WATER
    ph = pka + math.log10(left / (total - left))
    noise = math.log(10) * left * (total - left) / total * 0.02 * D_WATER
    amino = 20.0 * (1 / (1 + 10 ** (9.6 - ph)) - 1 / (1 + 10 ** (9.6 - 8.2)))   # 以国标终点 pH 8.2 为准
    return ph, noise, amino


def acid():
    print("\n六、酸室：干碱 12 mmol/L，稀释 20 倍；汤里另有 20 mmol/L 氨基酸（会跟着放出酸，造成多报）")
    for start in (10.5, 8.6):
        text = []
        for meq in (5, 20, 60, 120, 170):
            ph, noise, amino = acid_room(meq, start)
            text.append(f"{meq} → pH {ph:.2f}，±{noise:.1f}，偏 {amino:+.1f}")
        print(f"  干碱先调到 pH {start}（单位 mmol/L）：" + "；".join(text))
    q = 3e-6 * 0.170 * F
    print(f"  电量滴定：3 µL、170 mmol/L 要 {q * 1e3:.0f} mC，0.5 mA 用 {q / 5e-4:.0f} 秒；耗银 {q / F * 107.9 * 1e6:.0f} µg。")


def currents():
    print("\n七、电极电流（电极 2 mm²，第 5 秒）")
    for name, n, c, diff in (("糖，12 % 蔗糖拆出的葡萄糖", 2, 351 / D_WATER, 6.5e-6), ("糖，0.2 %", 2, 5.8 / D_WATER, 6.5e-6),
                             ("核苷酸，0.01 %", 2, 2 * 0.255 / D_WATER, 1.4e-5), ("核苷酸，0.05 %", 2, 2 * 1.27 / D_WATER, 1.4e-5)):
        print(f"  {name}：{cottrell(n, c, 2, 5, diff):.3g} µA")
    print(f"  辣，电极 7 mm²，脉冲 50 ms：原汤 1 mg/L → {1e3 * cottrell(2, 1 / 305.4 / D_ALC, 7, 0.05, 4e-6):.0f} nA；"
          f"100 mg/L → {cottrell(2, 100 / 305.4 / D_ALC, 7, 0.05, 4e-6):.1f} µA")


def enzyme():
    need = 351 / D_WATER / 30 * 60 * 2e-6 * 1e3      # 2 µL、30 秒内反应完，U = µmol/min
    print(f"\n  糖室：12 % 蔗糖稀释后，2 µL 里 30 秒反应完至少要 {need:.2f} U 的酶；按 10–20 倍余量放 1–2 U")
    print(f"  四个糖室的铁氰化钾一共 {4 * 1.7e-6 * 0.05 * 329 * 1e3:.2f} mg；分子量 329，50 mmol/L")


def flow():
    print("\n八、流路")
    h, length = 0.25e-3, 40e-3
    for eta, name in ((1e-3, "清汤"), (5e-3, "浓汤"), (0.1, "稀酱")):
        cap = 2 * 0.045 * 0.5 / h
        t = [6 * eta * length ** 2 / (h * h * p) for p in (cap, cap + 2000)]
        print(f"  {name} {eta * 1e3:.0f} mPa·s，流道 0.25 × 40 mm：只靠毛细 {t[0]:.1f} 秒，加 2 kPa 吸力 {t[1]:.1f} 秒")
    print(f"  混匀只靠扩散：1 mm 厚要 {(0.5e-3) ** 2 / (2 * 0.6e-9):.0f} 秒，0.25 mm 厚要 {(0.125e-3) ** 2 / (2 * 0.6e-9):.0f} 秒 → 必须来回推")
    print(f"  倒流：3 秒里分子只能扩散 {1e3 * math.sqrt(2 * 1e-9 * 3):.2f} mm；走完吸嘴到第一处试剂的 25 mm 要 {0.025 ** 2 / 2e-9 / 3600:.0f} 小时")
    print(f"  30 µL、90 °C 的汤进胶囊（热容约 5 J/K）：整体只升 {30e-3 * 4.18 * 53 / 5:.1f} K；0.25 mm 薄层 {(0.25e-3) ** 2 / 1.4e-7:.1f} 秒内降温")
    print(f"  加热：20 → 37 °C，2.5 W 用 {5 * 17 / 2.5:.0f} 秒（可以在取样前先热好）")
    print(f"  油滴要挤过 2 µm 的亲水滤孔需 {2 * 0.005 / 1e-6 / 1e3:.0f} kPa，吸力只有 2 kPa，过不去；比孔小的乳化油滴照样过")
    print(f"  疏水透气膜（孔 0.45 µm）：水的顶破压力约 {4 * 0.072 * 0.34 / 0.45e-6 / 1e3:.0f} kPa；酒精会浸透普通疏水膜 → 酒精侧要用疏油膜")
    for name, a, top in (("水泡", 4.2, 3.7), ("酒精泡", 3.3, 3.2)):
        print(f"  {name}：球冠底径 {2 * a:.1f} mm、高 {top} mm，容积 {math.pi * top * (3 * a * a + top * top) / 6:.0f} µL")
    rooms = dict(原汤室=9.2 * 3 * .25, 计量段=1.7 * 8.2 * .25, 孪生室=5 * 3 * .25, 混合室=5.8 * 11.8 * 1.02, 不滤油原汤=7.4 * 2.3 * .25,
                 八个电极室=8 * 1.85 * 3.7 * .25, 五个光学室=math.pi * 1.65 ** 2 * (4 * 1 + .25), 辣室=3.3 * 4.8 * .25, 麻室=math.pi * 1.65 ** 2)
    print("  各室体积 µL：" + "，".join(f"{k} {v:.1f}" for k, v in rooms.items()))
    print(f"  两极相距 2 mm、宽 2 mm、高 0.25 mm：原汤（1 % 盐）{40 / cond(0.171):.1f} kΩ，稀释液 {40 / cond(0.004):.0f} kΩ")
    print(f"  奶白汤（1 % 细油滴）稀释 20 倍，1 mm 光程的吸光度 {haze(0.01 / D_WATER, 1.0, 0.59, 1.10) * 0.1:.2f}")


def handle(force=100.0, arm=30.0):
    """手柄 32 × 26 × 6 mm，做成上下两层皮、中间有筋；大人两手用力掰，按 100 N、力臂 30 mm 算（[假设]）。"""
    print("\n九、手柄（整颗 62 × 26 × 6 mm）")
    for name, inside in (("实心 2 mm 薄片", None), ("6 mm 厚、皮厚 1.2 mm 的中空加筋", 3.6)):
        t = 6.0 if inside else 2.0
        inertia = 26 * (t ** 3 - (inside or 0) ** 3) / 12
        print(f"  {name}：弯曲应力 {force * arm * t / 2 / inertia:.0f} MPa")
    print("  透明共聚酯（Tritan MX711）屈服强度 43 MPa（厂家数据）→ 薄片会断，中空加筋不会")
    vol = 32 * 26 * (2 * 1.2) + 5 * 32 * 1.0 * 3.6
    print(f"  手柄多用塑料 {vol / 1000:.1f} cm³，约 {vol / 1000 * 1.23:.1f} g")


def storage():
    print("\n十、保存：升温相当于把时间加快多少倍")
    for store in (5, 25):
        for ea in (60, 85, 110):
            text = "，".join(f"{t} °C {math.exp(ea * 1e3 / R * (1 / (store + 273.15) - 1 / (t + 273.15))):.1f} 倍" for t in (25, 37, 45) if t > store)
            print(f"  平时 {store} °C，活化能 {ea} kJ/mol：{text}")
    seal = 26.4e-3 * 40e-6 / 2e-3 * 0.25e-3        # 周长 × 胶厚 ÷ 封边宽 × 聚丙烯透湿系数（g·mm/(m²·天) → g/(m·天)）
    print(f"  液泡封边漏水约 {seal * 1e6:.2f} µg/天；18 个月 {seal * 1e3 * 548:.3f} mg，120 mg 的液泡可忽略。真正的风险是铝箔折痕和针孔。")


def cost():
    print("\n十一、成本，元/颗。逐项都是 [假设]，没有报价；只看量级和哪一项最大")
    items = [("印刷电极基板（含银、离子膜）", 30, 4.0, 0.8), ("干试剂：酶、辅酶、显色剂", 30, 5.0, 0.9), ("注塑主体（湿的一半）", 8, 1.5, 0.4),
             ("手柄：多出的塑料、基板、袋子", 6, 1.0, 0.3),
             ("滤膜、透气膜、双面胶、盖膜", 8, 2.0, 0.6), ("两个液泡和灌装", 20, 3.0, 0.8), ("点样、组装", 60, 5.0, 0.6),
             ("铝塑袋、干燥剂、码", 3, 0.8, 0.25), ("抽检和批次标定", 20, 3.0, 0.5)]
    volume, good, fixed = (1e3, 1e5, 1e7), (0.70, 0.88, 0.95), (1e5, 2.5e6, 3e7)
    for name, *v in items:
        print("  %-18s %7.1f %7.1f %7.2f" % (name, *v))
    run = [sum(i[k + 1] for i in items) / good[k] for k in range(3)]
    tool = [fixed[k] / volume[k] for k in range(3)]
    print("  除以良率 %.0f/%.0f/%.0f %%  %6.0f %7.0f %7.1f" % (*[100 * g for g in good], *run))
    print("  模具和设备摊销       %7.0f %7.0f %7.1f" % tuple(tool))
    print("  合计               %7.0f %7.0f %7.1f" % tuple(a + b for a, b in zip(run, tool)))


def main():
    for part in (methods, heat_table, light_table, oil_table, dilution, acid, currents, enzyme, flow, handle, storage, cost):
        part()


if __name__ == "__main__":
    main()
