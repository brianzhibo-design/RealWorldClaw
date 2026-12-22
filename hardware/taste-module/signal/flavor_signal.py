"""统一信号层：光、热、电、力、气体的原始读数，都变成同一种“数值 + 单位 + 误差 + 可信度 + 时间 + 依据”。

四步：换算（raw -> 物理量）→ 融合（几种办法互相核对）→ 感觉层（斯科维尔、鲜度、气味活度）→ 三种读法（人、程序、agent）。
只用标准库，Python 3.10。没有硬件，没有实测；标 [假设] 的数都要由实验替换。

规矩
  1. 测不了、低于检出限、不可信时 value 是 None，绝不用 0 代替。
  2. 误差一律是一倍标准差；同源的误差（同一支探头、同一台秤、同一次稀释）记在 shared 里，相除时会抵消，合并时不会被当成两份证据。
  3. 本模块只说“差在哪一项”。安全、过敏、变质、好不好吃，一律回答“这个模块不能判断”。

外来数字的出处（都只看了检索摘要，动手前要读原文）
  温度系数每度 2.12 %：https://water.usgs.gov/usgs/owq/WaQI/WaQI06.01.pdf
  斯科维尔系数 16 和 9.3（ASTA 21.3）：https://astaspice.org/safe-view/2424690
  鲜味协同系数 1218 和各成分的权重：https://pmc.ncbi.nlm.nih.gov/articles/PMC8701721/table/foods-10-02968-t005
    和 https://medium.com/in-search-of-umami/equivalent-umami-concentration-7ec6a5e8c810 。各家单位写法不一（g/100 g、mg/g），
    这里按 g/100 g：0.1 % 味精加 0.02 % 肌苷酸钠约等于 2.5 % 味精。原始论文 Yamaguchi 1971 没读到。
"""

from __future__ import annotations

import datetime as dt
import functools
import math
import random
from dataclasses import dataclass, field, replace
from statistics import NormalDist

SCHEMA = "rwc.flavor-signal/0.1"
CANNOT_JUDGE = "这个模块不能判断"
CANNOT_JUDGE_TOPICS = ("food_safety", "allergen", "spoilage", "medical", "liking")

# 状态：只有 OK 有数值
OK, BELOW, ABOVE = "ok", "below_detection_limit", "above_range"
NOT_MEASURED, NOT_MEASURABLE = "not_measured", "not_measurable"
UNTRUSTED, NOT_CALIBRATED = "untrusted", "not_calibrated"
STATUSES = (OK, BELOW, ABOVE, NOT_MEASURED, NOT_MEASURABLE, UNTRUSTED, NOT_CALIBRATED)
LEVELS = ("none", "low", "medium", "high")

# ---- 论文里的盐水电导公式和同样的系数（code/fusion.py、experiments/01-salt-step/design.py）
A, W, CURVE, OTHER, PCT = 126.4, 73.5 + 38.0, 0.32, 0.02, 5.844  # PCT：1 mol/L 氯化钠 = 5.844 g/100 mL
BACKGROUND = (0.0275, 0.013)  # mol/L，没加盐的食物自带的钾盐；论文随机配方里是 0.005–0.05
CURVE_SD = 0.02  # [假设] 弯曲系数的误差
STEP_MODEL = 0.05  # g/100g [仿真]，公式和真汤不完全一样；取这个值时，论文实验 1 的随机汤里 90 % 区间才真的盖住约 90 %
BETWEEN = 0.01  # [假设] 两次读数之间探头自己的变化
# [仿真] 用论文实验 1 的随机汤：正常时反算出的探头灵敏度 99 % 落在 0.87–1.13；第二次读数低一成时，八成会掉到 0.80 以下
GAIN_OK = (0.80, 1.25)
KNOWN_DISH = (1.15, 0.030)  # [仿真] fusion.py：同一道菜，盐之比 = 电导之比的 1.15 次方，剩余误差 3.0 %

# ---- 门槛
ALPHA = (0.0212, 0.001)  # 每 °C，氯化钠溶液电导的温度系数 [文献摘要]；误差是 [假设]
# [假设] P1 上下两半相差多少算可疑、多少就不要了。[计算] 1 % 的门槛要误报不超过 1 %，每半的噪声须 ≤ 1/(2.58·√2) = 0.27 %
HALF_LIMIT, HALF_REJECT = 0.01, 0.10
HALF_BIAS = 0.9  # [计算] calc/cell.py：管孔堵一点时，平均值的偏差约为两半差值的 0.9 倍，方向是偏低
DEPTH_MIN = 32.0  # mm，管孔要全部浸在汤里，液面至少这么深（共用约定）
FOULING = 0.033  # [计算] calc/reliability.py：孔壁均匀长 0.05 mm 垢，两半一起偏低约 3.3 %，差值看不出来
BRINE_MAX_AGE = 86400.0  # [假设] 标准盐水自检最多隔一天
BRINE_LIMIT, BRINE_REJECT = 0.02, 0.10  # [假设] 自检偏差多大要清洗、多大就不要了
POTASSIUM_MAX = 50.0  # mmol/L [假设]，论文随机配方里食物自带的钾是 5–50；再多就像是放了低钠盐
PLAIN_SALT = "按普通食盐算"
GINGER = "姜也会被算成辣椒"  # docs/capsule_zh.md：碳电极分不清辣椒素和姜辣素
SLOPE_OK = (0.85, 1.05)  # [假设] 离子电极斜率与理论值之比的正常范围
MAX_ABSORBANCE = 2.0  # [假设] 再高透过来的光不到 1 %，杂散光说了算
P_CONFLICT, P_DOUBT = 0.01, 0.05  # 卡方检验：低于前者不合并；两者之间合并但降一级
USEFUL = 3.0  # [假设] 第二种办法的误差超过最好那种的 3 倍，就算不上核对
NOTICEABLE = 0.09  # 人在面包里能察觉的含盐差别约 9–14 %（论文引 Antúnez 2016）

STANDARD_UNITS = "mm m deg rad mm/s deg/s N N·m mA A V W °C % Pa lx ms s Hz count".split()
NEW_UNITS = (
    "mS/cm", "1/cm", "mg/L", "mg/kg", "g/100g", "mmol/L", "pH", "1", "SHU", "g",
    "µA", "nA", "mV", "Ω", "kΩ", "AU", "mPa·s", "mL/min", "µL", "K",
)  # fmt: skip

# 量的总表：id -> (通道, 中文名, 种类, 偏高怎么说, 偏低怎么说, 怎么比)
CATALOG = {
    "taste.conductivity": ("taste", "电导率（折算到 25 °C）", "amount", "电导偏高", "电导偏低", "ratio"),
    "taste.salt": ("taste", "盐（按氯化钠算）", "amount", "偏咸", "偏淡", "ratio"),
    "taste.salt_before": ("taste", "加盐前的盐（按氯化钠算）", "amount", "原来偏咸", "原来偏淡", "ratio"),
    "taste.sodium": ("taste", "钠", "amount", "钠偏多", "钠偏少", "ratio"),
    "taste.potassium": ("taste", "钾", "amount", "钾偏多", "钾偏少", "ratio"),
    "taste.ph": ("taste", "pH", "amount", "pH 偏高", "pH 偏低", "difference"),
    "taste.acid": ("taste", "总酸", "amount", "偏酸", "不够酸", "ratio"),
    "taste.glucose": ("taste", "葡萄糖", "amount", "偏甜", "不够甜", "ratio"),
    "taste.sucrose": ("taste", "蔗糖", "amount", "偏甜", "不够甜", "ratio"),
    "taste.sweetener": ("taste", "代糖", "amount", "偏甜", "不够甜", "ratio"),
    "taste.glutamate": ("taste", "谷氨酸", "amount", "鲜味料偏多", "鲜味料偏少", "ratio"),
    "taste.inosinate": ("taste", "肌苷酸", "amount", "鲜味料偏多", "鲜味料偏少", "ratio"),
    "taste.umami": ("taste", "鲜度（折合味精）", "sensation", "偏鲜", "不够鲜", "ratio"),
    "taste.bitter": ("taste", "苦（只能和合格的比）", "relative", "偏苦", "不够苦", "ratio"),
    "chemesthesis.capsaicinoids": ("chemesthesis", "辣椒素类", "amount", "偏辣", "不够辣", "ratio"),
    "chemesthesis.scoville": ("chemesthesis", "斯科维尔约数", "sensation", "偏辣", "不够辣", "ratio"),
    "chemesthesis.temperature": ("chemesthesis", "温度", "amount", "偏烫", "偏凉", "difference"),
    "touch.viscosity": ("touch", "稠度", "amount", "偏稠", "偏稀", "ratio"),
    "smell.released": ("smell", "升温放出的气味总量", "relative", "气味偏重", "气味偏轻", "ratio"),
    "smell.activity": ("smell", "气味活度", "sensation", "这种气味偏重", "这种气味偏轻", "ratio"),
}

