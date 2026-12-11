# 两块同轴、相吸、相同圆柱磁铁的吸力（面磁荷模型的贝塞尔积分形式）：
# F(g) = Br^2/µ0 · πR^2 · ∫0^∞ J1(u)^2/u · [e^{-u g/R} − 2e^{-u(g+h)/R} + e^{-u(g+2h)/R}] du
# 只用它求“间隙衰减比例” F(g)/F(0)，再乘供应商页面吸力；绝对值仅作对照。运行：python3 -I magnet.py
import math
def J1(x, n=96):
    s = 0.0
    for i in range(n):
        t = math.pi * (i + 0.5) / n
        s += math.cos(t - x * math.sin(t))
    return s / n
def integral(g, h, R, U=400.0, N=40000):
    du = U / N; s = 0.0
    for i in range(N):
        u = (i + 0.5) * du
        j = J1(u)
        s += j * j / u * (math.exp(-u * g / R) - 2 * math.exp(-u * (g + h) / R) + math.exp(-u * (g + 2 * h) / R)) * du
    return s
mu0 = 4e-7 * math.pi; Br = 1.30
mags = {"S-05-03-N Ø5×3 N42": (2.5, 3.0, 6.86), "S-05-05-N Ø5×5 N45": (2.5, 5.0, 9.22),
        "S-06-03-N Ø6×3 N45": (3.0, 3.0, 9.71), "S-06-04-N Ø6×4 N45": (3.0, 4.0, 11.8)}
need = 7.8
for name, (R, h, Fp) in mags.items():
    I0 = integral(0.0, h, R)
    F0 = Br ** 2 / mu0 * math.pi * (R * 1e-3) ** 2 * I0
    out = []
    for g in (0.15, 0.25, 0.35, 0.5, 1.0):
        k = integral(g, h, R) / I0
        out.append("g=%.2f mm 比例 %.2f 两对 %.1f N" % (g, k, 2 * Fp * k))
    print("%s：模型贴合吸力 %.1f N/对（页面对钢板 %.2f N/块）；" % (name, F0, Fp) + "；".join(out))
print("需求：两对合计 ≥ 3 N 净保持 + 8 针 × 0.6 N = %.1f N；按 1.5 倍余量 ≥ %.1f N（间隙取最坏 0.35 mm）" % (need, 1.5 * need))
