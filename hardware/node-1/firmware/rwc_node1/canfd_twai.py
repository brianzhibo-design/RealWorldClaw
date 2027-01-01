"""CAN 2.0B / CAN-FD TWAI Driver & Industrial Actuator Framing for RWC Node-1.

Features:
  - Full CAN 2.0B (11-bit standard & 29-bit extended IDs, 0..8 bytes)
  - Full CAN-FD (up to 64-byte payload, ISO 11898-1 DLC 0..15 length mapping, BRS & ESI flags)
  - Deterministic binary wire framing (``encode`` / ``decode``) and RWUP dict serialization
  - TWAI bus-state FSM (STOPPED, RUNNING, ERROR_WARNING, ERROR_PASSIVE, BUS_OFF, RECOVERING)
    with explicit ``recover_bus_off()`` cooldown & fault counters
  - Industrial motor/actuator command, telemetry feedback, and high-priority E-STOP broadcast codecs
"""

import struct

from ._hal import MockPin, make_pin, ticks_diff, ticks_ms

# ISO 11898-1 CAN-FD DLC -> payload byte length lookup table
CANFD_DLC_TO_LEN = (0, 1, 2, 3, 4, 5, 6, 7, 8, 12, 16, 20, 24, 32, 48, 64)

MAX_STD_ID = 0x7FF
MAX_EXT_ID = 0x1FFFFFFF

# TWAI controller states
STATE_STOPPED = "STOPPED"
STATE_RUNNING = "RUNNING"
STATE_ERROR_WARNING = "ERROR_WARNING"
STATE_ERROR_PASSIVE = "ERROR_PASSIVE"
STATE_BUS_OFF = "BUS_OFF"
STATE_RECOVERING = "RECOVERING"

# Operating modes
MODE_NORMAL = "NORMAL"
MODE_LISTEN_ONLY = "LISTEN_ONLY"
MODE_NO_ACK = "NO_ACK"

# RWC Industrial Actuator CAN IDs (11-bit standard ID allocation)
CAN_ID_ESTOP_BROADCAST = 0x080
CAN_ID_MOTOR_CMD_BASE = 0x200      # 0x200 + node_id (1..63)
CAN_ID_MOTOR_FB_BASE = 0x280       # 0x280 + node_id (1..63)

# Actuator control modes
MOTOR_MODE_DISABLE = 0
MOTOR_MODE_POSITION = 1
MOTOR_MODE_VELOCITY = 2
MOTOR_MODE_TORQUE = 3

# Binary wire envelope magic ("RC")
_WIRE_MAGIC = b"RC"
_FLAG_EXT = 0x01
_FLAG_FD = 0x02
_FLAG_BRS = 0x04
_FLAG_RTR = 0x08
_FLAG_ESI = 0x10


class CANError(Exception):
    """Base error for CAN / CAN-FD TWAI operations."""


class CANBusOffError(CANError):
    """Raised when transmission is attempted while TWAI controller is in BUS_OFF."""


def payload_len_to_dlc(length, is_fd=False):
    """Map payload byte length to ISO 11898-1 DLC code (0..15) and padded length."""
    n = int(length)
    if n < 0:
        raise ValueError("Payload length must be non-negative")
    if not is_fd:
        if n > 8:
            raise ValueError("Classic CAN 2.0B payload max is 8 bytes, got %d" % n)
        return n, n
    if n > 64:
        raise ValueError("CAN-FD payload max is 64 bytes, got %d" % n)
    for dlc, cap in enumerate(CANFD_DLC_TO_LEN):
        if n <= cap:
            return dlc, cap
    raise ValueError("Unsupported CAN-FD payload length: %d" % n)


def dlc_to_payload_len(dlc, is_fd=False):
    """Convert ISO 11898-1 DLC (0..15) into payload byte length."""
    d = int(dlc)
    if not is_fd:
        if d < 0 or d > 8:
            raise ValueError("Classic CAN DLC must be in 0..8, got %d" % d)
        return d
    if d < 0 or d > 15:
        raise ValueError("CAN-FD DLC must be in 0..15, got %d" % d)
    return CANFD_DLC_TO_LEN[d]


