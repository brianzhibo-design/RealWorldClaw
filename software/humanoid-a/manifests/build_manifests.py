"""生成 RWC-H1A 各模块的模块清单（JSON），并算出写进识别芯片的 manifest_digest。

格式按 RWC 模块标准 v2 第 9 节；H 档补充的字段都放在 x_h、x_tool 下（v2 允许 x_ 前缀扩展，核心不认识的忽略）。
运行：python3 -I build_manifests.py   → 本目录下 *.json 和 digests.json
数值是设计值：关节范围、扭矩、速度上限在首台低速逐关节走一遍后再定（见 RWC-H1A-PR-001 第 9 节）。
"""
import hashlib
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
VENDOR = 0x0001          # 项目自用厂商号（暂定，正式值由模块库分配）


def zh_en(zh, en):
    return {"zh": zh, "en": en}


def num(id_, unit, rng, desc_zh, desc_en, **kw):
    d = {"id": id_, "type": "number", "unit": unit, "range": rng, "description": zh_en(desc_zh, desc_en)}
    d.update(kw)
    return d


def prop(id_, index, unit, rng, zh, en, rate=50, limit=None, monitor=None, access="read", callers=("agent", "human"), typ="number", **kw):
    d = {"id": id_, "index": index, "type": typ, "access": access, "callers": list(callers), "rate_hz": rate,
         "description": zh_en(zh, en)}
    if typ in ("number", "integer"):
        d["unit"] = unit
        d["range"] = rng
    if limit:
        d["limit"] = limit
        d["monitor_hz"] = monitor or 10
    d.update(kw)
    return d


def action(id_, index, args, zh, en, callers=("agent", "human"), timeout=3000, pre=("output_enabled",), interruptible=True,
           effects=(), confirm="none"):
    return {"id": id_, "index": index, "args": args, "callers": list(callers), "confirm": confirm, "timeout_ms": timeout,
            "preconditions": list(pre), "interruptible": interruptible, "effects": list(effects),
            "description": zh_en(zh, en)}


def stop_action(index):
    return action("stop", index, [], "立即停止并保持当前位置", "Stop immediately and hold position", timeout=100, pre=(),
                  interruptible=False)


def txt(id_, desc_zh, desc_en):
    return {"id": id_, "type": "string", "description": zh_en(desc_zh, desc_en)}


def over_data(unit):
    """核心监测属性越限时发的事件：哪个属性、当时的值、越过的上限（核心发，见 RWC-H1A-PR-001 第 7.9 节）。"""
    return [txt("property", "越限的属性", "Property over its limit"), num("value", unit, [-1e9, 1e9], "当时的值", "Value"),
            num("limit", unit, [-1e9, 1e9], "越过的上限", "Limit crossed")]


def limit_exceeded(unit=""):
    return event("limit_exceeded", 254, "critical", "属性越过上限，核心已停这个模块", "A property crossed its limit; module stopped",
                 data=over_data(unit), reaction="stop", source="core")


def event(id_, index, severity, zh, en, data=(), reaction="none", source="module"):
    return {"id": id_, "index": index, "severity": severity, "source": source, "data": list(data),
            "core_reaction": reaction, "callers": ["agent", "human"], "description": zh_en(zh, en)}


JOINT_MARGIN = 3.0     # deg：关节角监测余量。命令最多到上限，读回的角度超过上限再加 3° 才算越限（舵机 0.088° 一格，带载跟随误差 1–2°）


def limit(id_, idx, applies, on_exceed, mx=None, mn=None, human_adjustable=False, margin=None):
    """margin（monitor_margin）：只用于属性监测（on_exceed.property），参数夹紧/拒绝仍按 min/max。"""
    d = {"id": id_, "limit_index": idx, "applies_to": list(applies), "on_exceed": on_exceed,
         "human_adjustable": human_adjustable}
    if mx is not None:
        d["max"] = mx
    if mn is not None:
        d["min"] = mn
    if margin is not None:
        d["monitor_margin"] = margin
    return d


def identity(pid, model, cls, zh, en, ver="1.0.0"):
    return {"vendor_id": VENDOR, "product_id": pid, "hw_versions": ["1.0"], "manifest_version": ver, "model": model,
            "class": cls, "name": zh_en(zh, en)}