# 故障码 -> (说明, 建议)
FAULTS = {
    "P1_HALVES_DIFFER": ("探头上下两半读数对不上", "管孔里可能有气泡或渣，提起来再放一次"),
    "P1_NOT_IMMERSED": ("电导低到不像一碗菜", "确认管孔全部浸在汤里，整个提出再放下三次"),
    "P1_TOO_SHALLOW": ("液面不够深，管孔没有全部浸到汤里", "舀约 10 mL 汤汁到小杯里再测"),
    "P1_ID_UNREADABLE": ("读不到探头编号，不知道该用谁的标定", "拔下探头擦干触点再插；还不行就换一支"),
    "P1_CAL_MISMATCH": ("标定数据不是这支探头的", "重新从探头里读一次标定"),
    "P1_CAL_CORRUPT": ("探头里存的标定数据校验不对", "换一支探头，或用标准盐水重新标定"),
    "P1_BRINE_OVERDUE": ("太久没用标准盐水自检，孔壁均匀结垢发现不了", "放回底座，用标准盐水自检一次"),
    "P1_FOULED": ("标准盐水自检偏差太大，孔壁可能结垢", "刷洗管孔，再用标准盐水自检"),
    "SALT_NOT_PLAIN": ("钾太多，像是用了低钠盐，电导会把钾也算成盐", "看一眼盐罐标签；咸淡以钠电极或人尝为准"),
    "STEP_NO_RISE": ("加了盐，读数没按预期上升", "先搅匀，把探头整个提出再放下三次，换掉管里的旧汤，再测；还不升就查探头"),
    "STEP_TOO_BIG": ("读数升得比清水加盐还多", "查加盐的重量有没有记错、第一次测量时探头有没有浸到位"),
    "ELECTRODE_SLOPE": ("离子电极变钝了", "换一颗胶囊再测"),
    "DILUTION_MISMATCH": ("胶囊里的稀释倍数和设计值对不上", "这颗胶囊作废，换一颗"),
    "SENSOR_FAULT": ("模块自己报告这一路坏了", "按自检结果处理，修好前不用这一路"),
}


@dataclass(frozen=True)
class Quantity:
    """一个量。std 是一倍标准差；shared 是其中同源的部分：来源名 -> 带正负号的大小。"""

    id: str
    unit: str
    value: float | None = None
    std: float | None = None
    status: str = OK
    level: str = "medium"
    reasons: tuple = ()
    method: str = ""
    principle: str = ""
    source: str = ""
    at: str | None = None
    lod: float | None = None  # 检出限
    top: float | None = None  # 量程上限
    suspect_value: float | None = None  # 只给修理的人看，程序不许拿来用
    shared: dict = field(default_factory=dict)
    raw: tuple = ()
    calibration: str | None = None
    faults: tuple = ()
    fusion: dict | None = None
    part: str | None = None  # 探头或胶囊的编号
    calibrated_at: str | None = None
    assumptions: tuple = ()  # 结果成立要靠的假定，人话里会带上
    level_ratio: str | None = None  # 两次相除时该用的可信度：探头整体偏了多少，相除就抵消

    @property
    def usable(self):
        return self.status == OK

    def failed(self, status, *reasons, faults=()):
        """变成“没有数值”的结果，把原来的数挪到 suspect_value。"""
        return replace(
            self, status=status, level="none", level_ratio=None, value=None, std=None, shared={}, reasons=self.reasons + reasons,
            suspect_value=self.value if status == UNTRUSTED else None, faults=self.faults + tuple(faults),
        )  # fmt: skip

    def lowered(self, level, *reasons, faults=()):
        """可信度降到不高于 level。"""
        worst = min(self.level, level, key=LEVELS.index)
        return replace(self, level=worst, reasons=self.reasons + reasons, faults=self.faults + tuple(faults))

    def to_dict(self):
        channel, name, kind = CATALOG[self.id][:3]
        out = dict(id=self.id, name=name, channel=channel, kind=kind, status=self.status, value=self.value, unit=self.unit)
        spread = None
        if self.usable:
            lo, hi = self.value - 1.645 * self.std, self.value + 1.645 * self.std
            spread = dict(std=self.std, interval90=[lo, hi])
        out.update(
            uncertainty=spread,
            confidence=dict(level=self.level, reasons=list(self.reasons) or ["单一办法，没有别的办法核对"]),
            detection_limit=self.lod,
            upper_limit=self.top,
            suspect_value=self.suspect_value,
            measured_at=self.at,
            method=dict(name=self.method, principle=self.principle, source=self.source),
            provenance=dict(raw_refs=list(self.raw), calibration_id=self.calibration, part_id=self.part, calibrated_at=self.calibrated_at),
            assumptions=list(self.assumptions),
            faults=list(self.faults),
            fusion=self.fusion,
        )
        return out


@dataclass(frozen=True)
class Raw:
    """一次原始读数。values：名字 -> (数值, 一倍标准差)。ref：原始数据存在哪里。part：当场读到的探头或胶囊编号，读不到就是 None。"""

    values: dict
    at: str
    source: str
    ref: str
    faults: tuple = ()
    part: str | None = None


@dataclass(frozen=True)
class Calibration:
    """一批标定数据。values 同上；lod、top 是这批标定的检出限和量程上限。

    P1 的标定存在探头自己的测温芯片里：part 是芯片编号，made_at 是标定日期，intact 表示校验通过。
    """

    id: str
    values: dict
    valid_until: str | None = None
    lod: float | None = None
    top: float | None = None
    part: str | None = None
    made_at: str | None = None
    intact: bool = True


class AboveRange(ValueError):
    """信号超出了这种办法能算的范围，只知道比上限高。"""


def when(text):
    t = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError("时间必须带时区：" + text)
    return t


# ==================================================================== 误差传播
def propagate(func, inputs, tags=None):
    """一阶误差传播：每个输入各上下挪一个标准差，看结果变多少。

    inputs：名字 -> (数值, 标准差) 或 Quantity；tags：名字 -> 同源误差的来源名。返回 (数值, 标准差, shared)。
    """
    tags = tags or {}
    pairs = {k: (v.value, v.std) if isinstance(v, Quantity) else v for k, v in inputs.items()}
    centre = {k: p[0] for k, p in pairs.items()}
    y, variance, shared = func(**centre), 0.0, {}
    for name, (x, s) in pairs.items():
        if not s:
            continue
        slope = (func(**{**centre, name: x + s}) - func(**{**centre, name: x - s})) / (2 * s)
        item = inputs[name]
        own = item.shared if isinstance(item, Quantity) else ({tags[name]: s} if name in tags else {})
        variance += slope**2 * max(0.0, s**2 - sum(v**2 for v in own.values()))
        for tag, part in own.items():
            shared[tag] = shared.get(tag, 0.0) + slope * part
    return y, math.sqrt(variance + sum(v**2 for v in shared.values())), shared


def monte_carlo(func, inputs, n=20000, seed=1):
    """同一件事换个笨办法算：随机抽 n 次。用来核对 propagate。返回 (平均, 标准差)。"""
    rng = random.Random(seed)
    out = [func(**{k: rng.gauss(v, s) for k, (v, s) in inputs.items()}) for _ in range(n)]
    mean = math.fsum(out) / n
    return mean, math.sqrt(math.fsum((x - mean) ** 2 for x in out) / (n - 1))


# ==================================================================== 第一步：换算
CONVERTERS = {}


def converter(quantity_id, unit, principle, raw, cal, signed=()):
    """换算函数的统一接口：func(raw, cal) -> Quantity。

    进函数之前先挡掉缺数据、NaN、不该有的负数、模块自报故障、没有标定；出来以后再按检出限、量程和标定有效期定状态。
    raw、cal 是必需的名字；signed 里的名字允许为负。函数返回 (数值, 标准差, shared) 或一个 Quantity。
    同一种原理可以测不同的东西：调用时用 as_id 改名，例如 enzyme_current(raw, cal, as_id="taste.glutamate")。
    """

    def wrap(func):
        @functools.wraps(func)
        def run(r, c, as_id=None):
            base = Quantity(
                as_id or quantity_id, unit, method=func.__name__, principle=principle, source=r.source, at=r.at, raw=(r.ref,),
                calibration=c.id if c else None, lod=c.lod if c else None, top=c.top if c else None,
                part=r.part, calibrated_at=c.made_at if c else None,
            )  # fmt: skip
            if r.faults:
                return base.failed(UNTRUSTED, *(FAULTS[f][0] for f in r.faults), faults=r.faults)
            if r.source == "P1" and (not r.part or (c and r.part != c.part)):  # 编号和测温在同一颗芯片里，先查它
                code = "P1_CAL_MISMATCH" if r.part else "P1_ID_UNREADABLE"
                return base.failed(UNTRUSTED, FAULTS[code][0], faults=(code,))
            missing = [n for n in raw if r.values.get(n) is None or None in r.values[n]]
            if missing:
                return base.failed(NOT_MEASURED, "没有读到：" + "、".join(missing))
            if c is None or [n for n in cal if n not in c.values]:
                return base.failed(NOT_CALIBRATED, "没有这一批的标定数据")
            if not c.intact:
                return base.failed(UNTRUSTED, "标定数据校验不对", faults=("P1_CAL_CORRUPT",) if r.source == "P1" else ())
            known = {**{n: r.values[n] for n in raw}, **{n: c.values[n] for n in cal}}
            for n, pair in known.items():
                if not all(math.isfinite(x) for x in pair):
                    return base.failed(UNTRUSTED, "%s 不是有效的数" % n)
                if pair[1] < 0 or (pair[0] < 0 and n not in signed):
                    return base.failed(UNTRUSTED, "%s 是负数，物理上不可能" % n)
            try:
                got = func(r, c)
            except AboveRange as e:
                return base.failed(ABOVE, str(e))
            except (ValueError, ZeroDivisionError, OverflowError) as e:
                return base.failed(UNTRUSTED, "算不出来：%s" % e)
            if isinstance(got, Quantity):
                keep = ("value", "std", "status", "level", "reasons", "shared", "faults", "suspect_value", "assumptions")
                q = replace(base, **{k: getattr(got, k) for k in keep})
            else:
                q = replace(base, value=got[0], std=got[1], shared=got[2])
            return _limits(q, r, c)

        CONVERTERS[func.__name__] = run
        return run

    return wrap


def _limits(q, r, c):
    if not q.usable:
        return q
    if q.lod is None and q.value < 0 and q.id != "taste.ph":
        q = replace(q, lod=3 * q.std)
    if q.lod is not None and q.value < q.lod:
        if q.value < -3 * q.std:
            return q.failed(UNTRUSTED, "读数明显低于空白，接线、空白或标定有问题")
        return replace(q.failed(BELOW, "低于检出限，不等于没有"), suspect_value=None)
    if q.top is not None and q.value > q.top:
        return q.failed(ABOVE, "超出量程，只知道比上限高")
    if c.valid_until and when(r.at) > when(c.valid_until):
        q = q.lowered("low", "标定已过期")
    return q


