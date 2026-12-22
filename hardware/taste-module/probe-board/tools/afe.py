"""P1 读数板的计算：稳态波形、故障表、电磁炉干扰、蒙特卡洛良率。只要 numpy。所有输出都是 [计算]，不是实测。

做法：激励是正负对称的方波，电路对交流是线性的，所以稳态有闭式解：x(t) = x∞·(1 − 2e^{λt}/(1+e^{λT/2}))，
每块板子解一次特征值，不用一步步走时间。再把模数转换的非线性、量化、噪声、中点扫动逐个样本算出来。
"""
import sys

import numpy as np

import design as d

GND = -1
CDL = 20e-6 * d.RING_CM2            # 双电层电容，20 µF/cm²（量级，随材料和表面变）
R_MIN = 0.3                         # 环和液体之间最少也有的电阻，Ω
C_PAR = 27e-12                      # 一根探头线 150 mm 加一颗静电管
F0 = d.F0
CYCLES = 58                         # 每个通道约 100 ms
SAMPLES = 16                        # 每个半周取样个数
LSB = d.VDD / 4096
DITHER = d.dither()
AREA = np.array([d.RING_CM2] + [d.SENSE_CM2] * 4 + [d.RING_CM2] * 2)
# 电压环的表面电容使 K 变大多少（%）。抄自 ringcap.py：575 Hz、指数 0.9；行是 10/20/40/80 µF/cm²，列是 2/6/18/35/60 mS/cm
RING = np.array([[0.990, 1.030, 1.038, 1.039, 1.040], [0.895, 1.019, 1.035, 1.038, 1.038],
                 [0.650, 0.956, 1.025, 1.035, 1.037], [0.383, 0.792, 1.003, 1.024, 1.035]])
RING_10K = np.array([[0.248, 0.619, 0.947, 1.017, 1.025], [0.121, 0.350, 0.761, 0.943, 1.006],
                     [0.058, 0.186, 0.507, 0.751, 0.931], [0.029, 0.094, 0.274, 0.496, 0.696]])


class Net:
    """批量线性电路：节点电压为未知数，每个节点对地都有寄生电容。"""

    def __init__(self, n, batch, cpar=5e-12):
        self.g = np.zeros((batch, n, n))
        self.c = np.zeros((batch, n, n))
        self.b = np.zeros((batch, n))
        self.c[:, range(n), range(n)] = cpar

    def _two(self, m, p, q, v):
        if p != GND:
            m[:, p, p] += v
        if q != GND:
            m[:, q, q] += v
        if GND not in (p, q):
            m[:, p, q] -= v
            m[:, q, p] -= v

    def r(self, p, q, ohm):
        self._two(self.g, p, q, 1 / np.asarray(ohm, float))

    def cap(self, p, q, farad):
        self._two(self.c, p, q, farad)

    def src(self, p, volt, ohm):
        self.r(p, GND, ohm)
        self.b[:, p] += volt / np.asarray(ohm, float)

    def sample(self, half):
        """正半周里取样窗口内的平均节点电压。"""
        ci = np.linalg.inv(self.c)
        a = -ci @ self.g
        rhs = (ci @ self.b[:, :, None])[:, :, 0]
        lam, vec = np.linalg.eig(a)
        z = np.linalg.solve(vec, rhs[:, :, None].astype(complex))[:, :, 0]
        rise = np.mean([np.exp(lam * half * w) for w in np.linspace(*d.WINDOW, 5)], axis=0)
        gain = np.where(np.abs(lam) > 1e-6, -1 / lam, 0) * (1 - 2 * rise / (1 + np.exp(lam * half)))
        return np.real(np.einsum("bij,bj->bi", vec, z * gain))