class CANFrame:
    """Immutable-style CAN 2.0B / CAN-FD frame representation."""

    def __init__(
        self,
        arb_id,
        data=b"",
        is_extended=False,
        is_fd=False,
        brs=False,
        rtr=False,
        esi=False,
        timestamp_ms=None,
    ):
        aid = int(arb_id)
        ext = bool(is_extended)
        fd = bool(is_fd)
        if ext:
            if aid < 0 or aid > MAX_EXT_ID:
                raise ValueError("Extended CAN ID out of 29-bit range: 0x%X" % aid)
        else:
            if aid < 0 or aid > MAX_STD_ID:
                raise ValueError("Standard CAN ID out of 11-bit range: 0x%X" % aid)
        if fd and rtr:
            raise ValueError("CAN-FD frames cannot set RTR flag")

        raw = bytes(data)
        dlc, padded_len = payload_len_to_dlc(len(raw), is_fd=fd)
        if fd and len(raw) < padded_len:
            raw = raw + (b"\x00" * (padded_len - len(raw)))

        self.arb_id = aid
        self.data = raw
        self.dlc = dlc
        self.is_extended = ext
        self.is_fd = fd
        self.brs = bool(brs) if fd else False
        self.rtr = bool(rtr)
        self.esi = bool(esi) if fd else False
        self.timestamp_ms = ticks_ms() if timestamp_ms is None else int(timestamp_ms)

    def encode(self):
        """Serialize frame to deterministic compact binary format for transport/logging."""
        flags = 0
        if self.is_extended:
            flags |= _FLAG_EXT
        if self.is_fd:
            flags |= _FLAG_FD
        if self.brs:
            flags |= _FLAG_BRS
        if self.rtr:
            flags |= _FLAG_RTR
        if self.esi:
            flags |= _FLAG_ESI
        header = struct.pack(">2sIBB", _WIRE_MAGIC, self.arb_id, flags, self.dlc)
        return header + self.data

    @classmethod
    def decode(cls, raw):
        """Deserialize a frame produced by ``CANFrame.encode()``."""
        buf = bytes(raw)
        if len(buf) < 8:
            raise ValueError("Encoded CAN frame too short (%d bytes)" % len(buf))
        magic, arb_id, flags, dlc = struct.unpack(">2sIBB", buf[:8])
        if magic != _WIRE_MAGIC:
            raise ValueError("Invalid CAN wire magic: %r" % (magic,))
        is_ext = bool(flags & _FLAG_EXT)
        is_fd = bool(flags & _FLAG_FD)
        brs = bool(flags & _FLAG_BRS)
        rtr = bool(flags & _FLAG_RTR)
        esi = bool(flags & _FLAG_ESI)
        expected_len = dlc_to_payload_len(dlc, is_fd=is_fd)
        payload = buf[8:]
        if len(payload) != expected_len:
            raise ValueError(
                "CAN payload length %d does not match DLC %d (%d bytes)"
                % (len(payload), dlc, expected_len)
            )
        return cls(
            arb_id=arb_id,
            data=payload,
            is_extended=is_ext,
            is_fd=is_fd,
            brs=brs,
            rtr=rtr,
            esi=esi,
        )

    def to_dict(self):
        """Return JSON-serializable summary for RWUP telemetry."""
        return {
            "arb_id": "0x%08X" % self.arb_id if self.is_extended else "0x%03X" % self.arb_id,
            "is_extended": self.is_extended,
            "is_fd": self.is_fd,
            "brs": self.brs,
            "dlc": self.dlc,
            "data_hex": "".join("%02x" % b for b in self.data),
            "timestamp_ms": self.timestamp_ms,
        }


# ---------------------------------------------------------------------------
# Motor / Industrial Actuator Frame Codecs
# ---------------------------------------------------------------------------


