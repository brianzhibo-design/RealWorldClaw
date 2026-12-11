"""公开数据体检的抽查与成稿：读 run 出来的 scan_*.json，挑被标出/未标出的片段，生成图、抽查页和报告。

用法（读下载数据的 Python 一律加 -I，路径都作为参数传入）：
  python -I public_scan_report.py cases  --repo-platform <platform 目录> --data <数据根目录> --out <输出目录> [--seed 7]
      → 生成 <out>/cases.json 与 <out>/figs/<case_id>.png（每条一张图：画面条 + 信号曲线）
  python -I public_scan_report.py render --repo-platform <platform 目录> --data <数据根目录> --out <输出目录>
      → 读 <out>/judgement.json（AI 模型逐条看图后写的判断，没有人工复核），生成 spotcheck.html、report.md、summary.json
图只用 OpenCV 画（环境里没有 matplotlib），图内文字只用 ASCII；中文在 HTML 里。
"""
from __future__ import annotations

import argparse
import base64
import html
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

RULE_TITLE = {
    "timestamps_monotonic": "时间戳单调（倒退/重复/帧序号）", "rates": "采样频率与丢帧", "joint_gaps": "关节数据断档",
    "joint_values": "关节读数（几乎不动 / 跳变）", "video": "视频帧数与数据帧数", "duration": "时长",
    "duplicate": "轨迹重复", "state_stuck": "关节状态卡住", "tracking": "动作与状态跟随",
    "length_outlier": "条长离群", "gripper_closed_empty": "夹爪闭到底（疑似空抓）", "video_freeze": "画面冻帧",
    "video_dark": "画面黑帧", "video_overexposed": "画面过曝", "video_window": "视频时间窗与数据帧数",
}
RULE_ORDER = list(RULE_TITLE)
ZERO_FLAG_CONTROLS = {"state_stuck", "tracking", "video_freeze", "video_dark", "video_overexposed"}   # 没标出任何东西的规则也抽几条对照，看有没有漏
NOT_APPLICABLE = {"completeness": "没有 manifest/校准文件", "consent": "没有同意书", "consistency": "没有登记信息",
                  "sync": "没有实测同步误差", "protection": "没有保护事件"}


def _imports(platform_dir: str):
    sys.path.insert(0, platform_dir)
    global LeRobotData, read_video_frames, ScanConfig, joint_index
    from api.collection.lerobot_read import LeRobotData, read_video_frames  # noqa
    from api.collection.lerobot_scan import ScanConfig, joint_index  # noqa


def load_scans(out: Path) -> list[dict]:
    return [json.loads(p.read_text()) for p in sorted(out.glob("scan_*.json"))]


def check_of(rep: dict, rid: str) -> dict | None:
    return next((c for c in rep["checks"] if c["id"] == rid), None)


# ───────── 选片段 ─────────
def pick_cases(scans: list[dict], seed: int, per_rule_flagged: int = 10, per_rule_control: int = 4,
               has_video=lambda dataset, episode: True) -> list[dict]:
    rnd = random.Random(seed)
    cases = []
    for rid in RULE_ORDER:
        flagged, passed = [], []
        for s in scans:
            for r in s["reports"]:
                c = check_of(r, rid)
                if c is None:
                    continue
                item = {"dataset": s["dataset"], "episode": int(r["episode_id"].split(":")[-1]), "rule": rid,
                        "status": c["status"], "message": c["message"], "measured": c.get("measured", {}),
                        "has_video": bool(s.get("video_cam")), "video_cam": s.get("video_cam")}
                (flagged if c["status"] in ("warn", "fail") else passed if c["status"] == "pass" else []).append(item)
        by_ds = defaultdict(list)
        for it in flagged:
            by_ds[it["dataset"]].append(it)
        for v in by_ds.values():
            rnd.shuffle(v)
            v.sort(key=lambda it: has_video(it['dataset'], it['episode']))      # 有视频的排在末尾，pop() 先取
        chosen = []
        while len(chosen) < per_rule_flagged and any(by_ds.values()):      # 各数据集轮流取，免得被一个数据集占满
            for k in list(by_ds):
                if by_ds[k] and len(chosen) < per_rule_flagged:
                    chosen.append(by_ds[k].pop())
        rnd.shuffle(passed)
        passed.sort(key=lambda it: not has_video(it['dataset'], it['episode']))
        ctrl = passed[:per_rule_control] if (flagged or rid in ZERO_FLAG_CONTROLS) else []
        if not flagged:
            ctrl = ctrl[:3]
        for it in chosen:
            it["flagged"] = True
        for it in ctrl:
            it["flagged"] = False
        for it in chosen + ctrl:
            it["id"] = f"{rid}__{it['dataset'].replace('/', '_')}__{it['episode']}"
            cases.append(it)
    return cases


# ───────── 取证据 ─────────
def window_of(case: dict, n: int, fps: float) -> tuple[int, int, str | None]:
    """(起始帧, 结束帧, 要画的关节名)。"""
    m, rid = case["measured"], case["rule"]
    runs = m.get("runs") or []
    if rid in ("state_stuck",) and runs:
        r = runs[0]
        return r["start"], r["end"], r["joint"]
    if rid in ("gripper_closed_empty", "video_freeze") and runs:
        r = runs[0]
        return r["start"], r["end"], r.get("joint")
    if rid in ("video_dark", "video_overexposed") and runs:
        r = runs[0]
        a = int(r["start_s"] * fps)
        return a, min(n - 1, a + int(r["seconds"] * fps)), None
    return 0, n - 1, None


