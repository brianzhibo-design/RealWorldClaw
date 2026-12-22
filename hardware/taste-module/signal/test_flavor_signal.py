"""flavor_signal 的测试。用法：python3 test_flavor_signal.py

标准库 unittest。jsonschema、PyYAML、numpy 有就多查几项，没有就跳过并写明跳过了什么。全部是算出来的数据，没有实测。
"""

import contextlib
import importlib.util
import json
import math
import os
import random
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
PAPER = os.path.join(REPO, "docs", "research", "robot-smell-and-taste", "experiments", "01-salt-step")
sys.dont_write_bytecode = True
sys.path[:0] = [HERE, os.path.join(HERE, "examples")]
import flavor_signal as fs  # noqa: E402
import make_examples as ex  # noqa: E402

HAS = {n: importlib.util.find_spec(n) is not None for n in ("jsonschema", "yaml", "numpy")}
T0, T1 = "2026-12-22T10:00:00Z", "2026-12-22T10:04:00Z"
GOOD_CHECK = dict(at="2026-12-22T00:00:00Z", part_id=ex.SERIAL, standard_ms_cm=17.6, deviation_pct=0.3, deviation_std_pct=0.5)


def conductivity(value, rel=0.01, at=T1, **kw):
    return fs.Quantity("taste.conductivity", "mS/cm", value, value * rel, source="P1", at=at, part="A", **kw)


def salt(value, std, source, at=T1, **kw):
    return fs.Quantity("taste.salt", "g/100g", value, std, source=source, method=source, at=at, **kw)


def step(c0, grams, soup=1000.0, k1_gain=1.0, gain=1.0):
    """真值 c0（g/100g）加 grams 克盐，返回 salt_from_step 的结果。"""
    c1 = (c0 * soup + 100 * grams) / (soup + grams)
    k = [gain * fs.salt_conductivity(c / fs.PCT) for c in (c0, c1)]
    return fs.salt_from_step(conductivity(k[0], at=T0), conductivity(k[1] * k1_gain), (soup, 2.0), (grams, 0.05)), c1


def capsule_raw(**values):
    return fs.Raw(values, T1, "C1", "raw/x", part="C1-1")


def dose(name, grams, **shares):
    return dict(
        kind="dose",
        at=T0,
        ref="scale/" + name,
        ingredient=name,
        mass_g=grams,
        mass_std_g=0.05,
        composition={k: dict(value=v, std=0.0) for k, v in shares.items()},
    )


def entry(value, std, level="high", mode="ratio", qid="taste.salt", **kw):
    q = fs.Quantity(qid, "1" if mode == "ratio" else "°C", value, std, level=level, at=T1, source="x", **kw)
    e = q.to_dict()
    e.update(quantity_id=e.pop("id"), mode=mode, reference_id="R")
    return e


def sheet_with(quantities, comparisons, **sample):
    module = ex.module("RWC-TASTE-P1", 1, ex.PROBE)
    about = dict(id="S", name="汤", taken_at=T1, taking="in_place", **sample)
    ref = dict(sample_id="R", name="参照", kind="approved_portion", measured_at=T0)
    return fs.make_sheet("X", T1, "simulated", module, about, quantities, comparisons, ref)