# ------------------------------------------------------------------ 头部
def head():
    lim = [
        limit("yaw_range", 0, ["look.yaw", "yaw"], {"arg": "clamp", "property": "stop"}, mx=90.0, mn=-90.0, margin=JOINT_MARGIN),
        limit("pitch_range", 1, ["look.pitch", "pitch"], {"arg": "clamp", "property": "stop"}, mx=35.0, mn=-35.0, margin=JOINT_MARGIN),
        limit("neck_speed_max", 2, ["look.speed"], {"arg": "clamp"}, mx=120.0, human_adjustable=True),
        limit("neck_temp_max", 3, ["temp_yaw", "temp_pitch"], {"property": "stop"}, mx=70.0),
    ]
    props = [
        prop("yaw", 0, "deg", [-93.0, 93.0], "颈部偏航角（向左为正）", "Neck yaw, left positive", limit="yaw_range", monitor=50),
        prop("pitch", 1, "deg", [-38.0, 38.0], "头部俯仰角（抬头为正）", "Head pitch, up positive", limit="pitch_range", monitor=50),
        prop("temp_yaw", 2, "°C", [-20.0, 100.0], "偏航舵机 S7 温度", "S7 temperature", rate=2, limit="neck_temp_max", monitor=2),
        prop("temp_pitch", 3, "°C", [-20.0, 100.0], "俯仰舵机 S8 温度", "S8 temperature", rate=2, limit="neck_temp_max", monitor=2),
        prop("load_yaw", 4, "%", [-300.0, 300.0], "S7 负载（额定扭矩的百分比，堵转约 300 %）", "S7 load, % of rated"),
        prop("load_pitch", 5, "%", [-300.0, 300.0], "S8 负载", "S8 load, % of rated"),
    ]
    acts = [
        action("look", 0, [num("yaw", "deg", [-90.0, 90.0], "偏航角", "Yaw", limit="yaw_range"),
                           num("pitch", "deg", [-35.0, 35.0], "俯仰角", "Pitch", limit="pitch_range"),
                           num("speed", "deg/s", [5.0, 180.0], "角速度", "Angular speed", limit="neck_speed_max")],
               "转头到指定角度", "Turn the head to the given angles", timeout=4000, effects=["yaw", "pitch"]),
        stop_action(1),
        action("relax", 2, [], "两只颈部舵机卸力（头会因自重慢慢低下）", "Release neck torque", callers=("human",),
               confirm="none", pre=()),
    ]
    evs = [
        event("overheat", 0, "critical", "颈部舵机过热，已停止", "Neck servo overheated; stopped",
              data=over_data("°C"), reaction="stop", source="core"),
        limit_exceeded(),
        event("disconnected", 255, "warning", "头部模块掉线或被拔出", "Head module disconnected", data=[txt("reason", "断开原因", "Why it disconnected")], source="core"),
    ]
    return {
        "rwc_manifest": "2.0",
        "identity": identity(0x1001, "RWC-H1A-HEAD", "function", "头部（颈两轴 + 摄像头 + 屏 + 声卡）", "Head with 2-axis neck"),
        "interface": {"type": "h_bus", "i2c_speed_khz": 400},
        "power": {"v5_max_ma": 900, "v5_peak_ma": 1100, "v12_max_ma": 1500, "v12_peak_ma": 3000, "input_cap_uf": 100,
                  "reports_current": False},
        "mechanical": {"size": "H", "fixation": "locked", "lock_means": ["h_latch"]},
        "limits": lim, "properties": props, "actions": acts, "events": evs,
        "safe_state": {"description": zh_en("两只舵机保持当前位置（力矩不撤）", "Both servos hold their current position"),
                       "bus": [{"op": "hold_all"}]},
        "x_h": {"port_kind": "neck", "servo_baud": 1000000,
                "servos": [{"id": 7, "joint": "yaw", "model": "ST3215", "steps_per_rev": 4096, "sign": 1},
                           {"id": 8, "joint": "pitch", "model": "ST3215", "steps_per_rev": 4096, "sign": 1}],
                "usb": [{"role": "camera", "class": "uvc", "note": "OV2735 2 MP，96°，装在面罩右端隔着面罩看（和腕部同款）"},
                        {"role": "display", "class": "cdc", "note": "头部屏板 ESP32-S3，面部协议见 RWC-H1A-PR-001 第 8 节"},
                        {"role": "audio", "class": "uac", "note": "USB 声卡（双麦 + Φ40 喇叭）"}]},
        "package_ref": "rwc-h1a-head",
    }


# ------------------------------------------------------------------ 手臂（左右同一个模块）
JOINTS = [("s1", "肩俯仰（向前为正）", "Shoulder pitch, forward positive", [-20.0, 120.0], "STS3250"),
          ("s2", "肩侧摆（向外为负）", "Shoulder roll, outward negative", [-70.0, 5.0], "ST3215"),
          ("s3", "肘（屈肘为正）", "Elbow, flexion positive", [0.0, 105.0], "ST3215"),
          ("s4", "腕俯仰", "Wrist pitch", [-90.0, 90.0], "ST3215"),
          ("s5", "腕转", "Wrist roll", [-150.0, 150.0], "ST3215")]


