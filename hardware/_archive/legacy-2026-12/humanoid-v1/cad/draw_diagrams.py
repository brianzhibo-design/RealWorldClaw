"""RWC-H1 结构图：机械连接树、电气拓扑、数据链路（A3，与工程图同一图框）。python draw_diagrams.py"""
import json, os
from matplotlib.patches import FancyBboxPatch, Rectangle
import drawlib as D
from draw_h1 import finish, CALC, notes, table

def box(ax, x, y, w, h, title, lines=(), fc="white", bold=False, th=3.8, lh=2.9):
    ax.add_patch(Rectangle((x, y), w, h, fc=fc, ec="k", lw=D.THICK if bold else D.THIN * 1.4))
    D.text(ax, x + w / 2, y + h - th - 1.4, title, th, ha="center")
    for i, t in enumerate(lines): D.text(ax, x + w / 2, y + h - th - 2.0 - (i + 1) * (lh + 2.1), t, lh, ha="center", color="0.15")
    return (x, y, w, h)
def link(ax, a, b, label="", side="h", ls="-", lw=None, lab_off=(0, 1.0), h=2.2):
    D.line(ax, [a, b], lw=lw or D.THIN * 1.4, ls=ls)
    if label: D.text(ax, (a[0] + b[0]) / 2 + lab_off[0], (a[1] + b[1]) / 2 + lab_off[1], label, h, ha="center", color="0.1")
def elbow(ax, pts, label="", at=0, ls="-", lw=None, h=2.2, dx=1.0, dy=1.0, ha="left"):
    D.line(ax, pts, lw=lw or D.THIN * 1.4, ls=ls)
    if label: D.text(ax, pts[at][0] + dx, pts[at][1] + dy, label, h, ha=ha, color="0.1")
def arrowhead(ax, p, ang): D.arrow(ax, p[0], p[1], ang, L=2.6, w=0.55)

# ------------------------------------------------ 机械连接树
def mech():
    fig, ax = D.sheet()
    D.text(ax, 30, 282, "机械连接树（实线 = 刚性连接；双线框 = H 型接口，可徒手装拆；带 S 的为舵机关节）", 3.4)
    core = box(ax, 160, 168, 100, 52, "躯干（核心）", ["骨架：肩架 + 腰座 + 2020 型材 ×2", "外壳 4 块，电池、电源板、核心板 H、计算板", "4 个插座：颈、左肩、右肩、腰"], bold=True)
    def port(x, y, name):
        ax.add_patch(Rectangle((x - 13, y - 4.5), 26, 9, fc="white", ec="k", lw=D.THIN * 1.4))
        ax.add_patch(Rectangle((x - 12, y - 3.5), 24, 7, fc="white", ec="k", lw=D.THIN))
        D.text(ax, x, y - 1.2, name, 2.4, ha="center")
    # 颈 -> 头
    port(210, 232, "颈口"); link(ax, (210, 220), (210, 227.5))
    head = box(ax, 160, 244, 100, 36, "头部模块", ["S7 偏航 → 颈关节 → S8 俯仰 → 头骨架", "头壳、面罩、屏、摄像头、麦克风、喇叭"])
    link(ax, (210, 236.5), (210, 244))
    # 腰 -> 底盘
    port(210, 154, "腰口"); link(ax, (210, 158.5), (210, 168))
    ch = box(ax, 145, 96, 130, 50, "底盘模块", ["腰座（胯部）→ 车体 → 前桥（固定）/ 后摆桥（±6°）", "4 轮舱：舵机（轮式）→ 舵盘 → 轮毂（6806）→ 轮胎", "预留：二维激光雷达座、腿式下肢（经同一腰口）"])
    link(ax, (210, 149.5), (210, 146))
    for side, sx, nm in ((1, 1, "右"), (-1, -1, "左")):
        px = 210 + sx * 78
        port(px, 194, f"{nm}肩口"); link(ax, (210 + sx * 50, 194), (px - sx * 13, 194))
        x0 = px + sx * 18 if sx > 0 else px - 18 - 64
        arm = box(ax, x0, 150, 64, 82, f"{nm}臂模块（两臂互换）", ["肩座 ┃ S1 肩俯仰", "肩关节 ┃ S2 肩侧摆", "上臂 ┃ S3 肘", "前臂 + 示教握持套 ┃ S4 腕俯仰", "腕部 ┃ S5 腕转", "腕法兰（含腕口插座）", "腕部摄像头"])
        link(ax, (px + sx * 13, 194), (x0 if sx > 0 else x0 + 64, 194))
        wx = x0 + 32; port(wx, 140, "腕口"); link(ax, (wx, 150), (wx, 144.5))
        g = box(ax, x0, 96, 64, 38, "夹爪模块（可换工具）", ["S6 → 齿轮齿条 → 双滑块", "A 指：称重梁测夹持力", "开口 0–56 mm"])
        link(ax, (wx, 135.5), (wx, 134))
    D.text(ax, 30, 84, "载荷路径：模块重量与力矩 → 插头法兰面与导向柱 → 锁板（钢）→ 插座 → 肩架 / 腰座 → 2020 型材 → 腰口 → 底盘 → 轮。磁铁不在载荷路径上。", 2.7)
    D.text(ax, 30, 77, "关节共 18 个：头 2、臂 2×5、夹爪 2×1、轮 4。肩俯仰 S1 用 STS3250（同外形 50 kg·cm），其余 ST3215。", 2.7)
    D.text(ax, 30, 70, "以后的腿：去掉底盘模块，同一腰口接腿式下肢；腰口按 8 A 设计，接口与协议不变。", 2.7)
    D.title_block(ax, "机械连接树", "RWC-H1-00-004", "—")
    finish(fig, "RWC-H1-00-004_机械连接树")