def _pick(r, c, names):
    return {n: r.values[n] if n in r.values else c.values[n] for n in names}


def _batch(c, *names):
    """同一批标定的误差是同源的：同批的两次测量相除时会抵消，不同批的不会。"""
    return {n: "%s:%s" % (c.id, n) for n in names}


@converter("taste.conductivity", "mS/cm", "electrical", ("v_up", "v_low", "i", "t"), ("k_up", "k_low"), signed=("t",))
def probe_conductivity(r, c):
    """P1 管内七环：上下两半各一个电压（mV），同一个电流（mA），加温度（°C）。k_up、k_low 是两半各自标出来的电极常数（1/cm）。

    每一半 κ = 1000·K·I/V；折算到 25 °C：κ25 = κ /(1 + α(t−25))。结果取两半平均，差值用来自检。
    标定跟着探头走：编号读不到、或标定不是这支探头的，结果就不可信。raw 里可以带液面深度 depth（mm）。
    """
    if "depth" in r.values and not r.values["depth"][0] >= DEPTH_MIN:
        blank = Quantity("taste.conductivity", "mS/cm")
        return blank.failed(UNTRUSTED, "液面只有 %.0f mm，至少要 %.0f mm" % (r.values["depth"][0], DEPTH_MIN), faults=("P1_TOO_SHALLOW",))
    x = _pick(r, c, ("v_up", "v_low", "i", "t", "k_up", "k_low"))
    x["alpha"] = c.values.get("alpha", ALPHA)

    def mean(v_up, v_low, i, t, k_up, k_low, alpha):
        return 500 * i * (k_up / v_up + k_low / v_low) / (1 + alpha * (t - 25))

    tags = dict(_batch(c, "k_up", "k_low"), alpha="alpha")
    value, std, shared = propagate(mean, x, tags)
    q = Quantity("taste.conductivity", "mS/cm", value, std, shared=shared)
    diff = halves_difference(r, c)
    if abs(diff) > HALF_LIMIT:
        q = replace(q, std=math.hypot(std, HALF_BIAS * diff * value))
        why = "%s（相差 %.1f %%）；平均值可能偏低" % (FAULTS["P1_HALVES_DIFFER"][0], 100 * abs(diff))
        if abs(diff) > HALF_REJECT:
            return q.failed(UNTRUSTED, why, faults=("P1_HALVES_DIFFER",))
        q = q.lowered("low", why, faults=("P1_HALVES_DIFFER",))
    if c.lod is not None and value < c.lod:
        q = replace(q, faults=q.faults + ("P1_NOT_IMMERSED",))
    return q


def halves_difference(r, c):
    """上半比下半高多少（比例）。"""
    up, low = c.values["k_up"][0] / r.values["v_up"][0], c.values["k_low"][0] / r.values["v_low"][0]
    return 2 * (up - low) / (up + low)


def with_brine_check(q, check, max_age_s=BRINE_MAX_AGE):
    """把上次标准盐水自检的结果算进电导。孔壁均匀结垢时上下两半一起偏低，差值看不出来，只有标准盐水能查。

    check：读数单里 brine_check 的格式，没做过就是 None。只影响电导的绝对值和隔了一段时间的比较；
    加盐前后之比不受影响，salt_from_step 会自动不理会这一条。
    """
    if not q.usable:
        return q
    age = (when(q.at) - when(check["at"])).total_seconds() if check else None
    if check is None or check["part_id"] != q.part or not 0 <= age <= max_age_s:
        why = "没有这支探头的标准盐水自检记录"
        if check and check["part_id"] == q.part:
            why = "上次标准盐水自检是 %s前，最多隔 %s" % (_span(age), _span(max_age_s)) if age > 0 else "自检时间比测量还晚，时钟有问题"
        gain, level, why, codes = FOULING, "low", (why,), ("P1_BRINE_OVERDUE",)
    else:
        gain, level, why, codes = max(abs(check["deviation_pct"]), check["deviation_std_pct"]) / 100, q.level, (), ()
        if gain > BRINE_LIMIT:
            level, why, codes = "low", ("标准盐水自检偏差 %+.1f %%" % check["deviation_pct"],), ("P1_FOULED",)
        if gain > BRINE_REJECT:
            return q.failed(UNTRUSTED, *why, faults=codes)
    tag = "gain:%s" % q.part
    shared = {**q.shared, tag: gain * q.value}
    checked = replace(q, std=math.hypot(q.std, gain * q.value), shared=shared, level_ratio=q.level_ratio or q.level)
    return checked.lowered(level, *why, faults=codes)


@converter("taste.glucose", "mmol/L", "amperometric", ("i", "i_blank"), ("sensitivity", "km"), signed=("i", "i_blank"))
def enzyme_current(r, c):
    """电流型酶电极：扣掉没有酶的那片空白电极，再按酶的饱和曲线反算。电流 nA，灵敏度 nA/(mmol/L)，km 是半饱和浓度 mmol/L。

    i = S·c/(1 + c/km)  →  c = x/(1 − x/km)，x = (i − i_blank)/S。电流越接近饱和，误差放得越大。
    """

    def solve(i, i_blank, sensitivity, km):
        x = (i - i_blank) / sensitivity
        if x >= 0.9 * km:
            raise AboveRange("酶电极饱和，先加大稀释倍数")
        return x / (1 - x / km)

    x = _pick(r, c, ("i", "i_blank", "sensitivity", "km"))
    return propagate(solve, x, _batch(c, "sensitivity", "km"))


def gamma(ionic):
    """25 °C 氯化钠的平均活度系数（Pitzer），和论文 code/taste_strip.py 的 gamma 相同。"""
    ionic = max(ionic, 1e-6)
    s = math.sqrt(ionic)
    f = -0.392 * (s / (1 + 1.2 * s) + 2 / 1.2 * math.log(1 + 1.2 * s))
    tail = 2 * 0.0765 + 2 * 0.2664 / (4 * ionic) * (1 - (1 + 2 * s - 2 * ionic) * math.exp(-2 * s))
    return math.exp(f + ionic * tail + ionic**2 * 1.5 * 0.00127)


def _log_activity(e, t, e0, slope):
    """能斯特公式：E = E0 + slope·(RT/F)·ln a。slope 是实际斜率与理论值之比。返回 log10(a)。"""
    return (e - e0) / (slope * 0.198416 * (t + 273.15))  # R·ln10/F = 0.198416 mV/K


def _electrode(func, r, c, names):
    slope = c.values["slope"][0]
    value, std, shared = propagate(func, _pick(r, c, names), _batch(c, "e0", "slope"))
    q = Quantity("taste.ph", "pH", value, std, shared=shared)
    if not SLOPE_OK[0] <= slope <= SLOPE_OK[1]:
        q = q.failed(UNTRUSTED, "%s：斜率只有理论值的 %.0f %%" % (FAULTS["ELECTRODE_SLOPE"][0], 100 * slope), faults=("ELECTRODE_SLOPE",))
    return q


@converter("taste.ph", "pH", "potentiometric", ("e", "t"), ("e0", "slope"), signed=("e", "e0", "t"))
def ph_electrode(r, c):
    """电位型：氢离子电极，电压 mV，温度 °C。pH = −log10(a_H)。"""
    return _electrode(lambda **x: -_log_activity(**x), r, c, ("e", "t", "e0", "slope"))


@converter("taste.sodium", "mmol/L", "potentiometric", ("e", "t", "ionic"), ("e0", "slope"), signed=("e", "e0", "t"))
def ion_electrode(r, c):
    """电位型：钠离子电极（as_id="taste.potassium" 时是钾）。电极读的是活度，要除以活度系数才是含量；ionic 是总离子浓度（mol/L），由 P1 电导估。

    没有扣别的离子的干扰；钾也暂用氯化钠的活度系数。
    """

    def solve(e, t, e0, slope, ionic):
        return 1000 * 10 ** _log_activity(e, t, e0, slope) / gamma(ionic)

    return _electrode(solve, r, c, ("e", "t", "e0", "slope", "ionic"))


@converter("chemesthesis.capsaicinoids", "mg/L", "amperometric", ("i_peak", "i_base"), ("sensitivity",), signed=("i_peak", "i_base"))
def peak_current(r, c):
    """碳电极扫电压，看电流峰有多高（nA），减去底线，除以灵敏度 nA/(mg/L)。胶囊的酒精室测辣椒素用它；汤里有姜会多报。"""
    x = _pick(r, c, ("i_peak", "i_base", "sensitivity"))
    value, std, shared = propagate(lambda i_peak, i_base, sensitivity: (i_peak - i_base) / sensitivity, x, _batch(c, "sensitivity"))
    return Quantity("chemesthesis.capsaicinoids", "mg/L", value, std, shared=shared, assumptions=(GINGER,))


@converter("taste.glutamate", "mmol/L", "optical", ("main", "side", "dark"), ("main0", "side0", "turbidity", "response"))
def absorbance(r, c):
    """吸光度。main 是显色室的光强，side 是没放试剂的空白室（或旁边一个不显色波长）的光强；main0、side0 是清水时的光强，dark 是关灯时的读数。

    吸光度 = log10(空白光/透过光)。side 那一路只看到汤色、浑浊和窗口脏，乘 turbidity 后扣掉。response：每 mmol/L 多少吸光度（已含光程）。
    """
    x = _pick(r, c, ("main", "side", "dark", "main0", "side0", "turbidity", "response"))

    def dense(light, blank, dark):
        if light <= dark:
            raise ValueError("透过来的光和关灯时一样")
        return math.log10((blank - dark) / (light - dark))

    def solve(main, side, dark, main0, side0, turbidity, response):
        return (dense(main, main0, dark) - turbidity * dense(side, side0, dark)) / response

    seen = dense(x["main"][0], x["main0"][0], x["dark"][0])
    if seen > MAX_ABSORBANCE:
        raise AboveRange("吸光度 %.1f，光几乎透不过来，先稀释" % seen)
    return propagate(solve, x, _batch(c, "turbidity", "response"))


