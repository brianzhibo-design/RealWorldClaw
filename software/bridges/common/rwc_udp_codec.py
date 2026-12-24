#!/usr/bin/env python3
"""Pure-stdlib UDP/JSON wire codec and loopback helpers for `rwc-pilot --bridge-udp`.

Matches the exact wire schemas in `software/rust-pilot/crates/rwc-brain/src/bridge.rs`
and the 12 revolute + 4 prismatic finger joints in
`hardware/humanoid-a/description/rwc_h1a.urdf`.

Design stage / host simulation notice:
No physical RWC-H1A robot has been printed, energized, or field-tested yet.
Physical hardware actuation in `rwc-pilot` remains locked without `--mode hardware-armed`.
"""

from __future__ import annotations

import json
import math
import socket
import threading
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any

BRIDGE_TELEMETRY_SCHEMA = "rwc.bridge.telemetry.v1"
BRIDGE_COMMAND_SCHEMA = "rwc.bridge.command.v1"
BRIDGE_ACK_SCHEMA = "rwc.bridge.ack.v1"

DEFAULT_BRIDGE_HOST = "127.0.0.1"
DEFAULT_BRIDGE_PORT = 9450
DEFAULT_BRIDGE_ADDR = f"{DEFAULT_BRIDGE_HOST}:{DEFAULT_BRIDGE_PORT}"
MAX_BRIDGE_DATAGRAM_BYTES = 2048

FINRAY_MAX_FORCE_N = 8.0
GRIPPER_WIDTH_RANGE_MM = (0.0, 56.0)

# Exact 12 revolute joints in `hardware/humanoid-a/description/rwc_h1a.urdf`
# and `URDF_REVOLUTE_JOINT_NAMES` in `software/rust-pilot/crates/rwc-brain/src/bridge.rs`.
URDF_REVOLUTE_JOINT_NAMES: tuple[str, ...] = (
    "j_neck_yaw",
    "j_neck_pitch",
    "j_r_s1",
    "j_r_s2",
    "j_r_s3",
    "j_r_s4",
    "j_r_s5",
    "j_l_s1",
    "j_l_s2",
    "j_l_s3",
    "j_l_s4",
    "j_l_s5",
)

# Exact 4 prismatic gripper finger joints in `rwc_h1a.urdf` (`limit=[0, 0.028]` m).
URDF_PRISMATIC_FINGER_NAMES: tuple[str, ...] = (
    "j_l_finger_a",
    "j_l_finger_b",
    "j_r_finger_a",
    "j_r_finger_b",
)

URDF_ALL_ACTUATED_JOINT_NAMES: tuple[str, ...] = (
    URDF_REVOLUTE_JOINT_NAMES + URDF_PRISMATIC_FINGER_NAMES
)

VALID_BRIDGE_COMMANDS: frozenset[str] = frozenset(
    {
        "ping",
        "estop",
        "arm",
        "disarm",
        "resume",
        "move_arm",
        "nudge_tcp",
        "drive_base",
        "set_gripper",
        "grip_until_force",
        "look_at",
    }
)

VALID_SIDES: frozenset[str] = frozenset({"left", "right"})


class BridgeCodecError(ValueError):
    """Raised when a UDP bridge datagram violates schema, finiteness, or MTU limits."""