# ------------------------------------------------ 电气拓扑
def elec():
    fig, ax = D.sheet()
    D.text(ax, 30, 282, "电气拓扑（粗线 = 12 V 电机电源；细线 = 5 V；点划线 = USB 2.0；虚线 = 控制总线 / I²C / ID）", 3.4)
    bat = box(ax, 32, 226, 46, 34, "电池 3S2P", ["11.1 V 5 Ah（估）", "带保护板，主保险 15 A"], bold=True)
    pwr = box(ax, 32, 172, 46, 40, "电源板", ["急停 MOS（切 12 V）", "5 V 12 A 降压", "总电流采样"])
    es = box(ax, 32, 140, 46, 20, "急停 + 电源键", [], th=2.8)
    link(ax, (55, 226), (55, 212), "12 V", lw=D.THICK * 1.6, lab_off=(6, 0))
    link(ax, (55, 160), (55, 172), "", ls=D.DASH)
    core = box(ax, 104, 150, 92, 112, "核心板 H 版（自研）", ["每口：TPS25982 eFuse（12 V，≤ 8 A）", "     TPS2557（5 V，限流 1.2 A）", "     TS3USB221（USB 通断）", "     DS28E07 读 ID → 校验后上电", "     DET + 预断开关 → 硬件断电锁存", "USB2514B 四口集线器", "TCA9546A I²C 分口", "舵机总线 ×4（每口独立）", "ESP32-S3：口管理、指示灯"], bold=True)
    pi = box(ax, 104, 100, 92, 36, "计算板 树莓派 5 4 GB", ["录像与数据记录（统一时钟）", "连接 AI 代理（Wi-Fi）"])
    elbow(ax, [(78, 200), (104, 200)], "12 V", lw=D.THICK * 1.6, dy=1.2)
    elbow(ax, [(78, 186), (104, 186)], "5 V", dy=1.2)
    elbow(ax, [(150, 150), (150, 136)], "USB", ls=D.CENTER, dx=1.5, dy=-8)
    elbow(ax, [(170, 136), (170, 150)], "UART", ls=D.DASH, dx=1.5, dy=6)
    elbow(ax, [(78, 180), (90, 180), (90, 118), (104, 118)], "5 V 5 A", at=2, dy=1.2)
    ports = [("颈口 → 头部模块", "S7、S8；屏 ESP32-S3；OV2710；USB 声卡", "12 V 3 A · 5 V 1.2 A · USB", 246),
             ("右肩口 → 右臂 + 夹爪", "S1–S5、S6；OV2735；称重 NAU7802", "12 V 8 A · 5 V 1.2 A · USB", 210),
             ("左肩口 → 左臂 + 夹爪", "同右", "12 V 8 A · 5 V 1.2 A · USB", 174),
             ("腰口 → 底盘模块", "4 轮舵机；底盘板（IMU 预留、雷达预留）", "12 V 8 A · 5 V 1.2 A · 无 USB", 138)]
    for t, l1, l2, y in ports:
        box(ax, 250, y - 14, 120, 28, t, [l1, l2], th=3.3, lh=2.6)
        elbow(ax, [(196, y), (250, y)], "", lw=D.THICK * 1.6)
        D.line(ax, [(196, y - 4), (250, y - 4)], lw=D.THIN * 1.2, ls=D.CENTER if "无" not in l2 else D.DASH)
        D.line(ax, [(196, y - 8), (250, y - 8)], lw=D.THIN * 1.2, ls=D.DASH)
        D.text(ax, 223, y + 1.2, "15 针", 2.1, ha="center")
    box(ax, 380, 176, 30, 30, "腕口 ×2", ["夹爪", "12 V · BUS", "I²C · ID"], th=2.7, lh=2.1)
    elbow(ax, [(370, 196), (380, 196)], "")
    rows = [("口位", "12 V 限流", "5 V 典型", "USB", "12 V 典型", "数据")]
    for kname, v in CALC["ports"].items():
        rows.append((kname.split("（")[0], f"{v['efuse_A']:.0f} A", f"{v['i5']} A", "有" if ("颈" in kname or "肩" in kname) else "无", f"{v['i12_typ']} A", "总线 + I²C + ID"))
    from draw_h1 import table
    table(ax, 30, 92, rows, [22, 18, 14, 12, 18, 30], rh=5.6, h=2.4)
    B = CALC["battery"]
    lines = ["续航估计（可用 43 Wh）：" + "；".join(f"{k.split('（')[0]} {v['power_W']} W → {v['runtime_h']} h" for k, v in B["scenarios"].items()),
             "保护：每口独立 eFuse，一口过流不影响其他口；拔出前预断开关先断 DET，硬件关断；急停切全部 12 V（舵机掉电下垂，5 V 逻辑与记录不断）。"]
    for i, t in enumerate(lines): D.text(ax, 160, 86 - i * 6, t, 2.5)
    D.title_block(ax, "电气拓扑", "RWC-H1-00-005", "—")
    finish(fig, "RWC-H1-00-005_电气拓扑")

