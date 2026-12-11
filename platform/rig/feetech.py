"""飞特（Feetech）串行总线舵机：协议层与总线读写。

协议来源（只读查阅）：
- 官方 SDK（ftservo/FTServo_Python 的 scservo_sdk）：包头 0xFF 0xFF，
  校验和 = ~(ID + LEN + 指令/错误 + 参数之和) & 0xFF，
  指令码 PING 1、READ 2、WRITE 3、REG_WRITE 4、ACTION 5、SYNC_READ 0x82、SYNC_WRITE 0x83，广播 ID 0xFE；
- STS3215 控制表取自 LeRobot v0.3.3 的 `motors/feetech/tables.py`：Torque_Enable (40,1)、Acceleration (41,1)、
  Goal_Position (42,2)、Present_Position (56,2)、Present_Velocity (58,2)、Present_Load (60,2)、
  Present_Voltage (62,1)、Present_Temperature (63,1)，分辨率 4096，默认波特率 1 Mbps；两字节寄存器低字节在前。

**以上没有在实物上验证过。** Present_Load 的单位和符号位没有查到，这里按原始寄存器值保存。
真正打开串口的 `SerialTransport` 需要 pyserial（没装时只有在实例化时才报错）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Protocol

HEADER = b"\xff\xff"
BROADCAST_ID = 0xFE
INST_PING, INST_READ, INST_WRITE, INST_REG_WRITE, INST_ACTION = 1, 2, 3, 4, 5
INST_SYNC_READ, INST_SYNC_WRITE = 0x82, 0x83

ADDR_MODEL_NUMBER = 3           # 2 字节；LeRobot 的飞特表里 STS3215 的型号号码是 777。**未在实物上核对**
ADDR_ID = 5                     # 写入后舵机换成新 ID；要先解锁（Lock = 0），写完再锁（Lock = 1）。**未在实物上核对**
ADDR_LOCK = 55
# 地址已对照 LeRobot v0.3.3 的 motors/feetech/tables.py（STS_SMS_SERIES_CONTROL_TABLE）：
# 16/2 字节、28/2 字节、36/1 字节；
# 没对照飞特手册，没在真舵机上写过。
ADDR_MAX_TORQUE_LIMIT = 16
ADDR_PROTECTION_CURRENT = 28
ADDR_OVERLOAD_TORQUE = 36
MODEL_NUMBERS = {777: "STS3215"}   # 其余型号（如 STS3250）的号码没有查到，读出来是什么就记什么
ADDR_TORQUE_ENABLE = 40
ADDR_ACCELERATION = 41
ADDR_GOAL_POSITION = 42
ADDR_PRESENT_POSITION = 56      # 之后依次是：速度 58、负载 60、电压 62、温度 63
# 电流寄存器：2 字节；LeRobot 的飞特表写在 (69, 2)，单位约 6.5 mA/LSB。地址与单位都**未在实物上核对**
ADDR_PRESENT_CURRENT = 69
STATE_BLOCK_LEN = 15            # 56..70：位置到温度之间夹着几个本程序不用的字节，一次同步读把电流也读回来
CURRENT_OFFSET = ADDR_PRESENT_CURRENT - ADDR_PRESENT_POSITION


class BusError(RuntimeError):
    pass


class Transport(Protocol):
    def write(self, data: bytes) -> None: ...

    def read(self, n: int) -> bytes: ...

    def reset_input(self) -> None: ...


def checksum(body: bytes) -> int:
    """body = ID, LEN, 指令（或错误字节）, 参数……"""
    return (~sum(body)) & 0xFF


def build_packet(servo_id: int, instruction: int, params: bytes = b"") -> bytes:
    body = bytes([servo_id, len(params) + 2, instruction]) + bytes(params)
    return HEADER + body + bytes([checksum(body)])


def parse_status(data: bytes) -> tuple[int, int, bytes]:
    """解析状态包，返回 (servo_id, error, params)。格式不对抛 BusError。"""
    if len(data) < 6 or data[:2] != HEADER:
        raise BusError("bad header or short status packet")
    servo_id, length, error = data[2], data[3], data[4]
    if len(data) != length + 4:
        raise BusError("status packet length mismatch")
    if checksum(data[2:-1]) != data[-1]:
        raise BusError("status packet checksum mismatch")
    return servo_id, error, bytes(data[5:-1])


def build_read(servo_id: int, address: int, nbytes: int) -> bytes:
    return build_packet(servo_id, INST_READ, bytes([address, nbytes]))


def build_sync_read(ids: list[int], address: int, nbytes: int) -> bytes:
    return build_packet(BROADCAST_ID, INST_SYNC_READ, bytes([address, nbytes]) + bytes(ids))


def build_write(servo_id: int, address: int, data: bytes) -> bytes:
    return build_packet(servo_id, INST_WRITE, bytes([address]) + bytes(data))


def build_sync_write(address: int, items: list[tuple[int, bytes]]) -> bytes:
    nbytes = len(items[0][1])
    params = bytes([address, nbytes]) + b"".join(bytes([sid]) + data for sid, data in items)
    return build_packet(BROADCAST_ID, INST_SYNC_WRITE, params)


def u16(lo_hi: bytes) -> int:
    return lo_hi[0] | (lo_hi[1] << 8)


def to_u16_bytes(value: int) -> bytes:
    value = int(value)
    return bytes([value & 0xFF, (value >> 8) & 0xFF])


@dataclass(frozen=True)
class ServoState:
    servo_id: int
    position: int       # 原始读数（0–4095）
    load: int           # 原始寄存器值，单位未核实
    temperature_c: int
    voltage_raw: int = 0
    velocity_raw: int = 0
    current_raw: int = 0    # 原始寄存器值；换算成毫安的系数在配置里，未核对


class ServoBus(Protocol):
    """台架只依赖这个接口，真实总线和模拟总线都实现它。"""

    def read_states(self) -> list[ServoState]: ...

    def set_torque(self, enabled: bool, ids: Optional[list] = None) -> None: ...

    def write_positions(self, targets: dict[int, int]) -> None: ...


class FeetechBus:
    """用字节级传输层实现 ServoBus。传输层是真串口或模拟舵机。"""

    def __init__(self, transport: Transport, servo_ids: list[int], *, use_sync_read: bool = True,
                 retries: int = 1) -> None:
        self.transport = transport
        self.servo_ids = list(servo_ids)
        self.use_sync_read = use_sync_read
        self.retries = retries
        self.error_count = 0          # 累计通信失败次数，进质检的“数据断档”依据之一

    # —— 读 ——
    def _read_status(self, expected_params: int) -> tuple[int, int, bytes]:
        total = 6 + expected_params
        data = self.transport.read(total)
        if len(data) != total:
            raise BusError(f"timeout: wanted {total} bytes, got {len(data)}")
        return parse_status(data)

    def _decode(self, servo_id: int, params: bytes) -> ServoState:
        if len(params) != STATE_BLOCK_LEN:
            raise BusError("unexpected state block length")
        return ServoState(servo_id=servo_id, position=u16(params[0:2]), velocity_raw=u16(params[2:4]),
                          load=u16(params[4:6]), voltage_raw=params[6], temperature_c=params[7],
                          current_raw=u16(params[CURRENT_OFFSET:CURRENT_OFFSET + 2]))

    def read_states(self) -> list[ServoState]:
        """读所有舵机的位置、负载、温度。个别舵机读失败时只丢它那一份（返回里没有它），并计数。"""
        out: dict[int, ServoState] = {}
        if self.use_sync_read:
            self.transport.reset_input()
            self.transport.write(build_sync_read(self.servo_ids, ADDR_PRESENT_POSITION, STATE_BLOCK_LEN))
            for sid in self.servo_ids:
                try:
                    got_id, error, params = self._read_status(STATE_BLOCK_LEN)
                    if error == 0 and got_id == sid:
                        out[sid] = self._decode(sid, params)
                    else:
                        self.error_count += 1
                except BusError:
                    self.error_count += 1
                    break                    # 同步读的应答是依次排队的，一个丢了后面的就对不上了
        else:
            for sid in self.servo_ids:
                for _ in range(self.retries + 1):
                    try:
                        self.transport.reset_input()
                        self.transport.write(build_read(sid, ADDR_PRESENT_POSITION, STATE_BLOCK_LEN))
                        got_id, error, params = self._read_status(STATE_BLOCK_LEN)
                        if error == 0 and got_id == sid:
                            out[sid] = self._decode(sid, params)
                            break
                    except BusError:
                        pass
                else:
                    self.error_count += 1
        return [out[s] for s in self.servo_ids if s in out]

    # —— 写 ——
    def _write_ack(self, packet: bytes) -> None:
        self.transport.reset_input()
        self.transport.write(packet)
        data = self.transport.read(6)
        if len(data) == 6:
            _, error, _ = parse_status(data)
            if error:
                raise BusError(f"servo reported error flags {error:#04x}")

    def ping(self, servo_id: int) -> bool:
        """这个 ID 的舵机在不在总线上（用来判断当前插的是哪种模块）。"""
        for _ in range(self.retries + 1):
            try:
                self.transport.reset_input()
                self.transport.write(build_packet(servo_id, INST_PING))
                got, error, _ = parse_status(self.transport.read(6))
                if got == servo_id and error == 0:
                    return True
            except BusError:
                pass
        return False

    def set_torque(self, enabled: bool, ids: Optional[list] = None) -> None:
        """开扭矩前先把目标位置写成当前位置：关扭矩期间人拖动了臂，目标位置寄存器里还是旧值，
        直接开扭矩会让臂猛地弹回旧位置。读不到当前位置就不开扭矩。`ids` 只操作这几个舵机（默认全部）。"""
        targets = list(self.servo_ids if ids is None else ids)
        if enabled:
            states = {s.servo_id: s for s in self.read_states()}
            if any(i not in states for i in targets):
                raise BusError("cannot read current positions; refusing to enable torque")
            self.write_positions({i: states[i].position for i in targets})
        for sid in targets:
            self._write_ack(build_write(sid, ADDR_TORQUE_ENABLE, bytes([1 if enabled else 0])))

    # —— 总线维护：扫描、读写任意寄存器、设 ID ——
    def scan(self, ids=range(0, 254)) -> list[int]:
        """逐个 ID 发 ping，返回应答的 ID。真串口上每个没应答的 ID 要等一个超时，全扫一遍要十几秒。"""
        saved, self.retries = self.retries, 0
        try:
            return [i for i in ids if self.ping(i)]
        finally:
            self.retries = saved

    def read_register(self, servo_id: int, address: int, nbytes: int) -> bytes:
        self.transport.reset_input()
        self.transport.write(build_read(servo_id, address, nbytes))
        got, error, params = self._read_status(nbytes)
        if got != servo_id or error:
            raise BusError(f"servo {servo_id}: bad reply (id {got}, error {error:#04x})")
        return params

    def write_register(self, servo_id: int, address: int, data: bytes) -> None:
        self._write_ack(build_write(servo_id, address, data))

    def write_positions(self, targets: dict[int, int]) -> None:
        items = [(sid, to_u16_bytes(max(0, min(4095, pos)))) for sid, pos in targets.items()]
        if items:
            self.transport.write(build_sync_write(ADDR_GOAL_POSITION, items))     # 广播写，没有应答


class SerialTransport:
    """真串口传输层，需要 pyserial（未安装时实例化会报错）。**未在实物上测过。**"""

    def __init__(self, port: str, baudrate: int = 1_000_000, timeout_s: float = 0.05) -> None:
        try:
            import serial   # type: ignore[import-not-found]
        except ImportError as exc:      # pragma: no cover - 取决于环境
            raise BusError("pyserial 没有安装；真机接入需要先安装 pyserial") from exc
        self._serial = serial.Serial(port, baudrate=baudrate, timeout=timeout_s)

    def write(self, data: bytes) -> None:       # pragma: no cover
        self._serial.write(data)

    def read(self, n: int) -> bytes:            # pragma: no cover
        return self._serial.read(n)

    def reset_input(self) -> None:              # pragma: no cover
        self._serial.reset_input_buffer()

    def close(self) -> None:                    # pragma: no cover
        self._serial.close()


def open_bus(config, transport: Optional[Transport] = None) -> FeetechBus:
    """按配置建总线。给了 transport（模拟或测试用）就用它，否则打开串口。"""
    transport = transport or SerialTransport(config.bus.port, config.bus.baudrate, config.bus.timeout_s)
    return FeetechBus(transport, [j.servo_id for j in config.joints], use_sync_read=config.bus.use_sync_read)


def open_leader_bus(config, transport: Optional[Transport] = None) -> FeetechBus:
    """主臂的总线（另一个串口）；主臂不接受目标位置，只读。"""
    lc = config.leader
    transport = transport or SerialTransport(lc.bus.port, lc.bus.baudrate, lc.bus.timeout_s)
    return FeetechBus(transport, [j.servo_id for j in lc.joints], use_sync_read=lc.bus.use_sync_read)


def set_servo_id(bus: FeetechBus, new_id: int) -> dict:
    """给总线上**唯一**的一只舵机改 ID。总线上不止一只（或一只也没有）就拒绝，免得改错。
    流程：扫描 → 解锁 → 写 ID → 加锁 → 用新 ID 确认。寄存器地址未在实物上核对。"""
    if not 1 <= new_id <= 253:
        raise BusError("ID 必须在 1–253 之间")
    found = bus.scan()
    if len(found) != 1:
        raise BusError(f"总线上必须只接一只舵机，现在扫到 {len(found)} 只：{found}")
    old = found[0]
    if old == new_id:
        return {"old_id": old, "new_id": new_id, "changed": False}
    bus.write_register(old, ADDR_LOCK, bytes([0]))
    bus.write_register(old, ADDR_ID, bytes([new_id]))
    bus.write_register(new_id, ADDR_LOCK, bytes([1]))
    after = bus.scan()
    if after != [new_id]:
        raise BusError(f"改完以后扫描到 {after}，期望 [{new_id}]")
    return {"old_id": old, "new_id": new_id, "changed": True}


def read_model(bus: FeetechBus, servo_id: int) -> dict:
    raw = u16(bus.read_register(servo_id, ADDR_MODEL_NUMBER, 2))
    return {"servo_id": servo_id, "model_number": raw, "model": MODEL_NUMBERS.get(raw, "unknown")}


def apply_gripper_limits(bus: FeetechBus, servo_id: int, limits) -> dict:
    """给夹爪舵机写限力（Max_Torque_Limit / Protection_Current / Overload_Torque），写完读回来核对。
    顺序照 LeRobot：先关这只舵机的扭矩，再把 Lock 写成 0（LeRobot 的 disable_torque 就是写 Torque_Enable=0 再写 Lock=0；
    这三个是 EEPROM 寄存器，要解锁才写得进），写完加锁。数值 500/250/25 取自 LeRobot main 的 so_follower.configure()。
    读回的值和写的不一致就报错。没在真舵机上写过；这几个值写进舵机的 EEPROM，断电后仍在。"""
    want = {
        "max_torque_limit": (ADDR_MAX_TORQUE_LIMIT, to_u16_bytes(limits.max_torque_limit), limits.max_torque_limit),
        "protection_current": (ADDR_PROTECTION_CURRENT, to_u16_bytes(limits.protection_current),
                               limits.protection_current),
        "overload_torque": (ADDR_OVERLOAD_TORQUE, bytes([limits.overload_torque]), limits.overload_torque),
    }
    bus.set_torque(False, [servo_id])
    bus.write_register(servo_id, ADDR_LOCK, bytes([0]))
    try:
        for addr, data, _ in want.values():
            bus.write_register(servo_id, addr, data)
    finally:
        bus.write_register(servo_id, ADDR_LOCK, bytes([1]))
    got = {}
    for name, (addr, data, expected) in want.items():
        raw = bus.read_register(servo_id, addr, len(data))
        got[name] = u16(raw) if len(raw) == 2 else raw[0]
        if got[name] != expected:
            raise BusError(f"servo {servo_id}: {name} 写入 {expected}，读回 {got[name]}")
    return {"servo_id": servo_id, "written": {k: v[2] for k, v in want.items()}, "read_back": got, "verified": True}