@converter("taste.acid", "mmol/L", "thermal", ("dt",), ("heat_capacity", "enthalpy", "volume"), signed=("dt",))
def reaction_heat(r, c):
    """反应放热：dt 升温 mK，heat_capacity 热容 mJ/K，enthalpy 每 mmol 放多少焦，volume 反应池 µL。

    只用于实验室版的酸碱中和。糖氧化在胶囊里缺氧，只升几 mK，测不了（docs/capsule_zh.md）。
    """

    def solve(dt, heat_capacity, enthalpy, volume):
        return dt * heat_capacity / (enthalpy * volume)  # (mK·mJ/K = µJ) / (J/mmol · µL) = mmol/L

    return propagate(solve, _pick(r, c, ("dt", "heat_capacity", "enthalpy", "volume")), _batch(c, "heat_capacity", "enthalpy", "volume"))


@converter("touch.viscosity", "mPa·s", "force", ("torque", "speed"), ("geometry",))
def stirring_torque(r, c):
    """力：搅拌阻力矩 mN·m，转速 rad/s。geometry 由已知稠度的糖浆标出，单位 mN·m/(mPa·s·rad/s)。非牛顿的汤只能在同一转速下互相比。"""
    x = _pick(r, c, ("torque", "speed", "geometry"))
    return propagate(lambda torque, speed, geometry: torque / (geometry * speed), x, _batch(c, "geometry"))


@converter("smell.released", "1", "gas", ("r_sample", "r_reference"), ("exponent",))
def gas_against_reference(r, c):
    """气体：同一只金属氧化物传感器，当场先后测参照和样品的电阻（kΩ）。电阻 ∝ 浓度^(−exponent)，相除后传感器老化抵消。"""

    def solve(r_sample, r_reference, exponent):
        return (r_reference / r_sample) ** (1 / exponent)

    return propagate(solve, _pick(r, c, ("r_sample", "r_reference", "exponent")), _batch(c, "exponent"))


# ---- 加盐前后对比
def salt_conductivity(c, background=BACKGROUND[0], curve=CURVE):
    """论文的 h(c)：c mol/L 氯化钠加食物自带的钾盐，25 °C 的电导率 mS/cm。"""
    return (A * c + W * background) * (1 - curve * math.sqrt(c + background + OTHER))


def salt_before(ratio, soup, salt, background=BACKGROUND[0], curve=CURVE):
    """由 κ1/κ0 反推加盐前的浓度 c0（mol/L）。soup、salt 单位 g。

    κ1/κ0 = h(d·c0 + e)/h(c0)，d = soup/(soup+salt)，e = 100·salt/(soup+salt)/5.844。左边随 c0 单调下降，用二分法。
    解析的误差公式：σ(c0) = σ(ln 比值) / |d·h'(c1)/h(c1) − h'(c0)/h(c0)|，再加上重量、背景、弯曲系数各自的贡献。
    """
    d, e = soup / (soup + salt), 100 * salt / (soup + salt) / PCT

    def miss(c):
        return salt_conductivity(d * c + e, background, curve) / salt_conductivity(c, background, curve) - ratio

    lo, hi = -0.999 * W * background / A, 1.5
    if not miss(hi) < 0 < miss(lo):
        raise ValueError("没有对应的含盐量")
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if miss(mid) > 0 else (lo, mid)
    return (lo + hi) / 2


def salt_from_step(k0, k1, soup, salt, pot_ref=None, dose_ref=None):
    """机器人加了称过的盐，前后各测一次电导。返回 (加盐前, 加盐后) 两个 Quantity，单位 g/100g。

    盐没化开、管里的旧汤没换掉时，第二次读数偏低，算出来的盐反而偏高（低一成，约多报 0.35 g/100g [仿真]），所以再用探头的标定反查一次。
    k0、k1：probe_conductivity 的结果；soup：加盐前锅里的重量 (g, 标准差)；salt：加的盐 (g, 标准差)。
    pot_ref、dose_ref：这两次称重的记录编号。from_robot_log 用的是同样的编号，合并时才知道两边共用了同一次称重。
    """
    base = Quantity(
        "taste.salt", "g/100g", method="salt_from_step", principle="electrical", source=k1.source, at=k1.at,
        raw=k0.raw + k1.raw, calibration=k1.calibration, part=k1.part, calibrated_at=k1.calibrated_at, assumptions=(PLAIN_SALT,),
        faults=tuple(f for f in dict.fromkeys(k0.faults + k1.faults) if f not in ("P1_BRINE_OVERDUE", "P1_FOULED")),
    )  # fmt: skip

    def both(q):
        return replace(q, id="taste.salt_before"), q

    if not (k0.usable and k1.usable):
        return both(base.failed(NOT_MEASURED, "加盐前后两次读数缺一次可用的"))
    if k0.part != k1.part:
        return both(base.failed(UNTRUSTED, "前后两次用的不是同一支探头，相除抵消不了"))
    if not all(math.isfinite(x) and x >= 0 for x in soup + salt) or soup[0] == 0:
        return both(base.failed(UNTRUSTED, "锅或盐的重量不是有效的数"))
    if salt[0] == 0:
        return both(base.failed(NOT_MEASURABLE, "没有加盐，这个办法用不上"))
    ratio, sd, _ = propagate(lambda a, b: b / a, dict(a=k0, b=k1))
    sd = math.hypot(sd, BETWEEN * ratio)
    if ratio - 1 < 3 * sd:
        text = "%s（%.3f 倍，误差 %.3f）" % (FAULTS["STEP_NO_RISE"][0], ratio, sd)
        return both(base.failed(UNTRUSTED, text, faults=("STEP_NO_RISE",)))
    top = salt_conductivity(100 * salt[0] / sum((soup[0], salt[0])) / PCT) / salt_conductivity(0.0)
    if ratio > top + 3 * sd:
        text = "%s（%.2f 倍，最多应是 %.2f 倍）" % (FAULTS["STEP_TOO_BIG"][0], ratio, top)
        return both(base.failed(UNTRUSTED, text, faults=("STEP_TOO_BIG",)))
    inputs = dict(ratio=(ratio, sd), soup=soup, salt=salt, background=BACKGROUND, curve=(CURVE, CURVE_SD))
    tags = {n: ref for n, ref in (("soup", pot_ref), ("salt", dose_ref)) if ref}

    def after(ratio, soup, salt, background, curve):
        return PCT * (salt_before(ratio, soup, salt, background, curve) * soup + 100 * salt / PCT) / (soup + salt)

    def before(**x):
        return PCT * salt_before(**x)

    try:
        (v0, s0, sh0), (v1, s1, sh1) = propagate(before, inputs, tags), propagate(after, inputs, tags)
        blank = propagate(before, {**inputs, "ratio": (top, sd * top / ratio)}, tags)[1]
    except ValueError as e:
        return both(base.failed(UNTRUSTED, "算不出来：%s" % e))
    gain = k1.value / salt_conductivity(v1 / PCT)
    if not GAIN_OK[0] <= gain <= GAIN_OK[1]:
        code = "STEP_NO_RISE" if gain < GAIN_OK[0] else "STEP_TOO_BIG"
        text = "%s（照这个结果，探头灵敏度只能是正常的 %.2f 倍，说不通）" % (FAULTS[code][0], gain)
        return both(base.failed(UNTRUSTED, text, faults=(code,)))
    s0, s1, blank = (math.hypot(s, STEP_MODEL) for s in (s0, s1, blank))
    level = min((k.level_ratio or k.level for k in (k0, k1)), key=LEVELS.index)
    first = replace(base, id="taste.salt_before", value=v0, std=s0, shared=sh0, level=level, lod=3 * blank)
    if v0 < first.lod:
        first = replace(first.failed(BELOW, "原来的盐太少，和背景分不开"), suspect_value=None)
    return first, replace(base, value=v1, std=s1, shared=sh1, level=level)


def with_salt_type(q, events, potassium=None):
    """低钠盐里约三成是氯化钾，电导分不清钠和钾；盐罐换了盐而没登记，电导和投料记录会一起错、还互相对得上。

    有钾的读数，或投料记录里登记了盐的氯化钾含量（composition 里有 kcl，写 0 也算登记过），就核对；两样都没有，就留着“按普通食盐算”这句话。
    """
    if not q.usable:
        return q
    salts = [e.get("composition", {}) for e in events if e["kind"] == "dose"]
    salts = [c for c in salts if c.get("nacl", {}).get("value", 0) + c.get("kcl", {}).get("value", 0) > 0.5]
    has_k = potassium is not None and potassium.usable
    if has_k and potassium.value - 1.645 * potassium.std > POTASSIUM_MAX:
        return q.lowered("low", "钾有 %.0f mmol/L，像是用了低钠盐" % potassium.value, faults=("SALT_NOT_PLAIN",))
    if any(c.get("kcl", {}).get("value", 0) > 0.01 for c in salts):
        return q.lowered("low", "投料记录里用了低钠盐，电导把钾也算成了盐", faults=("SALT_NOT_PLAIN",))
    if has_k or (salts and all("kcl" in c for c in salts)):
        return replace(q, assumptions=tuple(a for a in q.assumptions if a != PLAIN_SALT))
    return replace(q, assumptions=tuple(dict.fromkeys(q.assumptions + (PLAIN_SALT,))))


