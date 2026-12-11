"""RWC-H1 物料清单：python bom_h1.py -> ../bom/bom.csv, ../bom/bom.md, ../bom/print-plan.csv
来源：页 = 商品页读取（零件资料调研记录未随仓库发布）；估 = 估计。打印件按 PrusaSlicer 切片（含支撑）。
"""
import csv, json, os, re
from collections import Counter
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "bom"); os.makedirs(OUT, exist_ok=True)
META = json.load(open(os.path.join(HERE, "build", "parts.json")))
WS = "https://www.waveshare.net/shop/"
LC = "https://www.lcsc.com/search?q="
ROWS = [  # 类别, 名称/型号, 用途, 数量, 单价, 来源, 链接
    ("舵机", "微雪 ST3215 总线舵机 12 V 30 kg·cm", "肩侧摆 S2、腕 S4/S5、夹爪 S6、颈 S7/S8、肘 S3、四轮", 14, 102.2, "页（4 件起单价）", WS + "ST3215-Servo.htm"),
    ("舵机", "飞特 STS3250 总线舵机 12 V 50 kg·cm（与 ST3215 同外形）", "肩俯仰 S1（左右各 1）", 2, 690, "估（海外店 $97–99 换算，国内价未查到）", "https://openelab.io/products/feetech-sts3250-c001-ttl-servo"),
    ("计算", "树莓派 5 4 GB", "计算板：录像、记录数据、连接 AI 代理", 1, 1299, "页", WS + "Raspberry-Pi-5-4GB.htm"),
    ("计算", "树莓派 5 官方主动散热器", "", 1, 38.38, "页", WS + "Raspberry-Pi-5-Official-Active-Cooler.htm"),
    ("计算", "microSD 64 GB A2", "系统与数据", 1, 45, "估", ""),
    ("感知", "微雪 OV2710 2MP USB 摄像头（38×38，145°）", "头部摄像头", 1, 186, "页", WS + "OV2710-2MP-USB-Camera-A.htm"),
    ("感知", "微雪 OV2735 2MP USB 摄像头（25×25，96°）", "腕部摄像头", 2, 79.79, "页", WS + "OV2735-2MP-USB-Camera-A.htm"),
    ("感知", "称重传感器 1 kg 平行梁 + NAU7802 ADC", "夹爪力传感手指", 2, 18, "估（ADC 页价 ¥9–20）", LC + "NAU7802"),
    ("交互", "微雪 ESP32-S3-Touch-LCD-2.8", "头部屏（表情、状态）", 1, 139.38, "页", WS + "ESP32-S3-Touch-LCD-2.8.htm"),
    ("交互", "微雪 USB TO AUDIO 声卡（板载麦克风）", "麦克风 + 喇叭驱动", 1, 43.43, "页", WS + "USB-TO-AUDIO.htm"),
    ("交互", "喇叭 8 Ω 3 W Φ40", "", 1, 8, "估", ""),
    ("电源", "3S2P 18650 电池组 11.1 V 5 Ah 带保护板", "整机电源（躯干后下）", 1, 120, "估", ""),
    ("电源", "12.6 V 2 A 充电器（DC5521）", "", 1, 25, "估", ""),
    ("电源", "DC5521 充电座 DC-005", "", 1, 0.9, "页", LC + "DC-005"),
    ("电源", "急停按钮 22 mm 自锁 + 黄色标识环", "切断全部 12 V", 1, 12, "估", ""),
    ("电源", "电源键 16 mm 带灯", "", 1, 8, "估", ""),
    ("电路板", "核心板 H 版（自研，4 层，含贴片）", "模块识别、校验后上电、限流、拔出断电、USB 集线、总线", 1, 380, "估：PCB+贴片约 ¥200，器件见下行", ""),
    ("电路板", "核心板器件：每口 TPS25982（12 V eFuse，限流设 8 A）×4、TPS2557（5 V，限流设 1.2 A）×4、TS3USB221 ×4、USB2514B、TCA9546A、ESP32-S3 模组等", "4 口：颈、左右肩、腰", 1, 260, "估（TPS25982 约 US$3.3、TPS2557 约 US$0.5，搜索摘要价，待核）", "https://www.ti.com/product/TPS25982"),
    ("电路板", "腕口器件（装在臂板上）：TPS25982 ×1、TPS2557 ×1、TS3USB221 ×1、预断开关输入", "每只臂 1 套，腕口先校验再上电", 2, 30, "估", "https://www.ti.com/product/TPS2557"),
    ("电路板", "电源板（自研：保险丝、急停 MOS、5 V 12 A 降压、电流采样）", "", 1, 120, "估", ""),
    ("电路板", "模块小板：头部板、臂板 ×2、夹爪板 ×2、底盘板（各含 DS28E07 识别芯片）", "", 6, 30, "估（DS28E07 页价 ¥11.9）", LC + "DS28E07"),
    ("接口", "A 面口板 1.6（4 层，内外层 2 oz，沉金；线宽线距按 ≥ 0.2 设计）", "6 片 + 4 片备用，一单 10 片", 10, 50, "估（四层厚铜样板一单约 ¥400–700，没有公开报价，下单页看实时价）", "https://jlcpcb.com/capabilities/Capab"),
    ("接口", "B 面焊盘板 1.0、电源焊盘板 1.6（2 oz）、凸边板 0.4（沉金）", "6 套", 18, 5, "估", ""),
    ("接口", "锁板 304 不锈钢 2 mm 激光切割；朝对接面一侧孔沿倒角 C0.3（切完另做，加价没问），背面只去毛刺", "6 个插座", 6, 25, "估", ""),
    ("机械", "2020 铝型材 167 mm", "躯干骨架", 2, 8, "估", ""),
    ("机械", "茶色亚克力面罩 2 mm 激光切割", "头部", 1, 20, "估", ""),
]