# ------------------------------------------------ 数据链路
def data():
    fig, ax = D.sheet()
    D.text(ax, 30, 282, "数据链路：所有传感器进入计算板，按同一时钟打时间戳，写入同一条时间轴", 3.4)
    srcs = [("头部摄像头 OV2710", "1080p30 MJPEG", "USB"), ("左腕摄像头 OV2735", "720p30", "USB"), ("右腕摄像头 OV2735", "720p30", "USB"),
            ("麦克风（USB 声卡）", "16 kHz", "USB"), ("关节 ×18（ST3215 / STS3250）", "位置、速度、负载、温度 100 Hz", "舵机总线"),
            ("夹爪力 ×2（NAU7802）", "夹持力 80 Hz", "I²C"), ("模块身份 ×6（DS28E07）", "型号、序列号、口位", "ID 线"),
            ("示教键 ×2 / 急停 / 电流", "事件、整机与每口电流", "核心板")]
    y0 = 252
    for i, (t, r, bus) in enumerate(srcs):
        y = y0 - i * 19
        box(ax, 30, y, 70, 15, t, [r], th=2.7, lh=2.2)
        elbow(ax, [(100, y + 7.5), (150, y + 7.5)], bus, dx=3, dy=1.0); arrowhead(ax, (150, y + 7.5), 0)
    hub = box(ax, 150, 106, 56, 161, "核心板 H", ["USB 集线", "舵机总线轮询", "I²C 采样", "口状态与电流", "", "硬件时间戳：", "PPS / 帧同步", "（AUX 触点）"], bold=True)
    elbow(ax, [(206, 186), (236, 186)], "USB + UART", dx=2, dy=1.0); arrowhead(ax, (236, 186), 0)
    pi = box(ax, 236, 150, 74, 72, "计算板 树莓派 5", ["统一时钟（单调时钟 + PTP 预留）", "每路数据打时间戳", "写入：视频 + 关节表 +", "力 + 音频 + 事件", "→ 一条时间轴（一次会话一份）"], bold=True)
    elbow(ax, [(310, 200), (340, 200)], "Wi-Fi", dx=2, dy=1.0); arrowhead(ax, (340, 200), 0)
    box(ax, 340, 186, 70, 30, "AI 代理（云端 / 局域网）", ["看图问答、对话、下达指令"], th=2.7)
    elbow(ax, [(340, 192), (310, 192)], "指令", dx=-12, dy=-5); arrowhead(ax, (310, 192), 3.1416)
    elbow(ax, [(273, 150), (273, 128)], "存储 / 上传", dx=2, dy=-4); arrowhead(ax, (273, 128), -1.5708)
    box(ax, 236, 100, 74, 28, "数据包（一次会话）", ["video_*.mp4、joints.parquet、", "force.parquet、audio.wav、events.jsonl"], th=2.7, lh=2.1)
    notes(ax, 30, 92, "两种记录方式", [
        "1. 代理指挥：AI 代理下达任务，机器人执行；同时记录摄像头画面、关节、夹持力和指令文本。",
        "2. 拖动示教：按住前臂示教键，该臂舵机卸力，人握住腕部前的握持套带着手臂做；松开键恢复力矩。",
        "   示教时舵机仍按 100 Hz 回报位置与负载，形成“人怎么做”的示范数据（不需要主臂）。",
        "时间对齐目标：各路时间戳误差 ≤ 10 ms（设计目标，未实测）；USB 摄像头按到帧时间计，记录帧号与系统时间。"], h=2.6, dy=5.2)
    D.title_block(ax, "数据链路", "RWC-H1-00-006", "—")
    finish(fig, "RWC-H1-00-006_数据链路")

if __name__ == "__main__":
    mech(); elec(); data()
