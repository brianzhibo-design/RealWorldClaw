# 规范计算脚本

> **Summary.** Small Python scripts behind the numbers in `docs/specs/rwc-module-standard-v2-draft.zh.md` (contact geometry and mis-mating analysis, pin and magnet margins, current-limit and timing estimates). Each script prints to the screen; the saved output is in the `.out` file next to it. Standard library only. All results are design calculations, not measurements. Licensed under Apache-2.0 (see the root `LICENSING.md`).

最后更新：2026-12。

## 是什么

规范 `docs/specs/rwc-module-standard-v2-draft.zh.md` 附录 E 里引用的计算脚本。它们只用 Python 标准库。结果都是设计计算，不是实测。

| 脚本 | 算什么 | 对应规范章节 | 保存的输出 |
|---|---|---|---|
| `geom_core.py` | 触点坐标、焊盘半径、刚体变换和接触判定；被 `geom.py`、`geom2.py`、`rev2_calc.py` 引用，自己不输出 | 2.2、附录 A | 无 |
| `geom.py` | 91 种整格错位重算；1×8 顺序对照；顶针头有效接触直径 0、0.5、0.9、1.0 mm 时的并接扫描 | 2.3、2.7、3.9、附录 A | `geom.out` |
| `geom2.py` | 连续姿态：滑动、扭转、剥离顺序、凸台进错孔 | 3.9 | 无 |
| `rev2_calc.py` | 长短针剥离顺序（含公差）；定位间隙内的接触；单个定位销进错孔时各列间隙；TPS2553 限流公式；DET 分压、放电、滤波；有电无地时流入核心的电流；单线识别时间；电源预算与延长线；顶针弹力外推、磁铁余量、长孔最窄宽度 | 2.3、2.5、3.2、3.3、3.4、3.6、3.7、7、11.2 | `rev2_calc.out` |
| `magnet.py` | 两块同轴圆柱磁铁吸力（面磁荷模型）；只取间隙衰减比例，乘供应商页面吸力 | 2.4 | `magnet.out` |

## 怎么运行

在本目录里运行（脚本通过自己所在目录找到 `geom_core.py`）：

```bash
python3 -I geom.py > /tmp/geom.txt
python3 -I rev2_calc.py > /tmp/rev2_calc.txt
python3 -I magnet.py > /tmp/magnet.txt
python3 -I geom2.py
diff /tmp/geom.txt geom.out      # 与保存的输出比对
```

要求 Python 3；重跑核对时用的是 Python 3.15.2，其它版本没有逐个试过。

## 注意

- 输入数值（顶针行程、磁铁吸力、板厂公差）来自商品页和厂家页面，出处写在规范附录 E；脚本里“假设”的值已在注释里标出。
- 结果没有经过任何实物验证。

许可证：Apache-2.0，见仓库根目录 [`LICENSING.md`](../../LICENSING.md)。