def main():
    # 打印件
    pe = {r["part"]: r for r in csv.DictReader(open(os.path.join(HERE, "print-estimates.csv")))}
    cnt = Counter(p for _, p, _, _, _ in META["instances"]["rest"])
    def hrs(t):
        h = re.search(r"(\d+)h", t); m = re.search(r"(\d+)m", t); d = re.search(r"(\d+)d", t)
        return (int(d.group(1)) * 24 if d else 0) + (int(h.group(1)) if h else 0) + (int(m.group(1)) / 60 if m else 0)
    plan = []; tot = {"PETG": [0, 0, 0], "TPU": [0, 0, 0]}
    for p, d in META["parts"].items():
        if d["kind"] != "print": continue
        n = cnt.get(p, 0)
        if n == 0 or p not in pe: continue
        r = pe[p]; g = float(r["print_g"]); net = float(r["net_g"]); h = hrs(r["print_time"])
        plan.append((p, d["desc"], r["material"], n, net, g, round(h, 2), round(n * g, 1), round(n * h, 1), d.get("print_bbox")))
        t = tot[r["material"]]; t[0] += n * net; t[1] += n * g; t[2] += n * h
    with open(os.path.join(OUT, "print-plan.csv"), "w", newline="") as f:
        w = csv.writer(f); w.writerow(["零件", "名称", "材料", "数量", "单件净重 g", "单件耗材 g（含支撑）", "单件时长 h", "合计耗材 g", "合计时长 h", "打印朝向包围盒 mm"])
        for row in sorted(plan, key=lambda x: -x[8]): w.writerow(list(row[:9]) + ["×".join(str(v) for v in row[9] or [])])
    petg_kg = tot["PETG"][1] / 1000 * 1.15; tpu_kg = tot["TPU"][1] / 1000 * 1.15   # 15% 试打/失败余量
    import fasteners_h1 as FH
    FH.main(); hs = json.load(open(os.path.join(OUT, "hardware-summary.json")))
    hw_rows = list(csv.reader(open(os.path.join(OUT, "hardware.csv"))))[1:]
    cb_rows = list(csv.reader(open(os.path.join(OUT, "cables.csv"))))[1:]
    rows = list(ROWS) + [("五金", f"紧固件、热熔螺母、轴承、弹簧、磁铁、顶针、销、开关等 {len(hw_rows)} 项 {hs['hardware_pcs']} 件", "逐项见下表“五金明细”", 1, hs["hardware_rmb"], "估（顶针为页价）", ""),
                         ("线束", f"线束 {len(cb_rows)} 种 {sum(int(r[8]) for r in cb_rows) if cb_rows and len(cb_rows[0]) > 8 else len(cb_rows)} 根（含接插件）", "逐根见下表“线束”", 1, hs["cable_rmb"], "估", ""),
                         ("打印耗材", "PETG 1.75 mm（含 15% 余量）", "外壳、骨架、接口、关节", round(petg_kg, 2), 75, "估（¥60–90/kg）", ""),
                         ("打印耗材", "TPU 95A 1.75 mm（含 15% 余量）", "轮胎、示教握持套、指垫", round(tpu_kg, 2), 90, "估（¥70–110/kg）", "")]
    total = 0.0
    with open(os.path.join(OUT, "bom.csv"), "w", newline="") as f:
        w = csv.writer(f); w.writerow(["序号", "类别", "名称/型号", "用途", "数量", "单价 元", "小计 元", "来源", "链接"])
        for k, (c, n, u, q, p, s, l) in enumerate(rows, 1):
            sub = round(q * p, 1); total += sub; w.writerow([k, c, n, u, q, p, sub, s, l])
        w.writerow(["", "", "合计", "", "", "", round(total), "", ""])
    page = sum(round(q * p, 1) for c, n, u, q, p, s, l in rows if s.startswith("页"))
    opt = [("选配（未计入）", "思岚 RPLIDAR C1 二维激光雷达", "以后导航；前桥已留安装位", 1, 449, "页", WS + "RPLIDAR-C1.htm"),
           ("替换方案（未计入）", "肘 S3 也换 STS3250（左右 2 只）", "前臂平举持物时肘部扭矩余量", 2, 690 - 102.2, "估（差价）", "")]
    md = ["# RWC-H1 物料清单（设计稿，未下单、未实测）", "",
          f"合计约 **{round(total):,} 元**，其中按商品页读取的价格占 {round(page):,} 元，其余为估计。不含主臂、激光雷达、工具和运费。", "",
          "| 序号 | 类别 | 名称/型号 | 用途 | 数量 | 单价（元） | 小计（元） | 来源 |", "|---|---|---|---|---|---|---|---|"]
    for k, (c, n, u, q, p, s, l) in enumerate(rows, 1):
        nm = f"[{n}]({l})" if l else n
        md.append(f"| {k} | {c} | {nm} | {u} | {q} | {p:g} | {q * p:,.1f} | {s} |")
    md += [f"| | | **合计** | | | | **{round(total):,}** | |", "", "## 未计入的选配与替换", "",
           "| 项目 | 说明 | 数量 | 单价（元） | 来源 |", "|---|---|---|---|---|"]
    for c, n, u, q, p, s, l in opt: md.append(f"| {n} | {u} | {q} | {p:g} | {s} |")
    md += ["", "## 五金明细（每颗螺钉、螺母、热熔螺母、轴承、弹簧、磁铁、顶针）", "",
           "孔位一栏：模型 = 三维模型里已开孔；待补 = 模型里还没开孔，按实物尺寸补。", "",
           "| 编号 | 模块 | 位置 | 名称 | 规格 | 数量 | 固定方式 | 单价 | 小计 | 孔位 |", "|---|---|---|---|---|---|---|---|---|---|"]
    for r in hw_rows: md.append("| " + " | ".join(r) + " |")
    md += ["", "## 线束（每根线：从哪里到哪里、经过哪个接口和关节、余量怎么留）", "",
           "| 编号 | 起点 | 终点 | 经过接口 | 经过关节与余量 | 线材 | 长度 mm | 接插件 | 数量 | 单价 |", "|---|---|---|---|---|---|---|---|---|---|"]
    for r in cb_rows: md.append("| " + " | ".join(r) + " |")
    md += ["", "## 打印", "",
           f"- PETG：零件净重 {tot['PETG'][0]/1000:.2f} kg，含支撑耗材 {tot['PETG'][1]/1000:.2f} kg，单机打印 {tot['PETG'][2]:.0f} 小时。",
           f"- TPU：零件净重 {tot['TPU'][0]/1000:.2f} kg，耗材 {tot['TPU'][1]/1000:.2f} kg，单机打印 {tot['TPU'][2]:.0f} 小时。",
           f"- 合计单机 {tot['PETG'][2] + tot['TPU'][2]:.0f} 小时（PrusaSlicer 普通模式估算，0.4 喷嘴、0.2 层高）。两台 256 mm 级打印机并行约 {(tot['PETG'][2] + tot['TPU'][2]) / 2 / 24:.1f} 天。",
           "- 切片参数：受力件 4 圈 30% 填充，外壳 3 圈 15%，45° 以上自动支撑。明细见 print-plan.csv。", "",
           "来源说明：页 = 商品页读取的价格（2026-12 查询，调研记录未随仓库发布）；估 = 估计。舵机 STS3250 国内价格未查到，按海外店价格换算。"]
    open(os.path.join(OUT, "bom.md"), "w").write("\n".join(md) + "\n")
    res = dict(total_rmb=round(total), page_rmb=round(page), petg_kg=round(tot["PETG"][1] / 1000, 2), tpu_kg=round(tot["TPU"][1] / 1000, 2),
               print_hours=round(tot["PETG"][2] + tot["TPU"][2]), printed_net_kg=round((tot["PETG"][0] + tot["TPU"][0]) / 1000, 2))
    json.dump(res, open(os.path.join(OUT, "bom-summary.json"), "w"), ensure_ascii=False, indent=1); print(res)

if __name__ == "__main__":
    main()