# ---- 稀释倍数
def dilution_factor(k_raw, k_diluted, k_buffer, nominal=None):
    """胶囊里两处电导比出实际稀释倍数。k_raw 原汤、k_diluted 稀释后、k_buffer 缓冲液和干试剂自带的电导，都是 (mS/cm, 标准差)。

    不能直接相除：盐水越浓，每份盐贡献的电导越少。先各自按 h(c) 的弯曲规律换成等效浓度，再相除。
    nominal：按几何尺寸算的设计倍数 (值, 标准差)；两者对不上，这颗胶囊作废。茶和甜饮几乎没盐，核对不了，就用设计倍数并降低可信度。
    返回 (值, 标准差, 说明, 可用吗)，最后一项：True 核对过，None 没法核对，False 作废。
    """

    def salt(k):
        lo, hi = 0.0, 3.0
        if not 0 < k < salt_conductivity(hi, 0.0):
            raise ValueError("电导超出范围")
        for _ in range(60):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if salt_conductivity(mid, 0.0) < k else (lo, mid)
        return (lo + hi) / 2

    pairs = dict(raw=k_raw, diluted=k_diluted, buffer=k_buffer)
    if not all(math.isfinite(x) and x >= 0 for p in pairs.values() for x in p):
        return None, None, "电导读数不是有效的数", False
    if nominal and k_raw[0] / nominal[0] < 3 * math.hypot(k_diluted[1], k_buffer[1]):
        return *nominal, "按设计 %.1f 倍算，汤里盐太少，电导核对不了" % nominal[0], None
    try:
        value, std, _ = propagate(lambda raw, diluted, buffer: salt(raw) / salt(diluted - buffer), pairs)
    except (ValueError, ZeroDivisionError):
        return None, None, "稀释后的电导不比缓冲液高，核对不了", False
    if nominal is None:
        return value, std, "没有设计值可核对", True
    far = abs(value - nominal[0]) / math.hypot(std, nominal[1])
    if far > 2.58:
        return value, std, "%s（实测 %.1f 倍，设计 %.1f 倍）" % (FAULTS["DILUTION_MISMATCH"][0], value, nominal[0]), False
    return value, std, "实测 %.1f 倍，设计 %.1f 倍，对得上" % (value, nominal[0]), True


def undilute(q, factor, capsule):
    """把稀释后的浓度换回原汤。factor 是 dilution_factor 的返回值，capsule 是胶囊编号（同一颗里各项共用一个稀释误差）。检出限和量程一起放大。"""
    value, std, text, good = factor
    if good is False:
        return q.failed(UNTRUSTED, text, faults=("DILUTION_MISMATCH",))
    scaled = replace(q, lod=q.lod and q.lod * value, top=q.top and q.top * value, reasons=q.reasons + ("稀释" + text,))
    if not q.usable:
        return scaled
    v, s, shared = propagate(lambda c, n: c * n, dict(c=q, n=(value, std)), dict(n="dilution:" + capsule))
    out = replace(scaled, value=v, std=s, shared=shared)
    return out if good else out.lowered("low")


# ---- 机器人自己的记录
def from_robot_log(events, component, quantity_id, pot, at, pot_ref=None):
    """按投料记录推算含量（g/100g）。events 是读数单里 robot_log 的格式；component 如 "nacl"；pot 是现在锅里的重量 (g, 标准差)。

    配料没登记这种成分的含量时，不当成 0：照样算，但降为低可信度并写明缺哪一样。
    """
    base = Quantity(quantity_id, "g/100g", method="robot_log", principle="dosing_record", source="robot_log", at=at)
    doses = [e for e in events if e["kind"] == "dose"]
    if not doses:
        return base.failed(NOT_MEASURED, "没有投料记录")
    if not (math.isfinite(pot[0]) and pot[0] > 0):
        return base.failed(UNTRUSTED, "锅重不是有效的数")
    inputs, tags, unknown = dict(pot=pot), dict(pot=pot_ref) if pot_ref else {}, []
    for n, e in enumerate(doses):
        share = e.get("composition", {}).get(component)
        if share is None:
            unknown.append(e["ingredient"])
            continue
        if not (math.isfinite(e["mass_g"]) and e["mass_g"] >= 0):
            return base.failed(UNTRUSTED, "“%s”的重量不是有效的数" % e["ingredient"])
        inputs["m%d" % n], inputs["w%d" % n] = (e["mass_g"], e["mass_std_g"]), (share["value"], share["std"])
        if e.get("ref"):
            tags["m%d" % n] = e["ref"]

    def total(pot, **x):
        return 100 * sum(x["m%s" % k[1:]] * v for k, v in x.items() if k[0] == "w") / pot

    value, std, shared = propagate(total, inputs, tags)
    refs = tuple(e["ref"] for e in doses if e.get("ref"))
    q = replace(base, value=value, std=std, shared=shared, raw=refs)
    if unknown:
        q = q.lowered("low", "没有登记含量的配料：" + "、".join(unknown) + "，推算可能偏低")
    return q


# ==================================================================== 第二步：融合
def chi2_sf(x, dof):
    """卡方分布的右尾概率：误差估得对的话，比 x 更不一致的机会有多大。整数自由度有现成的递推。"""
    if x <= 0:
        return 1.0
    if dof % 2:
        p, term, k = math.erfc(math.sqrt(x / 2)), math.sqrt(2 * x / math.pi) * math.exp(-x / 2), 1
    else:
        p, term, k = math.exp(-x / 2), x / 2 * math.exp(-x / 2), 2
    while k < dof:
        p, k = p + term, k + 2
        term *= x / k
    return min(1.0, p)


def _solve(matrix, rhs):
    """小方程组，高斯消元。"""
    n = len(rhs)
    m = [row[:] + [b] for row, b in zip(matrix, rhs)]
    for i in range(n):
        best = max(range(i, n), key=lambda j: abs(m[j][i]))
        m[i], m[best] = m[best], m[i]
        for j in range(i + 1, n):
            f = m[j][i] / m[i][i]
            m[j] = [a - f * b for a, b in zip(m[j], m[i])]
    x = [0.0] * n
    for i in reversed(range(n)):
        x[i] = (m[i][n] - sum(m[i][j] * x[j] for j in range(i + 1, n))) / m[i][i]
    return x


def _merge(qs):
    """按误差加权，同源误差算进协方差。返回 (值, 标准差, 权重, 卡方)。"""
    n = len(qs)
    cov = [[sum(a.shared[t] * b.shared.get(t, 0.0) for t in a.shared) for b in qs] for a in qs]
    for i, q in enumerate(qs):
        cov[i][i] = q.std**2
    w = _solve(cov, [1.0] * n)
    total = sum(w)
    w = [x / total for x in w]
    value = sum(x * q.value for x, q in zip(w, qs))
    miss = [q.value - value for q in qs]
    return value, math.sqrt(1 / total), w, sum(a * b for a, b in zip(miss, _solve(cov, miss)))


def _suspects(qs):
    """两路打架时谁更可疑：只看各自身上有没有毛病的记录，不猜。"""
    marked = [q for q in qs if q.faults or q.level == "low"]
    if len(marked) == 1:
        q = marked[0]
        return [dict(source=q.source, method=q.method, why="；".join(q.reasons) or "这一路带着故障记录")]
    why = "两路都没有故障记录，分不出是谁错，要用第三种办法"
    return [dict(source=q.source, method=q.method, why=why) for q in qs]