def arm():
    lim = []
    for k, (j, zh, en, rng, model) in enumerate(JOINTS):
        lim.append(limit(f"{j}_range", k, [f"move_joints.{j}", f"q_{j}"], {"arg": "clamp", "property": "stop"}, mx=rng[1], mn=rng[0],
                         margin=JOINT_MARGIN))
    lim += [
        limit("joint_speed_max", 5, ["move_joints.speed"], {"arg": "clamp"}, mx=90.0, human_adjustable=True),
        limit("arm_temp_max", 6, [f"temp_{j[0]}" for j in JOINTS], {"property": "stop"}, mx=70.0),
        limit("duration_min", 7, ["move_joints.duration_ms"], {"arg": "clamp"}, mn=200.0),
    ]
    props, i = [], 0
    for j, zh, en, rng, model in JOINTS:
        props.append(prop(f"q_{j}", i, "deg", [rng[0] - JOINT_MARGIN, rng[1] + JOINT_MARGIN], f"{zh} 角度", f"{en} angle", rate=50, limit=f"{j}_range", monitor=50))
        i += 1
    for j, zh, en, rng, model in JOINTS:
        props.append(prop(f"dq_{j}", i, "deg/s", [-400.0, 400.0], f"{zh} 角速度", f"{en} velocity", rate=50))
        i += 1
    for j, zh, en, rng, model in JOINTS:
        props.append(prop(f"load_{j}", i, "%", [-300.0, 300.0], f"{j.upper()} 负载（额定扭矩的百分比，超过 100 % 是过载）", f"{j.upper()} load", rate=50))
        i += 1
    for j, zh, en, rng, model in JOINTS:
        props.append(prop(f"temp_{j}", i, "°C", [-20.0, 100.0], f"{j.upper()} 温度", f"{j.upper()} temperature", rate=2,
                          limit="arm_temp_max", monitor=2))
        i += 1
    props.append(prop("teach_button", i, None, None, "示教键是否按下", "Teach button pressed", typ="boolean", rate=50))
    i += 1
    props.append(prop("busy", i, None, None, "是否有动作在执行", "An action is running", typ="boolean", rate=50))
    args = [num(j, "deg", rng, zh, en, limit=f"{j}_range") for j, zh, en, rng, model in JOINTS]
    args += [num("speed", "deg/s", [5.0, 180.0], "最大关节角速度", "Max joint speed", limit="joint_speed_max"),
             num("duration_ms", "ms", [0.0, 20000.0], "希望用时（0 = 按速度算）", "Desired duration, 0 = by speed", limit="duration_min")]
    acts = [
        action("move_joints", 0, args, "五个关节同时平滑地转到目标角度（新指令会接替旧指令）",
               "Move all five joints smoothly to the targets (a new command replaces the old one)", timeout=22000,
               effects=[f"q_{j[0]}" for j in JOINTS]),
        stop_action(1),
        action("teach_mode", 2, [{"id": "on", "type": "boolean", "description": zh_en("开或关", "On or off")}],
               "开示教：按住前臂示教键时这条臂卸力，人带着走；松开恢复保持", "Teach mode: hold the forearm button to move the arm by hand",
               callers=("human",), pre=()),
    ]
    evs = [
        event("teach_pressed", 0, "info", "示教键按下", "Teach button pressed"),
        event("teach_released", 1, "info", "示教键松开", "Teach button released"),
        event("overheat", 2, "critical", "关节舵机过热，已停止", "Joint servo overheated; stopped",
              data=over_data("°C"), reaction="stop", source="core"),
        limit_exceeded(),
        event("disconnected", 255, "warning", "手臂模块掉线或被拔出", "Arm module disconnected", data=[txt("reason", "断开原因", "Why it disconnected")], source="core"),
    ]
    return {
        "rwc_manifest": "2.0",
        "identity": identity(0x1002, "RWC-H1A-ARM", "function", "手臂（五自由度，带腕口）", "5-DOF arm with wrist port"),
        "interface": {"type": "h_bus", "i2c_speed_khz": 400},
        "power": {"v5_max_ma": 600, "v5_peak_ma": 900, "v12_max_ma": 4000, "v12_peak_ma": 8000, "input_cap_uf": 220,
                  "reports_current": False},
        "mechanical": {"size": "H", "fixation": "locked", "lock_means": ["h_latch"]},
        "limits": lim, "properties": props, "actions": acts, "events": evs,
        "safe_state": {"description": zh_en("五只舵机保持当前位置（力矩不撤，手臂不掉）", "All joints hold position (arm does not drop)"),
                       "bus": [{"op": "hold_all"}]},
        "x_h": {
            "port_kind": "shoulder", "servo_baud": 1000000,
            "servos": [{"id": k + 1, "joint": j, "model": model, "steps_per_rev": 4096,
                        "sign_right": 1, "sign_left": [-1, 1, -1, -1, 1][k]} for k, (j, zh, en, rng, model) in enumerate(JOINTS)],
            "child_ports": [{"kind": "wrist", "port_offset": 3, "note": "右肩 1 → 右腕 4，左肩 2 → 左腕 5"}],
            "i2c": [{"addr": 0x20, "part": "TCA9534", "use": "P0 腕口 5 V 使能 / P1 腕口在位 / P2 示教键 / P3 腕口过流 / P4 腕口 12 V 使能（加 100 kΩ 下拉确保上电复位断电）"}],
            "usb": [{"role": "wrist_camera", "class": "uvc", "note": "OV2735 720p，经臂板集线器"}],
            "kinematics": {"frame": "右臂零位下垂；x 右、y 前、z 上，原点在肩俯仰轴与臂中面交点",
                           "shoulder_xyz_mm": [176.0, 0.0, 0.0], "elbow_dz_mm": -95.0, "wrist_pitch_dz_mm": -90.0,
                           "wrist_port_dz_mm": -96.0},
        },
        "package_ref": "rwc-h1a-arm",
    }


