"""P1 探头要等多久、要换几次水：扩散、提动、整个提出、受热。需要 numpy。

模型都很粗：汤当成牛顿流体，管子当成长圆筒。用来定操作步骤，不能当实测。
"""
import math

import numpy as np

A, L = 3e-3, 30e-3                     # 管孔半径、长度，m
OD = 6.5e-3                            # 头部外半径
SOUPS = (("清汤", 3.6e-4), ("薄芡", 0.02), ("浓芡", 0.1), ("很稠的羹", 0.5))    # 80 °C 粘度，Pa·s [假设]


def diffusion():
    d = 1.6e-9                         # 25 °C 盐在水里的扩散系数
    print("一、不动它：盐只能从两端扩散进来（管壁不透水），约 %.0f 小时才换掉六成；所以必须动" % (L ** 2 / math.pi ** 2 / d / 3600))


def through(u_tube, mu, rho=980.0, dp=0.0):
    """头部在汤里以 u_tube 移动时，管里的流速（惯性 + 两端粘性压差，对层流阻力）。"""
    drive = 0.55 * rho * u_tube ** 2 + 4 * mu * u_tube / OD + dp
    a, b = 1.15 * rho, 8 * mu * (L + 0.8 * A) / A ** 2
    return (-b + math.sqrt(b * b + 4 * a * drive)) / (2 * a)


def left_after(volumes):
    """层流推过去若干管体积后，还剩多少旧水。"""
    return 1 - volumes if volumes <= 0.5 else 1 / (4 * volumes)


def left_after_lift(mu, rho=980.0, tension=0.06):
    """整个提出液面、让水流掉：壁上的膜加上挂在下端的一小段，占管体积的比例；和流空时间。"""
    v = through(0, mu, rho, rho * 9.81 * L)
    ca = mu * v / tension
    film = 1.34 * A * ca ** (2 / 3) / (1 + 3.35 * ca ** (2 / 3))
    hang = 2 * tension / (rho * 9.81 * A) / L
    return min(1.0, 1 - (1 - film / A) ** 2 + hang), L / v


def renewal():
    print("二、管里旧汤剩多少（一次动作之后；粘度是假设）")
    for name, mu in SOUPS:
        stay = left_after(0.03 * through(0.1, mu) / 0.1 / L)
        out, t = left_after_lift(mu)
        n = math.ceil(math.log(0.02) / math.log(out))
        print("  %-5s 在汤里提动 3 cm：剩 %2.0f %%；整个提出再放下：剩 %2.0f %%（流空约 %.1f 秒），降到 2 %% 以下要 %d 次" % (name, 100 * stay, 100 * out, t, n))


def heating(renew, start=25.0, soup=80.0, end=240.0):
    """管孔里的水和 PEEK 壁一起受热。renew：管里水换新的时间常数，秒。返回 [(秒, 水温差)]。"""
    k, rho, cp = 0.27, 1300.0, 1500.0
    n = 50
    r = np.linspace(A, OD, n + 1)
    rc, dr, vol = (r[1:] + r[:-1]) / 2, r[1] - r[0], np.pi * (r[1:] ** 2 - r[:-1] ** 2)
    g = 2 * np.pi * r[1:-1] * k / dr
    gi = 1 / (1 / (2 * np.pi * A * 500) + dr / 2 / (2 * np.pi * A * k))
    go = 1 / (1 / (2 * np.pi * OD * 800) + dr / 2 / (2 * np.pi * OD * k))
    cw = np.pi * A ** 2 * 980 * 4190
    temp, water, dt, out = np.full(len(rc), float(start)), soup, 0.3 * dr ** 2 * rho * cp / k, []
    for i in range(int(end / dt)):
        q = g * np.diff(temp)
        f = np.zeros(n)
        f[:-1] += q
        f[1:] -= q
        qi = gi * (water - temp[0])
        f[0] += qi
        f[-1] += go * (soup - temp[-1])
        temp += dt * f / (vol * rho * cp)
        water += dt * (-qi / cw + (soup - water) / renew)
        out.append((dt * (i + 1), soup - water))
    return out


def settle(curve, limit):
    late = [t for t, d in curve if d > limit]
    return late[-1] if late else 0.0


def temperature():
    print("三、管里的水和锅里差多少度（锅 80 °C）")
    for name, renew, start in (("冷探头，清汤，管里水约 1 秒换一次", 1.0, 25), ("冷探头，清汤，约 5 秒换一次", 5.0, 25), ("冷探头，浓芡，约 60 秒换一次", 60.0, 25),
                               ("在 70 °C 冲洗杯里预热过，清汤，约 5 秒换一次", 5.0, 70)):
        c = heating(renew, start)
        print("  %s：差到 1 °C 以内要 %.0f 秒，0.25 °C 以内要 %.0f 秒" % (name, settle(c, 1.0), settle(c, 0.25)))
    print("四、两次读数的温差没修正时，加盐反推的原咸度错多少（每 °C 电导差约 1.8 %）")
    for ratio in (1.2, 1.5):
        print("  电导升到 %.1f 倍：" % ratio + "  ".join(
            "差 %.1f °C → %.0f %%" % (d, 100 * abs((ratio - 1) / (ratio * (1 + 0.018 * d) - 1) - 1)) for d in (0.1, 0.5, 1.0)))


if __name__ == "__main__":
    diffusion()
    renewal()
    temperature()
