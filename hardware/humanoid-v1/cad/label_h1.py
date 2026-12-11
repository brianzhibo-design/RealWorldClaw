"""给渲染图加角标：左下角“由三维模型渲染，不是实物照片 · 设计稿，未实测”；可选左上角步骤说明。
    python label_h1.py <in_dir> <out_dir>
"""
import os, sys
from PIL import Image, ImageDraw, ImageFont
CAP = {
    "05_attach_1_align": "装：对准 —— 主键朝前，插头对正插座",
    "06_attach_2_push_lock": "装：推入 —— 锁板自动卡入锁槽（咔嗒），磁铁把触点板吸合",
    "07_attach_3_press_release": "拆：按住橙色释放钮 —— 锁板让开、触点先断电，再拔出",
    "08_interface_socket_A": "接口 A 面（躯干侧）：15 针弹簧顶针（大电流 6、信号 9）· 护板 · 2 定位销 · 4 磁铁 · 锁板",
    "09_interface_plug_B": "接口 B 面（模块侧）：平面焊盘 · 主键/编码键 · 锁槽",
    "10_chassis_threshold_25mm": "右前轮压上 25 mm 门槛，后摆桥摆动 4.7°，四轮着地",
    "11_chassis_rocker": "底盘：四轮驱动，前桥固定，后桥绕纵轴摆动 ±6°",
    "12_explode_head": "头部拆解：颈口插头 · 颈座 · 偏航舵机 S7 · 轭架 · 俯仰舵机 S8 · 骨架 · 摄像头 · 屏 · 喇叭 · 头部板 · 前后壳 · 面罩",
    "13_explode_arm_r": "右臂拆解：肩口插头 · 肩座 · S1–S5 五个舵机与舵盘 · 上臂 · 前臂 · 握持套 · 腕 · 腕法兰 · 腕口插座",
    "14_explode_gripper_r": "夹爪拆解：腕口插头 · 壳体 · S6 与小齿轮 · 滑轨 · 两个滑块 · 手指 · 称重梁 · 指尖 · 侧盖",
    "15_explode_chassis": "底盘拆解：腰口插头 · 腰座 · 车体 · 底盘板 · 底板 · 前桥 · 后摆桥 · 四个轮舱、舵机、轮毂、轮胎",
    "16_explode_torso": "躯干拆解：四块外壳 · 肩架与三个插座 · 两根型材 · 电子架 · 树莓派 · 核心板 · 电池 · 电源板 · 腰座与腰口插座",
    "17_explode_interface": "接口拆解（右肩口）：后盖 · 口板（15 顶针、定位销）· 护板（兼磁铁座）· 插座 · 锁板与弹簧 · 释放钮 · 插头 · 焊盘板",
}
FONT = "/System/Library/Fonts/Hiragino Sans GB.ttc"
src, dst = sys.argv[1], sys.argv[2]; os.makedirs(dst, exist_ok=True)
for f in sorted(os.listdir(src)):
    if not f.endswith(".png"): continue
    im = Image.open(os.path.join(src, f)).convert("RGB"); W, H = im.size; d = ImageDraw.Draw(im)
    s = max(14, int(max(W, H) * 0.0095)); ft = ImageFont.truetype(FONT, s); fc = ImageFont.truetype(FONT, int(s * 1.25))
    band = Image.new("RGBA", (W, int(H * 0.07)), (236, 237, 238, 215)); im.paste(band, (0, H - band.size[1]), band); d = ImageDraw.Draw(im)
    if f[:-4] in CAP:
        tb = Image.new("RGBA", (W, int(H * 0.085)), (236, 237, 238, 215)); im.paste(tb, (0, 0), tb); d = ImageDraw.Draw(im)
    txt = "由三维模型渲染，不是实物照片 · 设计稿，未实测"
    d.text((int(W * 0.025), H - int(H * 0.035) - s), txt, font=ft, fill=(96, 98, 102))
    d.text((W - int(W * 0.025) - d.textlength("RWC-H1", font=ft), H - int(H * 0.035) - s), "RWC-H1", font=ft, fill=(96, 98, 102))
    k = f[:-4]
    if k in CAP: d.text((int(W * 0.025), int(H * 0.035)), CAP[k], font=fc, fill=(40, 42, 46))
    im.save(os.path.join(dst, f), optimize=True); print("LABEL", f)