# ------------------------------------------------------------------ 底盘
def base():
    lim = [
        limit("speed_max", 0, ["set_velocity.vx", "set_velocity.vy", "move_relative.speed"], {"arg": "clamp"}, mx=170.0,
              human_adjustable=True),
        limit("yaw_rate_max", 1, ["set_velocity.wz", "move_relative.yaw_rate"], {"arg": "clamp"}, mx=60.0, human_adjustable=True),
        limit("accel_max", 2, ["set_velocity.accel"], {"arg": "clamp"}, mx=800.0, human_adjustable=True),
        limit("step_max", 3, ["move_relative.dx", "move_relative.dy"], {"arg": "reject"}, mx=1000.0, mn=-1000.0),
        limit("turn_max", 4, ["move_relative.dyaw"], {"arg": "reject"}, mx=180.0, mn=-180.0),
        limit("ttl_max", 5, ["set_velocity.ttl_ms"], {"arg": "clamp"}, mx=500.0),
        limit("wheel_temp_max", 6, ["temp_w1", "temp_w2", "temp_w3", "temp_w4"], {"property": "stop"}, mx=70.0),
        limit("tilt_max", 7, ["tilt"], {"property": "stop"}, mx=6.0),
    ]
    props = [
        prop("odom_x", 0, "mm", [-1e6, 1e6], "里程计 x（开机时为 0，向右为正）", "Odometry x"),
        prop("odom_y", 1, "mm", [-1e6, 1e6], "里程计 y（向前为正）", "Odometry y"),
        prop("odom_yaw", 2, "deg", [-1e6, 1e6], "里程计航向（逆时针为正，累计）", "Odometry heading, CCW positive"),
        prop("vx", 3, "mm/s", [-250.0, 250.0], "实测横向速度", "Measured lateral speed"),
        prop("vy", 4, "mm/s", [-250.0, 250.0], "实测前进速度", "Measured forward speed"),
        prop("wz", 5, "deg/s", [-120.0, 120.0], "实测转向角速度", "Measured yaw rate"),
    ]
    for k in range(4):
        props.append(prop(f"temp_w{k + 1}", 6 + k, "°C", [-20.0, 100.0], f"轮舵机 W{k + 1} 温度", f"Wheel servo {k + 1} temperature",
                          rate=2, limit="wheel_temp_max", monitor=2))
    for k in range(4):
        props.append(prop(f"load_w{k + 1}", 10 + k, "%", [-300.0, 300.0], f"轮舵机 W{k + 1} 负载", f"Wheel servo {k + 1} load"))
    props += [
        prop("tilt", 14, "deg", [0.0, 90.0], "车体倾角（没装 IMU 时读 0 并在 imu_present 里说明）", "Body tilt", limit="tilt_max", monitor=50),
        prop("tilt_dir", 15, "deg", [-180.0, 180.0], "倾斜方向（0 = 车头向下）", "Tilt direction"),
        prop("imu_present", 16, None, None, "是否装了 IMU", "IMU fitted", typ="boolean", rate=1),
        prop("busy", 17, None, None, "是否有动作在执行", "An action is running", typ="boolean"),
        prop("guard", 18, None, None, "感知系统（测距、边沿检测、防撞圈）的状态：none 没装，最快 60 mm/s；starting 正在启动，不能开车；"
             "ok 正常；limited 测距不能用，最快 100 mm/s；fault 故障，不能开车", "State of the obstacle, edge and bumper sensing",
             typ="enum", values=["none", "starting", "ok", "limited", "fault"], rate=5),
    ]
    for k, (sfx, zh, en) in enumerate((("r", "右", "right"), ("fr", "右前", "front right"), ("f", "前", "forward"), ("fl", "左前", "front left"),
                                       ("l", "左", "left"), ("bl", "左后", "back left"), ("b", "后", "backward"), ("br", "右后", "back right"))):
        props.append(prop(f"free_{sfx}", 19 + k, "mm", [0.0, 1020.0], f"往{zh}还能平移多少才碰到看得见的东西；1020 = 约 1 m 内没看到"
                          "（黑色和透明的东西可能看不见）；没有测距时没有值", f"Free travel {en}; 1020 = nothing seen within about 1 m", rate=30))
    props += [
        prop("edge", 27, "", [0, 255], "哪几只边沿传感器下面没有地：位 0 起从右前轮舱的右侧逆时针数", "Edge sensors over a drop, bit field", typ="integer"),
        prop("bump", 28, "", [0, 15], "哪几段防撞圈碰到了东西：位 0 右前、1 左前、2 左后、3 右后", "Bumper sections pressed, bit field", typ="integer"),
    ]
    acts = [
        action("move_relative", 0, [
            num("dx", "mm", [-1000.0, 1000.0], "向右走多少", "Right", limit="step_max"),
            num("dy", "mm", [-1000.0, 1000.0], "向前走多少", "Forward", limit="step_max"),
            num("dyaw", "deg", [-180.0, 180.0], "原地转多少（逆时针为正）", "Turn, CCW positive", limit="turn_max"),
            num("speed", "mm/s", [10.0, 170.0], "最高线速度", "Max speed", limit="speed_max"),
            num("yaw_rate", "deg/s", [5.0, 60.0], "最高角速度", "Max yaw rate", limit="yaw_rate_max")],
            "按实测里程计走一段，到了自动停；路上有东西会减速，过不去、碰到或踩空就停下并说明原因",
            "Drive a bounded distance by measured odometry; slows for and stops at obstacles, contact and drops", timeout=30000,
            effects=["odom_x", "odom_y", "odom_yaw"]),
        action("set_velocity", 1, [
            num("vx", "mm/s", [-170.0, 170.0], "横向速度", "Lateral", limit="speed_max"),
            num("vy", "mm/s", [-170.0, 170.0], "前进速度", "Forward", limit="speed_max"),
            num("wz", "deg/s", [-60.0, 60.0], "转向角速度", "Yaw rate", limit="yaw_rate_max"),
            num("accel", "mm/s²", [50.0, 800.0], "加速度", "Acceleration", limit="accel_max"),
            num("ttl_ms", "ms", [50.0, 500.0], "有效期：到期没有新指令就减速到停", "Time to live", limit="ttl_max")],
            "按速度开（遥控用；指令要不断续上，否则到期自动停）", "Velocity command with a dead-man time-to-live", timeout=600,
            effects=["vx", "vy", "wz"]),
        stop_action(2),
    ]
    evs = [
        event("tilt_warning", 0, "warning", "车体倾角超过 5°", "Body tilt above 5 degrees",
              data=[num("tilt", "deg", [0, 90], "倾角", "Tilt")]),
        event("tilt_stop", 1, "critical", "车体倾角超过 6°，已停", "Body tilt above 6 degrees; stopped",
              data=over_data("deg"), reaction="stop", source="core"),
        event("overheat", 3, "critical", "轮舵机过热，已停止", "Wheel servo overheated; stopped",
              data=over_data("°C"), reaction="stop", source="core"),
        event("edge", 4, "critical", "前进方向没有地面（台阶或桌边），已停", "No floor ahead; stopped",
              data=[txt("why", "哪边、只能往哪退", "Which side, and which way is allowed")], reaction="stop", source="core"),
        event("bump", 5, "critical", "防撞圈碰到东西，已停", "Bumper pressed; stopped",
              data=[txt("why", "哪边、只能往哪退", "Which side, and which way is allowed")], reaction="stop", source="core"),
        event("guard_lost", 6, "critical", "开着车时感知系统失联或出故障，已停", "Sensing lost while driving; stopped",
              data=[txt("why", "原因", "Cause")], reaction="stop", source="core"),
        event("base_blocked", 7, "critical", "开着车时轮子转不动，或手臂碰到东西，已停", "A wheel stuck, or an arm hit something, while driving; stopped",
              data=[txt("why", "原因", "Cause")], reaction="stop", source="core"),
        limit_exceeded(),
        event("disconnected", 255, "warning", "底盘模块掉线或被拔出", "Base module disconnected", data=[txt("reason", "断开原因", "Why it disconnected")], source="core"),
    ]
    return {
        "rwc_manifest": "2.0",
        "identity": identity(0x1003, "RWC-H1A-BASE", "function", "四轮 X 形全向底盘", "4-wheel X omni base", ver="1.1.1"),
        "interface": {"type": "h_bus", "i2c_speed_khz": 400},
        "power": {"v5_max_ma": 800, "v5_peak_ma": 1100, "v12_max_ma": 3000, "v12_peak_ma": 8000, "input_cap_uf": 220,
                  "reports_current": False},
        "mechanical": {"size": "H", "fixation": "locked", "lock_means": ["h_latch"]},
        "limits": lim, "properties": props, "actions": acts, "events": evs,
        "safe_state": {"description": zh_en("四轮速度置零（舵机仍上力，原地刹住）", "All wheels to zero speed (braked)"),
                       "bus": [{"op": "wheels_zero"}]},
        "x_h": {
            "port_kind": "waist", "servo_baud": 1000000,
            "servos": [{"id": 11 + k, "joint": w, "model": "ST3215", "mode": "wheel", "steps_per_rev": 4096, "sign": -1,
                        "phi_deg": phi} for k, (w, phi) in enumerate((("w1_fr", 45.0), ("w2_fl", 135.0), ("w3_rl", 225.0), ("w4_rr", 315.0)))],
            "i2c": [{"addr": 0x6A, "part": "LSM6DSL（6 轴 IMU）", "use": "倾角：陀螺仪和加速度计合起来算"},
                    {"addr": 0x30, "part": "感知主板 guard-board（RP2040）", "use": "测距、边沿检测、防撞圈，见 x_h.guard"}],
            "guard": {"addr": 0x30, "block_bytes": 32, "block_ver": 1, "edge_sensors": 8, "bumper_loops": 4, "range_sensors": 12,
                      "speed_mm_s": {"ok": 120.0, "limited": 100.0, "none": 60.0}, "stop_margin_mm": 30.0, "ttc_s": 1.0,
                      "outline_mm": {"axis": 225.0, "diagonal": 245.0},
                      "note": "寄存器表见 RWC-H1A-PR-001 第 9.7 节。装没装由识别芯片 h_flags 位 4 说明；没装就限速"},
            "kinematics": {"type": "x_omni", "wheel_radius_mm": 50.0, "wheel_ring_radius_mm": 194.0,
                           "center_xy_mm": [0.0, -20.0],
                           "note": "轮轴沿径向向外，滚动方向沿切向；sign 首台逐轮核对"},
        },
        "package_ref": "rwc-h1a-base",
    }