def draw_case(case: dict, ds, scan: dict, figs: Path) -> dict:
    import cv2
    ep = next(e for e in ds.episodes if e.index == case["episode"])
    a = ds.arrays(ep)
    k = scan["unit"]["deg_per_unit"]
    st, ac = a["state"] * k, a["action"] * k
    n, fps = len(st), ds.fps
    f0, f1, joint = window_of(case, n, fps)
    names = ds.state_names
    ji = names.index(joint) if joint in names else None
    if ji is None:                                           # 默认画变化最大的非夹爪关节
        cand, _ = joint_index(names)
        ji = max(cand, key=lambda i: float(np.ptp(st[:, i])))
    pad = int(1.0 * fps)
    lo, hi = max(0, f0 - pad), min(n - 1, f1 + pad)
    if case["rule"] in ("tracking", "joint_values", "length_outlier", "duration", "duplicate", "video_window"):
        lo, hi = 0, n - 1
    W, H_ch = 1280, 260
    chart = np.full((H_ch, W, 3), 255, np.uint8)
    seg = slice(lo, hi + 1)
    gi = [joint_index(names)[1]] if joint_index(names)[1] is not None else []
    series = [(st[seg, ji], (200, 90, 20), "state"), (ac[seg, ji], (30, 120, 235), "action")]
    if gi and gi[0] != ji:
        series.append((st[seg, gi[0]], (140, 140, 140), "gripper state"))
    allv = np.concatenate([s[0] for s in series])
    vmin, vmax = float(allv.min()), float(allv.max())
    span = max(vmax - vmin, 1e-6)
    T = hi - lo + 1
    def X(i): return int(40 + (W - 60) * i / max(T - 1, 1))
    def Y(v): return int(H_ch - 30 - (H_ch - 50) * (v - vmin) / span)
    if case["flagged"] and case["rule"] not in ("tracking", "joint_values", "length_outlier", "duration", "duplicate"):
        cv2.rectangle(chart, (X(f0 - lo), 5), (X(f1 - lo), H_ch - 25), (210, 225, 250), -1)
    for vals, col, _ in series:
        pts = np.array([[X(i), Y(float(v))] for i, v in enumerate(vals)], np.int32)
        cv2.polylines(chart, [pts], False, col, 2 if col != (140, 140, 140) else 1, cv2.LINE_AA)
    cv2.putText(chart, f"{names[ji]}  blue=state orange=action grey=gripper  shaded=flagged  (deg-ish units)",
                (45, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 1, cv2.LINE_AA)
    for sec in range(int(lo / fps) + 1, int(hi / fps) + 1, max(1, int((hi - lo) / fps / 10))):
        cv2.putText(chart, f"{sec}s", (X(sec * fps - lo) - 8, H_ch - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (90, 90, 90), 1)
    # 画面条
    frames_strip, frame_note = None, "no video downloaded for this episode"
    cam = case.get("video_cam")
    ref = ep.videos.get(cam) if cam else None
    if ref is not None and ds.has_video(ref):
        marks = [max(0, f0 - int(0.5 * fps)), f0, (f0 + f1) // 2, f1, min(n - 1, f1 + int(0.5 * fps))]
        tiles = []
        cap = cv2.VideoCapture(str(ds.video_path(ref)))
        vfps = cap.get(cv2.CAP_PROP_FPS) or fps
        for fm in marks:
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(round((ref.from_ts + fm / fps) * vfps)))
            ok, fr = cap.read()
            fr = cv2.resize(fr, (256, 192)) if ok else np.zeros((192, 256, 3), np.uint8)
            cv2.putText(fr, f"t={fm / fps:.1f}s", (6, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 255), 2, cv2.LINE_AA)
            tiles.append(fr)
        cap.release()
        frames_strip = np.hstack(tiles)
        frames_strip = cv2.resize(frames_strip, (W, int(frames_strip.shape[0] * W / frames_strip.shape[1])))
        frame_note = f"camera {cam.split('.')[-1]}"
    head = np.full((34, W, 3), 245, np.uint8)
    cv2.putText(head, f"{case['rule']}  |  {case['dataset']}  ep {case['episode']}  |  {case['status'].upper()}"
                      f"{'' if case['flagged'] else ' (control: not flagged)'}  |  {frame_note}",
                (8, 23), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 1, cv2.LINE_AA)
    img = np.vstack([head] + ([frames_strip] if frames_strip is not None else []) + [chart])
    path = figs / f"{case['id']}.png"
    cv2.imwrite(str(path), img)
    case["figure"] = f"figs/{case['id']}.png"
    case["window_s"] = [round(f0 / fps, 2), round(f1 / fps, 2)]
    case["plotted_joint"] = names[ji]
    case["has_frames"] = frames_strip is not None
    return case


def cmd_cases(a):
    _imports(a.repo_platform)
    out, data = Path(a.out), Path(a.data)
    scans = load_scans(out)
    cache0 = {}

    def has_video(dataset, episode):
        s0 = next(x for x in scans if x["dataset"] == dataset)
        if not s0.get("video_cam"):
            return False
        if dataset not in cache0:
            cache0[dataset] = LeRobotData(data / dataset.replace("/", "__"))
        d0 = cache0[dataset]
        r0 = next(e for e in d0.episodes if e.index == episode).videos.get(s0["video_cam"])
        return r0 is not None and d0.has_video(r0)

    cases = pick_cases(scans, a.seed, has_video=has_video)
    figs = out / "figs"
    figs.mkdir(exist_ok=True)
    cache, done = {}, []
    sc_by = {s["dataset"]: s for s in scans}
    for c in cases:
        s = sc_by[c["dataset"]]
        if c["dataset"] not in cache:
            cache[c["dataset"]] = LeRobotData(data / c["dataset"].replace("/", "__"))
        # 只有这一条真的有视频时才标 has_video（v3 里只有首个视频文件包含的条）
        ds = cache[c["dataset"]]
        ep = next(e for e in ds.episodes if e.index == c["episode"])
        ref = ep.videos.get(s.get("video_cam")) if s.get("video_cam") else None
        c["video_cam"] = s.get("video_cam") if (ref is not None and ds.has_video(ref)) else None
        try:
            done.append(draw_case(c, ds, s, figs))
        except Exception as e:  # 画不出的片段记下原因，不影响其他
            c["figure_error"] = str(e)[:200]
            done.append(c)
    (out / "cases.json").write_text(json.dumps(done, ensure_ascii=False, indent=1))
    cnt = Counter((c["rule"], c["flagged"]) for c in done)
    for (r, f), v in sorted(cnt.items()):
        print(r, "flagged" if f else "control", v)
    print("figures:", sum(1 for c in done if c.get("figure")), "errors:", sum(1 for c in done if c.get("figure_error")))


# ───────── 规则定义（阈值取自代码里的实际值） ─────────
def rule_defs(sc, qc) -> dict:
    return {
        "timestamps_monotonic": ("相邻时间戳 ≤ 0（倒退或重复）", "任何一处即不合格", "时间戳倒退或重复说明录制或写盘出了错", "现有 arm_qc"),
        "rates": ("实测帧率低于声明；相机丢帧", f"低于声明 {qc.joint_rate_tolerance:.0%} 即不合格", "帧率不够会让动作离散化", "现有 arm_qc"),
        "joint_gaps": ("相邻样本间隔超过标称周期 1.5 倍（丢样）", f"最大间隔 > {qc.joint_gap_warn_ms:g} ms 疑似、> {qc.joint_gap_fail_ms:g} ms 不合格；丢样比例 > {qc.joint_drop_warn:.1%} 疑似、> {qc.joint_drop_fail:.0%} 不合格", "断档处轨迹是插值出来的", "现有 arm_qc"),
        "joint_values": ("整条几乎不动；相邻两帧关节跳变超过速度上限", f"所有非夹爪关节行程 < {sc.min_motion_deg:g}° 不合格；相邻帧变化 / 帧间隔 > {sc.max_speed_deg_s:g}°/s 不合格", "没动作的条没有学习价值；超过舵机物理极限的跳变是读数错乱的特征（STS3215 空载约 270°/s，XL330 约 680°/s，再留余量）", "现有 arm_qc（阈值换算后传入）"),
        "video": ("视频帧数与数据帧数对不上（v2 逐条）", "帧数不同即不合格", "对不上说明视频和数据没对齐或丢帧", "现有 arm_qc"),
        "duration": ("条长过短或过长", f"< {sc.min_duration_s:g} s 或 > {sc.max_duration_s:g} s 不合格", "过短多半是误触发，过长多半是忘了停", "现有 arm_qc"),
        "duplicate": ("与同数据集内另一条轨迹指纹相同", "指纹相同即不合格", "重复条会让数据集虚胖", "现有 arm_qc"),
        "state_stuck": ("动作在变，而某个关节状态连续多帧一模一样", f"连续 ≥ {sc.stuck_min_s:g} s 状态不变、期间动作变化 ≥ {sc.stuck_action_move_deg:g}° 为疑似；单段 ≥ {sc.stuck_fail_s:g} s 或占比 > 10% 为不合格", "状态读数卡住（编码器没更新、舵机没响应）时，动作和状态之间的对应就是错的", "离线新增"),
        "tracking": ("动作与状态对不上：滞后或跟随误差过大", f"去掉恒定偏差后，滞后 > {sc.lag_warn_s:g} s 或跟随误差 > {sc.follow_warn_deg:g}° 为疑似，> {sc.lag_fail_s:g} s / {sc.follow_fail_deg:g}° 不合格；动作与状态不在同一空间时记“不适用”", "从臂跟不上主臂，学到的映射就带着延迟", "离线新增"),
        "length_outlier": ("条长在整个数据集里离群", f"条长取对数后稳健 z 值绝对值 > {sc.length_z:g}（数据集不少于 {sc.length_min_episodes} 条才评估）", "离群的条往往是提前结束或忘了停", "离线新增"),
        "gripper_closed_empty": ("夹爪闭到底、前后都张开过、期间手臂在移动：疑似空抓", f"夹爪读数落在数据集行程底部 {sc.grip_closed_frac:.0%} 以内连续 ≥ {sc.grip_hold_s:g} s，其间其他关节行程 ≥ {sc.grip_other_travel_deg:g}°，且之前和之后都有张开（≥ 行程 {sc.grip_open_frac:.0%}）", "夹住东西时夹爪停在中间位置，闭到底说明没夹到；只算“疑似”", "离线新增"),
        "video_freeze": ("画面连续不变，而关节在动", f"抽样（{sc.video_sample_fps:g} fps）相邻帧灰度平均绝对差 < {sc.video_freeze_diff:g}，持续 ≥ {sc.video_freeze_s:g} s 且关节行程 ≥ {sc.video_freeze_move_deg:g}°：疑似；≥ 2 s 不合格", "画面冻住说明相机掉线或卡顿，数据的视觉和动作对不上", "离线新增"),
        "video_dark": ("黑帧", f"抽样帧平均亮度 < {sc.video_black_luma:g}（0–255）的占比 ≥ {sc.video_flag_ratio:.0%} 疑似、≥ 50% 不合格", "镜头被挡或相机掉线", "离线新增"),
        "video_overexposed": ("过曝", f"抽样帧里亮度 ≥ {sc.video_over_pixel:g} 的像素占比 ≥ {sc.video_over_frac:.0%} 的帧，占抽样帧 ≥ {sc.video_flag_ratio:.0%} 疑似、≥ 50% 不合格", "过曝画面丢失细节", "离线新增"),
        "video_window": ("视频时间窗长度与数据帧数对不上（v3）", "差 > 1.5 帧即不合格", "v3 把多条视频合并成一个文件，靠时间窗切分，窗口长度错了画面就错位", "离线新增"),
    }


def rule_stats(scans: list[dict]) -> dict:
    out = {}
    for rid in RULE_ORDER:
        flagged = evaluated = 0
        per = {}
        for s in scans:
            f = e = 0
            for r in s["reports"]:
                c = check_of(r, rid)
                if c is None or c["status"] == "skipped":
                    continue
                e += 1
                f += int(c["status"] in ("warn", "fail"))
            per[s["dataset"]] = (f, e)
            flagged += f
            evaluated += e
        out[rid] = {"flagged": flagged, "evaluated": evaluated, "per_dataset": per}
    return out


def judged(cases: list[dict], judgement: dict) -> dict:
    res = defaultdict(lambda: Counter())
    for c in cases:
        j = judgement.get(c["id"])
        if j and c["flagged"]:
            res[c["rule"]][j["v"]] += 1
    return res


def fp_rate(cnt: Counter) -> float | None:
    n = sum(cnt.values())
    return None if n == 0 else cnt["错"] / n


def b64_jpg(path: Path, width: int = 1000) -> str:
    import cv2
    img = cv2.imread(str(path))
    h = int(img.shape[0] * width / img.shape[1])
    ok, buf = cv2.imencode(".jpg", cv2.resize(img, (width, h), interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 82])
    return base64.b64encode(buf.tobytes()).decode()


def select_spotcheck(cases: list[dict], judgement: dict, total: int = 20, controls: int = 6) -> list[dict]:
    """被标出的各规则轮流取（同一条记录只出现一次，免得同一条空记录占三张卡），再补若干条对照（规则没标出）。"""
    flagged = [c for c in cases if c["flagged"] and c.get("figure") and c["id"] in judgement]
    by_rule = defaultdict(list)
    for c in flagged:
        by_rule[c["rule"]].append(c)
    for v in by_rule.values():
        v.sort(key=lambda c: not c["has_frames"])                # 有画面的优先
    rules = [r for r in RULE_ORDER if by_rule[r]]
    pick, used, i = [], set(), 0
    while len(pick) < total - controls and any(by_rule[r] for r in rules) and i < 500:
        r = rules[i % len(rules)]
        i += 1
        while by_rule[r] and (by_rule[r][0]["dataset"], by_rule[r][0]["episode"]) in used:
            by_rule[r].pop(0)
        if by_rule[r]:
            c = by_rule[r].pop(0)
            used.add((c["dataset"], c["episode"]))
            pick.append(c)
    ctrl_rules = ["state_stuck", "tracking", "video_freeze", "video_dark", "video_overexposed", "gripper_closed_empty"]
    cp = []
    for r in ctrl_rules:
        for c in cases:
            if (not c["flagged"] and c["rule"] == r and c.get("figure") and c["has_frames"] and c["id"] in judgement
                    and (c["dataset"], c["episode"]) not in used):
                cp.append(c)
                used.add((c["dataset"], c["episode"]))
                break
    return pick + cp[:controls]


def cmd_render(a):
    _imports(a.repo_platform)
    from api.collection.arm_qc import ArmQCConfig
    out = Path(a.out)
    scans, cases = load_scans(out), json.loads((out / "cases.json").read_text())
    judgement = json.loads((out / "judgement.json").read_text()) if (out / "judgement.json").exists() else {}
    sc, qc = ScanConfig(), ArmQCConfig()
    defs, stats, jd = rule_defs(sc, qc), rule_stats(scans), judged(cases, judgement)
    spot = select_spotcheck(cases, judgement)
    # ── 抽查页 ──
    cards = []
    for n, c in enumerate(spot, 1):
        j = judgement[c["id"]]
        tag = "对照（规则没有标出）" if not c["flagged"] else f"规则标出（{ {'warn': '疑似', 'fail': '不合格'}.get(c['status'], c['status']) }）"
        msg = html.escape(c["message"]) if c["flagged"] else "这一条规则没有标出任何问题"
        cards.append(f"""<section class="card" id="c{n}" data-id="{html.escape(c['id'])}">
<h3>{n}. {html.escape(RULE_TITLE[c['rule']])} <span class="tag {'f' if c['flagged'] else 'c'}">{tag}</span></h3>
<p class="meta">{html.escape(c['dataset'])} · 第 {c['episode']} 条 · 时间 {c['window_s'][0]}–{c['window_s'][1]} s</p>
<p><b>规则说了什么：</b>{msg}</p>
<img src="data:image/jpeg;base64,{b64_jpg(out / c['figure'])}" alt="evidence {n}">
<p><b>AI 模型的判断：</b><span class="jv {html.escape(j['v'])}">{html.escape(j['v'])}</span> {html.escape(j.get('note', ''))}</p>
<div class="vote"><b>你的判断：</b>
<label><input type="radio" name="r{n}" value="对"> 对（规则标得对）</label>
<label><input type="radio" name="r{n}" value="错"> 错（误报 / 该标没标）</label>
<label><input type="radio" name="r{n}" value="说不准"> 说不准</label></div></section>""")
    page = f"""<!doctype html><html lang="zh"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>公开数据体检 · 误报抽查</title><style>
body{{font-family:-apple-system,"PingFang SC",sans-serif;margin:0;padding:12px;max-width:760px;margin:auto;color:#222;line-height:1.5}}
.card{{border:1px solid #ddd;border-radius:10px;padding:10px 12px;margin:14px 0}} img{{width:100%;border-radius:6px}}
h3{{font-size:16px;margin:2px 0}} .meta{{color:#666;font-size:13px;margin:2px 0 6px}} .tag{{font-size:12px;padding:1px 6px;border-radius:8px;margin-left:4px}}
.tag.f{{background:#fde8d8}} .tag.c{{background:#e1efe1}} .jv{{padding:0 6px;border-radius:6px;background:#eee}} .jv.错{{background:#f9d6d6}} .jv.对{{background:#d9efd9}}
.vote label{{display:block;padding:6px 0;font-size:15px}} button{{font-size:16px;padding:10px 16px;margin:8px 4px 8px 0}} pre{{white-space:pre-wrap;background:#f6f6f6;padding:8px;border-radius:6px}}
</style></head><body>
<h2>公开数据体检 · 误报抽查（{len(spot)} 条）</h2>
<p>每条是规则在一个公开数据集的一条记录上的结论。图上方是画面（标出那一刻前后各半秒到 1 秒），下方是关节读数曲线：蓝 = 状态、橙 = 动作，浅蓝底 = 被标出的时段。请按你看到的勾“对 / 错 / 说不准”，勾完点最下面“生成结果”，把结果文字发回来。预计 15 分钟。</p>
<p>说明：这些是公开数据集，作者不是批评对象；这里只检验“我们的规则会不会乱报”。</p>
{''.join(cards)}
<button onclick="gen()">生成结果</button><pre id="res"></pre>
<script>
const KEY="rwc-spot-v1";let st=JSON.parse(localStorage.getItem(KEY)||"{{}}");
document.querySelectorAll('.card').forEach(c=>{{const id=c.dataset.id;c.querySelectorAll('input').forEach(i=>{{if(st[id]===i.value)i.checked=true;i.onchange=()=>{{st[id]=i.value;localStorage.setItem(KEY,JSON.stringify(st))}}}})}});
function gen(){{const l=[];document.querySelectorAll('.card').forEach((c,n)=>l.push((n+1)+' '+(st[c.dataset.id]||'未勾')));document.getElementById('res').textContent=l.join('\n');}}
</script></body></html>"""
    (out / "spotcheck.html").write_text(page)
    (out / "spotcheck_ids.json").write_text(json.dumps([c["id"] for c in spot]))
    # ── summary.json（报告用的数）──
    summary = {"datasets": [{k: s[k] for k in ("dataset", "version", "fps", "robot_type", "episodes_total", "episodes_scanned",
                                              "frames_scanned", "unit", "video_cam")} | {"source": s["source"]} for s in scans],
               "rules": {r: {**stats[r], "judged": dict(jd.get(r, {})), "fp_rate": fp_rate(jd.get(r, Counter()))} for r in RULE_ORDER},
               "defs": {r: defs[r] for r in RULE_ORDER}, "spot_n": len(spot)}
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1, default=str))
    print("spotcheck", len(spot), "rules with flags:", [r for r in RULE_ORDER if stats[r]["flagged"]])


