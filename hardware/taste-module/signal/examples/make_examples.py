"""生成三份示例读数单（全部是模拟数据）并打印三种读法。先编一碗“真汤”，算出传感器该读到什么，加上噪声，再交给 flavor_signal 解读。

用法：python3 examples/make_examples.py          重写 examples/*.json
"""

import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import flavor_signal as fs  # noqa: E402

DAY = "2026-12-22T%s+08:00"
K_UP, K_LOW = 0.697, 0.707  # 这支“真探头”的电极常数，1/cm
SERIAL, MADE = "SIM-P1-0007", "2026-12-16T09:00:00+08:00"  # 探头头部测温芯片里的编号和标定日期
K = dict(k_up=(0.699, 0.005), k_low=(0.705, 0.005))
P1 = fs.Calibration("P1-0007-20261216", K, "2027-12-16T09:00:00+08:00", 0.5, 120.0, SERIAL, MADE)
TRUE_BACKGROUND = 0.031  # 真汤里的钾盐，解读时并不知道


def near(rng, value, rel):
    return value * (1 + rng.gauss(0, rel)), abs(value) * rel


def dip(rng, salt_pct, celsius, at, ref, block=0.0):
    """把探头放进含盐 salt_pct 的汤。block：上半管孔被堵的截面比例；影响按 calc/cell.py：每堵 1 %，上半电阻加 0.56 %，下半加 0.16 %。"""
    k = fs.salt_conductivity(salt_pct / fs.PCT, TRUE_BACKGROUND) * (1 + 0.0212 * (celsius - 25)) * (1 + rng.gauss(0, 0.005))
    up, low = 1000 * K_UP / k * (1 + 0.56 * block), 1000 * K_LOW / k * (1 + 0.16 * block)
    t = (celsius + rng.gauss(0, 0.2), 0.2)
    return fs.Raw(dict(v_up=near(rng, up, 0.002), v_low=near(rng, low, 0.002), i=(1.0, 0.001), t=t), at, "P1", ref, part=SERIAL)


def dose(at, ref, ingredient, grams, std, **composition):
    shares = {k: dict(value=v, std=s) for k, (v, s) in composition.items()}
    return dict(kind="dose", at=at, ref=ref, ingredient=ingredient, mass_g=grams, mass_std_g=std, composition=shares)


def weigh(at, ref, grams, std):
    return dict(kind="weigh", at=at, ref=ref, mass_g=grams, mass_std_g=std)


def module(model, product, *consumables):
    return dict(
        model=model, vendor_id=0xFFF0, product_id=product, serial="SIM-0001", stage="R",
        hw_version="0.1", fw_version="0.1", consumables=list(consumables),
    )  # fmt: skip


def probe_test(raw, at):
    d = abs(fs.halves_difference(raw, P1))
    status = "pass" if d <= fs.HALF_LIMIT else "fail"
    text = "上下两半相差 %.1f %%" % (100 * d) + ("" if status == "pass" else "，管孔里可能有气泡或渣，提起来再放一次")
    return dict(id="p1_halves", status=status, at=at, value=100 * d, limit=100 * fs.HALF_LIMIT, unit="%", text=text)


PROBE = dict(kind="P1", batch="P1-2026W50", uid=SERIAL, calibrated_at=MADE, uses=212)
APPROVED = dict(sample_id="REF-0931", name="紫菜蛋花汤（主厨认可的那份）", kind="approved_portion", approved_by="主厨")


def brine(at, deviation):
    return dict(at=at, part_id=SERIAL, standard_ms_cm=17.6, deviation_pct=deviation, deviation_std_pct=0.5)