# ------------------------------------------------------------------ 手：平行夹爪（标准手）
def hand_p1():
    lim = [
        limit("force_max", 0, ["grip_force", "close_to_force.force"], {"arg": "reject", "property": "stop"}, mx=20.0, human_adjustable=True),
        limit("speed_max", 1, ["open.speed", "close_to_force.speed"], {"arg": "clamp"}, mx=40.0, human_adjustable=True),
        limit("width_range", 2, ["open.width"], {"arg": "clamp"}, mx=56.0, mn=0.0),
        limit("grip_temp_max", 3, ["temp"], {"property": "stop"}, mx=70.0),
    ]
    props = [
        prop("opening", 0, "mm", [0.0, 56.0], "两指间距", "Distance between fingers", rate=50),
        prop("grip_force", 1, "N", [0.0, 40.0], "夹持力（A 指称重梁）", "Grip force", rate=80, limit="force_max", monitor=80),
        prop("temp", 2, "°C", [-20.0, 100.0], "夹爪舵机 S6 温度", "S6 temperature", rate=2, limit="grip_temp_max", monitor=2),
        prop("load", 3, "%", [-300.0, 300.0], "夹爪舵机负载（额定扭矩的百分比）", "S6 load"),
        prop("holding", 4, None, None, "是否夹着东西（夹持力 > 0.5 N 且开口没到 0）", "Holding an object", typ="boolean"),
        prop("fingertip_kit", 5, None, None, "装的是哪种指尖：hard 硬指、finray 软指", "Fingertip kit", typ="enum",
             values=["hard", "finray"], rate=1),
    ]
    acts = [
        action("open", 0, [num("width", "mm", [0.0, 56.0], "张到多宽", "Target width", limit="width_range"),
                           num("speed", "mm/s", [2.0, 60.0], "速度", "Speed", limit="speed_max")],
               "张开到指定宽度", "Open to the given width", effects=["opening", "grip_force"]),
        action("close_to_force", 1, [num("force", "N", [0.5, 40.0], "目标夹持力", "Target grip force", limit="force_max"),
                                     num("speed", "mm/s", [2.0, 60.0], "速度", "Speed", limit="speed_max")],
               "合拢，夹持力到目标值后保持", "Close until the grip force reaches the target, then hold", timeout=5000,
               effects=["opening", "grip_force", "holding"]),
        stop_action(2),
        action("set_fingertip_kit", 3, [{"id": "kit", "type": "enum", "values": ["hard", "finray"],
                                         "description": zh_en("指尖种类", "Kit")}],
               "换指尖后告诉核心装的是哪种（软指的夹持力上限自动降到 8 N）", "Declare the fitted fingertip kit",
               callers=("human",), pre=()),
    ]
    evs = [
        event("over_force", 0, "critical", "夹持力超过上限，已停止并松开 2 mm", "Grip force above the limit; stopped",
              data=over_data("N"), reaction="stop", source="core"),
        limit_exceeded(),
        event("grasp_lost", 1, "warning", "夹着的东西滑掉了（夹持力从 0.5 N 以上掉到 0.5 N 及以下）", "Object slipped out",
              data=[num("force", "N", [0, 50], "夹持力", "Force")]),
        event("overheat", 2, "critical", "夹爪舵机过热，已停止", "Gripper servo overheated; stopped",
              data=over_data("°C"), reaction="stop", source="core"),
        event("disconnected", 255, "warning", "手部模块掉线或被拔出", "Hand module disconnected", data=[txt("reason", "断开原因", "Why it disconnected")], source="core"),
    ]
    return {
        "rwc_manifest": "2.0",
        "identity": identity(0x1101, "RWC-HAND-P1", "function", "平行夹爪（带力觉）", "Parallel gripper with force sensing"),
        "interface": {"type": "h_bus", "i2c_speed_khz": 400},
        "power": {"v5_max_ma": 50, "v5_peak_ma": 80, "v12_max_ma": 800, "v12_peak_ma": 2500, "input_cap_uf": 47,
                  "reports_current": False},
        "mechanical": {"size": "H", "fixation": "locked", "lock_means": ["h_latch"]},
        "limits": lim, "properties": props, "actions": acts, "events": evs,
        "safe_state": {"description": zh_en("舵机保持当前开口（夹着的东西不松）", "Servo holds the current opening"),
                       "bus": [{"op": "hold_all"}]},
        "x_h": {"port_kind": "wrist", "servo_baud": 1000000,
                "servos": [{"id": 6, "joint": "grip", "model": "ST3215", "steps_per_rev": 4096, "sign": 1,
                            "mm_per_rad": 20.0, "note": "齿轮 m1 z20，两指各走 10 mm/rad"}],
                "i2c": [{"addr": 0x2A, "part": "NAU7802", "use": "A 指称重梁，80 Hz"}],
                "finray_force_max": 8.0},
        "x_tool": {"tcp_offset_mm": [0.0, 0.0, 108.5], "tcp_by_kit": {"hard": [0.0, 0.0, 108.5], "finray": [0.0, 0.0, 120.0]},
                   "frame": "腕口坐标：z 沿手指朝外，x 为开合方向；tcp_offset_mm 是装硬指时的值，装了别的指尖按 tcp_by_kit 和属性 fingertip_kit 换算"
                            "（硬指：指垫中心；软指：前缘中段）",
                   "mass_g": 275},
        "package_ref": "rwc-hand-p1",
    }