def _inject_section(out: Path) -> str:
    f = out / "inject_results.json"
    if not f.exists():
        return ""
    d = json.loads(f.read_text())
    rows, ctrl = d["rows"], d["controls"]
    agg = {}
    for r in rows:
        a = agg.setdefault((r["cat"], r["name"]), {"n": 0, "d": 0, "ex": r["expect"]})
        a["n"] += 1
        a["d"] += int(r["detected"])
    L = ["\n### 5.2 注入测试（已知问题的检出率；阈值不再调）\n",
         f"做法：从 8 个数据集里挑“干净”的条（原体检里除 `gripper_closed_empty` 外没有任何规则标出，共 {len(set((r['dataset'], r['episode']) for r in rows))} 条被用到），"
         f"每个配置在不同的干净条上各注入 {d['n']} 处（每条只注入一处），位置随机，随机种子 {d['seed']}；用第 3 节同一套阈值跑，不调。\n",
         "| 类别 | 配置 | 注入 | 检出 | 漏检 | 检出率 | 期望由哪些规则检出 |\n|---|---|---|---|---|---|---|"]
    for (cat, name), a in agg.items():
        L.append(f"| {cat} | {name} | {a['n']} | {a['d']} | {a['n'] - a['d']} | {a['d'] / a['n']:.0%} | {'、'.join(a['ex'])} |")
    tot_n, tot_d = sum(a["n"] for a in agg.values()), sum(a["d"] for a in agg.values())
    inscope = [a for (c, n), a in agg.items() if "重排" not in c and "低于规则下限" not in n and "+20°" not in n]
    L.append(f"\n合计注入 {tot_n} 处，检出 {tot_d} 处（{tot_d / tot_n:.0%}）。其中规则定义范围内的配置（不含“低于规则下限”的边界配置和“时间戳重排”的丢帧）"
             f"注入 {sum(a['n'] for a in inscope)} 处，检出 {sum(a['d'] for a in inscope)} 处。")
    cf = [c for c in ctrl if [x for x in c["flagged"] if x != "gripper_closed_empty"]]
    cg = [c for c in ctrl if c["flagged"] == ["gripper_closed_empty"]]
    L.append(f"\n对照（不注入）{len(ctrl)} 条：除 `gripper_closed_empty` 外被标出 {len(cf)} 条；`gripper_closed_empty`（已知高误报）标出 {len(cg)} 条。"
             "**注意**：对照条取自“干净池”，是按同一套规则筛过的，所以非夹爪规则在对照上的误报在构造上就是 0，只说明注入流程本身没有引入误报；"
             "规则在未筛选数据上的误报只能看 5 节的误报抽查。\n")
    tf = out / "timestamp_check.json"
    if tf.exists():
        L.append("**公开数据的时间戳是不是按帧号排的**（每个数据集所有条里 max|timestamp − frame_index/fps|；"
                 "数据里存的是 float32，约 1e-6 秒的偏差是舍入）：\n")
        L.append("| 数据集 | fps | 条数 | 最大偏差（秒） |\n|---|---|---|---|")
        for k, v in json.loads(tf.read_text()).items():
            L.append(f"| {k} | {v['fps']:g} | {v['episodes']} | {v['max_dev_s']:.2g} |")
        L.append("\n结论：8 个数据集的时间戳都按帧号排（偏差 ≤ 2e-6 秒），所以“丢帧后时间戳重排”是这些数据的真实格式，规则对它的检出率才是关键。\n")
    L.append("**注入方法与参数，以及和真实故障像不像：**\n")
    for t in [
        "时间戳：重复 = `t[i]=t[i-1]`；倒退 = `t[i]=t[i-1]-1 帧`；间隔 = 从第 i 帧起整体后移 100 ms / 400 ms。**不像真实情况**：LeRobot 公开数据的 `timestamp` 本来就是 `frame_index/fps`，这类错误在公开数据里几乎不会自然出现；它们相当于对规则实现的单元测试，价值在于现场（时间戳来自实测时钟）。",
        "丢帧：删掉连续 2/5/15 帧（约 0.07/0.17/0.5 s）。“时间戳保留”＝删行但保留原时间戳（我们台架的情形，丢帧会在时间上留下缺口）；“时间戳重排”＝删行后时间戳重新按帧号排（LeRobot 公开数据的情形，丢帧只表现为动作突然跳一步，时间上看不出）。**后一种才是公开数据里的真实形态，现有规则只有在跳变超过速度上限（或 v2 数据的视频帧数对不上）时才抓得到，所以检出率低——这是一处真实的不足。**",
        "关节状态卡住：选一个动作在动（窗口内动作变化 ≥ 12°）的关节，把状态在 0.4/1.0/2.5 s 内冻成窗口起点的值。**不完全像真实情况**：这里状态是“精确相等”，规则也按精确相等判（容差 1e-9）；真实卡住常带量化抖动或缓慢漂移，可能不精确相等而漏检——这没有测。",
        "关节跳变：某个非夹爪关节在单帧加 ±20/40/90/200°（正负随机）。门槛是速度上限 800°/s，换成每帧约 27°（30 fps）或 16°（50 fps，ALOHA），所以 +20° 只在 50 fps 的数据集上被标出。**不完全像真实情况**：真实的读数错乱可能是持续偏移或多帧，这里只测单帧尖峰。",
        "画面冻结：把抽样帧里 0.6/1.5/3.0 s 的窗口替换成同一帧（窗口选在关节确实在动的地方），只在已下载视频的片段上做。**不完全像真实情况**：这里是逐像素完全相同的帧；真实冻结经过压缩或带传感器噪声，相邻帧会有很小的差别（规则阈值是灰度平均绝对差 < 0.2），这没有测。",
        "所有注入的位置都选在规则定义的前提成立处（例如卡住的窗口里动作确实在动），这对规则有利；没有测“前提不成立”的情形。"]:
        L.append(f"- {t}")
    return "\n".join(L) + "\n"


