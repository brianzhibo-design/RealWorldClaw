"""电压环的表面电容让电极常数偏多少：方波激励、在半周后段取平均时。需要 scipy；读 ../../calc/cell.py 的几何。约 40 秒。

金属环贴着液体有一层表面电容。频率高时电容导通，环把旁边的电流抄近路，K 变小；频率低时电容堵住，环等于不存在，K 停在上限。
真实金属不是理想电容，用指数 1.0（理想）、0.9、0.8 三种都算。afe.py 里的 RING 表抄自这里 0.9 那几行。
"""
import os
import sys

import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "calc"))
import cell  # noqa: E402

U = np.logspace(-4.5, 0.5, 15)                              # 电导率 / (角频率 × 面电容)，cm
N = np.arange(1, 4001, 2)
SIGMA = np.array([2, 6, 18, 35, 60]) * 1e-3
WINDOW = np.linspace(0.6, 0.98, 9)


def table(alpha, base):
    return np.array([cell.tube(film={k: u * 10 / 1j ** alpha for k in range(7)})[0] / base - 1 for u in U])


def shift(tab, freq, cap, alpha):
    """cap：10 kHz 下的面电容。返回各电导率下 K 的相对变化。"""
    w, w0 = 2 * np.pi * freq * N, 2 * np.pi * 1e4
    u = SIGMA[:, None] / (cap * w0 * (w / w0) ** alpha)
    lg, x = np.log(np.maximum(u, U[0])), np.log(U)
    dk = (np.interp(lg, x, tab.real) + 1j * np.interp(lg, x, tab.imag)) * np.minimum(u / U[0], 1)
    return np.mean([np.sum(4 / np.pi / N * np.imag(dk * np.exp(1j * np.pi * N * q)), axis=1) for q in WINDOW], axis=0)


def main():
    base = cell.tube()[0]
    print("K 每半 %.3f /cm。下表：K 的变化（%%），电导率 2 / 6 / 18 / 35 / 60 mS/cm" % base)
    for alpha in (1.0, 0.9, 0.8):
        tab = table(alpha, base)
        for freq in (575, 10000):
            for cap in (10e-6, 20e-6, 40e-6, 80e-6):
                print("  %5d Hz  指数 %.1f  %2.0f µF/cm²：" % (freq, alpha, cap * 1e6) + "  ".join("%+.3f" % (100 * x) for x in shift(tab, freq, cap, alpha)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