# ------------------------------------------------------------------ 手：吸盘手（v2 智能型，I2C 标准寄存器块）
def hand_v1():
    lim = [
        limit("vacuum_min", 0, ["grip.target", "vacuum"], {"arg": "clamp"}, mn=-70000.0),
        limit("pump_time_max", 1, ["grip.hold_s"], {"arg": "clamp"}, mx=120.0, human_adjustable=True),
        limit("pump_temp_max", 2, ["temp"], {"property": "stop"}, mx=60.0),
        limit("pump_current_max", 3, ["pump_current"], {"property": "power_off"}, mx=900.0),
    ]
    props = [
        prop("vacuum", 0, "Pa", [-100000.0, 0.0], "吸盘内表压（负值，越小吸得越紧）", "Cup gauge pressure", rate=50),
        prop("holding", 1, None, None, "是否吸住（表压低于 -15 kPa 并保持 0.3 s）", "Object held", typ="boolean"),
        prop("pump_on", 2, None, None, "泵是否在转", "Pump running", typ="boolean"),
        prop("temp", 3, "°C", [-20.0, 100.0], "泵电机附近温度", "Pump temperature", rate=2, limit="pump_temp_max", monitor=2),
        prop("pump_current", 4, "mA", [0.0, 2000.0], "泵电流（12 V 侧）", "Pump current", rate=20, limit="pump_current_max", monitor=20),
    ]
    acts = [
        action("grip", 0, [num("target", "Pa", [-70000.0, -10000.0], "目标表压", "Target gauge pressure", limit="vacuum_min"),
                           num("hold_s", "s", [1.0, 600.0], "最长保持多久（到时自动放）", "Max hold time", limit="pump_time_max")],
               "开泵吸住；到目标真空后泵间歇补气保持", "Start suction and hold", timeout=4000, effects=["vacuum", "holding", "pump_on"]),
        action("release", 1, [], "停泵、开泄气阀放下东西", "Stop the pump and vent", effects=["vacuum", "holding", "pump_on"]),
        stop_action(2),
    ]
    evs = [
        event("no_seal", 0, "warning", "吸不住：2 s 内表压没到 -15 kPa（表面不平、漏气或太小）", "No seal within 2 s"),
        event("seal_lost", 1, "warning", "吸住的东西掉了或漏气", "Seal lost while holding",
              data=[num("vacuum", "Pa", [-100000, 0], "表压", "Pressure")]),
        event("overheat", 2, "critical", "泵过热，已停", "Pump overheated; stopped",
              data=over_data("°C"), reaction="stop", source="core"),
        limit_exceeded(),
        event("disconnected", 255, "warning", "吸盘手掉线或被拔出", "Suction hand disconnected", data=[txt("reason", "断开原因", "Why it disconnected")], source="core"),
    ]
    return {
        "rwc_manifest": "2.0",
        "identity": identity(0x1102, "RWC-HAND-V1", "function", "吸盘手", "Suction hand"),
        "interface": {"type": "smart", "i2c_address": 0x40, "i2c_speed_khz": 400},
        "power": {"v5_max_ma": 60, "v5_peak_ma": 100, "v12_max_ma": 500, "v12_peak_ma": 900, "input_cap_uf": 47,
                  "reports_current": True},
        "mechanical": {"size": "H", "fixation": "locked", "lock_means": ["h_latch"]},
        "limits": lim, "properties": props, "actions": acts, "events": evs,
        "safe_state": {"description": zh_en(
                            "固件向 0x05 写 0x02（STOP）停泵，过流保护（power_off）同时切断腕口 5 V/12 V。"
                            "当前 BOM 电磁阀为二位三通常态通大气，12 V 断电或急停时会立即泄气；"
                            "如需断电保压须改用单向阀+常闭泄气阀（未选用）。",
                            "Firmware writes 0x05=0x02 (STOP) to stop the pump; power_off fault also cuts wrist 5 V/12 V. "
                            "The current BOM 3/2 valve is normally open to atmosphere and vents immediately on 12 V loss / E-stop; "
                            "a check valve + NC vent valve (not fitted) is required to hold vacuum without power."),
                       "registers": [{"reg": 0x05, "write": 0x02}]},
        "x_h": {"port_kind": "wrist",
                "mcu": "智能型：I²C 0x40（看门狗 500 ms；0x40 事件序号与 v2 草案 EVT_POP 有差异，见 PR-001 第 6.4.2 节；V1 板 MCU 固件与原理图尚未入库）"},
        "x_tool": {"tcp_offset_mm": [0.0, 0.0, 96.0], "compliance_mm": 10.0, "frame": "腕口坐标：z 沿吸盘轴朝外",
                   "mass_g": 205},
        "package_ref": "rwc-hand-v1",
    }