def board(n, rng=None):
    """一批板子的元件实际值。rng=None 给标称值。"""
    out = {}
    for ref, (_, v, tol, tcr) in d.PARTS.items():
        out[ref] = v * np.ones(n) if rng is None else v * (1 + tol * rng.uniform(-1, 1, n))
        out[ref + "t"] = np.zeros(n) if rng is None else tcr * 1e-6 * rng.uniform(-1, 1, n)
    one = np.ones(n)
    out["pin"] = d.R_PIN * (one if rng is None else rng.uniform(0.7, 1.7, n))
    out["line"] = d.R_LINE * (np.ones((n, 8)) if rng is None else rng.uniform(0.99, 1.01, (n, 8)))
    out["bias"] = d.R_BIAS * (np.ones((n, 4)) if rng is None else rng.uniform(0.99, 1.01, (n, 4)))
    out["ccm"] = d.C_CM * (np.ones((n, 2)) if rng is None else rng.uniform(0.95, 1.05, (n, 2)))
    out["bw"] = one if rng is None else rng.uniform(0.7, 1.3, n)
    s = 0 * one if rng is None else rng.uniform(-1, 1, n)
    out["cmrr"] = np.stack([s * 10 ** (-84 / 20), s * 10 ** (-104 / 20)])     # INA826 下限：84 dB（G=1）、104 dB（G=10）
    out["flat"] = 0 * one if rng is None else rng.uniform(-1, 1, n) * 0.15 / 1700      # 开关导通电阻随电压变 0.15 Ω
    return out


def val(bd, ref, dt=0.0):
    return bd[ref] * (1 + bd[ref + "t"] * dt)


# 节点：0 限流后 1 N2 2 N1 3 N0 4 I 线 5 I 环处液体 6 V1+ 7 V1− 8 V2+ 9 V2− 10 G 环处液体(上) 11 (下) 12 G 线 13 R9 后
# 14/15 环金属 16/17 1k 与电容之间 18/19 偏置点 20/21 开关后；22 仪放 23 ADC 脚
def reading(bd, chan, hi, sigma, film=None, dt=0.0, freq=F0, fault=None):
    """某个通道的 ADC 脚电压幅值（相对中点）。chan：V1 V2 REFL REFH。sigma：每块板对应的电导率。"""
    n = len(sigma)
    film = np.zeros((n, 7)) if film is None else film       # 接触电阻 Ω：I V1+ V1− V2+ V2− G上 G下
    fault = fault or {}
    rh = 1000 * d.KHALF / sigma
    re = 1000 * (d.KDRV - d.KHALF) / 2 / sigma
    net = Net(24, n)
    net.src(0, d.VDD / 2, bd["pin"] + val(bd, "R6", dt))
    net.cap(0, 1, bd["C8"])
    net.r(1, 2, val(bd, "R7", dt))
    net.r(2, 3, val(bd, "R8", dt))
    net.r(2, GND, d.R_BIAS)
    net.cap(3, 4, 1 / (1 / bd["C9"] + 1 / CDL))              # 双电层电容和隔直电容串联，合成一只
    net.cap(4, GND, C_PAR)
    net.cap(12, GND, C_PAR)
    wet = fault.get("wet", 1.0)                            # 没浸到液体：液体电阻乘很大的数
    net.r(4, 5, film[:, 0] + R_MIN + (1e9 if "I" in fault.get("open", ()) else 0))
    for vp, vm, g, k in ((6, 7, 10, 5), (8, 9, 11, 6)):
        net.r(5, vp, 2 * re * wet)                         # 两半并联，每半的液体电阻是等效值的两倍
        net.r(vp, vm, 2 * rh * wet)
        net.r(vm, g, 2 * re * wet)
        net.r(g, 12, film[:, k] + R_MIN + (1e9 if "G" in fault.get("open", ()) else 0))
    if "pot" in fault:                                     # 锅接到电路的地：电流从管口漏给锅
        net.r(10, GND, fault["pot"])
        net.r(11, GND, fault["pot"])
    if "leak" in fault:                                    # 插头进水：I 和 G 之间漏电
        net.r(4, 12, fault["leak"])
    net.r(12, 13, val(bd, "R9", dt))
    net.cap(13, GND, 1 / (1 / bd["C10"] + 1 / (2 * CDL)))
    if chan in ("V1", "V2"):
        nodes = (6, 7) if chan == "V1" else (8, 9)
        base = 0 if chan == "V1" else 2
        names = ("V1+", "V1-") if chan == "V1" else ("V2+", "V2-")
        for j in (0, 1):
            cut = 1e9 if names[j] in fault.get("open", ()) else 0
            net.r(nodes[j], 14 + j, film[:, 1 + base + j] + R_MIN + cut)
            net.cap(14 + j, GND, C_PAR)
            net.r(14 + j, 16 + j, bd["line"][:, base + j])
            net.cap(16 + j, 18 + j, d.C_LINE)
            net.r(18 + j, GND, bd["bias"][:, base + j])
            net.r(18 + j, 20 + j, d.R_MUX)
        other = (8, 9) if chan == "V1" else (6, 7)
        for j in (0, 1):
            net.r(other[j], GND, d.R_BIAS)
    else:
        for j, node in enumerate((2, 3) if chan == "REFL" else (1, 2)):
            net.r(node, 20 + j, bd["line"][:, 4 + j] + d.R_MUX)
            net.r(14 + j, GND, 1.0)
            net.r(16 + j, GND, 1.0)
            net.r(18 + j, GND, 1.0)
        for node in (6, 7, 8, 9):
            net.r(node, GND, d.R_BIAS)
    net.cap(20, GND, bd["ccm"][:, 0])
    net.cap(21, GND, bd["ccm"][:, 1])
    net.cap(20, 21, d.C_DIFF)
    # 仪放：一阶极点；ADC 脚：1k + 1nF。用很小的导纳做单向受控源
    r28, br = val(bd, "R28", dt), val(bd, "R29", dt) + val(bd, "R30", dt) + d.R_SW
    gain = 1 + d.INA_K / (r28 * br / (r28 + br) if hi else r28)
    tau = 1 / (2 * np.pi * 5e6 * bd["bw"] / gain)
    g0 = 1e-3
    net.c[:, 22, 22] = tau * g0
    net.g[:, 22, 22] += g0
    e = bd["cmrr"][1 if hi else 0]
    net.g[:, 22, 20] -= g0 * gain * (1 + e / 2)
    net.g[:, 22, 21] -= g0 * gain * (-1 + e / 2)
    net.c[:, 23, 23] = d.C_ADC
    net.g[:, 23, 23] += 1 / d.R_ADC
    net.g[:, 23, 22] -= 1 / d.R_ADC
    x = net.sample(0.5 / freq)
    cm = (x[:, 20] + x[:, 21]) / 2
    out = x[:, 23] * (1 + (bd["flat"] * cm / 0.5 if hi else 0))
    return out, dict(cm=cm, top=np.maximum(np.abs(x[:, 20]), np.abs(x[:, 21])), i=(x[:, 1] - x[:, 2]) / val(bd, "R7", dt), v_i=x[:, 4], v_g=x[:, 12])