def reference(rng, salt, check):
    """早上那份合格的汤：真值 0.93 %。"""
    at = DAY % "09:30:00"
    k = fs.with_brine_check(fs.probe_conductivity(dip(rng, 0.93, 60.0, at, "raw/ref-0931.bin"), P1), check)
    log = [
        dose(DAY % "09:10:00", "scale/0910", "高汤", 970.0, 3.0, nacl=(0.0012, 0.0004)),
        dose(DAY % "09:15:00", "scale/0915", "生抽", 25.0, 0.3, nacl=(0.155, 0.01)),
        dose(DAY % "09:25:00", "scale/0925", "盐", 4.25, 0.05, **salt),
    ]
    books = fs.from_robot_log(log, "nacl", "taste.salt", (997.0, 3.0), at, "scale/0928")
    return k, books, dict(APPROVED, measured_at=at)


def soup(rng, sheet_id, trouble=False):
    """机器人做的一锅：加 5.5 g 盐，前后各测一次。真值 1.07 %，合格的那份 0.93 %。

    trouble：第二次测量时管孔上半被气泡堵了 10 %，标准盐水自检已经三天没做，盐罐也没登记是不是低钠盐。
    """
    salt = dict(nacl=(1.0, 0.0)) if trouble else dict(nacl=(1.0, 0.0), kcl=(0.0, 0.0))
    check = brine("2026-12-19T08:05:00+08:00", -0.4) if trouble else brine(DAY % "08:05:00", -0.4)
    k_ref, books_ref, ref = reference(rng, salt, check)
    t0, t1 = DAY % "11:40:00", DAY % "11:44:00"
    log = [
        dose(DAY % "11:20:00", "scale/1120", "高汤", 970.0, 3.0, nacl=(0.0012, 0.0004)),
        dose(DAY % "11:25:00", "scale/1125", "生抽", 25.0, 0.3, nacl=(0.155, 0.01)),
        weigh(DAY % "11:39:00", "scale/1139", 980.0, 3.0),
        dose(DAY % "11:41:00", "scale/1141", "盐", 5.5, 0.05, **salt),
        dict(kind="heat", at=DAY % "11:30:00", power_w=1200.0, duration_s=540.0, note="小滚"),
        dict(kind="stir", at=DAY % "11:42:00", duration_s=40.0),
    ]
    pot, step = (980.0, 3.0), (5.5, 0.05)
    truth0 = 100 * (970 * 0.0012 + 25 * 0.155) / 980
    truth1 = (980 * truth0 + 550) / 985.5
    r0 = dip(rng, truth0, 63.0, t0, "raw/%s-a.bin" % sheet_id)
    r1 = dip(rng, truth1, 61.5, t1, "raw/%s-b.bin" % sheet_id, 0.10 if trouble else 0.0)
    k0, k1 = fs.probe_conductivity(r0, P1), fs.with_brine_check(fs.probe_conductivity(r1, P1), check)
    before, after = fs.salt_from_step(k0, k1, pot, step, "scale/1139", "scale/1141")
    books = fs.from_robot_log(log, "nacl", "taste.salt", (985.5, 3.0), t1, "scale/1139")
    hours = 4 * 3600  # [假设] 同一支探头、同一天之内的参照还能用
    ratio = fs.fuse([fs.salt_ratio_from_probe(k1, k_ref, hours), fs.compare(books, books_ref, hours)])
    salt_now, before, ratio = (fs.with_salt_type(q, log) for q in (fs.fuse([after, books]), before, ratio))
    warm = fs.Quantity("chemesthesis.temperature", "°C", *r1.values["t"], method="probe_chip", principle="thermal", source="P1", at=t1, raw=(r1.ref,))
    where = dict(taking="ladled", depth_mm=33.0, volume_ml=10.0) if trouble else dict(taking="in_place", depth_mm=90.0)
    return fs.make_sheet(
        sheet_id, DAY % "11:45:00", "simulated", module("RWC-TASTE-P1", 0x0301, PROBE),
        dict(id="POT-1120", name="紫菜蛋花汤", recipe_id="R-017", taken_at=t1, mass_g=985.5, same_portion=True, **where),
        [salt_now, before, k1, warm], [ratio], ref, log, [probe_test(r0, t0), probe_test(r1, t1)],
        [dict(quantity_id="taste.salt", unit="g/100g", max=1.2, source="R-017")], check,
    )  # fmt: skip