# ------------------------------------------------------------------ 工具：触控笔（被动，只有识别芯片）
def tool_t1():
    return {
        "rwc_manifest": "2.0",
        "identity": identity(0x1103, "RWC-TOOL-T1", "passive_tool", "触控笔工具", "Touch stylus tool"),
        "interface": {"type": "passive"},
        "power": {"v5_max_ma": 0, "v5_peak_ma": 0, "v12_max_ma": 0, "v12_peak_ma": 0, "input_cap_uf": 0, "reports_current": False},
        "mechanical": {"size": "H", "fixation": "locked", "lock_means": ["h_latch"]},
        "properties": [], "actions": [], "events": [
            event("disconnected", 255, "warning", "工具被拔出", "Tool removed", data=[txt("reason", "断开原因", "Why it disconnected")], source="core")],
        "x_h": {"port_kind": "wrist", "note": "无源：只有识别芯片；笔尖经导线接腕口 USB 地"},
        "x_tool": {"tcp_offset_mm": [0.0, 0.0, 124.0], "compliance_mm": 6.0, "tip": "Φ8 导电橡胶笔头，弹簧行程 6 mm",
                   "press_force_n": [1.0, 3.0], "frame": "腕口坐标：z 沿笔朝外", "mass_g": 90,
                   "agent_tools": ["tap_at"]},
        "package_ref": "rwc-tool-t1",
    }