def inl_table(n, rng, peak=None):
    """每块板一条模数转换误差曲线（LSB）：二进制权重误差 + 平滑弯曲 + 逐码随机。峰值按 STM32G031 手册的 EL：典型 2.5、上限 3.5。"""
    code = np.arange(4096)
    bits = ((code[:, None] >> np.arange(12)) & 1).astype(float)
    w = rng.normal(0, 1, (n, 12)) * np.sqrt(2.0 ** np.arange(12))
    y = w @ bits.T
    u = code / 4095 * 2 - 1
    y /= np.abs(y).max(axis=1, keepdims=True)
    y += rng.uniform(-1, 1, (n, 1)) * (1 - u ** 2) + rng.uniform(-1, 1, (n, 1)) * (u ** 3 - u) * 2.6
    y -= y[:, :1] + (y[:, -1:] - y[:, :1]) * (code / 4095)
    pk = np.full(n, peak) if peak else rng.uniform(1.0, 3.5, n)
    y *= (pk / np.abs(y).max(axis=1))[:, None]
    return y + rng.normal(0, 0.25, (n, 4096))


def convert(amp, inl, rng, hi, dither=DITHER, steps=512):
    """把幅值（V）变成一次测量的结果（V）：中点在 ±dither 内慢扫，正负两个样本相减，再平均。"""
    n = len(amp)
    mid = d.VDD / 2 + dither * np.linspace(-1, 1, steps) + rng.uniform(-0.01, 0.01, (n, 1))
    out = 0
    noise = np.hypot(1.0 * LSB, 18e-9 * np.sqrt(1.57 * 2.5e5) * (30 if hi else 6))
    reps = max(1, CYCLES * SAMPLES // steps)
    for s in (1, -1):
        v = mid + s * amp[:, None]
        clip = np.clip(v / LSB + rng.normal(0, noise / LSB / np.sqrt(reps), v.shape), 0, 4095)
        lo = np.floor(clip).astype(int)
        fr = clip - lo
        hi_i = np.minimum(lo + 1, 4095)
        dith = np.take_along_axis(inl, lo, 1) * (1 - fr) + np.take_along_axis(inl, hi_i, 1) * fr
        out = out + s * (np.round(clip * reps) / reps + dith).mean(axis=1) * LSB
    return out / 2


def choose(sigma, bd):
    """固件的选挡：先用低增益看一眼，内侧幅值乘高增益后不超过 1.1 V 就用高挡。"""
    v, _ = reading(bd, "V1", False, sigma)
    g = d.gains()
    return v / g[0] * g[1] < 1.1


def measure(bd, sigma, hi, inl, rng, film=None, dt=0.0, dither=DITHER, freq=F0, async_err=None):
    """返回 (R上, R下)，单位 Ω，按标称参考电阻换算。hi 是逐板的布尔数组。不扣固定偏差。"""
    res = []
    vals = {}
    for ch in ("V1", "V2", "REFL", "REFH"):
        a_lo, _ = reading(bd, ch, False, sigma, film, dt, freq)
        a_hi, _ = reading(bd, ch, True, sigma, film, dt, freq)
        if inl is None:
            vals[ch] = np.where(hi, a_hi, a_lo)
        else:
            vals[ch] = np.where(hi, convert(np.minimum(a_hi, 1.6), inl, rng, True, dither), convert(a_lo, inl, rng, False, dither))
        if async_err is not None:
            vals[ch] = vals[ch] * (1 + async_err * rng.normal(0, 1, len(sigma)))
    for ch in ("V1", "V2"):
        res.append(np.where(hi, vals[ch] / vals["REFL"] * d.value("R8"), vals[ch] / vals["REFH"] * d.value("R7")))
    return np.stack(res)


def nominal_offset():
    """固件里写死的两个修正数（低挡、高挡）：标称元件在 14 mS/cm 时的固定偏差，所有板子都一样。"""
    bd = board(1)
    sg = np.array([14.0])
    return [measure(bd, sg, np.array([h]), None, None).mean() / (1000 * d.KHALF / 14.0) for h in (False, True)]


def operating_points():
    print("一、各种液体下的工作点（标称值，激励 %.0f Hz）" % F0)
    g = d.gains()
    print("  增益 %.2f / %.1f；输入偏置 %.2f V；激励峰值 ±%.2f V" % (g[0], g[1], d.bias(), d.VDD / 2))
    print("  电导率   R半    电流    内侧信号  挡位  ADC脚幅值      参考幅值  共模摆幅  内部节点离上限/下限")
    for s in (2, 5, 10, 14, 20, 40, 60):
        bd = board(1)
        sg = np.array([float(s)])
        hi = bool(choose(sg, bd)[0])
        v, info = reading(bd, "V1", hi, sg)
        r, ri = reading(bd, "REFL" if hi else "REFH", hi, sg)
        gg = g[1] if hi else g[0]
        up, lo = 9.0, 9.0
        for amp, q in ((v[0], info), (r[0], ri)):
            for sign in (1, -1):
                cm = d.bias() + 0.035 + sign * abs(q["cm"][0]) + np.array([-0.25, 0.25])
                half = abs(amp) / 2
                up = min(up, 0.98 * d.VDD - 0.1 - 0.75 - (cm.max() + half))      # INA826 内部节点 = 共模 + 二极管压降 ± 输出/2
                lo = min(lo, cm.min() + 0.5 - half - 0.1, cm.min())
        print("  %3d mS/cm %6.1f Ω %5.2f mA %6.1f mV  %4.1f× %5.0f mV(%4d 码) %5.0f mV  %4.0f mV   %+.2f / %+.2f V" % (
            s, 1000 * d.KHALF / s, 1e3 * info["i"][0], 1e3 * v[0] / gg, gg, 1e3 * v[0], v[0] / LSB, 1e3 * r[0], 1e3 * max(info["top"][0], ri["top"][0]), up, lo))
    print("  （内部节点余量已扣掉 ±0.25 V 的电磁炉共模和 LDO −2 %；正数才算能用）")


def systematic():
    print("二、电路本身带来的固定偏差（标称元件，不含模数转换）")
    bd = board(1)
    for f in (300.0, F0, 1e4):
        row = []
        for s in (2.0, 10.0, 60.0):
            sg = np.array([s])
            hi = choose(sg, bd)
            est = measure(bd, sg, hi, None, None, freq=f).mean(axis=0)
            row.append("%+.3f %%" % (100 * (est[0] / (1000 * d.KHALF / s) - 1)))
        print("  %5.0f Hz：σ=2 %s  σ=10 %s  σ=60 %s" % (f, *row))


def induction(rng, n=400):
    print("三、电磁炉：共模电流 5 mA 从锅经汤流进 G 环（[假设] 的上限；20–60 kHz，跟着市电 100 Hz 起伏，频率还来回晃）")
    print("  G 环被抬高 %.2f V（R9 + 回流电容）。残余误差（每个通道 100 ms，汉宁窗加权）：" % (5e-3 * (d.value("R9") + 2)))
    amp = 5e-3 * (d.value("R9") + 2) / (d.VDD / 2)
    find = rng.uniform(20e3, 60e3, n)
    cand = np.arange(565.0, 586.0, 1.0)                    # 只在 575 Hz 附近挪，仍避开工频谐波
    res = {}
    w = np.hanning(CYCLES + 2)[1:-1]
    k = np.arange(CYCLES)
    frac = np.linspace(*d.WINDOW, SAMPLES) / 2
    for name, listen in (("固定频率", False), ("先听再选频", True)):
        out = np.zeros(n)
        for m in range(n):
            ph, p100 = rng.uniform(0, 2 * np.pi, 2)
            got = []
            for fe in (cand if listen else [F0]):
                t = (k / fe)[:, None] + frac[None, :] / fe
                err = 0
                for s, off in ((1, 0.0), (-1, 0.5 / fe)):
                    tt = t + off
                    phase = 2 * np.pi * find[m] * tt + 300 / 100 * np.sin(2 * np.pi * 100 * tt + p100) + ph
                    err = err + s * (np.cos(phase) * np.abs(np.sin(2 * np.pi * 50 * tt + p100))).mean(axis=1)
                got.append(abs(amp * np.sum(w * err) / np.sum(w) / 2))
            # 先听：关掉激励听一遍，挑噪声小的频率；正式测时噪声略有变化，用最小五个的平均代表
            out[m] = np.mean(np.sort(got)[:5]) if listen else got[0]
        res[name] = out
        print("    %-10s 一半情况 ≤ %.3f %%，95 %% 的情况 ≤ %.3f %%，最坏 %.2f %%" % (
            name, 100 * np.median(out), 100 * np.quantile(out, 0.95), 100 * out.max()))
    return float(np.sqrt(np.mean(res["先听再选频"] ** 2)))


def dc_faults():
    print("四、单一故障时流进汤里的直流（汤经锅和电路的地连通；VBUS 最高 5.5 V）")
    vb = d.bias() / d.R_BIAS
    leak = d.VDD / 2 / 10e6                                 # 两只隔直电容串联，各按 10 MΩ 绝缘电阻算 [假设]
    rows = [
        ("激励脚卡死在 3.3 V", leak, "C8、C9 隔直，只剩电容自身漏电"),
        ("C8 或 C9 短路", vb + leak, "另一只还在；N1 的偏置只有 1 MΩ 一条路"),
        ("C10 短路", 0.0, "那一侧是地，没有直流源"),
        ("任一检测线的 470 nF 短路", vb, "偏置 %.2f V 经 1 MΩ" % d.bias()),
        ("开关或仪放输入脚对电源短路", d.VDD / 10e6, "470 nF 隔直，再串 1 kΩ"),
        ("稳压器击穿，3.3 V 变成 5.5 V", leak * 5.5 / d.VDD, "各路仍有电容，只剩漏电"),
        ("测温线在探头里破皮，固件先试弱上拉", d.VDD / d.R_WEAK, "只有试探的约 5 ms；拉不高就停，不开 R34"),
        ("测温线破皮，固件也没拦住（两个故障）", d.VDD / d.R_DQ, "3.3 V 经 1.5 kΩ，测温时约 40 ms 一次；锅不接地时只有约 3 µA"),
    ]
    for name, i, why in rows:
        print("  %-34s %8.4f mA  %s" % (name, 1e3 * i, why))
    q = d.VDD / 2 / (d.R_PIN + d.value("R6")) * (0.5 / F0) * 1e6
    print("  正常测量时每半周搬运电荷 ≤ %.1f µC，环面电容上下只摆 ±%.0f mV，低于电解需要的约 1 V" % (q, 0.5e3 * q * 1e-6 / CDL))


def fault_table():
    print("五、断线、没浸到、短路时电路看到什么（σ = 10 mS/cm，低增益挡，正常判据：电流正常、上下两半差 ≤ 1 %；驱动回路的数含隔直电容的压降）")
    bd = board(1)
    s = np.array([10.0])
    cases = [
        ("正常", {}), ("没浸到液体", dict(wet=1e6)), ("I 断线", dict(open=("I",))), ("G 断线", dict(open=("G",))),
        ("V1+ 断线", dict(open=("V1+",))), ("V1− 断线", dict(open=("V1-",))), ("V2+ 断线", dict(open=("V2+",))), ("V2− 断线", dict(open=("V2-",))),
        ("锅接地，漏 100 Ω", dict(pot=100.0)), ("锅接地，漏 10 Ω", dict(pot=10.0)),
        ("I 与 G 短路（插头进水）", dict(leak=0.5)), ("I 与 G 漏电 100 kΩ", dict(leak=1e5)), ("I 与 G 漏电 10 kΩ", dict(leak=1e4)), ("空气里漏电 10 kΩ", dict(wet=1e6, leak=1e4)),
        ("空气里漏电 100 kΩ", dict(wet=1e6, leak=1e5)),
    ]
    for name, f in cases:
        i = reading(bd, "REFH", False, s, fault=f)[0][0] / d.gains()[0] / d.value("R7")
        v1 = reading(bd, "V1", False, s, fault=f)[0][0] / d.gains()[0]
        v2 = reading(bd, "V2", False, s, fault=f)[0][0] / d.gains()[0]
        loop = d.VDD / 2 / i - d.R_PIN - d.value("R6") - d.value("R7") - d.value("R8") - d.value("R9") if abs(i) > 1e-9 else float("inf")
        print("  %-18s 电流 %8.2f µA  V1 %7.2f mV  V2 %7.2f mV  每半 %7.2f Ω  驱动回路 %s" % (
            name, 1e6 * i, 1e3 * v1, 1e3 * v2, (v1 + v2) / 2 / i, "%.1f Ω" % loop if loop < 1e5 else "开路(>100 kΩ)"))
    ta = d.VDD / 2 / 2
    print("  空气里电流近似为零时再从 TST 脚经 1 MΩ 推 V1−：环悬空时 V1− 摆 ±%.2f V（仪放顶满），浸在汤里时 < %.0f mV：分得清“没浸到”和“I/G 断线”" % (ta, 1e3 * d.VDD / 2 / d.R_BIAS * 1e-3 / d.C_LINE))


def temperature():
    print("  测温芯片：最小刻度 0.0078 °C，重复性 ±2 格 = ±0.016 °C，折合电导 ±%.3f %%；全程误差 ±0.2 °C 折合 ±0.4 %%，前后两次用同一颗，大部分抵消" % (0.0156 * 2))


def ring(sigma, cap, tab=RING):
    """电压环电容造成的相对偏差。cap 单位 µF/cm²；探头用 17.6 mS/cm 的标准盐水标过，扣掉那一点的值。"""
    def at(sg):
        cols = np.stack([np.interp(np.log(sg), np.log([2, 6, 18, 35, 60]), row) for row in tab])
        x = np.clip(np.log2(cap / 10), 0, 3)
        lo = np.minimum(x.astype(int), 2)
        k = np.arange(len(sg))
        return cols[lo, k] * (1 - x + lo) + cols[lo + 1, k] * (x - lo)
    return (at(sigma) - at(np.full(len(sigma), 17.6))) / 100


def pct(x):
    a = np.abs(100 * x)
    return "中位 %.3f %%，95 %% 分位 %.3f %%，99 %% 分位 %.3f %%" % (np.median(a), np.quantile(a, 0.95), np.quantile(a, 0.99))


def monte(rng, async_rms, n=1000):
    print("六、蒙特卡洛：%d 块板，每块配一锅随机的汤（加盐前 2–45 mS/cm，加盐后是 1.1–2 倍，不超过 60）" % n)
    bd = board(n, rng)
    inl = inl_table(n, rng)
    s1 = np.exp(rng.uniform(np.log(2), np.log(45), n))
    r = np.minimum(rng.uniform(1.1, 2.0, n), 60 / s1)
    s2 = s1 * r
    t_board = rng.uniform(-15, 25, n)                       # 板温偏离 25 °C
    t_step = rng.uniform(-8, 8, n)                          # 两次之间板温变化
    f1 = rng.uniform(0, 0.5, (n, 7)) / AREA                 # 接触层 0–0.5 Ω·cm²（每个环各自独立）
    f2 = f1 * rng.uniform(0.5, 1.5, (n, 7))
    hi1 = choose(s1, bd)
    hi2 = choose(s2, bd)
    keep = hi1 == hi2
    hi_b = np.where(keep, hi1, False)                       # 跨挡时两次都用低挡
    truth1, truth2 = 1000 * d.KHALF / s1, 1000 * d.KHALF / s2
    cap = np.exp(rng.uniform(np.log(10), np.log(80), n))    # 环表面电容 µF/cm² [假设]
    cap2 = cap * rng.uniform(0.9, 1.1, n)

    def pair(dither=DITHER, table=inl):
        a = measure(bd, s1, hi_b, table, rng, f1, t_board, dither, async_err=async_rms).mean(axis=0)
        b = measure(bd, s2, hi_b, table, rng, f2, t_board + t_step, dither, async_err=async_rms).mean(axis=0)
        return a, b
    a, b = pair()
    fixed = nominal_offset()
    k0 = np.where(hi_b, fixed[1], fixed[0])
    abs_err = a / k0 / truth1 - 1
    ratio_err = (a / b) / (truth1 / truth2) - 1
    both = ratio_err + ring(s1, cap) - ring(s2, cap2)
    old = ring(s1, cap, RING_10K) - ring(s2, cap2, RING_10K)
    # 一次标定：25 °C 下接两组标准（每半 220 Ω、22 Ω，误差 ±0.05 %），两挡各存一个系数
    cal = []
    for rstd, h in ((220.0, False), (22.0, True)):
        sg = np.full(n, 1000 * d.KHALF / rstd)
        got = measure(bd, sg, np.full(n, h), inl, rng).mean(axis=0)
        cal.append(got / (rstd * (1 + rng.uniform(-5e-4, 5e-4, n))))
    k = np.where(hi_b, cal[1], cal[0])
    abs_cal = a / k / truth1 - 1
    print("  固件写死的修正数：低挡 %.5f，高挡 %.5f（所有板子相同，不算标定）" % tuple(fixed))
    print("  绝对电阻，不标定：%s" % pct(abs_err))
    print("  绝对电阻，标一次：%s" % pct(abs_cal))
    print("  加盐前后的比值，只算电路：%s" % pct(ratio_err))
    print("  环表面电容单独造成的比值误差：%.0f Hz %s；若用 10 kHz %s" % (F0, pct(ring(s1, cap) - ring(s2, cap2)), pct(old)))
    print("  加盐前后的比值，电路加环电容：%s；若用 10 kHz %s" % (pct(both), pct(ratio_err + old)))
    for lim in (0.2, 0.3, 0.5):
        print("    合格线 %.1f %%：比值（电路加环电容）%.1f %%；绝对不标定 %.1f %%；绝对标一次 %.1f %%（占全部板子）" % (
            lim, 100 * np.mean(np.abs(both) < lim / 100), 100 * np.mean(np.abs(abs_err) < lim / 100), 100 * np.mean(np.abs(abs_cal) < lim / 100)))
    for name, sel in (("淡 2–6", s1 < 6), ("中 6–20", (s1 >= 6) & (s1 < 20)), ("咸 20–45", s1 >= 20), ("两次跨挡", ~keep)):
        print("    %-9s mS/cm（%3d 块）比值误差 95 %% 分位 %.3f %%" % (name, sel.sum(), 100 * np.quantile(np.abs(both[sel]), 0.95)))
    a0, b0 = pair(dither=0.0)
    e0 = (a0 / b0) / (truth1 / truth2) - 1
    print("  中点不扫动时比值（只算电路）：%s；合格率（0.3 %%）%.1f %%" % (pct(e0), 100 * np.mean(np.abs(e0) < 3e-3)))
    print("  没有列进来的：探头本身电极常数的误差（每支单独标定）、温度换算（0.1 °C 约 0.2 %）、气泡和渣")
    x = np.sqrt(np.mean(both ** 2)) * 100
    print("  比值均方根误差 %.3f %%；若加的盐使电导变 1.3 倍，原含盐量误差约 %.1f %%（放大 r/(r−1) = %.1f 倍）" % (x, x * 1.3 / 0.3, 1.3 / 0.3))
    return ratio_err, abs_err, abs_cal


def yields(rng, async_rms, n=300, soups=10):
    """真正的良率：同一块板连测 10 锅不同的汤，最差的一次也要合格。"""
    bd = board(n, rng)
    inl = inl_table(n, rng)
    worst = np.zeros(n)
    fixed = nominal_offset()
    worst_abs = np.zeros(n)
    cap = np.exp(rng.uniform(np.log(10), np.log(80), n))
    for _ in range(soups):
        s1 = np.exp(rng.uniform(np.log(2), np.log(45), n))
        r = np.minimum(rng.uniform(1.1, 2.0, n), 60 / s1)
        film = rng.uniform(0, 0.5, (n, 7)) / AREA
        t1, step = rng.uniform(-15, 25, n), rng.uniform(-8, 8, n)
        hi1 = choose(s1, bd)
        hi = hi1 & (choose(s1 * r, bd) == hi1)
        a = measure(bd, s1, hi, inl, rng, film, t1, async_err=async_rms).mean(axis=0)
        b = measure(bd, s1 * r, hi, inl, rng, film * rng.uniform(0.5, 1.5, (n, 7)), t1 + step, async_err=async_rms).mean(axis=0)
        worst = np.maximum(worst, np.abs(a / b / r - 1 + ring(s1, cap) - ring(s1 * r, cap * rng.uniform(0.9, 1.1, n))))
        worst_abs = np.maximum(worst_abs, np.abs(a / np.where(hi, fixed[1], fixed[0]) / (1000 * d.KHALF / s1) - 1 + ring(s1, cap)))
    print("  良率（%d 块板，每块连测 %d 锅不同的汤，最差一次也要合格，都不逐板标定）：" % (n, soups))
    for lim in (0.3, 0.4, 0.5):
        print("    %.1f %% 以内：比值 %.1f %%，绝对电阻 %.1f %%" % (lim, 100 * np.mean(worst < lim / 100), 100 * np.mean(worst_abs < lim / 100)))


def budget(rng, n=300):
    print("七、比值误差从哪来（每次只开一项，95 % 分位；σ 14→20 mS/cm，低增益挡，这是信号最小的情况）")
    s1, s2 = np.full(n, 14.0), np.full(n, 20.0)
    lo = np.zeros(n, bool)
    zero = np.zeros((n, 4096))

    def run(bd, inl, f1=None, f2=None, t1=0.0, t2=0.0, dither=DITHER):
        a = measure(bd, s1, lo, inl, rng, f1, t1, dither).mean(axis=0)
        b = measure(bd, s2, lo, inl, rng, f2, t2, dither).mean(axis=0)
        return 100 * np.quantile(np.abs((a / b) / (20 / 14) - 1), 0.95)
    nom = board(n)
    f = rng.uniform(0, 0.5, (n, 7)) / AREA
    f_oil = rng.uniform(0, 10, (n, 7)) / AREA
    print("  只有量化和噪声        %.3f %%" % run(nom, zero))
    print("  元件误差              %.3f %%" % run(board(n, rng), zero))
    print("  板温变 8 °C           %.3f %%" % run(board(n, rng), zero, t1=0.0, t2=8.0))
    print("  接触层 0–0.5 Ω·cm²    %.3f %%" % run(nom, zero, f, f * 1.5))
    print("  油膜 0→10 Ω·cm²       %.3f %%" % run(nom, zero, f, f_oil))
    print("  模数转换非线性，扫动  %.3f %%" % run(nom, inl_table(n, rng)))
    print("  模数转换非线性，不扫  %.3f %%" % run(nom, inl_table(n, rng), dither=0.0))


def main():
    rng = np.random.default_rng(20261222)
    operating_points()
    systematic()
    rms = induction(rng)
    dc_faults()
    fault_table()
    temperature()
    monte(rng, rms)
    yields(rng, rms)
    budget(rng)
    return 0


if __name__ == "__main__":
    sys.exit(main())