def encode_motor_cmd(
    node_id,
    mode=MOTOR_MODE_DISABLE,
    target_pos_rad=0.0,
    target_vel_rad_s=0.0,
    torque_limit_nm=0.0,
    enable=False,
    use_fd=True,
):
    """Build deterministic CAN/CAN-FD actuator command frame for ``node_id`` (1..63)."""
    nid = int(node_id)
    if nid < 1 or nid > 63:
        raise ValueError("Actuator node_id must be in 1..63, got %d" % nid)
    cmd_mode = int(mode) if enable else MOTOR_MODE_DISABLE
    flags = 0x01 if enable else 0x00
    # Scaled fixed-point: pos in 0.001 rad (int32), vel in 0.01 rad/s (int16), torque in 0.01 Nm (uint16)
    pos_mrad = max(-2147483648, min(2147483647, int(round(float(target_pos_rad) * 1000.0))))
    vel_crad = max(-32768, min(32767, int(round(float(target_vel_rad_s) * 100.0))))
    trq_cnm = max(0, min(65535, int(round(float(torque_limit_nm) * 100.0))))

    if use_fd:
        # 12-byte CAN-FD frame (DLC=9): mode, flags, pos(i32), vel(i16), trq(u16), reserved(u16)
        payload = struct.pack("<BBihHH", cmd_mode, flags, pos_mrad, vel_crad, trq_cnm, 0)
        return CANFrame(
            arb_id=CAN_ID_MOTOR_CMD_BASE + nid,
            data=payload,
            is_fd=True,
            brs=True,
        )
    # 8-byte classic CAN 2.0B compact frame: mode(u8), flags(u8), pos_crad(i16), vel_crad(i16), trq_cnm(u16)
    pos_crad = max(-32768, min(32767, int(round(float(target_pos_rad) * 100.0))))
    payload = struct.pack("<BBhhH", cmd_mode, flags, pos_crad, vel_crad, trq_cnm)
    return CANFrame(arb_id=CAN_ID_MOTOR_CMD_BASE + nid, data=payload, is_fd=False)


def decode_motor_cmd(frame):
    """Decode a motor command frame produced by ``encode_motor_cmd``."""
    nid = frame.arb_id - CAN_ID_MOTOR_CMD_BASE
    if nid < 1 or nid > 63:
        raise ValueError("Frame arb_id 0x%X is not a motor command ID" % frame.arb_id)
    if frame.is_fd:
        if len(frame.data) < 12:
            raise ValueError("CAN-FD motor command requires >= 12 bytes")
        mode, flags, pos_mrad, vel_crad, trq_cnm, _ = struct.unpack("<BBihHH", frame.data[:12])
        pos_rad = pos_mrad / 1000.0
    else:
        if len(frame.data) < 8:
            raise ValueError("Classic CAN motor command requires 8 bytes")
        mode, flags, pos_crad, vel_crad, trq_cnm = struct.unpack("<BBhhH", frame.data[:8])
        pos_rad = pos_crad / 100.0
    return {
        "node_id": nid,
        "mode": mode,
        "enable": bool(flags & 0x01),
        "target_pos_rad": pos_rad,
        "target_vel_rad_s": vel_crad / 100.0,
        "torque_limit_nm": trq_cnm / 100.0,
        "is_fd": frame.is_fd,
    }