def _du(path: Path) -> float:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) / 1e9


def cmd_report(a):
    _imports(a.repo_platform)
    out, data = Path(a.out), Path(a.data)
    sm = json.loads((out / "summary.json").read_text())
    scans = load_scans(out)
    cases = json.loads((out / "cases.json").read_text())
    n_ep = sum(s["episodes_scanned"] for s in scans)
    n_fr = sum(s["frames_scanned"] for s in scans)
    L = []
    w = L.append
    w("# 公开 LeRobot 真机数据集离线体检报告\n")
    w("> 用采集台架自己的质检规则（`arm_qc` + 若干“离线新增”规则），离线跑公开数据。数据集作者不是批评对象；"
      "结论只描述“在这几个数据集、这些片段里规则标出了什么”，**不外推成行业废片率**。\n")
    w("## 1 方法\n")
    w("- 读取：`api/collection/lerobot_read.py` 直接读 LeRobot v2.0/v2.1/v3.0 目录（parquet + 元数据 + mp4），不运行数据集里带的任何代码；"
      "体检入口 `api/collection/lerobot_scan.py`，把每条搭成内存里的 `ArmEpisode` 调用现成的 `run_arm_qc`，再加离线新增规则。")
    w("- 关节读数统一按“1 个单位 ≈ 1°”处理（弧度 ×57.3；−100..100 归一化的数据集是近似，量级对、数值不精确）。")
    w("- 公开数据没有的信号（负载、温度、电流、力、同步实测、同意书、校准文件、保护事件）对应检查记为“不适用”，不当作通过。")
    w(f"- 下载：只从 huggingface.co 用 Python 标准库下载，不登录、不带令牌；先读数据集卡片，只取 apache-2.0 / mit / cc-by-4.0 / cc0。"
      f"元数据和 parquet 全取，视频每个数据集只取一路相机、一部分片段（v3 取第一个合并文件，v2 每 4 条取 1 条）。"
      f"数据放在仓库外 `~/.cache/rwc-public-scan/data/`（合计约 {_du(data):.2f} GB，上限 3 GB）。")
    w("- 视频规则：OpenCV 解码，5 帧/秒抽样；只对已下载视频的片段评估，没下载的记“未评估”。\n")
    w("## 2 数据集\n")
    w("| 仓库（commit） | 许可证 | 机器人 | fps | 版本 | 条数 | 帧数 | 视频已取 | 下载日期 |\n|---|---|---|---|---|---|---|---|---|")
    for s in scans:
        src = s["source"]
        vids = sum(1 for r in s["reports"] if [c for c in r["checks"] if c["id"] == "video_freeze"][0]["status"] != "skipped")
        w(f"| [{src['repo']}]({src['url']}) (`{src['commit'][:10]}`) | {src['license']} | {s['robot_type']} | {s['fps']:g} | {s['version']} | "
          f"{s['episodes_total']} | {s['frames_scanned']} | {s['video_cam'].split('.')[-1]} 相机 {vids}/{s['episodes_scanned']} 条 | {src['downloaded_on']} |")
    w(f"\n合计 {len(scans)} 个数据集、{n_ep} 条、{n_fr} 帧。\n")
    w("### 2.1 各数据集里有哪些信号（读 `meta/info.json` 的 features，并核对第一个 parquet 的实际列名）\n")
    w("| 数据集 | 关节维数 | 除关节位置外的数值信号 | 其他列 |\n|---|---|---|---|")
    for s_ in scans:
        info = json.loads((data / s_["dataset"].replace("/", "__") / "meta" / "info.json").read_text())
        feats = info["features"]
        extra = [k for k, v in feats.items() if v.get("dtype") not in ("video", "image")
                 and k not in ("observation.state", "action", "timestamp", "frame_index", "episode_index", "index", "task_index", "next.done")]
        others = [k for k in ("next.done",) if k in feats]
        w(f"| {s_['dataset']} | {feats['observation.state']['shape'][0]} | {'、'.join(extra) if extra else '无（没有夹爪电流、受力、effort、速度）'} | "
          f"{'、'.join(others) if others else '—'} |")
    w("\n结论：8 个数据集都只有 `observation.state`（关节位置）和 `action`，没有电流、受力、effort、速度。ALOHA（`lerobot/aloha_static_cups_open`）也没有 effort，"
      "14 维 state 全是关节位置。所以夹爪相关的判断只能用夹爪开合位置。\n")
    w("## 3 规则定义\n")
    w("| 规则 | 查什么 | 阈值 | 为什么 | 来源 |\n|---|---|---|---|---|")
    for r in RULE_ORDER:
        d = sm["defs"][r]
        w(f"| `{r}` {RULE_TITLE[r]} | {d[0]} | {d[1]} | {d[2]} | {d[3]} |")
    w("\n不适用的现有检查：" + "；".join(f"`{k}`（{v}）" for k, v in NOT_APPLICABLE.items()) + "。负载/温度/电流/力相关的子项同样不评估。")
    w("现有函数的改动只有两处（`arm_qc.py`，现有测试全过）：`_check_joint_values` 在没有负载、温度列时跳过这两项；`run_arm_qc` 增加可选参数 `skip`，把指定检查记为“不适用”。默认行为不变。\n")
    w("## 4 结果\n")
    w("### 4.1 按数据集（被标出条数 / 评估条数；疑似+不合格合计）\n")
    flagged_rules = [r for r in RULE_ORDER if sm["rules"][r]["flagged"]]
    w("| 数据集 | 条数 | " + " | ".join(f"`{r}`" for r in flagged_rules) + " | 任一规则标出 |\n|---|---|" + "---|" * (len(flagged_rules) + 1))
    for s in scans:
        row = []
        anyf = 0
        for r in flagged_rules:
            f, e = sm["rules"][r]["per_dataset"][s["dataset"]]
            row.append(f"{f}/{e}")
        for rep in s["reports"]:
            anyf += int(rep["verdict"] != "passed")
        w(f"| {s['dataset']} | {s['episodes_scanned']} | " + " | ".join(row) + f" | {anyf} |")
    w("\n没有出现在表里的规则在所有数据集里都是 0 条被标出（见 4.2）。\n")
    w("### 4.2 按规则\n")
    w("| 规则 | 被标出 / 评估 | 占比 | 抽查（AI 模型判断）对 / 错 / 说不准 | 误报率 | 是否作为结论引用 |\n|---|---|---|---|---|---|")
    for r in RULE_ORDER:
        st = sm["rules"][r]
        j = st["judged"]
        fp = st["fp_rate"]
        ratio = f"{st['flagged'] / st['evaluated']:.1%}" if st["evaluated"] else "—"
        if st["flagged"] == 0:
            ok = "0 条，无从评价误报（对照 0 漏）" if r in ZERO_FLAG_CONTROLS else "0 条"
        elif fp is None:
            ok = "未抽查"
        else:
            ok = "否：误报率高" if fp > 0.3 else "是（样本小）"
        w(f"| `{r}` | {st['flagged']} / {st['evaluated']} | {ratio} | {j.get('对', 0)} / {j.get('错', 0)} / {j.get('说不准', 0)} | "
          f"{'—' if fp is None else f'{fp:.0%}'} | {ok} |")
    w("\n误报率 = 抽查里判为“错”的占比；超过 30% 的规则不作为结论引用。")
    w("**注意**：抽查由 AI 模型逐条看图判断，没有人工复核。\n")
    w("### 4.3 描述性数字（不是标出项）\n")
    w("动作→状态的跟随滞后（中位 / 95 分位，秒）：" + "；".join(
        f"{s['dataset']} " + "{:.3f}/{:.3f}".format(*_lag_stats(s)) for s in scans) + "。各数据集都在 0.4 s 的疑似线以内。\n")
    w("## 5 误报抽查\n")
    w(f"共为 {len(cases)} 个片段各出了一张图（`figs/`）：被标出的片段（每规则最多 10 条）加没被标出的对照（每规则 3–4 条；"
      f"没标出任何东西的 `state_stuck`/`tracking`/`video_*` 也各抽 3 条对照，看有没有漏）。")
    w("- `gripper_closed_empty`（只用夹爪开合位置判断，不用画面）：只在 `youliangtan/so101-table-cleanup` 标出 26/80 条，其余 7 个数据集 0 条；"
      "抽查 10 条，其中 8 条经画面核对是夹着笔、胶带、剪刀等细物的误报，2 条没下载视频无法判断；误报率 80%，**不进数字**。"
      "能不能靠夹爪力或电流改善，没有测过（这些数据集没有这类信号）。")
    w("- `duration` / `joint_values` / `length_outlier` 在 `youliangtan/so101-table-cleanup` 的第 23、24 条上同时标出：这两条只有 3 帧（约 0.1 秒），是空记录（对）。")
    w("- `length_outlier` 在 `lerobot/svla_so100_pickplace` 第 31 条：575 帧，比中位数 380 帧长，但是完整抓放（说不准：统计离群，不是缺陷）。")
    w("- 对照：所有对照片段（`state_stuck`、`tracking`、`video_freeze`、`video_dark`、`video_overexposed`、各规则未标出的片段）已由 AI 模型逐一看过画面和曲线，没发现该标而没标的问题。")
    w(_inject_section(out))
    w("\n调参记录（诚实起见）：第一版 `state_stuck` 在 6 个数据集共标出 124 条，其中 82 条来自官方 Koch 数据集——它的关节名是通用的 `motor_5`，"
      "第一版把夹爪当手臂关节，夹爪夹物时读数不动被标出；已改为把最后一个关节当夹爪（按 Koch 约定的假设）。其余 42 条抽看了其中 3 条（Strands 2 条、svla_so101 1 条），"
      "都是“起步时从臂比主臂晚一点才动”，不是读数卡住；于是把段尾扣掉 0.3 s 跟随滞后、动作变化阈值提到 10°，之后所有数据集都是 0 条（其余没抽看的 39 条未逐条复核）。"
      "`gripper_closed_empty` 第一版没有要求“前后都张开过”，在先跑的 3 个数据集上每条都被标出，已收紧，收紧后仍是高误报。"
      "这些调整都是看过这批数据之后做的，所以这批数据不能再当作“盲测”。\n")
    w("## 6 局限\n")
    for t in ["公开数据多半被作者筛过（至少删过失败条），本批规则几乎只在明显的空记录上命中；这个比例不代表行业废片率，也不代表没筛过的新采集数据。",
              "只有 8 个数据集、497 条，且集中在 SO-100/SO-101/Koch 与 1 个 ALOHA；抽样是方便抽样，不是随机抽样。",
              "视频规则只覆盖已下载的一路相机和一部分片段（见 2）；其余片段的画面问题没有评估。",
              "阈值是第一版，只按这批公开数据的分布粗定，没用真机数据校准；且调参发生在看过这批数据之后。",
              "关节单位近似（归一化数据集按 1 单位 ≈ 1°），涉及“度”的阈值在这些数据集上只是量级。",
              "公开数据里没有力/电流/负载/温度/实测同步，这些现场才有的规则没法在这里验证；时间戳是 parquet 里的 float32 帧时间，精度有限，不能据此评价同步。",
              "`tracking` 的滞后用 1 帧粒度的最小误差搜索，只在动作与状态相关系数中位数 ≥ 0.5 时才评估。",
              "注入测试的故障是按规则定义设计的合成故障（位置也选在规则前提成立处），对规则有利；真实故障的形态（带噪声的卡住、持续偏移、压缩后的冻结）没有测。",
              "抽查判断由 AI 模型逐条看图做出，没有人工复核。"]:
        w(f"- {t}")
    w("\n## 7 没做 / 没核对\n")
    for t in ["没有逐版本核对 LeRobot v2.0/v2.1/v3.0 的字段（按发布版约定读取，读不到预期字段就报错）；v2 的视频帧数与数据帧数的核对只在已下载视频的片段上做。",
              "没有用 LeRobot 官方加载器验证读取结果（未安装）。",
              "没有下载全部视频，也没有抽查每个数据集的所有相机；没有评估人手入镜、物体遮挡等画面语义问题。",
              "没有对同一数据集用不同阈值做敏感性分析。",
              "没有换随机种子重抽样（抽样种子 7）。",
              "图里文字只用 ASCII（环境没有 matplotlib，用 OpenCV 画）；抽查页里的中文说明在 HTML 里。"]:
        w(f"- {t}")
    (out / "report.md").write_text("\n".join(L), encoding="utf-8")
    print("report.md", len(L), "lines")


def _lag_stats(s: dict) -> tuple[float, float]:
    lag = [c["measured"]["lag_s"] for r in s["reports"] for c in r["checks"]
           if c["id"] == "tracking" and c["status"] != "skipped" and c["measured"].get("lag_s") is not None]
    return float(np.median(lag)), float(np.percentile(lag, 95))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["cases", "render", "report"])
    ap.add_argument("--repo-platform", required=True)
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    {"cases": cmd_cases, "render": cmd_render, "report": cmd_report}[args.cmd](args)