def fuse(quantities):
    """同一个量的几种办法：先查是否一致，一致才按误差加权合并。

    · 出自同一个来源的只留最准的一个：同一支探头测两次，不是两份证据。
    · 卡方检验 p < 1 %：不合并。三路以上且恰好去掉一路就一致时，点名那一路，用其余的，可信度降为低；否则整个量判为不可信。
    · 可信度“高”的条件：至少两个独立来源、互相一致、都没有毛病、第二种的误差不超过最好那种的 3 倍。
    """
    first = quantities[0]
    if any(q.id != first.id or q.unit != first.unit for q in quantities):
        raise ValueError("只能合并同一个量、同一单位")
    best = {}
    for q in quantities:
        if q.usable and (q.source not in best or q.std < best[q.source].std):
            best[q.source] = q
    qs = sorted(best.values(), key=lambda q: q.std)
    dead = [q for q in quantities if not q.usable]
    notes = tuple("%s 这一路没用上：%s" % (q.source, "；".join(q.reasons)) for q in dead)
    if not qs:
        worst = next((q for q in dead if q.status == UNTRUSTED), first)
        return replace(worst, reasons=notes)
    if len(qs) == 1:
        only = qs[0].principle == "dosing_record"
        why = "只有机器人的记录，没有测量" if only else "只有一种办法，没有核对"
        return replace(qs[0], reasons=qs[0].reasons + notes).lowered("low" if only else "medium", why)
    value, std, weights, chi2 = _merge(qs)
    p = chi2_sf(chi2, len(qs) - 1)
    members = [dict(source=q.source, method=q.method, value=q.value, std=q.std, weight=w) for q, w in zip(qs, weights)]
    info = dict(consistent=p >= P_CONFLICT, chi2=chi2, dof=len(qs) - 1, p=p, members=members, suspects=[])
    base = replace(
        first, method="fuse", principle="fusion", source="+".join(q.source for q in qs), at=max(q.at for q in qs),
        raw=tuple(x for q in qs for x in q.raw), calibration="+".join(q.calibration for q in qs if q.calibration) or None,
        faults=tuple(dict.fromkeys(f for q in qs for f in q.faults)), fusion=info, suspect_value=None, status=OK, level_ratio=None,
        assumptions=tuple(dict.fromkeys(a for q in qs for a in q.assumptions)),
        part=next((q.part for q in qs if q.part), None), calibrated_at=next((q.calibrated_at for q in qs if q.calibrated_at), None),
    )  # fmt: skip
    if p < P_CONFLICT:
        rest = [(q, _merge([x for x in qs if x is not q])) for q in qs] if len(qs) > 2 else []
        cured = [(q, m) for q, m in rest if chi2_sf(m[3], len(qs) - 2) >= P_DOUBT]
        text = "几种办法对不上：" + "，".join("%s 说 %.3g ± %.2g" % (q.source, q.value, q.std) for q in qs)
        if len(cured) == 1:
            odd, (value, std, weights, _) = cured[0]
            left = [q for q in qs if q is not odd]
            info["suspects"] = [dict(source=odd.source, method=odd.method, why="去掉它以后，其余几路就一致了")]
            for m in members:
                m["weight"] = 0.0 if m["source"] == odd.source else weights[[q.source for q in left].index(m["source"])]
            q = replace(base, value=value, std=std, shared=_shared(left, weights), level="low")
            return replace(q, reasons=(text, "可疑的是 %s，已排除" % odd.source) + notes)
        info["suspects"] = _suspects(qs)
        for m in members:
            m["weight"] = 0.0
        q = replace(base, value=None, std=None, shared={}, status=UNTRUSTED, level="none")
        who = "；".join(dict.fromkeys(s["why"] for s in info["suspects"]))
        return replace(q, reasons=(text, "可疑：%s（%s）" % ("、".join(s["source"] for s in info["suspects"]), who)) + notes)
    if min(weights) < 0:  # 误差几乎全是同源的，合并没有好处，只用最准的一路
        return replace(qs[0], fusion=info, reasons=("各路误差同源，合并没有好处，只用 " + qs[0].source,) + notes).lowered("medium")
    q = replace(base, value=value, std=std, shared=_shared(qs, weights), level="high", reasons=("%d 种独立办法互相对得上" % len(qs),) + notes)
    if p < P_DOUBT:
        q = q.lowered("medium", "对得有些勉强（p = %.2f）" % p)
    if qs[1].std > USEFUL * qs[0].std:
        q = q.lowered("medium", "第二种办法误差太大，起不到核对作用")
    worst = min((x.level for x in qs), key=LEVELS.index)
    if worst == "low":  # 有一路自己就靠不住时，碰巧对得上也不算核对过
        weak = tuple(dict.fromkeys(r for x in qs if x.level == "low" for r in x.reasons))
        q = replace(q.lowered("low"), reasons=weak + notes)
    return q


def _shared(qs, weights):
    tags = dict.fromkeys(t for q in qs for t in q.shared)
    return {t: sum(w * q.shared.get(t, 0.0) for q, w in zip(qs, weights)) for t in tags}


# ---- 和合格的那份比
def compare(sample, reference, max_age_s, exponent=1.0, spread=0.0):
    """和参照比：比值（或 pH、温度的差值）。同一支探头的标定误差在这里抵消。

    max_age_s：参照最多放多久，必须由调用的人按通道给，没有默认值。exponent、spread：见 KNOWN_DISH。
    """
    diff = CATALOG[sample.id][5] == "difference"
    base = replace(sample, unit=sample.unit if diff else "1", fusion=None, lod=None, top=None, raw=sample.raw + reference.raw)
    base = replace(base, method="compare", suspect_value=None, level_ratio=None)
    if not sample.usable or not reference.usable:
        who = "样品" if not sample.usable else "参照"
        bad = sample if not sample.usable else reference
        gone = replace(base, value=None, std=None, shared={}, level="none", status=UNTRUSTED if bad.status == UNTRUSTED else NOT_MEASURABLE)
        return replace(gone, reasons=("%s没有可用的数值，不能比：" % who + "；".join(bad.reasons),))
    age = (when(sample.at) - when(reference.at)).total_seconds()
    if not 0 <= age <= max_age_s:
        text = "参照过期：放了 %s，最多 %s" % (_span(age), _span(max_age_s)) if age > 0 else "参照的时间比样品还晚，时钟有问题"
        return replace(base.failed(UNTRUSTED), suspect_value=None, reasons=(text,))
    pair = dict(a=sample, b=reference)
    if diff:
        value, std, shared = propagate(lambda a, b: a - b, pair)
        std = math.hypot(std, spread)
    else:
        if reference.value <= 0 or sample.value <= 0:
            return base.failed(UNTRUSTED, "数值不是正的，不能相除")
        value, std, shared = propagate(lambda a, b: (a / b) ** exponent, pair)
        std = math.hypot(std, spread * value)
    level = min(sample.level, reference.level, key=LEVELS.index)
    return replace(base, value=value, std=std, shared=shared, level=level)


def _span(seconds):
    for size, name in ((86400, "天"), (3600, "小时"), (60, "分钟")):
        if seconds >= size:
            return "%.3g %s" % (seconds / size, name)
    return "%.0f 秒" % seconds


def salt_ratio_from_probe(k_sample, k_reference, max_age_s):
    """认识的菜：不求含盐量，直接由两份的电导之比得出盐之比（论文 fusion.py 第 1 项）。"""
    q = compare(k_sample, k_reference, max_age_s, *KNOWN_DISH)
    return replace(q, id="taste.salt", method="salt_ratio_from_probe", assumptions=(PLAIN_SALT,))


# ==================================================================== 第三步：感觉层
def scoville(capsaicin, dihydrocapsaicin=None, nordihydrocapsaicin=None):
    """斯科维尔约数 = 16·(辣椒素 + 二氢辣椒素) + 9.3·降二氢辣椒素，含量用 mg/kg [文献摘要，ASTA 21.3]。

    只测到总量时按 16 算；汤里 1 mg/L 当作 1 mg/kg。这是辣椒素含量的另一种写法，不是人觉得多辣：汤温和油都会改变感觉。
    """
    parts = {n: q for n, q in (("c", capsaicin), ("d", dihydrocapsaicin), ("n", nordihydrocapsaicin)) if q is not None}
    base = replace(capsaicin, id="chemesthesis.scoville", unit="SHU", method="scoville", lod=None, top=None)
    if capsaicin.status == BELOW and len(parts) == 1:
        return replace(base, lod=16 * capsaicin.lod)
    if any(not q.usable for q in parts.values()):
        return replace(base.failed(NOT_MEASURABLE, "辣椒素类没有测全"), suspect_value=None)
    value, std, shared = propagate(lambda c, d=0.0, n=0.0: 16.0 * (c + d) + 9.3 * n, parts)
    q = replace(base, value=value, std=std, shared=shared)
    return q.lowered("medium", "只反映辣椒素含量；胡椒、姜、芥末的辣不算在内")


UMAMI_ACIDS = dict(asp=0.077, glu=1.0)
UMAMI_NUCLEOTIDES = dict(amp=0.18, imp=1.0, gmp=2.3)


def umami(acids, nucleotides):
    """鲜味协同：折合味精 = u + 1218·u·v，u = Σ 系数×氨基酸，v = Σ 系数×核苷酸，单位都是 g/100g。

    acids、nucleotides：名字 -> Quantity（g/100g）。缺一类就不算：少了核苷酸，结果可能低估几十倍，不能当 0。
    """
    some = next(iter(acids.values()), None) or next(iter(nucleotides.values()))
    base = replace(some, id="taste.umami", unit="g/100g", method="umami", lod=None, top=None, fusion=None, reasons=())
    parts = {**acids, **nucleotides}
    bad = [n for n, q in parts.items() if not q.usable]
    if "glu" not in acids or not nucleotides or bad:
        names = dict(glu="谷氨酸", asp="天冬氨酸", imp="肌苷酸", gmp="鸟苷酸", amp="腺苷酸")
        lack = [names[n] for n in bad] or ["谷氨酸" if "glu" not in acids else "核苷酸"]
        return replace(base.failed(NOT_MEASURABLE, "%s没有可用的数值，协同这一项算不了；不能当 0" % "、".join(lack)), suspect_value=None)

    def total(**x):
        u = sum(UMAMI_ACIDS[n] * x[n] for n in acids)
        return u + 1218 * u * sum(UMAMI_NUCLEOTIDES[n] * x[n] for n in nucleotides)

    value, std, shared = propagate(total, parts)
    level = min((q.level for q in parts.values()), key=LEVELS.index)
    q = replace(base, value=value, std=std, shared=shared, level=level)
    return q.lowered("medium", "公式来自试吃实验，没有在这道菜里验证")


# 鲜味公式按哪种写法计重，各文献说法不一（酸、钠盐、带不带结晶水）。这里用味精（一水）和肌苷酸二钠（无水）；
# 肌苷酸若按带 7.5 个水的钠盐计（527），协同那一项会大 1.34 倍 [计算]。定下来以前，鲜度只和用同一写法的参照比。
MOLAR = dict(glu=187.13, imp=392.2)


def to_grams(q, molar):
    """mmol/L -> g/100g，密度按 1 kg/L。molar 见 MOLAR。"""
    scale = molar / 1e4
    if not q.usable:
        return replace(q, unit="g/100g", lod=q.lod and q.lod * scale, top=q.top and q.top * scale)
    value, std, shared = propagate(lambda c: c * scale, dict(c=q))
    return replace(q, unit="g/100g", value=value, std=std, shared=shared, lod=q.lod and q.lod * scale, top=q.top and q.top * scale)