def capsule(rng):
    """一碗酸辣汤，用一颗胶囊和一片气味滤头。演示：两处电导核对稀释、鲜用颜色和电流各测一次、低于检出限、测不了、参照过期。

    通道按 docs/capsule_zh.md：糖和核苷酸量电流，谷氨酸颜色加电流，辣椒素量酒精室的电流峰。灵敏度都是编的。"""
    at = DAY % "12:10:00"
    batch = fs.Calibration("C1-2026W48-B3", dict(sensitivity=(42.0, 1.3), km=(6.0, 0.5)), "2027-05-01T00:00:00+08:00", 0.05, 4.0)
    blank = dict(main0=(3040.0, 6.0), side0=(3040.0, 6.0), turbidity=(1.05, 0.03), response=(0.32, 0.013))
    dye = fs.Calibration("C1-2026W48-B3", blank, None, 0.03, 5.0)
    pepper = fs.Calibration("C1-2026W48-B3", dict(sensitivity=(22.0, 1.2)), None, 0.5, 120.0)
    ion = fs.Calibration("C1-2026W48-B3", dict(e0=(412.0, 1.5), slope=(0.97, 0.01)), "2027-05-01T00:00:00+08:00")
    k = (fs.salt_conductivity(0.17, TRUE_BACKGROUND), fs.salt_conductivity(0.17 / 20.6, TRUE_BACKGROUND / 20.6) + 0.55)
    factor = fs.dilution_factor(near(rng, k[0], 0.01), near(rng, k[1], 0.01), (0.55, 0.01), (20.0, 1.7))

    def enzyme(mmol, qid, when, uid):
        cell = mmol / 20.6
        i = 42.7 * cell / (1 + cell / 6.2) + 3.0
        raw = fs.Raw(
            dict(i=near(rng, i, 0.01), i_blank=(3.0 + rng.gauss(0, 0.3), 0.3)), when, "C1", "raw/%s-%s.bin" % (uid, qid.split(".")[1]), part=uid
        )
        return fs.undilute(fs.enzyme_current(raw, batch, as_id=qid), factor, uid)

    def colour(mmol, when, uid):
        side = 3000 * 10**-0.08
        light = dict(main=near(rng, side * 10 ** -(0.32 * mmol / 20.6 + 0.004) + 40, 0.003), side=near(rng, side + 40, 0.003), dark=(40.0, 2.0))
        return fs.undilute(fs.absorbance(fs.Raw(light, when, "C1 颜色", "raw/%s-colour.bin" % uid, part=uid), dye), factor, uid)

    def savoury(mmol, when, uid):
        current = enzyme(mmol, "taste.glutamate", when, uid)
        return fs.fuse([colour(mmol, when, uid), fs.replace(current, source="C1 电流")])

    ref_at = DAY % "11:55:00"
    glucose, inosinate = enzyme(24.0, "taste.glucose", at, "C1-88121"), enzyme(0.3, "taste.inosinate", at, "C1-88121")
    glucose0 = enzyme(23.0, "taste.glucose", ref_at, "C1-88120")
    glutamate, glutamate0 = savoury(19.0, at, "C1-88121"), savoury(12.5, ref_at, "C1-88120")
    acid = fs.ph_electrode(
        fs.Raw(dict(e=(412.0 - 0.97 * 59.6 * 3.9 + rng.gauss(0, 1), 1.0), t=(27.5, 0.3)), at, "C1", "raw/C1-88121-ph.bin", part="C1-88121"), ion
    )
    peak = dict(i_peak=near(rng, 22.0 * 11 + 15, 0.01), i_base=(15.0, 2.0))  # 这里直接当成原汤里的含量，酒精侧 10 倍稀释已算进灵敏度
    hot = fs.peak_current(fs.Raw(peak, at, "C1", "raw/C1-88121-pepper.bin", part="C1-88121"), pepper)
    grams = dict(glu=fs.to_grams(glutamate, fs.MOLAR["glu"])), dict(imp=fs.to_grams(inosinate, fs.MOLAR["imp"]))
    sweet = fs.Quantity("taste.sweetener", "mg/L", at=at, source="C1", method="none", principle="amperometric")
    bitter = fs.Quantity("taste.bitter", "1", at=at, source="C1", method="none", principle="potentiometric")
    smell = fs.gas_against_reference(
        fs.Raw(dict(r_sample=(41.0, 0.5), r_reference=(52.0, 0.6)), at, "G1", "raw/G1-0412.bin", part="G1-0412"),
        fs.Calibration("G1-2026W47", dict(exponent=(0.6, 0.05))),
    )
    stale = fs.compare(smell, fs.replace(smell, at="2026-12-19T12:00:00+08:00", value=1.0), 600)
    kit = [
        dict(kind="C1", batch="C1-2026W48", uid="C1-88121", expires="2027-05-01T00:00:00+08:00", uses=0),
        dict(kind="G1", batch="G1-2026W47", uid="G1-0412", uses=37),
    ]
    fresh = 3600
    return fs.make_sheet(
        "SHEET-0003", DAY % "12:16:00", "simulated", module("RWC-TASTE-R1", 0x0302, *kit),
        dict(id="POT-1155", name="酸辣汤", taken_at=at, taking="ladled", volume_ml=10.0, same_portion=True, note="没有称锅重"),
        [glucose, glutamate, inosinate, fs.umami(*grams), acid, hot, fs.scoville(hot),
         sweet.failed(fs.NOT_MEASURABLE, "酶电极只认糖，代糖测不了"), bitter.failed(fs.NOT_MEASURABLE, "这颗胶囊不测苦")],
        [fs.compare(glucose, glucose0, fresh), fs.compare(glutamate, glutamate0, fresh), stale],
        dict(sample_id="REF-1150", name="酸辣汤（认可的那份）", kind="approved_portion", measured_at=DAY % "11:55:00", approved_by="店长"),
        self_test=[
            dict(id="c1_dilution", status="pass" if factor[3] else "fail", at=at, value=factor[0], limit=None, unit="1", text="稀释" + factor[2]),
            dict(id="g1_leak", status="not_run", at=at, text="这次没有做漏气检查"),
        ],
    )  # fmt: skip