# ------------------------------------------------------------------ 工具：通用 1/4″-20 腕座（被动，只有识别芯片）
def tool_g1():
    return {
        "rwc_manifest": "2.0",
        "identity": identity(0x1104, "RWC-TOOL-G1", "passive_tool", "通用 1/4″-20 腕座", "Universal 1/4\"-20 wrist mount"),
        "interface": {"type": "passive"},
        "power": {"v5_max_ma": 0, "v5_peak_ma": 0, "v12_max_ma": 0, "v12_peak_ma": 0, "input_cap_uf": 0, "reports_current": False},
        "mechanical": {"size": "H", "fixation": "locked", "lock_means": ["h_latch"]},
        "limits": [], "properties": [], "actions": [], "events": [
            event("disconnected", 255, "warning", "工具被拔出", "Tool removed", data=[txt("reason", "断开原因", "Why it disconnected")], source="core")],
        "x_h": {"port_kind": "wrist",
                "note": "无源：仅含 DS28E07 识别芯片（与 T1 同规格，无自研 MCU）；中心 Φ23.0 mm 过线孔支持可选无源腕口 USB 2.0 透传"},
        "x_tool": {"tcp_offset_mm": [0.0, 0.0, 50.0],
                   "frame": "腕口坐标：z 沿腕座朝外；50.0 mm 为硬质 PETG 顶安装面（1.5 mm TPU 防滑垫未压紧高出 0.5 mm 至 50.5 mm，锁紧后压平至 50.0 mm）",
                   "mount": "1/4\"-20 × 1/2\"（12.7 mm，ISO 1222 螺柱伸出 4.9 mm 至 z = 54.9 mm）；2 × Φ3.1 × 5 mm 防转销孔（y = ±14.0 mm）",
                   "envelope_mm": {"body_dia": 64.0, "body_h": 46.0, "pad_dia": 48.0, "mounted_h_uncompressed": 62.9, "bore_dia": 23.0},
                   "mass_g": 82,
                   "mass_note": "含腕口插头组件与 4× M3×8 + 4× M3×5.7 紧固件约 82 g（不含 M3 紧固件 77.2 g，仅模块本体 49.7 g；模型估重，未称重）",
                   "payload_max_g": 300,
                   "payload_recommended_g": 150,
                   "agent_tools": []},
        "package_ref": "rwc-tool-g1",
    }


def canonical(m) -> bytes:
    return json.dumps(m, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def main():
    out = {}
    for fn, name in ((head, "head-h1a"), (arm, "arm-h1a"), (base, "base-h1a"), (hand_p1, "hand-p1"), (hand_v1, "hand-v1"),
                     (tool_t1, "tool-t1"), (tool_g1, "tool-g1")):
        m = fn()
        with open(os.path.join(HERE, name + ".json"), "w", encoding="utf-8") as f:
            json.dump(m, f, ensure_ascii=False, indent=1)
            f.write("\n")
        dg = hashlib.sha256(canonical(m)).digest()[:8]
        out[name] = {"vendor_id": m["identity"]["vendor_id"], "product_id": m["identity"]["product_id"],
                     "model": m["identity"]["model"], "manifest_version": m["identity"]["manifest_version"],
                     "manifest_digest": dg.hex()}
    with open(os.path.join(HERE, "digests.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
        f.write("\n")
    for k, v in out.items():
        print(f"{k:10s} 0x{v['product_id']:04x} {v['model']:14s} {v['manifest_digest']}")


if __name__ == "__main__":
    main()