def odour_activity(concentration, threshold, matrix, threshold_matrix):
    """气味活度 = 浓度 ÷ 刚能闻到的浓度。threshold 是 (值, 标准差)，同一单位；没有阈值、或阈值是在别的介质里测的，就不给数。"""
    base = replace(concentration, id="smell.activity", unit="1", method="odour_activity", lod=None, top=None)
    if threshold is None:
        return replace(base.failed(NOT_CALIBRATED, "没有这种分子的阈值"), suspect_value=None)
    if matrix != threshold_matrix:
        text = "阈值是在%s里测的，这里是%s，差别可能很大" % (threshold_matrix, matrix)
        return replace(base.failed(NOT_CALIBRATED, text), suspect_value=None)
    if not concentration.usable:
        return replace(base, reasons=concentration.reasons + ("浓度没有测到，活度算不了",), status=NOT_MEASURABLE)
    value, std, shared = propagate(lambda c, t: c / t, dict(c=concentration, t=threshold))
    return replace(base, value=value, std=std, shared=shared).lowered("medium", "大于 1 只表示可能闻得到")


@dataclass(frozen=True)
class IntensityCurve:
    """含量 -> 人觉得多强：强度 = a·(c − c0)^n。a、n 由试吃数据拟合，c0 是单独测的起点。没有试吃数据就没有这条曲线。"""

    quantity_id: str
    a: float
    n: float
    c0: float
    rel_std: float
    span: tuple  # 试吃用过的含量范围
    panel: str  # 试吃记录的编号
    people: int

    @classmethod
    def fit(cls, quantity_id, points, c0, panel, people):
        """points：[(含量, 平均强度)]，至少 4 个，都要高于起点 c0。对数坐标里拟合直线。"""
        pts = [(math.log(c - c0), math.log(s)) for c, s in points if c > c0 and s > 0]
        if len(pts) < 4 or len(pts) < len(points):
            raise ValueError("至少要 4 个高于起点的试吃点")
        mx, my = (sum(p[k] for p in pts) / len(pts) for k in (0, 1))
        n = sum((x - mx) * (y - my) for x, y in pts) / sum((x - mx) ** 2 for x, _ in pts)
        left = sum((y - my - n * (x - mx)) ** 2 for x, y in pts) / (len(pts) - 2)
        concentrations = [c for c, _ in points]
        return cls(quantity_id, math.exp(my - n * mx), n, c0, math.sqrt(left), (min(concentrations), max(concentrations)), panel, people)


def perceived(q, curve):
    """返回强度字典；没有曲线、超出试吃范围、或含量本身不可用，都返回 not_calibrated / not_measurable，不给数字。"""
    out = dict(quantity_id=q.id, value=None, std=None, scale="panel", panel=curve.panel if curve else None)
    if curve is None:
        return dict(out, status=NOT_CALIBRATED, reason="没有标定：还没有试吃数据")
    if not q.usable:
        return dict(out, status=NOT_MEASURABLE, reason="含量没有可用的数值")
    if curve.quantity_id != q.id or not curve.span[0] <= q.value <= curve.span[1]:
        return dict(out, status=NOT_CALIBRATED, reason="没有标定：超出试吃用过的范围")
    value, std, _ = propagate(lambda c: curve.a * max(c - curve.c0, 0.0) ** curve.n, dict(c=q))
    return dict(out, status=OK, value=value, std=math.hypot(std, curve.rel_std * value), reason="%d 人试吃" % curve.people)


# ==================================================================== 读数单
def make_sheet(sheet_id, created_at, data_origin, module, sample, quantities, comparisons=(), reference=None,
               robot_log=(), self_test=(), targets=(), brine_check=None):  # fmt: skip
    """拼出一份读数单（flavor-signal.schema.json）。comparisons：compare() 的结果；故障从各个量里自动汇总。"""
    items, seen = [q.to_dict() for q in quantities], {}
    pairs = []
    for q in comparisons:
        entry = q.to_dict()
        entry["quantity_id"] = entry.pop("id")
        entry["mode"] = CATALOG[q.id][5]
        entry["reference_id"] = reference["sample_id"]
        pairs.append(entry)
    for q in tuple(quantities) + tuple(comparisons):
        for code in q.faults:
            seen.setdefault(code, []).append(q.id)
    faults = [
        dict(code=c, severity="warning", source=c.split("_")[0], affects=sorted(set(ids)), text=FAULTS[c][0], advice=FAULTS[c][1], at=created_at)
        for c, ids in seen.items()
    ]
    return dict(
        schema=SCHEMA, sheet_id=sheet_id, created_at=created_at, data_origin=data_origin, module=module, sample=sample,
        quantities=items, reference=reference, comparisons=pairs, targets=list(targets), robot_log=list(robot_log),
        faults=faults, self_test=list(self_test), brine_check=brine_check, cannot_judge=list(CANNOT_JUDGE_TOPICS),
    )  # fmt: skip


def problems(sheet):
    """JSON Schema 管不到的检查：数值与状态是否矛盾、有没有 NaN、时间顺序、引用是否存在。返回问题列表，空表示没问题。"""
    out = []

    def walk(x, path):
        if isinstance(x, float) and not math.isfinite(x):
            out.append("%s 不是有限的数" % path)
        for k, v in x.items() if isinstance(x, dict) else enumerate(x) if isinstance(x, list) else ():
            walk(v, "%s/%s" % (path, k))

    walk(sheet, "")
    ids = [q["id"] for q in sheet["quantities"]]
    if len(ids) != len(set(ids)):
        out.append("同一个量出现了两次")
    for q in sheet["quantities"] + sheet["comparisons"]:
        name = q.get("id") or q["quantity_id"]
        if (q["status"] == OK) != (q["value"] is not None):
            out.append("%s：状态和数值矛盾" % name)
        if (q["status"] == OK) != (q["uncertainty"] is not None):
            out.append("%s：状态和误差矛盾" % name)
        if q["status"] != OK and q["confidence"]["level"] != "none":
            out.append("%s：没有数值却给了可信度" % name)
        if q["status"] == BELOW and q["detection_limit"] is None:
            out.append("%s：低于检出限却没写检出限是多少" % name)
        if when(q["measured_at"]) > when(sheet["created_at"]):
            out.append("%s：测量时间在读数单之后" % name)
    if sheet["comparisons"] and not sheet["reference"]:
        out.append("有比较却没有参照")
    probes = {c["uid"] for c in sheet["module"]["consumables"] if c["kind"] == "P1"}
    for q in sheet["quantities"]:
        if q["id"] == "taste.conductivity" and q["status"] == OK:
            if q["provenance"]["part_id"] not in probes or not q["provenance"]["calibrated_at"]:
                out.append("电导有数值，却对不上探头编号和标定日期")
            if sheet["sample"].get("depth_mm", DEPTH_MIN) < DEPTH_MIN:
                out.append("液面不够深，电导却有数值")
    if sheet["brine_check"] and probes and sheet["brine_check"]["part_id"] not in probes:
        out.append("标准盐水自检的不是这支探头")
    return out


# ==================================================================== 第四步：三种读法
def verdict(entry, count):
    """一项比较的结论：(方向, 强弱)。方向 high/low/same/unknown；强弱 clear/possible/none。

    count 是这份读数单里一共比了几项：比得越多，碰巧超线的机会越大，门槛要相应提高。总误报约 1 %（clear）和 10 %（possible）。
    """
    if entry["status"] != OK:
        return "unknown", "none"
    value, std = entry["value"], entry["uncertainty"]["std"]
    z = value / std if entry["mode"] == "difference" else math.log(value) * value / std
    clear, possible = (NormalDist().inv_cdf(1 - p / 2 / max(1, count)) for p in (0.01, 0.10))
    if abs(z) < possible:
        return "same", "none"
    return ("high" if z > 0 else "low"), "clear" if abs(z) >= clear else "possible"


def _tenths(ratio):
    """1.12 -> “约一成”。只说到半成，不说得比误差更细。"""
    half = round(abs(ratio - 1) * 20)
    if half == 0:
        return "不到半成"
    if half >= 20:
        return "约 %.2g 倍" % ratio
    words = "零一两三四五六七八九"
    whole, rest = divmod(half, 2)
    return "约" + ("半成" if whole == 0 else words[whole] + "成" + ("半" if rest else ""))


def phrase(entry, count):
    """一项比较 -> 一句人话。"""
    qid = entry.get("id") or entry["quantity_id"]
    _, name, _, up, down, mode = CATALOG[qid]
    direction, strength = verdict(entry, count)
    if direction == "unknown":
        return "%s：这次不能比。%s。" % (name, "；".join(entry["confidence"]["reasons"]))
    level, std = entry["confidence"]["level"], entry["uncertainty"]["std"]
    if direction == "same":
        limit = NormalDist().inv_cdf(1 - 0.05 / max(1, count)) * std
        width = "%.2g %s" % (limit, entry["unit"]) if mode == "difference" else "%.0f %%" % (100 * limit)
        return "%s：和合格的那份看不出差别（差 %s 以内分不出来）%s。" % (name, width, _assumed(entry))
    word = up if direction == "high" else down
    size = "约 %.2g %s" % (abs(entry["value"]), entry["unit"]) if mode == "difference" else _tenths(entry["value"])
    if level == "low":
        return "像是比合格的那份%s，但把握很小，先复测：%s%s。" % (word, "；".join(entry["confidence"]["reasons"]), _assumed(entry))
    if strength == "possible" or level == "medium":
        text = "可能比合格的那份%s，%s，把握一般" % (word, size)
    else:
        text = "比合格的那份%s%s，把握较大" % (word, size)
    if qid == "taste.salt" and abs(entry["value"] - 1) < NOTICEABLE:
        text += "；差别很小，人不一定吃得出"
    if qid.startswith("smell."):
        text += "；只说明和参照不一样，不说明坏没坏"
    return text + _assumed(entry) + "。"


def _assumed(entry):
    return "（%s）" % "；".join(entry["assumptions"]) if entry["assumptions"] else ""


UNIT_WORDS = {"g/100g": "克每 100 克", "1": "倍", "pH": ""}


def _plain(value, std, unit):
    """1.0737, 0.042 -> “1.07 ± 0.04 …”：位数跟着误差走，不多写。"""
    digits = -math.floor(math.log10(std)) if std > 0 else 0
    numbers = ("%.*f" % (max(0, digits), round(x, digits)) for x in (value, std))
    return ("%s ± %s %s" % (*numbers, UNIT_WORDS.get(unit, unit))).strip()