def build():
    return {
        "01-soup-a-bit-salty.json": soup(random.Random(4), "SHEET-0001"),
        "02-probe-in-trouble.json": soup(random.Random(4), "SHEET-0002", trouble=True),
        "03-capsule-with-gaps.json": capsule(random.Random(7)),
    }


def main():
    for name, sheet in build().items():
        with open(os.path.join(HERE, name), "w", encoding="utf-8") as f:
            json.dump(sheet, f, ensure_ascii=False, indent=1, allow_nan=False)
            f.write("\n")
        print("\n== %s  %s" % (name, "；".join(fs.problems(sheet)) or "检查通过"))
        print("给人看：")
        for line in fs.to_human(sheet):
            print("  " + line)
        print("给程序：")
        for key, q in fs.to_program(sheet).items():
            number = "没有数值" if q["value"] is None else "%.4g ± %.2g %s" % (q["value"], q["std"], q["unit"])
            print("  %-34s %-28s %s / %s" % (key, number, q["status"], q["confidence"]))
        print("给 agent（节选）：")
        show = ("quantity_id", "direction", "strength", "confidence", "suggested_actions", "forbidden_actions")
        for finding in fs.to_agent(sheet)["findings"]:
            print("  " + json.dumps({k: finding[k] for k in show}, ensure_ascii=False))


if __name__ == "__main__":
    main()
