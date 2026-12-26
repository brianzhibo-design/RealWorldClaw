"""台架配置：舵机编号与关节顺序、相机、力传感器、阈值。全部可配置，默认值只是占位。

舵机 ID 和关节顺序以实际使用的单臂物料清单为准——对照清单之前，下面的默认值
（S1–S5 加夹爪，ID 1–6）只是占位，**未对照实物**。
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Optional

TICKS_PER_REV = 4096          # STS3215 的位置分辨率（LeRobot v0.3.3 的 MODEL_RESOLUTION；未对照实物）


@dataclass
class JointConfig:
    name: str
    servo_id: int
    kind: str = "joint"                 # joint | gripper
    zero_ticks: int = 2048              # 关节零位对应的舵机读数；标定后会改
    invert: bool = False
    min_ticks: int = 0                  # 重放时的限幅（防止指令越界）
    max_ticks: int = 4095
    model: str = ""                     # 舵机型号（设计值）
    reduction: Optional[str] = None     # 减速比；没核对到就是 None
    limit_deg: Optional[list] = None    # 软件限位 [最小, 最大]（度，零位 = 设计图里的自然位）；设计值
    hard_limit: bool = False            # True = limit_deg 是必须守的限位，标定写回不得放宽（SO-101 肩转 ±60°）
    teach_torque_off: bool = True       # 拖动示教时是否关这个关节的扭矩（夹爪保持扭矩，设 False）
    optional: bool = False              # 随可换模块插拔：总线上没有它时按另一种模块处理
    stroke_mm: Optional[float] = None   # 夹爪开口行程（毫米）；刻度与毫米的换算还没有标定
    open_ticks: Optional[int] = None    # 夹爪“开”“合”对应的刻度（占位，没有标定）
    closed_ticks: Optional[int] = None
    ramp_ticks_s: float = 800.0         # 夹爪开合命令的速度斜坡（刻度/秒）

    def to_rad(self, ticks: float) -> float:
        rad = (ticks - self.zero_ticks) * 2.0 * math.pi / TICKS_PER_REV
        return -rad if self.invert else rad

    def from_rad(self, rad: float) -> float:
        r = -rad if self.invert else rad
        return r * TICKS_PER_REV / (2.0 * math.pi) + self.zero_ticks

    def apply_limit_deg(self) -> None:
        """由 `limit_deg` 和 `zero_ticks` 算出 `min_ticks / max_ticks`（零位或方向改了要重算）。"""
        if not self.limit_deg:
            return
        a, b = (self.from_rad(math.radians(d)) for d in self.limit_deg)
        self.min_ticks = int(max(0, min(4095, round(min(a, b)))))
        self.max_ticks = int(max(0, min(4095, round(max(a, b)))))


@dataclass
class CameraConfig:
    name: str                           # wrist | overview（名字会进文件名和 LeRobot 的视频键）
    device: Any = 0                     # 设备序号或路径
    fourcc: str = ""                    # 像素格式，如 MJPG；空 = 不设
    exposure: Optional[float] = None    # 固定曝光（设备自己的单位）；空 = 自动。测同步时要固定得短
    fps: int = 30
    width: int = 640
    height: int = 480
    primary: bool = False               # 导出时以主相机的帧为时间基准
    intrinsics: Optional[dict] = None   # 标定后填：fx fy cx cy 与畸变；没标定就是 None


@dataclass
class ForceConfig:
    enabled: bool = False
    sensor: str = "nau7802"
    rate_hz: float = 80.0
    gain: float = 1.0                   # 原始读数 → 牛顿，需要标定；未标定时 force_n 不可信
    offset: float = 0.0
    i2c_bus: str = ""                   # 例如 /dev/i2c-1；空 = 没有接
    i2c_address: int = 0                # 7 位地址
    i2c_speed_hz: int = 0               # 总线速率（仅记录；要在系统里设置）
    adc_rate_sps: int = 80
    pga_gain: int = 128
    calibration_file: str = ""          # 零点与量程标定文件（按夹爪编号区分）


@dataclass
class BusConfig:
    port: str = "/dev/ttyACM0"
    baudrate: int = 1_000_000           # LeRobot v0.3.3 的 DEFAULT_BAUDRATE
    timeout_s: float = 0.05
    use_sync_read: bool = True


@dataclass
class ProtectionConfig:
    """重放时的保护阈值。保守的占位值：负载单位未核实，电流上限没有对照电源和舵机手册。"""

    enabled: bool = True
    load_limit_fraction: float = 0.6        # 负载超过 load_mask 的这个比例算超限
    # 总线电流上限（有 INA226 才用）。依据（均为设计值/估算，**待实测**）：电源 6.67 A，保险 7.5 A，
    # 夹爪限力后峰值约 5.5 A，正常平均 2–3 A。所以取 6.0 A：高于估算峰值 5.5 A（正常夹取不误停），
    # 低于电源额定 6.67 A 与保险 7.5 A（先于保险动作）。裕量只有 0.5 A：到货后记下实测峰值，
    # 按“峰值 × 1.1，且不超过 6.5 A”重定。
    # 旧值 2 A 低于正常平均电流，正常运行就会触发。
    current_limit_ma: float = 6000.0
    consecutive_samples: int = 3            # 连续这么多个采样都超限才停（50 Hz 下约 60 ms）
    shunt_ohm: float = 0.01                 # INA226 分流电阻 10 mΩ（模块丝印 R010；买到别的阻值要改这里）
    ina226_i2c_bus: str = ""                # INA226 所在的 I²C 设备；空 = 没接，不读总电流（接在哪条到货时填）
    ina226_address: int = 0x40              # INA226 默认地址；模块上的地址跳线改了就要改这里（未核对）
    servo_current_limit_ma: float = 1200.0  # 单个舵机的电流上限（占位，没对照舵机手册）
    # 夹爪的单舵机电流上限，单独一项。夹住东西时夹爪电流会停在舵机自己的保护电流附近（250 格，按 6.5 mA/格约 1.6 A，
    # 单位未核实），所以软件上限必须放在它之上：让舵机自己限流，软件只管真故障（卡死、短路）。
    # 低于舵机自身保护电流的话，一夹住东西软件就关扭矩，东西会掉。2000 mA ≈ 1.23 倍，**待实测**：
    # 抓取测试前先测夹爪夹持电流，再定这个值（要求 > 夹持电流峰值，且 > 舵机保护电流）。
    gripper_servo_current_limit_ma: float = 2000.0
    # 按关节覆盖：{关节名: {"load_limit_fraction": x, "current_limit_ma": y}}；没写的关节用上面的默认值。
    # 占位值，到货实测后再定。
    per_joint: dict = field(default_factory=dict)

    def load_fraction_for(self, joint_name: str) -> float:
        return float(self.per_joint.get(joint_name, {}).get("load_limit_fraction", self.load_limit_fraction))

    def servo_current_limit_for(self, joint_name: str, kind: str = "joint") -> float:
        """按关节覆盖优先；没覆盖时夹爪用 `gripper_servo_current_limit_ma`，其余用 `servo_current_limit_ma`。"""
        default = self.gripper_servo_current_limit_ma if kind == "gripper" else self.servo_current_limit_ma
        return float(self.per_joint.get(joint_name, {}).get("current_limit_ma", default))


@dataclass
class GripperLimitConfig:
    """从臂夹爪的舵机限力，照 LeRobot so_follower 的做法。夹住东西后夹爪会一直堵转（约 2.7 A），不限力会压过量程。
    寄存器地址和数值已对照 LeRobot 源码（v0.3.3 tables.py、main 的 so_follower.py），
    **未对照飞特手册、未在真舵机上写过**；连上后写完会读回来核对。"""

    enabled: bool = True
    max_torque_limit: int = 500
    protection_current: int = 250
    overload_torque: int = 25


@dataclass
class TeleopConfig:
    """主从遥操作：读主臂位置、写到从臂当目标位置。全部占位，没有在真机上定过。"""

    enabled: bool = False
    max_step_ticks: int = 60                # 每个周期从臂目标最多变化这么多刻度（限速；50 Hz 时约 264°/s）
    max_start_gap_ticks: int = 300          # 开始前主从位置差超过这个值就拒绝启动（约 26°），先把主臂摆到从臂旁边
    soft_start_s: float = 1.5               # 开始时从臂从当前位置缓慢过渡到主臂位置的时间


@dataclass
class LeaderConfig:
    """主臂：另一条舵机总线上的另一组舵机，关节名与从臂一一对应。主臂各关节的减速比可以不同。"""

    bus: BusConfig = field(default_factory=lambda: BusConfig(port="/dev/rwc_leader"))
    joints: list[JointConfig] = field(default_factory=list)


@dataclass
class RigConfig:
    module_id: str = "UNSET"            # 以后从接口上的 ID 芯片读；现在写在配置里
    bench_id: str = "bench-0"
    joints: list[JointConfig] = field(default_factory=list)
    sample_hz: float = 100.0            # 舵机总线轮询频率；总线跟不上时实测频率会低于它，质检会发现
    cameras: list[CameraConfig] = field(default_factory=list)
    force: ForceConfig = field(default_factory=ForceConfig)
    bus: BusConfig = field(default_factory=BusConfig)
    protection: ProtectionConfig = field(default_factory=ProtectionConfig)
    leader: Optional[LeaderConfig] = None           # 有主臂 = 主从遥操作台架；None = 原来的拖动示教台架
    teleop: TeleopConfig = field(default_factory=TeleopConfig)
    gripper_limits: GripperLimitConfig = field(default_factory=GripperLimitConfig)
    current_ma_per_lsb: float = 6.5     # 舵机电流寄存器的换算系数；**未核对**
    current_unit_verified: bool = False
    module_kind: str = "gripper"        # 当前插的模块：gripper | wiper（按总线上能 ping 到的舵机判断）
    config_status: str = "placeholder"  # placeholder | design_value_unverified | verified
    config_source: str = ""
    load_mask: int = 0x3FF              # 负载寄存器的幅值位（假设 10 位，**未核实**）；只用于判断是否顶到上限
    temperature_warn_c: float = 60.0
    software_version: str = "rig-0.1.0"
    consent_version: str = "consent-bench-draft"     # 占位，同意书文本还没有

    def joint_names(self) -> list[str]:
        return [j.name for j in self.joints]

    def without_optional(self, present_ids: set) -> "RigConfig":
        """按总线上实际能连到的舵机，去掉没连到的可选关节（如擦拭模块没有夹爪舵机），返回新配置。"""
        import copy
        cfg = copy.deepcopy(self)
        missing = [j for j in cfg.joints if j.servo_id not in present_ids]
        if any(not j.optional for j in missing):
            names = [j.name for j in missing if not j.optional]
            raise ValueError(f"必需的关节没有应答：{names}")
        cfg.joints = [j for j in cfg.joints if j.servo_id in present_ids]
        if cfg.module_kind in ("gripper", "wiper"):
            cfg.module_kind = "wiper" if missing else "gripper"
        return cfg

    def primary_camera(self) -> CameraConfig:
        for c in self.cameras:
            if c.primary:
                return c
        return self.cameras[0]

    def calibration(self) -> dict:
        """写进每个采集包的标定。calibration_id 是其余内容规范化 JSON 的 sha256 前 12 位（不含 id 本身，不循环）。"""
        body = {
            "joints": [{"name": j.name, "servo_id": j.servo_id, "kind": j.kind, "zero_ticks": j.zero_ticks,
                        "invert": j.invert, "min_ticks": j.min_ticks, "max_ticks": j.max_ticks} for j in self.joints],
            "ticks_per_rev": TICKS_PER_REV,
            "cameras": {c.name: {"width": c.width, "height": c.height, "fps": c.fps, "intrinsics": c.intrinsics}
                        for c in self.cameras},
            "force": asdict(self.force),
            "load_mask": self.load_mask,
            "module_kind": self.module_kind,
            "leader": None if self.leader is None else {
                "joints": [{"name": j.name, "servo_id": j.servo_id, "zero_ticks": j.zero_ticks, "invert": j.invert,
                            "min_ticks": j.min_ticks, "max_ticks": j.max_ticks, "model": j.model,
                            "reduction": j.reduction} for j in self.leader.joints]},
            "teleop": asdict(self.teleop) if self.leader is not None else None,
            "current": {"register": 69, "ma_per_lsb": self.current_ma_per_lsb, "verified": self.current_unit_verified},
        }
        digest = hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:12]
        return {"calibration_id": digest, "module_id": self.module_id, **body}

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "RigConfig":
        data = dict(data)
        return cls(
            module_id=data.get("module_id", "UNSET"), bench_id=data.get("bench_id", "bench-0"),
            joints=[JointConfig(**j) for j in data.get("joints", [])],
            sample_hz=float(data.get("sample_hz", 100.0)),
            cameras=[CameraConfig(**c) for c in data.get("cameras", [])],
            force=ForceConfig(**data.get("force", {})), bus=BusConfig(**data.get("bus", {})),
            protection=ProtectionConfig(**data.get("protection", {})),
            leader=None if not data.get("leader") else LeaderConfig(
                bus=BusConfig(**data["leader"].get("bus", {"port": "/dev/rwc_leader"})),
                joints=[JointConfig(**j) for j in data["leader"].get("joints", [])]),
            teleop=TeleopConfig(**data.get("teleop", {})),
            gripper_limits=GripperLimitConfig(**data.get("gripper_limits", {})),
            load_mask=int(data.get("load_mask", 0x3FF)),
            module_kind=data.get("module_kind", "gripper"),
            current_ma_per_lsb=float(data.get("current_ma_per_lsb", 6.5)),
            current_unit_verified=bool(data.get("current_unit_verified", False)),
            config_status=data.get("config_status", "placeholder"), config_source=data.get("config_source", ""),
            temperature_warn_c=float(data.get("temperature_warn_c", 60.0)),
            software_version=data.get("software_version", "rig-0.1.0"),
            consent_version=data.get("consent_version", "consent-bench-draft"),
        )


def default_config() -> RigConfig:
    """占位配置：S1–S5 加夹爪，舵机 ID 1–6，两路相机，力传感器未启用。"""
    joints = [JointConfig(f"s{i}", i) for i in range(1, 6)] + [
        JointConfig("gripper", 6, kind="gripper", open_ticks=2600, closed_ticks=1700)]
    cameras = [CameraConfig("wrist", 0, primary=True), CameraConfig("overview", 1)]
    return RigConfig(joints=joints, cameras=cameras)


def design_config() -> RigConfig:
    """RWC-B1 单臂台架第一台的设计值（来自硬件接口配置）。**设计值，未实测，到货逐项核对**：
    舵机型号与减速比、软件限位、设备名、相机设定、力传感器的总线与地址。
    零位 `zero_ticks` 仍是占位 2048（要在实物上标定），所以由限位换算出的刻度也只是占位。"""
    spec = [  # 名字, ID, 型号, 减速比, 限位(度)
        ("s1", 1, "STS3250", None, [-30, 120]), ("s2", 2, "ST3215", "1:345", [-20, 10]),
        ("s3", 3, "STS3250", None, [0, 105]), ("s4", 4, "ST3215", "1:345", [-85, 85]),
        ("s5", 5, "ST3215", "1:345", [-90, 90]),
    ]
    joints = [JointConfig(n, i, model=m, reduction=r, limit_deg=lim) for n, i, m, r, lim in spec]
    joints.append(JointConfig("gripper", 6, kind="gripper", model="ST3215", reduction="1:345", teach_torque_off=False,
                              optional=True, stroke_mm=56.0, open_ticks=2600, closed_ticks=1700))
    for j in joints:
        j.apply_limit_deg()
    cameras = [
        CameraConfig("wrist", "/dev/rwc_cam_wrist", fourcc="MJPG", fps=30, width=640, height=480, primary=True),
        CameraConfig("overview", "/dev/rwc_cam_scene", fourcc="MJPG", fps=30, width=640, height=480),
    ]
    force = ForceConfig(enabled=True, rate_hz=80.0, i2c_bus="/dev/i2c-1", i2c_address=0x2A, i2c_speed_hz=50_000,
                        adc_rate_sps=80, pga_gain=128)
    return RigConfig(bench_id="rwc-b1-1", joints=joints, sample_hz=50.0, cameras=cameras, force=force,
                     bus=BusConfig(port="/dev/rwc_arm", baudrate=1_000_000),
                     config_status="design_value_unverified",
                     config_source="硬件接口配置（设计值，到货核对）")


def so101_config() -> RigConfig:
    """SO-101 Pro 主从臂台架（计划用现成的主从臂，采集软件装在从臂一侧，尚未到货）。

    **全部是占位或资料值，没有对照实物**：关节名与顺序按 LeRobot 的 SO-101 约定，舵机 ID 1–6，零位 2048，
    限位是占位（标定后以实测行程为准），主臂各关节的减速比取自资料、各关节不同、未核对。
    主从两条总线各自独立（设备名 `/dev/rwc_arm`、`/dev/rwc_leader`），两边 ID 都是 1–6。"""
    names = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll", "gripper"]
    follower_red = "1:345"
    leader_red = ["1:191", "1:345", "1:191", "1:147", "1:147", "1:147"]       # 取自资料，未核对
    limits = [[-60, 60], [-100, 100], [-97, 97], [-95, 95], [-160, 160], [0, 100]]    # 占位，标定后改
    follower = [JointConfig(n, i + 1, kind="gripper" if n == "gripper" else "joint", model="STS3215",
                            reduction=follower_red, limit_deg=None if n == "gripper" else limits[i],
                            teach_torque_off=False, open_ticks=2600, closed_ticks=1700 if n == "gripper" else None)
                for i, n in enumerate(names)]
    for j in follower:
        if j.kind != "gripper":
            j.open_ticks = j.closed_ticks = None
        j.hard_limit = j.name == "shoulder_pan"          # 布置要求：肩转限 ±60°，不转向操作者一侧
        j.apply_limit_deg()
    leader = [JointConfig(n, i + 1, kind="gripper" if n == "gripper" else "joint", model="STS3215",
                          reduction=leader_red[i], limit_deg=None if n == "gripper" else limits[i])
              for i, n in enumerate(names)]
    for j in leader:
        j.apply_limit_deg()
    cameras = [
        CameraConfig("wrist", "/dev/rwc_cam_wrist", fourcc="MJPG", fps=30, width=640, height=480, primary=True),
        CameraConfig("overview", "/dev/rwc_cam_scene", fourcc="MJPG", fps=30, width=640, height=480),
    ]
    # 夹爪不在这里写电流上限：它用 `gripper_servo_current_limit_ma`（高于舵机自身保护电流）
    prot = ProtectionConfig(per_joint={n: ({"load_limit_fraction": 0.6} if n == "gripper"
                                           else {"load_limit_fraction": 0.6, "current_limit_ma": 1200.0})
                                       for n in names})
    return RigConfig(bench_id="so101-1", joints=follower, sample_hz=50.0, cameras=cameras,
                     bus=BusConfig(port="/dev/rwc_arm", baudrate=1_000_000), protection=prot,
                     leader=LeaderConfig(bus=BusConfig(port="/dev/rwc_leader", baudrate=1_000_000), joints=leader),
                     teleop=TeleopConfig(enabled=True), module_kind="so101",
                     config_status="design_value_unverified",
                     config_source="SO-101 Pro 主从臂；型号、减速比、限位为资料值或占位，到货核对")


def load_config(path: str | Path) -> RigConfig:
    return RigConfig.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def save_config(config: RigConfig, path: str | Path) -> None:
    Path(path).write_text(json.dumps(config.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