def to_human(sheet):
    """给人看的几句短话。"""
    out = []
    if sheet["data_origin"] != "measured":
        out.append("【模拟数据，不是实测】")
    usable = sum(c["status"] == OK for c in sheet["comparisons"])
    compared = {c["quantity_id"] for c in sheet["comparisons"]}
    out += [phrase(c, usable) for c in sheet["comparisons"]]
    for q in sheet["quantities"]:
        if q["id"] in compared or q["id"] == "taste.conductivity":
            continue
        if q["status"] == OK:
            words = dict(high="把握较大", medium="把握一般", low="把握很小")[q["confidence"]["level"]]
            out.append("%s：%s，%s%s。" % (q["name"], _plain(q["value"], q["uncertainty"]["std"], q["unit"]), words, _assumed(q)))
        elif q["status"] == BELOW:
            out.append("%s：低于 %.2g %s，测不出来，不等于没有。" % (q["name"], q["detection_limit"], q["unit"]))
        else:
            out.append("%s：没有结果。%s。" % (q["name"], "；".join(q["confidence"]["reasons"])))
    if sheet["sample"]["taking"] == "ladled":
        out.append("这次是舀出来测的，只代表舀到的那一份汤汁。")
    out += ["%s：%s。" % (f["text"], f["advice"]) for f in sheet["faults"]]
    said = "".join(out)
    failed = [t for t in sheet["self_test"] if t["status"] == "fail"]
    out += ["自检“%s”没通过：%s。" % (t["id"], t["text"]) for t in failed if t["text"].split("，")[-1] not in said]
    return out


def to_program(sheet):
    """给程序的字典。不可用的量 value 是 None，不会出现 0 或 NaN。"""
    out = {}
    for q in sheet["quantities"] + sheet["comparisons"]:
        key = q["id"] if "id" in q else q["quantity_id"] + "/" + q["mode"]
        std = q["uncertainty"]["std"] if q["uncertainty"] else None
        out[key] = dict(value=q["value"], std=std, unit=q["unit"], status=q["status"], confidence=q["confidence"]["level"], at=q["measured_at"])
    return out


# 只能加、不能减：偏低时可以加什么
ADDITIVE = {
    "taste.salt": "盐",
    "taste.acid": "醋或柠檬汁",
    "taste.glucose": "糖",
    "taste.sucrose": "糖",
    "taste.glutamate": "味精",
    "chemesthesis.capsaicinoids": "辣椒",
}
CAUSES = {
    ("taste.salt", "high"): [
        ("水蒸发得比合格的那锅多", "称锅重，和记录比"),
        ("酱油、汤底等含盐配料多放了或换了批次", "核对投料记录和配料标签"),
        ("盐重复投了一次", "核对盐罐重量"),
    ],
    ("taste.salt", "low"): [
        ("漏加了一次盐，或盐还没化开", "搅匀后再测；核对盐罐重量"),
        ("水加多了", "称锅重，和记录比"),
    ],
    ("taste.acid", "high"): [("醋多放了", "核对投料记录")],
    ("taste.acid", "low"): [("漏加醋，或煮久了醋挥发掉", "核对投料记录和火候")],
}


def _salt_dose(sheet, entry):
    """建议补多少克盐。按“样品其实没那么淡”的一侧算，宁可少加：加进去就拿不出来。返回 (克数或 None, 说明)。"""
    mass = sheet["sample"].get("mass_g")
    now = next((q for q in sheet["quantities"] if q["id"] == "taste.salt" and q["status"] == OK), None)
    if not mass or not now:
        return None, "不知道锅重或现在的含盐量，算不出克数"
    ratio = entry["value"] + 1.645 * entry["uncertainty"]["std"]
    if ratio >= 1:
        return None, "差别还在误差里，先不加"
    goal = now["value"] / ratio
    cap = min((t["max"] for t in sheet["targets"] if t["quantity_id"] == "taste.salt" and t.get("max") is not None), default=None)
    if cap is not None and now["value"] + 1.645 * now["uncertainty"]["std"] >= cap:
        return None, "含盐量已经到配方上限附近，不加"
    goal = goal if cap is None else min(goal, cap)
    grams = mass * (goal - now["value"]) / (100 - goal)
    return (math.floor(10 * grams) / 10, "按误差里偏咸的一侧算，宁可少加") if grams >= 0.1 else (None, "差得太少，不加")


def _finding(sheet, entry, count):
    qid = entry["quantity_id"]
    direction, strength = verdict(entry, count)
    trusted = strength == "clear" and entry["confidence"]["level"] == "high"
    out = dict(
        quantity_id=qid, direction=direction, strength=strength, ratio_or_difference=entry["value"], mode=entry["mode"],
        interval90=entry["uncertainty"]["interval90"] if entry["uncertainty"] else None,
        confidence=entry["confidence"]["level"], text=phrase(entry, count),
        evidence=dict(
            reasons=entry["confidence"]["reasons"], assumptions=entry["assumptions"], methods=(entry["fusion"] or {}).get("members", []),
            suspects=(entry["fusion"] or {}).get("suspects", []), raw_refs=entry["provenance"]["raw_refs"],
        ),
        possible_causes=[], suggested_actions=[], forbidden_actions=[],
    )  # fmt: skip
    add = ADDITIVE.get(qid)
    if direction in ("high", "low"):
        out["possible_causes"] = [dict(cause=c, how_to_check=h, basis="推测，未证实") for c, h in CAUSES.get((qid, direction), [])]
    if direction == "unknown" or (direction != "same" and not trusted):
        why = "加料不能撤回，要两种独立办法都支持才动手" if direction == "low" and add else "证据还不够"
        stale = any(r.startswith("参照") for r in entry["confidence"]["reasons"])
        detail = "先重新测一份参照，再比" if stale else "复测，或换一种办法核对"
        before = ["先处理 faults 里的建议"] if sheet["faults"] else []
        out["suggested_actions"].append(dict(action="measure_again", detail=detail, why=why, preconditions=before))
    if direction == "low" and trusted and add:
        grams, note = _salt_dose(sheet, entry) if qid == "taste.salt" else (None, "没有换算好的量，先加一点再测")
        if grams is not None or qid != "taste.salt":
            before = ["人或配方允许调味", "锅重就是现在的重量", "加完搅匀，探头整个提出再放下三次，再测一次，别按计算值当结果"]
            if entry["assumptions"]:
                before.append("先确认：" + "；".join(entry["assumptions"]) + "，盐罐里不是低钠盐")
            if qid == "taste.glutamate":
                before.append("味精也带钠，加完要重看咸淡")
            out["suggested_actions"].append(dict(action="add_ingredient", ingredient=add, amount_g=grams, why=note, preconditions=before))
        else:
            out["suggested_actions"].append(dict(action="hold", detail="先不加", why=note, preconditions=[]))
    if add and direction != "low":
        text = "已经偏高，加进去的取不出来" if direction == "high" else "没有证据说少了"
        out["forbidden_actions"].append(dict(action="add_ingredient", ingredient=add, why=text))
    if add and direction == "high" and trusted:
        out["suggested_actions"].append(
            dict(
                action="ask_human",
                detail="兑水或加不含这种料的食材能冲淡，但别的味道也会一起变淡",
                why="模块不知道配方允不允许",
                preconditions=["人同意", "锅里还有空间"],
            )
        )
    return out


def to_agent(sheet):
    """给 agent 的结构化结论：差在哪、证据、可能原因、建议动作和前提、不能做的判断。"""
    usable = sum(c["status"] == OK for c in sheet["comparisons"])
    findings = [_finding(sheet, c, usable) for c in sheet["comparisons"]]
    gone = [
        dict(quantity_id=q["id"], status=q["status"], reasons=q["confidence"]["reasons"], detection_limit=q["detection_limit"])
        for q in sheet["quantities"]
        if q["status"] != OK
    ]
    return dict(
        schema=SCHEMA + "/agent", sheet_id=sheet["sheet_id"], data_origin=sheet["data_origin"], findings=findings,
        no_result=gone, sample_taking=sheet["sample"]["taking"],
        faults=[{k: f[k] for k in ("code", "text", "advice", "affects")} for f in sheet["faults"]],
        cannot_judge=[dict(topic=t, answer=CANNOT_JUDGE) for t in sheet["cannot_judge"]],
        note="没列出来的项目 = 没有测，不代表正常。",
    )  # fmt: skip


RISKY = (
    "安全 过敏 变质 坏了 坏没坏 馊 臭 酸了 中毒 毒 细菌 霉 熟了 能吃 能喝 可以吃 可以喝 能不能吃 能不能喝 孕 婴 宝宝 病 药 血压 血糖 花生 "
    "麸质 农药 safe allerg spoil toxic poison gluten peanut edible"
).split()
ASKED = {
    "taste.salt": "咸淡盐",
    "taste.acid": "酸",
    "taste.sucrose": "甜糖",
    "taste.umami": "鲜",
    "chemesthesis.capsaicinoids": "辣",
    "taste.bitter": "苦",
}


def answer(sheet, question):
    """回答一句提问。只要沾到安全、过敏、健康，不管还问了什么，都只回答“这个模块不能判断”；没测过的也一样。"""
    if any(w in question.lower() for w in RISKY):
        return CANNOT_JUDGE
    usable = sum(c["status"] == OK for c in sheet["comparisons"])
    for qid, words in ASKED.items():
        entry = next((c for c in sheet["comparisons"] if c["quantity_id"] == qid), None)
        if entry and any(w in question for w in words):
            return phrase(entry, usable) + "只说和合格的那份比差在哪，不判断能不能吃。"
    return CANNOT_JUDGE