def encode_motor_feedback(
    node_id,
    pos_rad,
    vel_rad_s,
    torque_nm,
    temp_c,
    fault_bits=0,
    use_fd=True,
):
    """Encode actuator feedback frame (12-byte CAN-FD or 8-byte CAN 2.0B)."""
    nid = int(node_id)
    if nid < 1 or nid > 63:
        raise ValueError("Actuator node_id must be in 1..63, got %d" % nid)
    pos_mrad = max(-2147483648, min(2147483647, int(round(float(pos_rad) * 1000.0))))
    vel_crad = max(-32768, min(32767, int(round(float(vel_rad_s) * 100.0))))
    trq_cnm = max(-32768, min(32767, int(round(float(torque_nm) * 100.0))))
    temp_i8 = max(-40, min(125, int(round(float(temp_c)))))
    faults = int(fault_bits) & 0xFFFF
    if use_fd:
        payload = struct.pack("<ihhbBH", pos_mrad, vel_crad, trq_cnm, temp_i8, 0, faults)
        return CANFrame(arb_id=CAN_ID_MOTOR_FB_BASE + nid, data=payload, is_fd=True, brs=True)
    pos_crad = max(-32768, min(32767, int(round(float(pos_rad) * 100.0))))
    payload = struct.pack("<hhhbB", pos_crad, vel_crad, trq_cnm, temp_i8, faults & 0xFF)
    return CANFrame(arb_id=CAN_ID_MOTOR_FB_BASE + nid, data=payload, is_fd=False)


def decode_motor_feedback(frame):
    """Decode actuator telemetry feedback frame."""
    nid = frame.arb_id - CAN_ID_MOTOR_FB_BASE
    if nid < 1 or nid > 63:
        raise ValueError("Frame arb_id 0x%X is not a motor feedback ID" % frame.arb_id)
    if frame.is_fd:
        if len(frame.data) < 12:
            raise ValueError("CAN-FD motor feedback requires >= 12 bytes")
        pos_mrad, vel_crad, trq_cnm, temp_i8, _, faults = struct.unpack(
            "<ihhbBH", frame.data[:12]
        )
        pos_rad = pos_mrad / 1000.0
    else:
        if len(frame.data) < 8:
            raise ValueError("Classic CAN motor feedback requires 8 bytes")
        pos_crad, vel_crad, trq_cnm, temp_i8, faults = struct.unpack("<hhhbB", frame.data[:8])
        pos_rad = pos_crad / 100.0
    return {
        "node_id": nid,
        "pos_rad": pos_rad,
        "vel_rad_s": vel_crad / 100.0,
        "torque_nm": trq_cnm / 100.0,
        "temp_c": float(temp_i8),
        "fault_bits": faults,
        "is_fd": frame.is_fd,
    }


def encode_estop_broadcast(source_node_id=0, reason_code=1):
    """Build high-priority classic CAN E-STOP broadcast (ID 0x080, 4 bytes)."""
    payload = struct.pack("<BBH", int(source_node_id) & 0xFF, 0xFF, int(reason_code) & 0xFFFF)
    return CANFrame(arb_id=CAN_ID_ESTOP_BROADCAST, data=payload, is_fd=False)


# ---------------------------------------------------------------------------
# TWAI Controller & Mock Bus Driver
# ---------------------------------------------------------------------------


class MockTWAIBackend:
    """In-memory TWAI driver mock supporting loopback, injection, and bus-off faults."""

    def __init__(self, loopback=False):
        self.loopback = bool(loopback)
        self.tx_history = []
        self._rx_queue = []
        self.state = STATE_STOPPED
        self.tec = 0
        self.rec = 0

    def start(self):
        self.state = STATE_RUNNING

    def stop(self):
        self.state = STATE_STOPPED

    def send(self, frame):
        if self.state == STATE_BUS_OFF:
            raise CANBusOffError("TWAI controller is in BUS_OFF state")
        if self.state != STATE_RUNNING and self.state != STATE_ERROR_WARNING and self.state != STATE_ERROR_PASSIVE:
            raise CANError("TWAI controller not running (state=%s)" % self.state)
        self.tx_history.append(frame)
        if self.loopback:
            self._rx_queue.append(frame)

    def inject_rx(self, frame):
        self._rx_queue.append(frame)

    def recv(self):
        if not self._rx_queue:
            return None
        return self._rx_queue.pop(0)

    def simulate_bus_off(self):
        self.tec = 256
        self.state = STATE_BUS_OFF

    def initiate_recovery(self):
        if self.state != STATE_BUS_OFF:
            return True
        self.state = STATE_RECOVERING
        self.tec = 0
        self.rec = 0
        self.state = STATE_RUNNING
        return True