def _require_finite_float(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise BridgeCodecError(f"field {field!r} must be a finite number, got {type(value).__name__}")
    out = float(value)
    if not math.isfinite(out):
        raise BridgeCodecError(f"field {field!r} must be finite (no NaN/Inf)")
    return out


def _require_int(value: Any, field: str, *, minimum: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise BridgeCodecError(f"field {field!r} must be an integer, got {type(value).__name__}")
    if minimum is not None and value < minimum:
        raise BridgeCodecError(f"field {field!r} must be >= {minimum}, got {value}")
    return value


def _require_bool(value: Any, field: str) -> bool:
    if not isinstance(value, bool):
        raise BridgeCodecError(f"field {field!r} must be a bool, got {type(value).__name__}")
    return value


def _require_str(value: Any, field: str) -> str:
    if not isinstance(value, str):
        raise BridgeCodecError(f"field {field!r} must be a str, got {type(value).__name__}")
    return value


def _require_finite_vec(value: Any, length: int, field: str) -> tuple[float, ...]:
    if not isinstance(value, (list, tuple)) or len(value) != length:
        raise BridgeCodecError(f"field {field!r} must be a sequence of length {length}")
    return tuple(_require_finite_float(v, f"{field}[{i}]") for i, v in enumerate(value))


def _check_datagram_size(raw: bytes) -> None:
    if len(raw) == 0:
        raise BridgeCodecError("empty UDP bridge datagram")
    if len(raw) > MAX_BRIDGE_DATAGRAM_BYTES:
        raise BridgeCodecError(
            f"datagram {len(raw)} B exceeds MTU limit {MAX_BRIDGE_DATAGRAM_BYTES} B"
        )


def _decode_json_object(raw: bytes) -> dict[str, Any]:
    _check_datagram_size(raw)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise BridgeCodecError(f"invalid UTF-8 datagram: {exc}") from exc

    def _reject_constant(token: str) -> Any:
        raise BridgeCodecError(f"non-standard JSON numeric constant rejected: {token}")

    try:
        obj = json.loads(text, parse_constant=_reject_constant)
    except json.JSONDecodeError as exc:
        raise BridgeCodecError(f"malformed JSON datagram: {exc}") from exc
    if not isinstance(obj, dict):
        raise BridgeCodecError("UDP bridge datagram must be a JSON object")
    return obj


def _encode_json_object(obj: dict[str, Any]) -> bytes:
    try:
        raw = json.dumps(obj, separators=(",", ":"), allow_nan=False).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise BridgeCodecError(f"failed to encode JSON datagram: {exc}") from exc
    _check_datagram_size(raw)
    return raw


def parse_host_port(spec: str) -> tuple[str, int]:
    """Parse `HOST:PORT` string into `(host, port)` with bounds validation."""
    host, sep, port_s = spec.rpartition(":")
    if not sep or not host or not port_s:
        raise BridgeCodecError(f"expected HOST:PORT, got {spec!r}")
    try:
        port = int(port_s)
    except ValueError as exc:
        raise BridgeCodecError(f"invalid port in {spec!r}") from exc
    if not (0 <= port <= 65535):
        raise BridgeCodecError(f"port out of range 0..=65535: {port}")
    return host, port


def deg_to_rad_list(values_deg: list[float] | tuple[float, ...]) -> list[float]:
    """Convert finite joint angles from degrees to radians."""
    return [math.radians(_require_finite_float(v, f"deg[{i}]")) for i, v in enumerate(values_deg)]


def rad_to_deg_list(values_rad: list[float] | tuple[float, ...]) -> list[float]:
    """Convert finite joint angles from radians to degrees."""
    return [math.degrees(_require_finite_float(v, f"rad[{i}]")) for i, v in enumerate(values_rad)]


def gripper_width_mm_to_finger_m(width_mm: float) -> float:
    """Convert total parallel jaw opening in mm (`0..56`) to URDF half-width in meters (`0..0.028`)."""
    val = _require_finite_float(width_mm, "width_mm")
    clamped = max(GRIPPER_WIDTH_RANGE_MM[0], min(GRIPPER_WIDTH_RANGE_MM[1], val))
    return clamped * 0.0005


def load_urdf_joint_names(urdf_path: str | Path) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Parse `(revolute_names, prismatic_names)` in document order from a URDF file."""
    tree = ET.parse(Path(urdf_path))
    root = tree.getroot()
    revolute: list[str] = []
    prismatic: list[str] = []
    for joint in root.findall("joint"):
        jtype = joint.attrib.get("type", "")
        name = joint.attrib.get("name", "")
        if jtype == "revolute":
            revolute.append(name)
        elif jtype == "prismatic":
            prismatic.append(name)
    return tuple(revolute), tuple(prismatic)


@dataclass(frozen=True)
class DualSide:
    """Paired left/right end-effector values."""

    left: Any
    right: Any

    def to_dict(self) -> dict[str, Any]:
        left_val = list(self.left) if isinstance(self.left, tuple) else self.left
        right_val = list(self.right) if isinstance(self.right, tuple) else self.right
        return {"left": left_val, "right": right_val}


@dataclass(frozen=True)
class RwcBridgeTelemetry:
    """MTU-safe (`<= 2048 B`) outbound UDP telemetry datagram (`rwc.bridge.telemetry.v1`)."""

    seq: int
    t_us: int
    mode: str
    safety_state: str
    simulation: bool
    joint_names: tuple[str, ...]
    joint_positions_deg: tuple[float, ...]
    joints_fresh: bool
    tcp_mm: DualSide
    gripper_width_mm: DualSide
    gripper_force_n: DualSide
    base_vel: tuple[float, float, float]
    ibat_ma: int | None
    estop: bool
    faults: tuple[str, ...]
    vetbook_incident_count: int
    schema: str = BRIDGE_TELEMETRY_SCHEMA

    def __post_init__(self) -> None:
        if self.schema != BRIDGE_TELEMETRY_SCHEMA:
            raise BridgeCodecError(
                f"unexpected telemetry schema {self.schema!r}, expected {BRIDGE_TELEMETRY_SCHEMA!r}"
            )
        _require_int(self.seq, "seq", minimum=0)
        _require_int(self.t_us, "t_us", minimum=0)
        _require_str(self.mode, "mode")
        _require_str(self.safety_state, "safety_state")
        _require_bool(self.simulation, "simulation")
        _require_bool(self.joints_fresh, "joints_fresh")
        _require_bool(self.estop, "estop")
        _require_int(self.vetbook_incident_count, "vetbook_incident_count", minimum=0)
        if tuple(self.joint_names) != URDF_REVOLUTE_JOINT_NAMES:
            raise BridgeCodecError(
                "joint_names must strictly match the 12 canonical URDF revolute joints"
            )
        if len(self.joint_positions_deg) != len(URDF_REVOLUTE_JOINT_NAMES):
            raise BridgeCodecError(
                f"joint_positions_deg length must be {len(URDF_REVOLUTE_JOINT_NAMES)}"
            )
        for i, val in enumerate(self.joint_positions_deg):
            _require_finite_float(val, f"joint_positions_deg[{i}]")
        _require_finite_vec(self.base_vel, 3, "base_vel")
        _require_finite_float(self.gripper_width_mm.left, "gripper_width_mm.left")
        _require_finite_float(self.gripper_width_mm.right, "gripper_width_mm.right")
        _require_finite_float(self.gripper_force_n.left, "gripper_force_n.left")
        _require_finite_float(self.gripper_force_n.right, "gripper_force_n.right")
        if self.tcp_mm.left is not None:
            _require_finite_vec(self.tcp_mm.left, 3, "tcp_mm.left")
        if self.tcp_mm.right is not None:
            _require_finite_vec(self.tcp_mm.right, 3, "tcp_mm.right")
        if self.ibat_ma is not None:
            _require_int(self.ibat_ma, "ibat_ma")

    def joint_positions_rad(self) -> tuple[float, ...]:
        """Return the 12 revolute joint angles in radians."""
        return tuple(math.radians(d) for d in self.joint_positions_deg)

    def finger_positions_m(self) -> tuple[float, float, float, float]:
        """Return `(j_l_finger_a, j_l_finger_b, j_r_finger_a, j_r_finger_b)` in meters."""
        lf = gripper_width_mm_to_finger_m(self.gripper_width_mm.left)
        rf = gripper_width_mm_to_finger_m(self.gripper_width_mm.right)
        return (lf, lf, rf, rf)

    def urdf_joint_state_rad_m(self) -> tuple[tuple[str, ...], tuple[float, ...]]:
        """Return `(16 URDF joint names, 12 rad + 4 meter positions)` for ROS 2 / Dora."""
        return (
            URDF_ALL_ACTUATED_JOINT_NAMES,
            self.joint_positions_rad() + self.finger_positions_m(),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "seq": self.seq,
            "t_us": self.t_us,
            "mode": self.mode,
            "safety_state": self.safety_state,
            "simulation": self.simulation,
            "joint_names": list(self.joint_names),
            "joint_positions_deg": list(self.joint_positions_deg),
            "joints_fresh": self.joints_fresh,
            "tcp_mm": self.tcp_mm.to_dict(),
            "gripper_width_mm": self.gripper_width_mm.to_dict(),
            "gripper_force_n": self.gripper_force_n.to_dict(),
            "base_vel": list(self.base_vel),
            "ibat_ma": self.ibat_ma,
            "estop": self.estop,
            "faults": list(self.faults),
            "vetbook_incident_count": self.vetbook_incident_count,
        }

    def encode_bytes(self) -> bytes:
        return _encode_json_object(self.to_dict())

    @classmethod
    def from_dict(cls, obj: dict[str, Any]) -> RwcBridgeTelemetry:
        schema = _require_str(obj.get("schema"), "schema")
        if schema != BRIDGE_TELEMETRY_SCHEMA:
            raise BridgeCodecError(f"unexpected telemetry schema {schema!r}")

        joint_names_raw = obj.get("joint_names")
        if not isinstance(joint_names_raw, list) or not all(
            isinstance(n, str) for n in joint_names_raw
        ):
            raise BridgeCodecError("field 'joint_names' must be a list of strings")

        joint_pos_raw = _require_finite_vec(
            obj.get("joint_positions_deg"),
            len(URDF_REVOLUTE_JOINT_NAMES),
            "joint_positions_deg",
        )

        tcp_raw = obj.get("tcp_mm")
        if not isinstance(tcp_raw, dict):
            raise BridgeCodecError("field 'tcp_mm' must be an object")
        tcp_l = None if tcp_raw.get("left") is None else _require_finite_vec(tcp_raw.get("left"), 3, "tcp_mm.left")
        tcp_r = None if tcp_raw.get("right") is None else _require_finite_vec(tcp_raw.get("right"), 3, "tcp_mm.right")

        gw_raw = obj.get("gripper_width_mm")
        gf_raw = obj.get("gripper_force_n")
        if not isinstance(gw_raw, dict) or not isinstance(gf_raw, dict):
            raise BridgeCodecError("gripper_width_mm and gripper_force_n must be objects")

        base_vel_raw = _require_finite_vec(obj.get("base_vel"), 3, "base_vel")
        faults_raw = obj.get("faults")
        if not isinstance(faults_raw, list) or not all(isinstance(f, str) for f in faults_raw):
            raise BridgeCodecError("field 'faults' must be a list of strings")

        ibat_raw = obj.get("ibat_ma")
        ibat = None if ibat_raw is None else _require_int(ibat_raw, "ibat_ma")

        return cls(
            schema=schema,
            seq=_require_int(obj.get("seq"), "seq", minimum=0),
            t_us=_require_int(obj.get("t_us"), "t_us", minimum=0),
            mode=_require_str(obj.get("mode"), "mode"),
            safety_state=_require_str(obj.get("safety_state"), "safety_state"),
            simulation=_require_bool(obj.get("simulation"), "simulation"),
            joint_names=tuple(joint_names_raw),
            joint_positions_deg=joint_pos_raw,
            joints_fresh=_require_bool(obj.get("joints_fresh"), "joints_fresh"),
            tcp_mm=DualSide(left=tcp_l, right=tcp_r),
            gripper_width_mm=DualSide(
                left=_require_finite_float(gw_raw.get("left"), "gripper_width_mm.left"),
                right=_require_finite_float(gw_raw.get("right"), "gripper_width_mm.right"),
            ),
            gripper_force_n=DualSide(
                left=_require_finite_float(gf_raw.get("left"), "gripper_force_n.left"),
                right=_require_finite_float(gf_raw.get("right"), "gripper_force_n.right"),
            ),
            base_vel=(base_vel_raw[0], base_vel_raw[1], base_vel_raw[2]),
            ibat_ma=ibat,
            estop=_require_bool(obj.get("estop"), "estop"),
            faults=tuple(faults_raw),
            vetbook_incident_count=_require_int(
                obj.get("vetbook_incident_count"), "vetbook_incident_count", minimum=0
            ),
        )

    @classmethod
    def decode_bytes(cls, raw: bytes) -> RwcBridgeTelemetry:
        return cls.from_dict(_decode_json_object(raw))


@dataclass(frozen=True)
class RwcBridgeAck:
    """Command acknowledgment datagram (`rwc.bridge.ack.v1`)."""

    seq: int
    ok: bool
    code: str
    message: str
    estop: bool
    schema: str = BRIDGE_ACK_SCHEMA

    def __post_init__(self) -> None:
        if self.schema != BRIDGE_ACK_SCHEMA:
            raise BridgeCodecError(
                f"unexpected ack schema {self.schema!r}, expected {BRIDGE_ACK_SCHEMA!r}"
            )
        _require_int(self.seq, "seq", minimum=0)
        _require_bool(self.ok, "ok")
        _require_str(self.code, "code")
        _require_str(self.message, "message")
        _require_bool(self.estop, "estop")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "seq": self.seq,
            "ok": self.ok,
            "code": self.code,
            "message": self.message,
            "estop": self.estop,
        }

    def encode_bytes(self) -> bytes:
        return _encode_json_object(self.to_dict())

    @classmethod
    def from_dict(cls, obj: dict[str, Any]) -> RwcBridgeAck:
        return cls(
            schema=_require_str(obj.get("schema"), "schema"),
            seq=_require_int(obj.get("seq"), "seq", minimum=0),
            ok=_require_bool(obj.get("ok"), "ok"),
            code=_require_str(obj.get("code"), "code"),
            message=_require_str(obj.get("message"), "message"),
            estop=_require_bool(obj.get("estop"), "estop"),
        )

    @classmethod
    def decode_bytes(cls, raw: bytes) -> RwcBridgeAck:
        return cls.from_dict(_decode_json_object(raw))


@dataclass(frozen=True)
class RwcBridgeCommand:
    """Validated inbound UDP command datagram (`rwc.bridge.command.v1`).

    Serializes flattened `{"schema": "rwc.bridge.command.v1", "seq": ..., "cmd": ..., ...}`
    compatible with `RwcBridgeCommand` in `software/rust-pilot/crates/rwc-brain/src/bridge.rs`.
    """

    seq: int
    cmd: str
    params: dict[str, Any]
    schema: str = BRIDGE_COMMAND_SCHEMA

    def __post_init__(self) -> None:
        if self.schema != BRIDGE_COMMAND_SCHEMA:
            raise BridgeCodecError(
                f"unexpected command schema {self.schema!r}, expected {BRIDGE_COMMAND_SCHEMA!r}"
            )
        _require_int(self.seq, "seq", minimum=0)
        if self.cmd not in VALID_BRIDGE_COMMANDS:
            raise BridgeCodecError(f"unknown bridge command {self.cmd!r}")
        if not isinstance(self.params, dict):
            raise BridgeCodecError("command params must be a dict")
        _validate_command_params(self.cmd, self.params)

    def to_dict(self, *, include_schema: bool = True) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if include_schema:
            out["schema"] = self.schema
        out["seq"] = self.seq
        out["cmd"] = self.cmd
        out.update(self.params)
        return out

    def encode_bytes(self, *, include_schema: bool = True) -> bytes:
        return _encode_json_object(self.to_dict(include_schema=include_schema))

    @classmethod
    def from_dict(cls, obj: dict[str, Any]) -> RwcBridgeCommand:
        schema = obj.get("schema", BRIDGE_COMMAND_SCHEMA)
        if not isinstance(schema, str) or schema != BRIDGE_COMMAND_SCHEMA:
            raise BridgeCodecError(f"unexpected command schema {schema!r}")
        seq = _require_int(obj.get("seq"), "seq", minimum=0)
        cmd = _require_str(obj.get("cmd"), "cmd")
        params = {k: v for k, v in obj.items() if k not in ("schema", "seq", "cmd")}
        return cls(seq=seq, cmd=cmd, params=params, schema=schema)

    @classmethod
    def decode_bytes(cls, raw: bytes) -> RwcBridgeCommand:
        return cls.from_dict(_decode_json_object(raw))


def _validate_side(params: dict[str, Any]) -> None:
    side = params.get("side")
    if side not in VALID_SIDES:
        raise BridgeCodecError(f"side must be 'left' or 'right', got {side!r}")


def _validate_command_params(cmd: str, params: dict[str, Any]) -> None:
    if cmd in ("ping", "arm", "disarm"):
        return
    if cmd == "estop":
        if "reason" in params:
            _require_str(params["reason"], "reason")
        return
    if cmd == "resume":
        _require_bool(params.get("confirmed"), "confirmed")
        return
    if cmd == "move_arm":
        _validate_side(params)
        _require_finite_vec(params.get("q_deg"), 5, "q_deg")
        if "speed_deg_s" in params:
            spd = _require_finite_float(params["speed_deg_s"], "speed_deg_s")
            if spd <= 0.0:
                raise BridgeCodecError("speed_deg_s must be > 0")
        return
    if cmd == "nudge_tcp":
        _validate_side(params)
        _require_finite_float(params.get("dx_mm"), "dx_mm")
        _require_finite_float(params.get("dy_mm"), "dy_mm")
        _require_finite_float(params.get("dz_mm"), "dz_mm")
        if "speed_deg_s" in params:
            spd = _require_finite_float(params["speed_deg_s"], "speed_deg_s")
            if spd <= 0.0:
                raise BridgeCodecError("speed_deg_s must be > 0")
        return
    if cmd == "drive_base":
        _require_finite_float(params.get("vx_mm_s"), "vx_mm_s")
        _require_finite_float(params.get("vy_mm_s"), "vy_mm_s")
        _require_finite_float(params.get("wz_deg_s"), "wz_deg_s")
        if "ttl_ms" in params:
            _require_int(params["ttl_ms"], "ttl_ms", minimum=1)
        return
    if cmd == "set_gripper":
        _validate_side(params)
        _require_finite_float(params.get("width_mm"), "width_mm")
        if "speed_mm_s" in params:
            spd = _require_finite_float(params["speed_mm_s"], "speed_mm_s")
            if spd <= 0.0:
                raise BridgeCodecError("speed_mm_s must be > 0")
        return
    if cmd == "grip_until_force":
        _validate_side(params)
        force = _require_finite_float(params.get("force_n"), "force_n")
        if force < 0.0:
            raise BridgeCodecError("force_n must be >= 0")
        if "speed_mm_s" in params:
            spd = _require_finite_float(params["speed_mm_s"], "speed_mm_s")
            if spd <= 0.0:
                raise BridgeCodecError("speed_mm_s must be > 0")
        return
    if cmd == "look_at":
        _require_finite_float(params.get("yaw_deg"), "yaw_deg")
        _require_finite_float(params.get("pitch_deg"), "pitch_deg")
        if "speed_deg_s" in params:
            spd = _require_finite_float(params["speed_deg_s"], "speed_deg_s")
            if spd <= 0.0:
                raise BridgeCodecError("speed_deg_s must be > 0")
        return
    raise BridgeCodecError(f"unhandled command {cmd!r}")


def cmd_ping(seq: int) -> RwcBridgeCommand:
    return RwcBridgeCommand(seq=seq, cmd="ping", params={})


def cmd_estop(reason: str = "bridge_estop") -> RwcBridgeCommand:
    """Build an unconditional E-STOP command (`seq = 0` always bypasses monotonicity & mode)."""
    return RwcBridgeCommand(seq=0, cmd="estop", params={"reason": reason})


def cmd_arm(seq: int) -> RwcBridgeCommand:
    return RwcBridgeCommand(seq=seq, cmd="arm", params={})


def cmd_disarm(seq: int) -> RwcBridgeCommand:
    return RwcBridgeCommand(seq=seq, cmd="disarm", params={})


def cmd_resume(seq: int, *, confirmed: bool) -> RwcBridgeCommand:
    return RwcBridgeCommand(seq=seq, cmd="resume", params={"confirmed": confirmed})


def cmd_move_arm(
    seq: int,
    side: str,
    q_deg: list[float] | tuple[float, ...],
    *,
    speed_deg_s: float = 40.0,
) -> RwcBridgeCommand:
    q5 = [_require_finite_float(v, f"q_deg[{i}]") for i, v in enumerate(q_deg)]
    return RwcBridgeCommand(
        seq=seq,
        cmd="move_arm",
        params={"side": side, "q_deg": q5, "speed_deg_s": float(speed_deg_s)},
    )


def cmd_nudge_tcp(
    seq: int,
    side: str,
    dx_mm: float,
    dy_mm: float,
    dz_mm: float,
    *,
    speed_deg_s: float = 40.0,
) -> RwcBridgeCommand:
    return RwcBridgeCommand(
        seq=seq,
        cmd="nudge_tcp",
        params={
            "side": side,
            "dx_mm": float(dx_mm),
            "dy_mm": float(dy_mm),
            "dz_mm": float(dz_mm),
            "speed_deg_s": float(speed_deg_s),
        },
    )


def cmd_drive_base(
    seq: int,
    vx_mm_s: float,
    vy_mm_s: float,
    wz_deg_s: float,
    *,
    ttl_ms: int = 250,
) -> RwcBridgeCommand:
    return RwcBridgeCommand(
        seq=seq,
        cmd="drive_base",
        params={
            "vx_mm_s": float(vx_mm_s),
            "vy_mm_s": float(vy_mm_s),
            "wz_deg_s": float(wz_deg_s),
            "ttl_ms": int(ttl_ms),
        },
    )


def cmd_set_gripper(
    seq: int,
    side: str,
    width_mm: float,
    *,
    speed_mm_s: float = 35.0,
) -> RwcBridgeCommand:
    return RwcBridgeCommand(
        seq=seq,
        cmd="set_gripper",
        params={"side": side, "width_mm": float(width_mm), "speed_mm_s": float(speed_mm_s)},
    )


def cmd_grip_until_force(
    seq: int,
    side: str,
    force_n: float,
    *,
    speed_mm_s: float = 35.0,
) -> RwcBridgeCommand:
    return RwcBridgeCommand(
        seq=seq,
        cmd="grip_until_force",
        params={"side": side, "force_n": float(force_n), "speed_mm_s": float(speed_mm_s)},
    )


def cmd_look_at(
    seq: int,
    yaw_deg: float,
    pitch_deg: float,
    *,
    speed_deg_s: float = 60.0,
) -> RwcBridgeCommand:
    return RwcBridgeCommand(
        seq=seq,
        cmd="look_at",
        params={
            "yaw_deg": float(yaw_deg),
            "pitch_deg": float(pitch_deg),
            "speed_deg_s": float(speed_deg_s),
        },
    )


def decode_datagram(raw: bytes) -> RwcBridgeTelemetry | RwcBridgeAck | RwcBridgeCommand:
    """Decode any valid UDP bridge datagram into its typed dataclass."""
    obj = _decode_json_object(raw)
    schema = obj.get("schema")
    if schema == BRIDGE_TELEMETRY_SCHEMA:
        return RwcBridgeTelemetry.from_dict(obj)
    if schema == BRIDGE_ACK_SCHEMA:
        return RwcBridgeAck.from_dict(obj)
    if schema == BRIDGE_COMMAND_SCHEMA or (schema is None and "cmd" in obj):
        return RwcBridgeCommand.from_dict(obj)
    raise BridgeCodecError(f"unknown UDP bridge datagram schema={schema!r}")


class RwcUdpClient:
    """Non-blocking stdlib UDP loopback client for `rwc-pilot --bridge-udp`."""

    def __init__(
        self,
        target: str | tuple[str, int] = DEFAULT_BRIDGE_ADDR,
        *,
        bind: str | tuple[str, int] = "127.0.0.1:0",
    ) -> None:
        self.target = parse_host_port(target) if isinstance(target, str) else target
        bind_addr = parse_host_port(bind) if isinstance(bind, str) else bind
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.bind(bind_addr)
        self._sock.setblocking(False)
        self._seq = 0
        self.latest_telemetry: RwcBridgeTelemetry | None = None
        self.last_ack: RwcBridgeAck | None = None
        self.last_telemetry_monotonic: float | None = None
        self.telemetry_count = 0
        self.ack_count = 0
        self.decode_errors = 0

    @property
    def local_addr(self) -> tuple[str, int]:
        addr = self._sock.getsockname()
        return (str(addr[0]), int(addr[1]))

    def next_seq(self) -> int:
        self._seq += 1
        return self._seq

    def send_command(self, cmd: RwcBridgeCommand) -> int:
        raw = cmd.encode_bytes()
        return self._sock.sendto(raw, self.target)

    def send_raw(self, raw: bytes) -> int:
        return self._sock.sendto(raw, self.target)

    def ping(self) -> RwcBridgeCommand:
        cmd = cmd_ping(self.next_seq())
        self.send_command(cmd)
        return cmd

    def estop(self, reason: str = "bridge_estop") -> RwcBridgeCommand:
        cmd = cmd_estop(reason=reason)
        self.send_command(cmd)
        return cmd

    def poll_datagrams(
        self, *, max_packets: int = 32
    ) -> list[RwcBridgeTelemetry | RwcBridgeAck]:
        """Drain pending UDP datagrams without blocking."""
        received: list[RwcBridgeTelemetry | RwcBridgeAck] = []
        for _ in range(max_packets):
            try:
                data, _ = self._sock.recvfrom(4096)
            except BlockingIOError:
                break
            try:
                msg = decode_datagram(data)
            except BridgeCodecError:
                self.decode_errors += 1
                continue
            if isinstance(msg, RwcBridgeTelemetry):
                self.latest_telemetry = msg
                self.last_telemetry_monotonic = time.monotonic()
                self.telemetry_count += 1
                received.append(msg)
            elif isinstance(msg, RwcBridgeAck):
                self.last_ack = msg
                self.ack_count += 1
                received.append(msg)
        return received

    def wait_for_telemetry(self, *, timeout_s: float = 1.0) -> RwcBridgeTelemetry | None:
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            for msg in self.poll_datagrams():
                if isinstance(msg, RwcBridgeTelemetry):
                    return msg
            time.sleep(0.005)
        return None

    def wait_for_ack(self, *, seq: int | None = None, timeout_s: float = 1.0) -> RwcBridgeAck | None:
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            for msg in self.poll_datagrams():
                if isinstance(msg, RwcBridgeAck) and (seq is None or msg.seq == seq):
                    return msg
            time.sleep(0.005)
        return None

    def is_telemetry_stale(self, timeout_s: float) -> bool:
        if self.last_telemetry_monotonic is None:
            return True
        return (time.monotonic() - self.last_telemetry_monotonic) > timeout_s

    def close(self) -> None:
        self._sock.close()

    def __enter__(self) -> RwcUdpClient:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


class MockRwcBridgeServer:
    """In-process stdlib UDP loopback simulator matching `rwc-pilot --bridge-udp` semantics.

    Used by offline unit tests and `--self-test` / `--dry-run` entrypoints so CI requires
    neither ROS 2, `dora-rs`, nor physical hardware.
    """

    def __init__(
        self,
        *,
        host: str = DEFAULT_BRIDGE_HOST,
        port: int = 0,
        mode: str = "sim-only",
        simulation: bool = True,
        telemetry_hz: float = 50.0,
    ) -> None:
        self.mode = mode
        self.simulation = simulation
        self.telemetry_period = 1.0 / max(1.0, min(200.0, telemetry_hz))
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.bind((host, port))
        self._sock.setblocking(False)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._peer: tuple[str, int] | None = None
        self._last_seq = 0
        self._telem_seq = 0
        self._t0 = time.monotonic()
        self.safety_state = "disarmed"
        self.estop_active = False
        self.joints_deg: list[float] = [0.0] * len(URDF_REVOLUTE_JOINT_NAMES)
        self.gripper_width_mm = [56.0, 56.0]
        self.gripper_force_n = [0.0, 0.0]
        self.base_vel = [0.0, 0.0, 0.0]
        self.received_commands: list[RwcBridgeCommand] = []

    @property
    def addr(self) -> tuple[str, int]:
        raw = self._sock.getsockname()
        return (str(raw[0]), int(raw[1]))

    @property
    def addr_str(self) -> str:
        host, port = self.addr
        return f"{host}:{port}"

    def _build_telemetry(self) -> RwcBridgeTelemetry:
        self._telem_seq += 1
        t_us = int((time.monotonic() - self._t0) * 1_000_000)
        return RwcBridgeTelemetry(
            seq=self._telem_seq,
            t_us=t_us,
            mode=self.mode,
            safety_state=self.safety_state,
            simulation=self.simulation,
            joint_names=URDF_REVOLUTE_JOINT_NAMES,
            joint_positions_deg=tuple(round(v, 3) for v in self.joints_deg),
            joints_fresh=True,
            tcp_mm=DualSide(left=(-88.6, 158.1, 425.2), right=(88.6, 158.1, 425.2)),
            gripper_width_mm=DualSide(
                left=round(self.gripper_width_mm[0], 3),
                right=round(self.gripper_width_mm[1], 3),
            ),
            gripper_force_n=DualSide(
                left=round(self.gripper_force_n[0], 3),
                right=round(self.gripper_force_n[1], 3),
            ),
            base_vel=(
                round(self.base_vel[0], 3),
                round(self.base_vel[1], 3),
                round(self.base_vel[2], 3),
            ),
            ibat_ma=1200,
            estop=self.estop_active,
            faults=("estop",) if self.estop_active else (),
            vetbook_incident_count=1 if self.estop_active else 0,
        )

    def _send_ack(
        self,
        peer: tuple[str, int],
        *,
        seq: int,
        ok: bool,
        code: str,
        message: str,
    ) -> None:
        ack = RwcBridgeAck(
            seq=seq, ok=ok, code=code, message=message, estop=self.estop_active
        )
        self._sock.sendto(ack.encode_bytes(), peer)

    def _handle_packet(self, raw: bytes, peer: tuple[str, int]) -> None:
        self._peer = peer
        if len(raw) > MAX_BRIDGE_DATAGRAM_BYTES:
            self._send_ack(
                peer, seq=0, ok=False, code="E_OVERSIZE", message="datagram exceeds 2048 B"
            )
            return
        try:
            cmd = RwcBridgeCommand.decode_bytes(raw)
        except BridgeCodecError as exc:
            self._send_ack(peer, seq=0, ok=False, code="E_INVALID", message=str(exc))
            return

        if cmd.cmd == "estop":
            self.estop_active = True
            self.safety_state = "estopped"
            self.base_vel = [0.0, 0.0, 0.0]
            self.received_commands.append(cmd)
            self._send_ack(
                peer, seq=cmd.seq, ok=True, code="OK", message="estop engaged immediately"
            )
            return

        if cmd.seq <= self._last_seq:
            self._send_ack(
                peer,
                seq=cmd.seq,
                ok=False,
                code="E_STALE_SEQ",
                message=f"stale seq {cmd.seq} <= {self._last_seq}",
            )
            return
        self._last_seq = cmd.seq

        if cmd.cmd == "ping":
            self.received_commands.append(cmd)
            self._send_ack(peer, seq=cmd.seq, ok=True, code="OK", message="pong")
            return

        if self.mode == "read-only":
            self._send_ack(
                peer,
                seq=cmd.seq,
                ok=False,
                code="E_PERMISSION",
                message=f"tool '{cmd.cmd}' blocked in read-only mode",
            )
            return

        if self.mode == "sim-only" and not self.simulation:
            self._send_ack(
                peer,
                seq=cmd.seq,
                ok=False,
                code="E_PERMISSION",
                message="hardware motion blocked in sim-only mode",
            )
            return

        self.received_commands.append(cmd)
        if cmd.cmd == "arm":
            if not self.estop_active:
                self.safety_state = "armed"
        elif cmd.cmd == "disarm":
            self.safety_state = "disarmed"
            self.base_vel = [0.0, 0.0, 0.0]
        elif cmd.cmd == "resume":
            if cmd.params.get("confirmed"):
                self.estop_active = False
                self.safety_state = "disarmed"
        elif cmd.cmd == "move_arm":
            q = cmd.params["q_deg"]
            offset = 2 if cmd.params["side"] == "right" else 7
            for i in range(5):
                self.joints_deg[offset + i] = float(q[i])
        elif cmd.cmd == "look_at":
            self.joints_deg[0] = float(cmd.params["yaw_deg"])
            self.joints_deg[1] = float(cmd.params["pitch_deg"])
        elif cmd.cmd == "drive_base":
            self.base_vel = [
                float(cmd.params["vx_mm_s"]),
                float(cmd.params["vy_mm_s"]),
                float(cmd.params["wz_deg_s"]),
            ]
        elif cmd.cmd == "set_gripper":
            idx = 0 if cmd.params["side"] == "left" else 1
            self.gripper_width_mm[idx] = max(0.0, min(56.0, float(cmd.params["width_mm"])))
        elif cmd.cmd == "grip_until_force":
            idx = 0 if cmd.params["side"] == "left" else 1
            self.gripper_force_n[idx] = min(FINRAY_MAX_FORCE_N, float(cmd.params["force_n"]))

        self._send_ack(peer, seq=cmd.seq, ok=True, code="OK", message=f"accepted {cmd.cmd}")

    def _run_loop(self) -> None:
        next_pub = time.monotonic()
        while not self._stop.is_set():
            for _ in range(16):
                try:
                    raw, peer = self._sock.recvfrom(4096)
                except BlockingIOError:
                    break
                self._handle_packet(raw, peer)
            now = time.monotonic()
            if self._peer is not None and now >= next_pub:
                telem = self._build_telemetry()
                self._sock.sendto(telem.encode_bytes(), self._peer)
                next_pub = now + self.telemetry_period
            time.sleep(0.004)

    def start(self) -> MockRwcBridgeServer:
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=1.0)
        self._sock.close()

    def __enter__(self) -> MockRwcBridgeServer:
        return self.start()

    def __exit__(self, *_: object) -> None:
        self.stop()