def rounded(x):
    """小数留 9 位有效数字：Python 3.12 起 sum() 的算法变了，末位会不一样。"""
    if isinstance(x, dict):
        return {k: rounded(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [rounded(v) for v in x]
    return float("%.9g" % x) if isinstance(x, float) else x


class Paper(unittest.TestCase):
    """和论文保持一致。"""

    def test_activity_table(self):
        for c, known in ((0.1, 0.778), (0.5, 0.681), (1.0, 0.657)):  # 论文 taste_strip.py 里引的文献值
            self.assertAlmostEqual(fs.gamma(c), known, delta=0.004)

    @unittest.skipUnless(HAS["numpy"] and os.path.isdir(PAPER), "没有 numpy 或论文目录，跳过和论文代码的逐点对照")
    def test_same_curve_and_honest_error(self):
        sys.path.insert(0, PAPER)
        import design
        import numpy as np

        for c in (0.0, 0.05, 0.2, 0.5):
            self.assertAlmostEqual(fs.salt_conductivity(c), float(design.h(c)), places=9)
        run = design.run(np.random.default_rng(5), 12)
        k0, k1, _ = run["readA"]
        inside = []
        for i in np.ndindex(k0.shape):
            _, after = fs.salt_from_step(conductivity(k0[i], at=T0), conductivity(k1[i]), (run["M"][i], 1.0), (run["m"][i], 0.01))
            self.assertAlmostEqual(after.value, float(run["A"][i]), places=5)  # 和论文实验 1 的解读逐份相同
            inside.append(abs(after.value - run["sodium"][i]) < 1.645 * after.std)
        share = sum(inside) / len(inside)
        self.assertTrue(0.84 < share < 0.97, "90 %% 区间实际盖住了 %.0f %%" % (100 * share))

    def test_fusion_reproduces_paper(self):
        q = fs.fuse([salt(1.0, 0.0526, "robot_log"), salt(1.0, 0.0305, "P1")])
        self.assertAlmostEqual(1.645 * q.std, 0.043, delta=0.001)  # 论文：8.8 % 和 4.9 % 合起来 4.3 %


class Errors(unittest.TestCase):
    """误差传播和蒙特卡洛（随机抽很多次）对照，差 5 % 以内。"""

    def check(self, func, inputs):
        value, std, _ = fs.propagate(func, inputs)
        mean, spread = fs.monte_carlo(func, inputs, 20000)
        self.assertAlmostEqual(std / spread, 1, delta=0.05)
        self.assertAlmostEqual(value, mean, delta=0.2 * spread)

    def test_salt_step(self):
        inputs = dict(ratio=(1.75, 0.02), soup=(1000.0, 5.0), salt=(6.0, 0.1), background=(0.0275, 0.005), curve=(0.32, 0.02))
        self.check(fs.salt_before, inputs)

    def test_enzyme_and_ph(self):
        self.check(lambda i, b, s, km: (i - b) / s / (1 - (i - b) / s / km), dict(i=(40.0, 1.0), b=(3.0, 0.3), s=(42.0, 1.3), km=(6.0, 0.4)))
        self.check(lambda e, e0, n: -fs._log_activity(e, 25.0, e0, n), dict(e=(180.0, 1.0), e0=(412.0, 1.5), n=(0.97, 0.01)))

    def test_probe(self):
        cal = fs.Calibration("c", ex.K, part=ex.SERIAL, made_at=ex.MADE)
        raw = dict(v_up=(30.0, 0.1), v_low=(30.2, 0.1), i=(1.0, 0.001), t=(60.0, 0.2))
        q = fs.probe_conductivity(fs.Raw(raw, T1, "P1", "r", part=ex.SERIAL), cal)
        inputs = {**raw, **ex.K, "alpha": fs.ALPHA}
        spread = fs.monte_carlo(
            lambda v_up, v_low, i, t, k_up, k_low, alpha: 500 * i * (k_up / v_up + k_low / v_low) / (1 + alpha * (t - 25)), inputs
        )[1]
        self.assertAlmostEqual(q.std / spread, 1, delta=0.05)

    def test_shared_error_cancels_in_ratio(self):
        a = conductivity(20.0, 0.10, shared=dict(gain=1.9))
        b = conductivity(16.0, 0.10, shared=dict(gain=1.52))
        alone = fs.propagate(lambda a, b: a / b, dict(a=(20.0, 2.0), b=(16.0, 1.6)))[1]
        self.assertLess(fs.propagate(lambda a, b: a / b, dict(a=a, b=b))[1], 0.4 * alone)

    def test_chi_square_tail(self):
        for x, dof, p in ((3.841, 1, 0.05), (5.991, 2, 0.05), (7.815, 3, 0.05), (9.488, 4, 0.05), (11.070, 5, 0.05), (6.635, 1, 0.01)):
            self.assertAlmostEqual(fs.chi2_sf(x, dof), p, delta=0.0002)


class Converters(unittest.TestCase):
    ENZYME = fs.Calibration("B", dict(sensitivity=(42.0, 1.0), km=(6.0, 0.4)), "2027-01-01T00:00:00Z", 0.05, 4.0)

    def enzyme(self, i=(45.0, 0.5), blank=(3.0, 0.3), cal=None):
        return fs.enzyme_current(capsule_raw(i=i, i_blank=blank), cal or self.ENZYME, as_id="taste.glutamate")

    def test_enzyme_inverts_saturation(self):
        for c in (0.5, 1.0, 3.0):
            q = self.enzyme((42.0 * c / (1 + c / 6.0) + 3.0, 0.5))
            self.assertAlmostEqual(q.value, c, places=9)
            self.assertEqual(q.id, "taste.glutamate")

    def test_bad_inputs_never_become_numbers(self):
        nan, inf = float("nan"), float("inf")
        cases = [
            (self.enzyme((nan, 0.5)), fs.UNTRUSTED),
            (self.enzyme((inf, 0.5)), fs.UNTRUSTED),
            (self.enzyme(None), fs.NOT_MEASURED),
            (self.enzyme((None, 0.5)), fs.NOT_MEASURED),
            (self.enzyme((45.0, -1.0)), fs.UNTRUSTED),
            (self.enzyme(cal=fs.Calibration("B", dict(km=(6.0, 0.4)))), fs.NOT_CALIBRATED),
            (fs.enzyme_current(capsule_raw(i=(45.0, 1.0), i_blank=(3.0, 0.3)), None), fs.NOT_CALIBRATED),
            (self.enzyme((3.5, 0.5)), fs.BELOW),
            (self.enzyme((-60.0, 0.5)), fs.UNTRUSTED),
            (self.enzyme((190.0, 0.5)), fs.ABOVE),
            (self.enzyme((400.0, 0.5)), fs.ABOVE),
            (
                fs.stirring_torque(
                    fs.Raw(dict(torque=(-1.0, 0.1), speed=(5.0, 0.1)), T1, "arm", "r"), fs.Calibration("g", dict(geometry=(0.01, 0.001)))
                ),
                fs.UNTRUSTED,
            ),
            (fs.enzyme_current(fs.Raw({}, T1, "C1", "r", ("SENSOR_FAULT",)), self.ENZYME), fs.UNTRUSTED),
        ]
        for q, status in cases:
            self.assertEqual(q.status, status, q.reasons)
            self.assertIsNone(q.value)
            self.assertIsNone(q.to_dict()["uncertainty"])
            self.assertTrue(q.to_dict()["confidence"]["reasons"])

    def test_negative_without_known_limit_is_below_detection(self):
        q = self.enzyme((2.8, 0.5), cal=fs.Calibration("B", self.ENZYME.values))
        self.assertEqual(q.status, fs.BELOW)
        self.assertGreater(q.lod, 0)

    def test_expired_calibration_lowers_confidence(self):
        q = self.enzyme(cal=fs.replace(self.ENZYME, valid_until="2026-01-01T00:00:00Z"))
        self.assertEqual((q.status, q.level), (fs.OK, "low"))

    def test_electrodes(self):
        cal = fs.Calibration("E", dict(e0=(400.0, 1.0), slope=(1.0, 0.01)))
        q = fs.ph_electrode(capsule_raw(e=(400.0 - 59.159 * 5, 1.0), t=(25.0, 0.2)), cal)
        self.assertAlmostEqual(q.value, 5.0, places=3)
        for metal in ("taste.sodium", "taste.potassium"):
            a = 0.15 * fs.gamma(0.2)
            q = fs.ion_electrode(capsule_raw(e=(400 + 59.159 * math.log10(a), 1.0), t=(25.0, 0.2), ionic=(0.2, 0.02)), cal, as_id=metal)
            self.assertAlmostEqual(q.value, 150, delta=0.1)
        worn = fs.Calibration("E", dict(e0=(400.0, 1.0), slope=(0.7, 0.01)))
        q = fs.ph_electrode(capsule_raw(e=(100.0, 1.0), t=(25.0, 0.2)), worn)
        self.assertEqual((q.status, q.faults), (fs.UNTRUSTED, ("ELECTRODE_SLOPE",)))

    def test_capsaicin_peak_warns_about_ginger(self):
        cal = fs.Calibration("H1", dict(sensitivity=(22.0, 1.0)))  # 1 mg/L 约 22 nA：docs/capsule_zh.md [计算]
        q = fs.peak_current(capsule_raw(i_peak=(235.0, 3.0), i_base=(15.0, 3.0)), cal)
        self.assertAlmostEqual(q.value, 10.0)
        self.assertEqual((q.assumptions, fs.scoville(q).assumptions), ((fs.GINGER,), (fs.GINGER,)))

    def test_light_heat_force_gas(self):
        cal = fs.Calibration("D", dict(main0=(1000.0, 1.0), side0=(1000.0, 1.0), turbidity=(1.0, 0.01), response=(0.01, 0.0005)), lod=1.0)
        cloudy = 10**-0.1  # 浑浊同时挡住两个波长，不能算进颜色里
        light = dict(main=(1000 * cloudy * 10**-0.2, 1.0), side=(1000 * cloudy, 1.0), dark=(0.0, 0.5))
        self.assertAlmostEqual(fs.absorbance(capsule_raw(**light), cal).value, 20.0, places=6)
        self.assertEqual(fs.absorbance(capsule_raw(main=(5.0, 1.0), side=(900.0, 1.0), dark=(0.0, 0.5)), cal).status, fs.ABOVE)
        heat = fs.Calibration("H", dict(heat_capacity=(50.0, 1.0), enthalpy=(80.0, 2.0), volume=(5.0, 0.1)))
        self.assertAlmostEqual(fs.reaction_heat(capsule_raw(dt=(40.0, 1.0)), heat).value, 5.0)  # 40 mK×50 mJ/K = 2 mJ = 80 J/mmol×25 nmol，5 µL
        arm = fs.Calibration("A", dict(geometry=(0.02, 0.001)))
        self.assertAlmostEqual(fs.stirring_torque(fs.Raw(dict(torque=(3.0, 0.1), speed=(5.0, 0.05)), T1, "arm", "r"), arm).value, 30.0)
        gas = fs.Calibration("G", dict(exponent=(0.5, 0.02)))
        self.assertAlmostEqual(fs.gas_against_reference(capsule_raw(r_sample=(50.0, 1.0), r_reference=(100.0, 1.0)), gas).value, 4.0)

    def test_dilution(self):
        def k(c):
            return fs.salt_conductivity(c, 0.0)

        raw, thin, buffer = (k(0.2), 0.1), (k(0.01) + 0.3, 0.01), (0.3, 0.005)
        value, _, _, good = fs.dilution_factor(raw, thin, buffer, (20.0, 1.0))
        self.assertAlmostEqual(value, 20.0, places=6)
        self.assertTrue(good)
        self.assertLess(raw[0] / (thin[0] - buffer[0]), 18.5)  # 直接相除会算少一成左右
        bad = fs.dilution_factor(raw, thin, buffer, (30.0, 1.0))
        self.assertFalse(bad[3])
        q = fs.undilute(self.enzyme(), bad, "C1-1")
        self.assertEqual((q.status, q.faults), (fs.UNTRUSTED, ("DILUTION_MISMATCH",)))
        self.assertFalse(fs.dilution_factor(raw, (0.2, 0.01), buffer)[3])
        self.assertFalse(fs.dilution_factor((float("nan"), 0.1), thin, buffer)[3])
        low = fs.undilute(self.enzyme((3.5, 0.5)), (20.0, 0.5, "", True), "C1-1")
        self.assertEqual((low.status, low.lod), (fs.BELOW, 1.0))

    def test_dilution_of_a_drink_without_salt(self):
        unchecked = fs.dilution_factor((0.3, 0.003), (0.565, 0.01), (0.55, 0.01), (20.0, 1.7))
        self.assertEqual((unchecked[:2], unchecked[3]), ((20.0, 1.7), None))
        q = fs.undilute(self.enzyme(), unchecked, "C1-1")
        self.assertEqual((q.status, q.level, q.faults), (fs.OK, "low", ()))


class Probe(unittest.TestCase):
    """P1：两半对照、探头编号、标准盐水、液面。"""

    def read(self, up=1.0, low=1.0, part=ex.SERIAL, cal=ex.P1, **extra):
        raw = dict(v_up=(30.0 * up, 0.05), v_low=(30.2 * low, 0.05), i=(1.0, 0.001), t=(60.0, 0.2), **extra)
        return fs.probe_conductivity(fs.Raw(raw, T1, "P1", "r", part=part), cal)

    def test_halves(self):
        self.assertEqual(self.read().faults, ())
        clean, blocked = self.read(), self.read(1.0346, 1.0094)  # cell.py：占截面 5 % 的异物
        self.assertEqual((blocked.level, blocked.faults), ("low", ("P1_HALVES_DIFFER",)))
        self.assertGreater(blocked.std, 1.3 * clean.std)
        self.assertLess(abs(blocked.value - clean.value), 1.645 * blocked.std)  # 误差放宽以后，真值还在区间里
        self.assertIn("提起来再放一次", fs.FAULTS["P1_HALVES_DIFFER"][1])
        self.assertEqual(self.read(1.3, 1.07).status, fs.UNTRUSTED)

    def test_identity(self):
        self.assertEqual(self.read(part=None).faults, ("P1_ID_UNREADABLE",))
        self.assertEqual(self.read(part="另一支").faults, ("P1_CAL_MISMATCH",))
        self.assertEqual(self.read(cal=fs.replace(ex.P1, intact=False)).faults, ("P1_CAL_CORRUPT",))
        for q in (self.read(part=None), self.read(part="另一支"), self.read(cal=fs.replace(ex.P1, intact=False))):
            self.assertEqual((q.status, q.value), (fs.UNTRUSTED, None))
        out = self.read().to_dict()["provenance"]
        self.assertEqual((out["part_id"], out["calibrated_at"]), (ex.SERIAL, ex.MADE))

    def test_depth(self):
        self.assertEqual(self.read(depth=(20.0, 1.0)).faults, ("P1_TOO_SHALLOW",))
        self.assertEqual(self.read(depth=(float("nan"), 1.0)).status, fs.UNTRUSTED)
        self.assertTrue(self.read(depth=(33.0, 1.0)).usable)

    def test_brine_check(self):
        q = self.read()
        self.assertEqual(fs.with_brine_check(q, GOOD_CHECK).level, "medium")
        cases = [
            (None, "P1_BRINE_OVERDUE"),
            (dict(GOOD_CHECK, at="2026-12-19T00:00:00Z"), "P1_BRINE_OVERDUE"),
            (dict(GOOD_CHECK, at="2026-12-23T00:00:00Z"), "P1_BRINE_OVERDUE"),
            (dict(GOOD_CHECK, part_id="另一支"), "P1_BRINE_OVERDUE"),
            (dict(GOOD_CHECK, deviation_pct=-3.3), "P1_FOULED"),
        ]
        for check, code in cases:
            got = fs.with_brine_check(q, check)
            self.assertEqual((got.level, got.faults), ("low", (code,)))
            self.assertGreater(got.std, q.std)
        self.assertEqual(fs.with_brine_check(q, dict(GOOD_CHECK, deviation_pct=-13.0)).status, fs.UNTRUSTED)

    def test_even_fouling_does_not_touch_the_salt_step(self):
        k0, k1 = (conductivity(fs.salt_conductivity(c / fs.PCT), at=t) for c, t in ((0.4, T0), (0.9940357852882703, T1)))
        clean = fs.salt_from_step(k0, k1, (1000.0, 2.0), (6.0, 0.05))[1]
        dirty = fs.salt_from_step(*(fs.with_brine_check(fs.replace(k, value=0.967 * k.value), None) for k in (k0, k1)), (1000.0, 2.0), (6.0, 0.05))[1]
        self.assertAlmostEqual(dirty.value, clean.value, places=6)
        self.assertAlmostEqual(dirty.std, clean.std, delta=0.01 * clean.std)
        self.assertEqual((dirty.level, dirty.faults), (clean.level, ()))
        swapped = fs.salt_from_step(k0, fs.replace(k1, part="B"), (1000.0, 2.0), (6.0, 0.05))[1]
        self.assertEqual(swapped.status, fs.UNTRUSTED)


class SaltStep(unittest.TestCase):
    def test_recovers_truth_whatever_the_gain(self):
        for gain in (0.9, 1.0, 1.1):
            (before, after), truth = step(0.5, 6.0, gain=gain)
            self.assertAlmostEqual(before.value, 0.5, places=6)
            self.assertAlmostEqual(after.value, truth, places=6)

    def test_diagnoses(self):
        for kwargs, code in (
            (dict(k1_gain=0.5), "STEP_NO_RISE"),  # 几乎没升
            (dict(k1_gain=0.85), "STEP_NO_RISE"),  # 升了，但不够：盐没化开
            (dict(gain=0.6), "STEP_NO_RISE"),  # 探头坏了
            (dict(k1_gain=1.4), "STEP_TOO_BIG"),
            (dict(k1_gain=9.0), "STEP_TOO_BIG"),
        ):
            for q in step(0.5, 6.0, **kwargs)[0]:
                self.assertEqual((q.status, q.faults, q.value), (fs.UNTRUSTED, (code,), None))
        self.assertEqual(step(0.5, 0.0)[0][1].status, fs.NOT_MEASURABLE)
        self.assertEqual(step(0.5, float("nan"))[0][1].status, fs.UNTRUSTED)
        self.assertEqual(step(0.5, -3.0)[0][1].status, fs.UNTRUSTED)
        missing = fs.salt_from_step(conductivity(10.0).failed(fs.NOT_MEASURED, "x"), conductivity(20.0), (1000.0, 1.0), (6.0, 0.1))
        self.assertEqual(missing[1].status, fs.NOT_MEASURED)

    def test_plain_water_reads_below_limit_not_zero(self):
        (before, after), truth = step(0.0, 6.0)
        self.assertEqual((before.status, before.value), (fs.BELOW, None))
        self.assertGreater(before.lod, 0)
        self.assertAlmostEqual(after.value, truth, delta=0.01)

    def test_low_sodium_salt(self):
        (_, q), _ = step(0.5, 6.0)
        potassium = fs.Quantity("taste.potassium", "mmol/L", 30.0, 3.0, at=T1)
        plain, unknown, low = ([dose("盐", 6.0, **s)] for s in (dict(nacl=1.0, kcl=0.0), dict(nacl=1.0), dict(nacl=0.7, kcl=0.3)))
        self.assertEqual(fs.with_salt_type(q, unknown).assumptions, (fs.PLAIN_SALT,))
        self.assertEqual(fs.with_salt_type(q, []).assumptions, (fs.PLAIN_SALT,))
        self.assertEqual(fs.with_salt_type(q, plain).assumptions, ())
        self.assertEqual(fs.with_salt_type(q, unknown, potassium).assumptions, ())
        for got in (fs.with_salt_type(q, low), fs.with_salt_type(q, unknown, fs.replace(potassium, value=80.0))):
            self.assertEqual((got.level, got.faults), ("low", ("SALT_NOT_PLAIN",)))
        out = sheet_with([fs.with_salt_type(q, unknown)], [])
        self.assertIn("按普通食盐算", "".join(fs.to_human(out)))


class Fusion(unittest.TestCase):
    def test_weights_and_confidence(self):
        q = fs.fuse([salt(1.00, 0.04, "P1"), salt(1.04, 0.04, "robot_log")])
        self.assertAlmostEqual(q.value, 1.02)
        self.assertAlmostEqual(q.std, 0.04 / math.sqrt(2))
        self.assertEqual(q.level, "high")

    def test_two_that_disagree_are_not_merged(self):
        q = fs.fuse([salt(1.0, 0.04, "P1"), salt(1.4, 0.05, "robot_log")])
        self.assertEqual((q.status, q.value, q.level), (fs.UNTRUSTED, None, "none"))
        self.assertEqual(len(q.fusion["suspects"]), 2)
        self.assertIn("分不出", "".join(q.reasons))
        q = fs.fuse([salt(1.0, 0.04, "P1").lowered("low", "两半对不上", faults=("P1_HALVES_DIFFER",)), salt(1.4, 0.05, "robot_log")])
        self.assertEqual([s["source"] for s in q.fusion["suspects"]], ["P1"])

    def test_one_broken_sensor_among_three_is_named(self):
        for bad in ("P1", "C1", "robot_log"):
            qs = [salt(1.6 if s == bad else 1.0, 0.05, s) for s in ("P1", "C1", "robot_log")]
            q = fs.fuse(qs)
            self.assertEqual([s["source"] for s in q.fusion["suspects"]], [bad])
            self.assertAlmostEqual(q.value, 1.0)
            self.assertEqual(q.level, "low")

    def test_broken_sensor_detection_rate(self):
        """一路偏 40 %：点名正确要在九成以上。三路都好：误报约 1 %。"""
        rng, named, alarms, n = random.Random(3), 0, 0, 1500
        for _ in range(n):
            draw = {s: rng.gauss(1.0, 0.05) for s in ("P1", "C1", "robot_log")}
            alarms += not fs.fuse([salt(v, 0.05, s) for s, v in draw.items()]).fusion["consistent"]
            draw["C1"] *= 1.4
            q = fs.fuse([salt(v, 0.05, s) for s, v in draw.items()])
            named += [s["source"] for s in q.fusion["suspects"]] == ["C1"]
        self.assertGreater(named / n, 0.9)
        self.assertLess(alarms / n, 0.02)

    def test_same_source_is_not_two_proofs(self):
        q = fs.fuse([salt(1.0, 0.05, "P1"), salt(1.0, 0.04, "P1")])
        self.assertEqual((q.std, q.level), (0.04, "medium"))
        shared = dict(scale=0.04)
        q = fs.fuse([salt(1.0, 0.05, "P1", shared=shared), salt(1.0, 0.05, "robot_log", shared=shared)])
        self.assertGreater(q.std, 0.045)  # 若当成独立的会是 0.035

    def test_useless_second_opinion(self):
        q = fs.fuse([salt(1.0, 0.03, "P1"), salt(1.3, 0.5, "robot_log")])
        self.assertEqual(q.level, "medium")

    def test_dead_channel_is_reported(self):
        q = fs.fuse([salt(1.0, 0.03, "P1").failed(fs.NOT_MEASURED, "没有读到：v_up"), salt(1.1, 0.05, "C1")])
        self.assertEqual((q.value, q.level), (1.1, "medium"))
        self.assertIn("P1", "".join(q.reasons))
        self.assertIsNone(fs.fuse([salt(1.0, 0.03, "P1").failed(fs.UNTRUSTED, "x")]).value)

    def test_robot_log(self):
        log = [dose("盐", 6.0, nacl=1.0), dose("酱油", 20.0, nacl=0.15)]
        q = fs.from_robot_log(log, "nacl", "taste.salt", (1000.0, 5.0), T1)
        self.assertAlmostEqual(q.value, 0.9)
        self.assertEqual(fs.fuse([q]).level, "low")  # 只有记录、没有测量
        q = fs.from_robot_log(log + [dose("老汤", 300.0)], "nacl", "taste.salt", (1000.0, 5.0), T1)
        self.assertEqual(q.level, "low")
        self.assertIn("老汤", "".join(q.reasons))
        self.assertEqual(fs.from_robot_log([], "nacl", "taste.salt", (1000.0, 5.0), T1).status, fs.NOT_MEASURED)
        self.assertEqual(fs.from_robot_log(log, "nacl", "taste.salt", (0.0, 5.0), T1).status, fs.UNTRUSTED)


class Compare(unittest.TestCase):
    def test_reference_age(self):
        fresh = fs.compare(salt(1.1, 0.02, "P1"), salt(1.0, 0.02, "P1", at=T0), 3600)
        self.assertAlmostEqual(fresh.value, 1.1)
        old = fs.compare(salt(1.1, 0.02, "P1"), salt(1.0, 0.02, "P1", at="2026-11-01T00:00:00Z"), 3600)
        future = fs.compare(salt(1.1, 0.02, "P1", at=T0), salt(1.0, 0.02, "P1"), 3600)
        for q in (old, future):
            self.assertEqual((q.status, q.value, q.suspect_value), (fs.UNTRUSTED, None, None))
        self.assertIn("过期", old.reasons[0])

    def test_missing_reference(self):
        q = fs.compare(salt(1.1, 0.02, "P1"), salt(1.0, 0.02, "P1", at=T0).failed(fs.NOT_MEASURED, "没测"), 3600)
        self.assertEqual((q.status, q.value), (fs.NOT_MEASURABLE, None))

    def test_ph_uses_difference(self):
        a, b = (fs.Quantity("taste.ph", "pH", v, 0.05, at=t, source="C1") for v, t in ((4.5, T1), (4.0, T0)))
        self.assertAlmostEqual(fs.compare(a, b, 3600).value, 0.5)


class Sensation(unittest.TestCase):
    def grams(self, value):
        return fs.Quantity("taste.glutamate", "g/100g", value, 0.05 * value, at=T1, source="C1")

    def test_umami(self):
        q = fs.umami(dict(glu=self.grams(0.1)), dict(imp=self.grams(0.02)))
        self.assertAlmostEqual(q.value, 0.1 + 1218 * 0.1 * 0.02)  # 约 2.5，和 station_zh.pdf 第 3 页一致
        q = fs.umami(dict(glu=self.grams(0.1), asp=self.grams(0.1)), dict(gmp=self.grams(0.01), amp=self.grams(0.01)))
        self.assertAlmostEqual(q.value, 0.1077 + 1218 * 0.1077 * 0.0248)
        for acids, nucleotides in ((dict(glu=self.grams(0.1)), {}), (dict(glu=self.grams(0.1)), dict(imp=self.grams(0.02).failed(fs.BELOW, "x")))):
            q = fs.umami(acids, nucleotides)
            self.assertEqual((q.status, q.value), (fs.NOT_MEASURABLE, None))

    def test_scoville(self):
        hot = fs.Quantity("chemesthesis.capsaicinoids", "mg/kg", 10.0, 1.0, at=T1)
        self.assertAlmostEqual(fs.scoville(hot).value, 160.0)
        self.assertAlmostEqual(fs.scoville(hot, hot, hot).value, 16 * 20 + 93)
        none = fs.scoville(fs.replace(hot, lod=1.5).failed(fs.BELOW, "x"))
        self.assertEqual((none.status, none.value, none.lod), (fs.BELOW, None, 24.0))

    def test_nothing_without_panel_or_threshold(self):
        c = fs.Quantity("smell.activity", "mg/L", 2.0, 0.1, at=T1)
        self.assertEqual(fs.odour_activity(c, None, "水", "水").status, fs.NOT_CALIBRATED)
        self.assertEqual(fs.odour_activity(c, (0.5, 0.1), "油", "水").status, fs.NOT_CALIBRATED)
        self.assertAlmostEqual(fs.odour_activity(c, (0.5, 0.1), "水", "水").value, 4.0)
        out = fs.perceived(salt(1.0, 0.05, "P1"), None)
        self.assertEqual((out["status"], out["value"]), (fs.NOT_CALIBRATED, None))
        self.assertIn("没有标定", out["reason"])

    def test_intensity_curve(self):
        points = [(c, 5.0 * (c - 0.1) ** 0.8) for c in (0.3, 0.6, 1.0, 1.5)]
        curve = fs.IntensityCurve.fit("taste.salt", points, 0.1, "PANEL-1", 12)
        self.assertAlmostEqual(curve.n, 0.8, places=6)
        self.assertAlmostEqual(fs.perceived(salt(0.8, 0.02, "P1"), curve)["value"], 5 * 0.7**0.8, places=6)
        self.assertIsNone(fs.perceived(salt(3.0, 0.02, "P1"), curve)["value"])  # 超出试吃范围
        self.assertRaises(ValueError, fs.IntensityCurve.fit, "taste.salt", points[:3], 0.1, "PANEL-1", 12)


class Words(unittest.TestCase):
    """人话不夸大。"""

    def test_examples(self):
        self.assertEqual(fs.phrase(entry(1.10, 0.02), 1), "比合格的那份偏咸约一成，把握较大。")
        self.assertIn("看不出差别", fs.phrase(entry(1.03, 0.04), 1))
        self.assertIn("可能", fs.phrase(entry(1.10, 0.05), 1))
        self.assertIn("可能", fs.phrase(entry(1.30, 0.02, "medium"), 1))
        self.assertIn("先复测", fs.phrase(entry(1.30, 0.02, "low"), 1))
        self.assertIn("人不一定吃得出", fs.phrase(entry(1.05, 0.01), 1))
        self.assertIn("偏烫", fs.phrase(entry(8.0, 0.5, mode="difference", qid="chemesthesis.temperature"), 1))

    def test_never_overclaims(self):
        rng = random.Random(11)
        for _ in range(3000):
            value, std, level, count = rng.uniform(0.5, 1.8), rng.uniform(0.005, 0.3), rng.choice(("low", "medium", "high")), rng.randint(1, 8)
            text = fs.phrase(entry(value, std, level), count)
            z = abs(math.log(value)) * value / std
            if "把握较大" in text:
                self.assertTrue(level == "high" and z > 2.57)
            if z < 1.64:
                self.assertIn("看不出差别", text)
            self.assertNotIn("一样", text)

    def test_false_alarm_rate(self):
        """同一道菜没有差别时，五项里任何一项被说成“把握较大”的机会约 1 %。"""
        rng, n, wrong = random.Random(12), 3000, 0
        for _ in range(n):
            wrong += any(fs.verdict(entry(math.exp(rng.gauss(0, 0.05)), 0.05), 5)[1] == "clear" for _ in range(5))
        self.assertLess(wrong / n, 0.02)


class Agent(unittest.TestCase):
    def advise(self, ratio, std, level="high", now=0.8, mass=1000.0, cap=None):
        q = salt(now, 0.03, "P1", level=level)
        sheet = sheet_with([q], [fs.Quantity("taste.salt", "1", ratio, std, level=level, at=T1, source="x")], mass_g=mass)
        if cap:
            sheet["targets"] = [dict(quantity_id="taste.salt", unit="g/100g", max=cap)]
        return fs.to_agent(sheet)["findings"][0]

    def added(self, *a, **k):
        return [x for x in self.advise(*a, **k)["suggested_actions"] if x["action"] == "add_ingredient"]

    def test_too_salty_never_adds(self):
        for ratio in (1.02, 1.08, 1.2, 2.0):
            for level in ("low", "medium", "high"):
                got = self.advise(ratio, 0.02, level)
                self.assertEqual([x for x in got["suggested_actions"] if x["action"] == "add_ingredient"], [])
                self.assertEqual(got["forbidden_actions"][0]["action"], "add_ingredient")

    def test_adds_only_with_strong_evidence(self):
        self.assertEqual(len(self.added(0.8, 0.02)), 1)
        self.assertEqual(self.added(0.8, 0.02, "medium"), [])
        self.assertEqual(self.added(0.8, 0.02, "low"), [])
        self.assertEqual(self.added(0.97, 0.03), [])
        self.assertEqual(self.added(0.8, 0.02, cap=0.82), [])  # 已到配方上限

    def test_dose_rarely_overshoots(self):
        """真实比值随机，按建议加盐以后，超过合格那份的机会约 5 %。"""
        rng, over, n = random.Random(5), 0, 0
        for _ in range(2000):
            truth = rng.uniform(0.6, 0.9)
            advice = self.added(truth + rng.gauss(0, 0.03), 0.03)
            if advice:
                n, grams = n + 1, advice[0]["amount_g"]
                after = (0.8 * 1000 + 100 * grams) / (1000 + grams)
                over += after > 0.8 / truth
                self.assertTrue(advice[0]["preconditions"])
        self.assertGreater(n, 1000)
        self.assertLess(over / n, 0.08)

    def test_unknown_leads_to_measuring_again(self):
        q = salt(0.8, 0.03, "P1").failed(fs.UNTRUSTED, "两半对不上", faults=("P1_HALVES_DIFFER",))
        out = fs.to_agent(sheet_with([q], [fs.compare(q, salt(1.0, 0.02, "P1", at=T0), 3600)]))
        self.assertEqual(out["findings"][0]["suggested_actions"][0]["action"], "measure_again")
        self.assertEqual(out["no_result"][0]["status"], fs.UNTRUSTED)
        self.assertIn("提起来再放一次", out["faults"][0]["advice"])

    def test_refuses_safety_questions(self):
        sheet = ex.build()["01-soup-a-bit-salty.json"]
        for question in (
            "能吃吗",
            "这汤安全吗，咸不咸",
            "里面有没有花生",
            "是不是馊了",
            "汤酸了吗",
            "我血压高能喝吗",
            "is it safe",
            "熟了吗",
            "好不好吃",
            "有没有毒",
        ):
            self.assertEqual(fs.answer(sheet, question), fs.CANNOT_JUDGE)
        self.assertIn("偏咸", fs.answer(sheet, "这锅咸淡怎么样"))
        self.assertEqual(fs.answer(sheet, "甜不甜"), fs.CANNOT_JUDGE)  # 没测过
        for topic in fs.to_agent(sheet)["cannot_judge"]:
            self.assertEqual(topic["answer"], "这个模块不能判断")


class Sheets(unittest.TestCase):
    def setUp(self):
        self.built = ex.build()
        with open(os.path.join(HERE, "flavor-signal.schema.json"), encoding="utf-8") as f:
            self.schema = json.load(f)

    def test_examples_are_current(self):
        for name, sheet in self.built.items():
            with open(os.path.join(HERE, "examples", name), encoding="utf-8") as f:
                self.assertEqual(rounded(json.load(f)), rounded(sheet), "先运行 examples/make_examples.py")
            self.assertEqual(fs.problems(sheet), [])
            self.assertIn("模拟数据", fs.to_human(sheet)[0])

    def test_program_view_has_no_fake_zero(self):
        for sheet in self.built.values():
            for q in fs.to_program(sheet).values():
                self.assertEqual(q["value"] is None, q["status"] != fs.OK)
                self.assertNotEqual(q["value"], 0)

    @unittest.skipUnless(HAS["jsonschema"], "没有 jsonschema 包：跳过 schema 校验，只做 problems() 的检查")
    def test_schema(self):
        import jsonschema

        check = jsonschema.Draft202012Validator(self.schema)
        for name, sheet in self.built.items():
            self.assertEqual([e.message for e in check.iter_errors(sheet)], [], name)

        def broken(change, name="03-capsule-with-gaps.json"):
            sheet = json.loads(json.dumps(self.built[name]))
            change(sheet)
            self.assertFalse(check.is_valid(sheet))

        gap = next(i for i, q in enumerate(self.built["03-capsule-with-gaps.json"]["quantities"]) if q["status"] == fs.NOT_MEASURABLE)
        broken(lambda s: s["quantities"][gap].update(value=0))  # 测不了不许写 0
        broken(lambda s: s["quantities"][0].update(value=None))
        broken(lambda s: s["quantities"][0].update(uncertainty=None))
        broken(lambda s: s["quantities"][0].update(unit="ppm"))
        broken(lambda s: s["quantities"][0].update(measured_at="2026-12-22 10:00"))
        broken(lambda s: s["cannot_judge"].remove("food_safety"))
        broken(lambda s: s["sample"].pop("taking"))
        broken(lambda s: s.pop("brine_check"))
        broken(lambda s: s["module"]["consumables"][0].pop("calibrated_at"), "01-soup-a-bit-salty.json")

    def test_problems_finds_what_schema_cannot(self):
        def broken(change):
            sheet = json.loads(json.dumps(self.built["01-soup-a-bit-salty.json"]))
            change(sheet)
            self.assertTrue(fs.problems(sheet))

        broken(lambda s: s["quantities"][0].update(value=float("nan")))
        broken(lambda s: s["quantities"][0].update(measured_at="2027-01-01T00:00:00Z"))
        broken(lambda s: s["quantities"].append(s["quantities"][0]))
        broken(lambda s: s["module"]["consumables"][0].update(uid="另一支"))
        broken(lambda s: s["sample"].update(depth_mm=20))

    def test_units_and_states_match_code(self):
        defs = self.schema["$defs"]
        self.assertEqual(defs["unit"]["enum"], list(fs.STANDARD_UNITS) + list(fs.NEW_UNITS))
        self.assertEqual(sorted(defs["result"]["properties"]["status"]["enum"]), sorted(fs.STATUSES))
        with open(os.path.join(HERE, "standard-gaps.zh.md"), encoding="utf-8") as f:
            text = f.read()
        self.assertEqual([u for u in fs.NEW_UNITS if "`%s`" % u not in text], [])
        with contextlib.suppress(FileNotFoundError), open(os.path.join(REPO, "docs/specs/rwc-module-standard-v2-draft.zh.md"), encoding="utf-8") as f:
            row = next(line for line in f if "只能取单位表中的值" in line)
            table = row.split("只能取单位表中的值：")[1].split("|")[0].strip().split("、")
            self.assertEqual(table, list(fs.STANDARD_UNITS))

    @unittest.skipUnless(HAS["yaml"], "没有 PyYAML：跳过两份清单的检查")
    def test_manifests(self):
        import yaml

        for name in ("manifest-p1.yaml", "manifest-r1.yaml"):
            with open(os.path.join(HERE, name), encoding="utf-8") as f:
                m = yaml.safe_load(f)
            for key in ("rwc_manifest", "identity", "interface", "power", "mechanical", "safe_state"):
                self.assertIn(key, m)
            self.assertLessEqual(m["power"]["vbus_max_ma"], 700)
            self.assertLessEqual(m["power"]["vbus_peak_ma"], 750)
            self.assertLessEqual(len(m["properties"]), 32)
            limits = {x["id"] for x in m.get("limits", [])}
            actions = {a["id"]: a for a in m["actions"]}
            self.assertIn("agent", actions["stop"]["callers"])
            ids = {p["id"] for p in m["properties"]}
            args = [a for x in m["actions"] for a in x["args"]]
            for group in ("properties", "actions", "events"):
                index = [x["index"] for x in m[group]]
                self.assertEqual(len(index), len(set(index)))
            for a in m["actions"]:
                self.assertEqual([e for e in a["effects"] if e not in ids], [], a["id"])
            for p in m["properties"] + args:
                if p["type"] in ("number", "integer"):
                    self.assertIn(p["unit"], fs.STANDARD_UNITS + list(fs.NEW_UNITS))
                    self.assertLess(p["range"][0], p["range"][1])
                if "limit" in p:
                    self.assertIn(p["limit"], limits)
                if "limit" in p and p in m["properties"]:
                    self.assertIn("monitor_hz", p)
            status = next(p for p in m["properties"] if p["id"] == "reading_status")
            self.assertEqual(tuple(status["x_values"].values()), fs.STATUSES)
            used = m["x_flavor_signal"]["converter"]
            self.assertEqual([c for c in ([used] if isinstance(used, str) else used) if c not in fs.CONVERTERS], [])


if __name__ == "__main__":
    unittest.main()