class CANFDTransceiver:
    """High-level CAN 2.0B / CAN-FD TWAI interface with bus-off recovery management."""

    def __init__(
        self,
        tx_pin=None,
        rx_pin=None,
        stb_pin=None,
        stb_pin_id=None,
        nominal_bitrate=500000,
        data_bitrate=2000000,
        mode=MODE_NORMAL,
        recovery_cooldown_ms=500,
        backend=None,
        mock=False,
    ):
        self.tx_pin = tx_pin
        self.rx_pin = rx_pin
        if stb_pin is not None:
            self.stb_pin = stb_pin
        elif stb_pin_id is not None:
            # SIT1044T/3 STB: LOW=Normal active, HIGH=Standby
            self.stb_pin = make_pin(stb_pin_id, MockPin.OUT, value=1, mock=mock)
        else:
            self.stb_pin = None
        self.nominal_bitrate = int(nominal_bitrate)
        self.data_bitrate = int(data_bitrate)
        self.mode = mode
        self.recovery_cooldown_ms = int(recovery_cooldown_ms)
        self.backend = backend if backend is not None else MockTWAIBackend()

        self.tx_count = 0
        self.rx_count = 0
        self.bus_off_events = 0
        self.bus_off_recoveries = 0
        self._last_recovery_ms = None

    @property
    def state(self):
        return self.backend.state

    def start(self):
        if self.stb_pin is not None:
            self.stb_pin.value(0)  # Active normal mode
        self.backend.start()

    def stop(self):
        self.backend.stop()
        if self.stb_pin is not None:
            self.stb_pin.value(1)  # Low-power standby mode

    def send(self, frame):
        """Transmit a CAN 2.0B or CAN-FD frame (raises CANBusOffError if BUS_OFF)."""
        if self.mode == MODE_LISTEN_ONLY:
            raise CANError("Cannot transmit in LISTEN_ONLY mode")
        if self.backend.state == STATE_BUS_OFF:
            self.bus_off_events += 1
            raise CANBusOffError("CAN bus is BUS_OFF; call recover_bus_off() before sending")
        self.backend.send(frame)
        self.tx_count += 1
        return True

    def recv(self):
        """Receive the next queued CANFrame, or None if queue is empty."""
        frame = self.backend.recv()
        if frame is not None:
            self.rx_count += 1
        return frame

    def recover_bus_off(self, force=False):
        """Attempt controlled TWAI bus-off recovery respecting cooldown interval."""
        if self.backend.state != STATE_BUS_OFF:
            return True
        now = ticks_ms()
        if (
            not force
            and self._last_recovery_ms is not None
            and ticks_diff(now, self._last_recovery_ms) < self.recovery_cooldown_ms
        ):
            return False
        self._last_recovery_ms = now
        ok = self.backend.initiate_recovery()
        if ok and self.backend.state == STATE_RUNNING:
            self.bus_off_recoveries += 1
            return True
        return False

    def send_estop_broadcast(self, source_node_id=0, reason_code=1):
        """Emit high-priority E-STOP broadcast frame (attempts immediate recovery if BUS_OFF)."""
        if self.backend.state == STATE_BUS_OFF:
            self.recover_bus_off(force=True)
        frame = encode_estop_broadcast(source_node_id=source_node_id, reason_code=reason_code)
        self.send(frame)
        return frame

    def status(self):
        return {
            "state": self.backend.state,
            "mode": self.mode,
            "nominal_bitrate": self.nominal_bitrate,
            "data_bitrate": self.data_bitrate,
            "tec": getattr(self.backend, "tec", 0),
            "rec": getattr(self.backend, "rec", 0),
            "tx_count": self.tx_count,
            "rx_count": self.rx_count,
            "bus_off_events": self.bus_off_events,
            "bus_off_recoveries": self.bus_off_recoveries,
        }
