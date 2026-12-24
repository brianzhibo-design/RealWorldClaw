"""核心板模拟器：照 RWC 模块标准 v2 第 8 节 + H 档（RWC-H1A-PR-001）实现核心一侧的协议和保护逻辑。

用途：没有机器人也能把上位机软件、局域网接口、agent 整套跑起来；也是核心固件的“参考行为”——
固件（firmware/h-core）和这里对同一条消息的反应应当一致，tests/ 里的用例两边都要过。

起法：python3 -m rwc_h1a.sim.core_sim --port 7300      （TCP 代替 USB 虚拟串口）
"""
from __future__ import annotations

import argparse
import asyncio
import math
import time

from .. import ident
from ..manifest import Registry, default_dir
from ..proto import frame as F
from ..proto.cobs import Deframer
from . import modules as M
from . import world as W

PORT_KIND = {0: "neck", 1: "shoulder", 2: "shoulder", 3: "waist", 4: "wrist", 5: "wrist"}
PORT_NAME = {0: "颈口", 1: "右肩口", 2: "左肩口", 3: "腰口", 4: "右腕口", 5: "左腕口"}
PARENT = {4: 1, 5: 2}
SIDE = {1: "right", 2: "left"}
MAX_SUBS = 16                       # 和固件一样：同时最多 16 个订阅
DEFAULT_LAYOUT = {0: "head-h1a", 1: "arm-h1a", 2: "arm-h1a", 3: "base-h1a", 4: "hand-p1", 5: "hand-p1"}
TICK = 0.01                                     # 100 Hz


class Port:
    def __init__(self, pid):
        self.id = pid
        self.kind = PORT_KIND[pid]
        self.module: M.ModSim | None = None
        self.manifest = None
        self.record = b""
        self.state = "empty"           # empty / ready / fault / unknown / mismatch
        self.detail = ""
        self.lowered = {}              # 人工调低的上限 {limit_id: {"max":..}}
        self.serial = 1000 + pid
        self.hot = False               # 过热锁定：从越限到所有温度都降到上限以下 10 °C
        self.hottest = ("", 0.0, 0.0)  # 最热的那个属性：名字、值、上限


class SimCore:
    BATT_WARN, BATT_CUT = 10.8, 9.9     # 和固件一致：3S 锂电 10.8 V 提醒，9.9 V 保护停止，都要持续 1 s
    BATT_FLOOR = 9.0                    # 低到这里（或采样断线）只等 0.2 s
    IBAT_THERM_MA = 15000               # RWC-H1A-POWER-001 L1：热稳态持续上限（15.0 A）
    IBAT_THERM_CLEAR_MA = 13000         # L1 热降速解除滞回门槛（13.0 A）
    IBAT_THERM_HOLD_S = 5.0             # L1 持续判定时长（5.0 s，防瞬态误报）
    IBAT_DERATE_SCALE = 0.5             # L1 热降速比例（50% 运动速度）
    IBAT_PEAK_MA = 25000                # RWC-H1A-POWER-001 L2：峰值防掉电上限（25.0 A）
    IBAT_PEAK_CLEAR_MA = 20000          # L2 人工恢复前母线电流安全门槛（< 20.0 A）
    HOT_RELEASE = 10.0                  # 过热锁定降到上限以下多少度才解除
    LOST_S, BACK_S = 0.25, 0.5          # 舵机多久没应答算失联、应答多久算回来
    CONFIRM_S = 10.0                    # 按确认键的时限
    FOLD_S = 8.0                        # 低电收臂最多用多久，之后断力
    RAIL_OFF_S = 3.0                    # 急停按下后，12 V 多久还在就算切断路径坏了（母线电容放电最坏约 1.2 s）
    RAIL_GONE_S = 0.2                   # 检测线说没按、12 V 却没了，持续这么久就当急停处理
    BENCH_S = 600.0                     # 检修模式最长多久

    def __init__(self, registry: Registry | None = None, layout=None, host_timeout=1.0):
        self.reg = registry or Registry.load_dir(default_dir())
        self.ports = {i: Port(i) for i in range(6)}
        self.host_timeout = host_timeout
        self.t0 = time.monotonic()
        self.writer = None
        self.hello_done = False
        self.version = None
        self.seq = 0
        self.last_rx = time.monotonic()
        self.safe_stop = set()          # 原因集合：host_timeout / estop / module
        self.estop = False
        self.subs = {}
        self.next_sub = 1
        self.runs = {}                  # call_id -> (port, Run)
        self.pending_confirm = []       # (到期时间, 回调, 请求帧)：最多一件
        self.out_queue = []             # 链路断开期间攒下的系统事件
        self.vbat = 12.1
        self.ina219_present = False
        self.ibat_ma = 0
        self.power_derated = False
        self._ibat_therm_s = 0.0
        self.world = W.World()          # 底盘周围有什么（测试、演示用）
        self.es_line = False            # 急停检测线断开（第二对触点）
        self.es_rail = True             # 急停后面的 12 V 母线有电（第一对触点）
        self.es_opened = False          # 这次按下以后，12 V 确实断过
        self.es_t = 0.0                 # 按下多久了
        self.rail_seen, self.rail_t = False, 0.0
        self.estop_fault = ""           # 两条路说法不一致：要完整地按一次、旋开一次才清
        self.fold_t = None              # 低电收臂已经用了多久
        self._batt_seen = False
        self._batt_warned = False
        self._low_s = {"warn": 0.0, "cut": 0.0, "floor": 0.0}   # 电压低于各条线已有多久
        self.frame_errors = 0
        self.fw = "sim-0.1.0"
        self._task = None
        for pid, key in (layout or DEFAULT_LAYOUT).items():
            self.attach(pid, key)

    # ------------------------------------------------------------ 时间
    def t_us(self):
        return int((time.monotonic() - self.t0) * 1e6)

    # ------------------------------------------------------------ 物理操作（测试、演示用）
    def attach(self, pid, key, tamper_digest=False, guard=True):
        p = self.ports[pid]
        m = self.reg.by_key.get(key)
        if m is None:
            raise KeyError(key)
        rec = bytearray(ident.build_record(m, serial=p.serial, guard=guard))
        if tamper_digest:
            rec[0x30] ^= 0xFF
            rec[0x5E:0x60] = ident.crc16_ccitt_false(bytes(rec[:0x5E])).to_bytes(2, "little")
        p.record = bytes(rec)
        self._bring_up(p)

    def _bring_up(self, p):
        self._identify(p)
        self._sys_event("port_attached", p.id, state=p.state, model=self._model_of(p))
        for c in (4, 5):                                  # 臂上还装着手：臂就绪后腕口再识别，各发各的 port_attached（同固件）
            if PARENT.get(c) == p.id and self.ports[c].record:
                self._bring_up(self.ports[c])

    @staticmethod
    def _model_of(p):
        try:
            return ident.parse_record(p.record)["model"]
        except (ident.IdentityError, KeyError):
            return "?"

    def detach(self, pid, why="模块被拔出", keep_record=False):
        """拔出 pid 口的模块（同固件 Core::detach 的顺序）。臂拔了，腕上的手跟着走：先报腕口的
        disconnected、port_detached，再报臂自己的。keep_record：手还装在臂上，臂插回来时重新识别。"""
        p = self.ports[pid]
        self._abort_port(pid, F.E_NO_MODULE, why)
        for c in (4, 5):
            if PARENT.get(c) == pid and self.ports[c].state != "empty":
                self.detach(c, "上级口断开", keep_record=True)
        if p.state == "ready" and p.manifest and "disconnected" in p.manifest.events:   # 清单 255 号事件：核心代发
            self._send(F.EVENT, {"port": pid, "event": "disconnected", "source": "core", "severity": "warning",
                                 "data": {"reason": why}, "t_us": self.t_us()})
        p.module, p.manifest, p.state, p.detail = None, None, "empty", ""
        if not keep_record:
            p.record = b""
        self._sys_event("port_detached", pid)

    def _identify(self, p: Port):
        """R-C12：校验身份 → 查清单（离线副本，核对摘要）→ 口位对不对 → 上电。"""
        try:
            info = ident.parse_record(p.record)
        except ident.IdentityError as e:
            p.state, p.detail = "fault", f"E_ID_INVALID：{e}"
            return
        m, code = self.reg.find(info["vendor_id"], info["product_id"], bytes.fromhex(info["manifest_digest"]))
        if m is None:
            p.state = "unknown" if code == F.E_MANIFEST_MISSING else "mismatch"
            p.detail = F.ERR_NAMES[code]
            return
        if m.x_h.get("port_kind") != p.kind or info.get("port_kind") != p.kind:
            p.state, p.detail = "fault", "模块不该插在这个口（口位编码不符）"
            return
        parent = PARENT.get(p.id)
        if parent is not None and self.ports[parent].state != "ready":
            p.state, p.detail = "fault", "上级口没就绪"
            return
        p.manifest = m
        cls = {"head-h1a": M.HeadSim, "base-h1a": M.BaseSim, "hand-p1": M.GripperSim, "hand-v1": M.SuctionSim}.get(m.key)
        if m.key == "arm-h1a":
            p.module = M.ArmSim(self, p.id, m, SIDE[p.id])
        elif cls:
            p.module = cls(self, p.id, m)
        else:
            p.module = M.PassiveSim(self, p.id, m)
        p.state, p.detail, p.hot = "ready", "", False
        if self.estop:
            p.module.relax()

    def module_at(self, pid):
        p = self.ports.get(pid)
        return p.module if p and p.state == "ready" else None

    def press_confirm(self):
        now = time.monotonic()
        todo = [cb for (exp, cb, _) in self.pending_confirm if exp >= now]
        self.pending_confirm.clear()
        for cb in todo:
            cb()

    def long_press_confirm(self):
        self._sys_event("confirm_long_press", -1)

    def set_vbat(self, v):
        self.vbat = float(v)

    def set_ina219(self, present=True, bus_mv=None, current_ma=0):
        """模拟电源板 INA219（0x45，2 mΩ）：控制是否在线、总线电压（mV）与整机母线电流（mA）。"""
        self.ina219_present = bool(present)
        if bus_mv is not None:
            self.vbat = float(bus_mv) / 1000.0
        self.ibat_ma = int(current_ma)

    def set_estop(self, pressed: bool, fault=""):
        """按下、旋开急停。fault="rail"：12 V 没被切掉（MOS 管短路、第一对触点粘住）；fault="line"：检测线没断（第二对触点粘住）。"""
        self.rail_seen = self.rail_seen or self.es_rail       # 主循环可能还没转过一圈
        self.es_line = bool(pressed) and fault != "line"
        self.es_rail = not pressed or fault == "rail"
        self._watch_estop(0.0)

    def _watch_estop(self, dt):
        """急停的两条路互相核对（同固件 poll_estop）：检测线断了，或 12 V 没了，都停；说法不一致就记故障。"""
        if self.es_rail:
            self.rail_seen, self.rail_t = True, 0.0
        else:
            self.rail_t += dt
        pressed = self.es_line or (self.rail_seen and self.rail_t >= self.RAIL_GONE_S)
        if pressed and not self.estop:
            self.estop, self.es_opened = True, False
            self.safe_stop.add("estop")
            self.fold_t = None
            for p in self.ports.values():
                if p.module:
                    self._abort_port(p.id, F.E_SAFE_STOP, "急停")
                    p.module.relax()
            self._sys_event("estop_pressed", -1)
            self._sys_event("safe_stop", -1, cause="estop" if self.es_line else "rail_off")
            if not self.es_line:
                self._estop_fault("检测线说没按，12 V 却断了")
        elif not pressed and self.estop:
            self.estop = False
            if self.es_opened:                            # 这次两条路都断开过，又都接通了
                self.estop_fault = ""
            self._sys_event("estop_released", -1, note="要人工 resume 才能恢复")
        if not self.es_line:
            self.es_t = 0.0
        elif self.es_t < self.RAIL_OFF_S:                 # 按下以后，12 V 要在 3 s 内断掉
            self.es_opened = self.es_opened or not self.es_rail
            self.es_t += dt
        elif not self.es_opened:
            self._estop_fault("急停按下了，12 V 却没断")

    def _estop_fault(self, why):
        if not self.estop_fault:
            self.estop_fault = why
            self._sys_event("estop_fault", -1, why=why)

    def _power_bad(self):
        """还不能恢复上力的原因；可以恢复返回空。"""
        if self.estop:
            return "急停还按着" if self.es_line else "急停后面的 12 V 没有电，检查急停按钮、接线和电源板"
        if self.estop_fault:
            return f"急停要检修：{self.estop_fault}。查好后按一次急停再旋开"
        if self._batt_bad():
            return "电量太低或采样异常，先检查电源"
        if self.ina219_present and self.ibat_ma >= self.IBAT_PEAK_CLEAR_MA:
            return "母线电流过高，先检查负载和电源"
        return ""

    def thing(self, x, y, r, kind=W.SEEN | W.TOUCH):
        """底盘周围放一个圆柱（mm，世界坐标）。"""
        self.world.things.append((x, y, r, kind))

    def drop(self, nx, ny, c):
        """nx·x + ny·y > c 的地方没有地面。"""
        self.world.voids.append((nx, ny, c))

    def clear_world(self):
        self.world.things.clear()
        self.world.voids.clear()

    def base_pose(self):
        return tuple(self.module_at(3).pose)

    def ring_set(self, alive=True, status=0x1F, fault=0, boot=0.0):
        """感知系统：应不应答、状态位、故障号、上电后几秒准备好。"""
        self.world.boot_s = boot
        r = self.module_at(3).ring
        r.alive, r.status, r.fault = alive, status, fault

    def press_teach(self, pid, down=True):
        m = self.module_at(pid)
        if isinstance(m, M.ArmSim):
            m.press_teach(down)

    def place_object(self, pid, **obj):
        m = self.module_at(pid)
        if m is not None:
            m.obj = obj or None

    def set_tilt(self, deg, direction=0.0):
        b = self.module_at(3)
        if b:
            b.tilt, b.tilt_dir = deg, direction

    def heat(self, pid, idx, temp):
        m = self.module_at(pid)
        if m is not None:
            m.servos[idx].temp = temp

    def servo_dead(self, pid, idx, dead=True):
        """舵机不应答总线（线松了、掉电、烧了）。口切过电以后要先 reset，模块重建时舵机是好的。"""
        m = self.module_at(pid)
        if m is not None:
            m.servos[idx].dead = dead

    def servo_reboot(self, pid, idx):
        """舵机因为跌压自己重启：很快又应答，但力矩没了。"""
        m = self.module_at(pid)
        if m is not None:
            m.servos[idx].torque_on = False

    def servo_at(self, pid, idx, deg):
        """把没力的关节放到某个角度（垂下来了、被人掰动了）。"""
        self.module_at(pid).qm[idx] = float(deg)

    def servo_stuck(self, pid, idx, stuck=True):
        """舵机有应答，但转不动（被挡住、齿轮打滑）。"""
        m = self.module_at(pid)
        if m is not None:
            m.servos[idx].stuck = stuck

    # ------------------------------------------------------------ 链路
    async def serve(self, host="127.0.0.1", port=7300):
        self._task = asyncio.ensure_future(self._loop())
        return await asyncio.start_server(self._conn, host, port)

    async def _conn(self, reader, writer):
        if self.writer is not None:            # 只有一个上位机
            try:
                self.writer.close()
            except Exception:
                pass
        self.writer = writer                   # 握手状态不动（同固件）：断线满 1 s 才由失联保护清掉，并停下所有动作
        dfr = Deframer()
        try:
            while True:
                data = await reader.read(4096)
                if not data:
                    break
                for raw in dfr.feed(data):
                    try:
                        fr = F.parse(raw)
                    except F.FrameError:
                        self.frame_errors += 1     # E_FRAME：只计数，不回应答
                        continue
                    self.last_rx = time.monotonic()
                    await self._handle(fr)
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        finally:
            if self.writer is writer:
                self.writer = None
            writer.close()                     # 对方断开后这一头要自己关，否则每重连一次漏一个句柄

    def _send(self, typ, payload, ref=0, flags=0):
        self.seq = (self.seq + 1) & 0xFFFF
        fr = F.Frame(typ, payload, seq=self.seq, ref=ref, flags=flags)
        wire = fr.to_bytes()                      # 超过 1024 字节在这里抛 FrameError：是核心自己的错，不能吞
        if self.writer is not None and self.hello_done:
            try:
                self.writer.write(wire)
            except (ConnectionError, RuntimeError):
                pass
        return fr

    def _send_raw(self, typ, payload, ref=0, flags=0):
        """HELLO_ACK / ERROR 这种在握手前也要发的。"""
        self.seq = (self.seq + 1) & 0xFFFF
        if self.writer is not None:
            self.writer.write(F.Frame(typ, payload, seq=self.seq, ref=ref, flags=flags).to_bytes())

    def port_event(self, pid, ev, **data):
        """核心替模块发的清单事件（同固件 emit(..., "core", ...)）。"""
        spec = self.ports[pid].manifest.events.get(ev, {})
        self._send(F.EVENT, {"port": pid, "event": ev, "source": "core", "severity": spec.get("severity", "critical"),
                             "data": data, "t_us": self.t_us()})

    def base_moving(self):
        b = self.module_at(3)
        return b is not None and b.moving()

    def arm_touched(self, why):
        """手臂碰到东西：底盘开着就一起停。"""
        if self.base_moving():
            self.module_at(3).stop_for("base_blocked", F.E_BLOCKED, why)

    def _err(self, fr, code, detail=""):
        self._send_raw(F.ERROR, {"code": code, "name": F.ERR_NAMES.get(code, "?"), "ref": fr.seq, "detail": detail}, ref=fr.seq)

    def _sys_event(self, ev, pid, **data):
        p = {"port": pid, "event": ev, "source": "core", "t_us": self.t_us(), "data": data,
             "severity": "critical" if ev in ("safe_stop", "estop_pressed", "estop_fault", "host_timeout", "overcurrent", "servo_lost")
             else ("warning" if ev in ("battery_low", "power_thermal_warn") else "info")}
        if self.writer is not None and self.hello_done:
            self._send(F.EVENT, p)
        else:
            self.out_queue.append(p)

    # ------------------------------------------------------------ 消息处理
    async def _handle(self, fr: F.Frame):
        t = fr.type
        p = fr.payload
        if t == F.HELLO:
            vers = [v for v in p.get("versions", []) if v in F.SUPPORTED_VERSIONS]
            if not vers:
                return self._err(fr, F.E_VERSION, "支持：" + ",".join(F.SUPPORTED_VERSIONS))
            self.version = max(vers, key=lambda v: tuple(int(x) for x in v.split(".")))
            self.hello_done = True
            self.subs.clear()                     # 新会话：订阅清空，上位机重订
            if "host_timeout" in self.safe_stop:
                self.safe_stop.discard("host_timeout")
                for prt in self.ports.values():
                    if prt.module:
                        prt.module.output_enabled = True
            self._send(F.HELLO_ACK, {"version": self.version, "fw": self.fw, "board": "RWC-H-CORE (sim)", "ports": 6,
                                     "caps": ["h_bus", "smart_i2c", "subports", "stop_all"], "max_frame": F.MAX_FRAME,
                                     "safe_stop": sorted(self.safe_stop), "t_us": self.t_us()}, ref=fr.seq)
            for ev in self.out_queue:
                self._send(F.EVENT, ev)
            self.out_queue.clear()
            return
        if t == F.PING:
            if not self.hello_done:                       # 失联超时后要重新握手：回“先发 HELLO”，和固件一致
                return self._err(fr, F.E_VERSION, "先发 HELLO")
            if self.writer is not None:
                self._send_raw(F.PONG, {"t_core_us": self.t_us(), "t_host_us": p.get("t_host_us")}, ref=fr.seq)
            return
        if not self.hello_done:
            return self._err(fr, F.E_VERSION, "先发 HELLO")
        handler = {F.LIST_PORTS: self._list_ports, F.GET_IDENTITY: self._get_identity, F.READ: self._read,
                   F.INVOKE: self._invoke, F.SUBSCRIBE: self._subscribe, F.UNSUBSCRIBE: self._unsubscribe,
                   F.STOP_ALL: self._stop_all, F.LIMITS_GET: self._limits_get, F.LIMITS_LOWER: self._limits_lower,
                   F.PORT_CTRL: self._port_ctrl}.get(t)
        if handler is None:
            return self._err(fr, F.E_UNSUPPORTED, f"类型 0x{t:02x}")
        handler(fr)

    def _port_or_err(self, fr):
        pid = fr.payload.get("port")
        if not isinstance(pid, int) or pid not in self.ports:
            self._err(fr, F.E_NO_PORT)
            return None
        prt = self.ports[pid]
        if prt.state != "ready":
            self._err(fr, F.E_NO_MODULE if prt.state == "empty" else F.E_NOT_READY, prt.state)
            return None
        return prt

    def _list_ports(self, fr):
        out = []                                   # 紧凑：6 个口加起来要放进一帧（≤1024 字节）；细节用 GET_IDENTITY
        for prt in self.ports.values():
            d = {"port": prt.id, "kind": prt.kind, "state": prt.state}
            if prt.detail:
                d["detail"] = prt.detail[:60]
            if prt.id in PARENT:
                d["parent"] = PARENT[prt.id]
            if prt.record:
                try:
                    i = ident.parse_record(prt.record)
                    d.update({"model": i["model"], "vid": i["vendor_id"], "pid": i["product_id"], "serial": i["serial"],
                              "digest": bytes.fromhex(i["manifest_digest"])})
                except ident.IdentityError:
                    d["model"] = "?"
            out.append(d)
        core = {"vbat": self.vbat, "estop": self.estop, "safe_stop": sorted(self.safe_stop), "frame_errors": self.frame_errors}
        if self.ina219_present:
            core["ibat_ma"] = int(self.ibat_ma)
        if self.power_derated:
            core["power_derated"] = True
        if self.estop_fault:
            core["estop_fault"] = self.estop_fault
        base = self.module_at(3)
        if isinstance(base, M.BaseSim) and base.bench_s > 0.0:
            core["bench_s"] = math.ceil(base.bench_s)
        self._send(F.PORTS, {"ports": out, "core": core}, ref=fr.seq)

    def _get_identity(self, fr):
        pid = fr.payload.get("port")
        if pid not in self.ports:
            return self._err(fr, F.E_NO_PORT)
        prt = self.ports[pid]
        if not prt.record:
            return self._err(fr, F.E_NO_MODULE)
        try:
            dec = ident.parse_record(prt.record)
        except ident.IdentityError as e:
            dec = {"error": str(e)}
        self._send(F.IDENTITY, {"port": pid, "raw": prt.record, "decoded": dec}, ref=fr.seq)

    def _caller(self, fr):
        c = fr.payload.get("caller")
        if c not in ("agent", "human"):
            self._err(fr, F.E_PAYLOAD, "caller 必须是 agent 或 human")
            return None
        return c

    def _read(self, fr):
        prt = self._port_or_err(fr)
        if not prt:
            return
        caller = self._caller(fr)
        if not caller:
            return
        want = fr.payload.get("props") or list(prt.manifest.props)
        vals = prt.module.props()
        out = {}
        for k in want:
            spec = prt.manifest.props.get(k)
            if spec is None:
                return self._err(fr, F.E_UNKNOWN_ITEM, k)
            if caller not in spec.get("callers", []):
                return self._err(fr, F.E_PERMISSION, k)
            out[k] = vals.get(k)
        self._send(F.READ_RESULT, {"port": prt.id, "values": out, "t_us": self.t_us()}, ref=fr.seq)

    def _invoke(self, fr):
        p = fr.payload
        prt = self._port_or_err(fr)
        if not prt:
            return
        caller = self._caller(fr)
        if not caller:
            return
        action, call_id = p.get("action"), p.get("call_id")
        if not isinstance(call_id, str) or not call_id:
            return self._err(fr, F.E_PAYLOAD, "缺 call_id")
        mod = prt.module
        if action == "stop":                                   # stop 任何时候都可用，不查权限（v2 第 8.6 节）
            self._abort_port(prt.id, F.OK, "stop")
            mod.halt()
            self._send(F.INVOKE_ACK, {"call_id": call_id, "status": "accepted", "applied": {}, "code": F.OK}, ref=fr.seq)
            self._send(F.ACTION_DONE, {"call_id": call_id, "status": "done", "code": F.OK}, ref=fr.seq, flags=F.F_FINAL)
            return
        status, applied, code, detail = prt.manifest.check_invoke(action, p.get("args", {}), caller, prt.lowered)
        spec = prt.manifest.actions.get(action, {})
        if status != "rejected" and self.safe_stop and "output_enabled" in spec.get("preconditions", []):
            status, code, detail = "rejected", F.E_SAFE_STOP, "保护停止中：" + ",".join(sorted(self.safe_stop))
        if status != "rejected":
            no = self._blocked(prt, action, spec, applied, caller)
            if no:
                status, (code, detail) = "rejected", no
        if status != "rejected" and spec.get("confirm") == "physical":
            return self._need_confirm(fr, lambda: self._start(fr, prt, action, applied, call_id, status, code, detail))
        if status == "rejected":
            self._send(F.INVOKE_ACK, {"call_id": call_id, "status": "rejected", "applied": {}, "code": code, "detail": detail},
                       ref=fr.seq)
            return
        self._start(fr, prt, action, applied, call_id, status, code, detail)

    def _blocked(self, prt, action, spec, applied, caller):
        """清单检查之外的核心规则（同固件 Core::blocked）：有舵机失联不动；过热没降下来，不接受 agent 的动作；底盘要那个方向走得通。

        停、断力、示教开关、换指尖不受影响；过热时张开夹爪、放开吸盘也不拦，要让人能把东西取下来。"""
        if "output_enabled" not in spec.get("preconditions", []):
            return None
        lost = next((s for s in prt.module.servos if s.lost), None)
        if lost:
            return F.E_BUS, lost.text
        lets_go = action == "release" or (isinstance(prt.module, M.GripperSim) and action == "open"
                                          and applied["width"] >= prt.module.plan - 1e-4)
        if prt.hot and caller == "agent" and not lets_go:
            pid, v, hi = prt.hottest
            return F.E_LIMIT, f"{pid} 过热（{v:.0f} °C），降到 {hi - self.HOT_RELEASE:.0f} °C 以下再动"
        if isinstance(prt.module, M.BaseSim):
            return prt.module.refuse(action, applied, caller)
        return None

    def _start(self, fr, prt, action, applied, call_id, status, code, detail):
        mod = prt.module
        spec = prt.manifest.actions[action]
        if mod.run and mod.run.status is None:
            cur = prt.manifest.actions.get(mod.run.action, {})
            if not cur.get("interruptible", True):
                self._send(F.INVOKE_ACK, {"call_id": call_id, "status": "rejected", "applied": {}, "code": F.E_BUSY}, ref=fr.seq)
                return
            mod.run.finish("aborted", F.OK, reason="superseded")
            self.flush(prt.id, mod.run)
        deadline_ms = fr.payload.get("deadline_ms") or spec.get("timeout_ms", 5000)
        run = M.Run(call_id, action, time.monotonic() + min(float(deadline_ms), float(spec.get("timeout_ms", 5000))) / 1000.0,
                    fr.payload.get("caller", "agent"))
        mod.run = run
        self._send(F.INVOKE_ACK, {"call_id": call_id, "status": status, "applied": applied, "code": code, "detail": detail},
                   ref=fr.seq)
        res = mod.begin(action, applied, run)
        if res is not None:
            run.finish("failed", res[0], detail=res[1])
        self.runs[call_id] = (prt.id, run)
        run.ref = fr.seq
        if run.status is not None:
            self.flush(prt.id, run)

    def flush(self, pid, run):
        if getattr(run, "sent", False):
            return
        run.sent = True
        self.runs.pop(run.call_id, None)
        self._send(F.ACTION_DONE, {"call_id": run.call_id, "port": pid, "status": run.status, "code": run.code,
                                   "result": run.result}, ref=getattr(run, "ref", 0), flags=F.F_FINAL)

    def _abort_port(self, pid, code, reason):
        prt = self.ports[pid]
        if prt.module and prt.module.run and prt.module.run.status is None:
            prt.module.run.finish("aborted", code, reason=reason)
            self.flush(pid, prt.module.run)

    def _subscribe(self, fr):
        prt = self._port_or_err(fr)
        if not prt:
            return
        caller = self._caller(fr)
        if not caller:
            return
        props = fr.payload.get("props") or [k for k, v in prt.manifest.props.items() if caller in v.get("callers", [])]
        for k in props:
            if k not in prt.manifest.props:
                return self._err(fr, F.E_UNKNOWN_ITEM, k)
        rate = max(0.5, min(50.0, float(fr.payload.get("rate_hz", 10))))
        if len(self.subs) >= MAX_SUBS:
            return self._err(fr, F.E_RESOURCE, f"订阅满了（{MAX_SUBS} 个）")
        sid = self.next_sub
        self.next_sub += 1
        self.subs[sid] = {"port": prt.id, "props": props, "period": 1.0 / rate, "next": 0.0}
        self._send(F.SUB_ACK, {"sub_id": sid, "rate_hz": rate}, ref=fr.seq)

    def _unsubscribe(self, fr):
        self.subs.pop(fr.payload.get("sub_id"), None)
        self._send(F.SUB_ACK, {"sub_id": fr.payload.get("sub_id"), "rate_hz": 0}, ref=fr.seq)

    def _stop_all(self, fr):
        stopped = []
        for prt in self.ports.values():
            if prt.module:
                self._abort_port(prt.id, F.OK, "stop_all")
                prt.module.halt()
                stopped.append(prt.id)
        self._send(F.STOP_ALL, {"stopped": stopped, "code": F.OK}, ref=fr.seq)

    def limit_value(self, pid, lid, default):
        prt = self.ports[pid]
        lim = prt.manifest.limits.get(lid) if prt.manifest else None
        if not lim:
            return default
        v = lim.get("max", default)
        lw = prt.lowered.get(lid, {})
        return min(v, lw.get("max", v))

    def _limits_get(self, fr):
        prt = self._port_or_err(fr)
        if not prt:
            return
        out = []
        for lid, lm in prt.manifest.limits.items():
            d = {"id": lid, "max": lm.get("max"), "min": lm.get("min"), "source": "manifest",
                 "human_adjustable": lm.get("human_adjustable", False)}
            if lid in prt.lowered:
                d.update(prt.lowered[lid])
                d["source"] = "lowered"
            out.append(d)
        self._send(F.LIMITS, {"port": prt.id, "limits": out}, ref=fr.seq)

    def _need_confirm(self, fr, cb, note="请在 10 s 内按核心板确认键（背部电源键旁）"):
        for _, _, old in self.pending_confirm:             # 和固件一样只等一件：新的顶掉旧的，旧的回 E_CONFIRM
            self._err(old, F.E_CONFIRM, "被新的确认请求取代")
        self.pending_confirm = [(time.monotonic() + self.CONFIRM_S, cb, fr)]
        self._sys_event("confirm_requested", fr.payload.get("port", -1), ref=fr.seq, note=note)

    def _limits_lower(self, fr):
        prt = self._port_or_err(fr)
        if not prt:
            return
        if fr.payload.get("caller") != "human":
            return self._err(fr, F.E_PERMISSION, "只接受人工")
        lid = fr.payload.get("limit")
        lim = prt.manifest.limits.get(lid)
        if not lim:
            return self._err(fr, F.E_UNKNOWN_ITEM, str(lid))
        if not lim.get("human_adjustable"):
            return self._err(fr, F.E_PERMISSION, f"{lid} 不允许人工调整")
        new = {}
        if "max" in fr.payload and lim.get("max") is not None:
            new["max"] = min(float(fr.payload["max"]), lim["max"])
        if "min" in fr.payload and lim.get("min") is not None:
            new["min"] = max(float(fr.payload["min"]), lim["min"])
        restore = bool(fr.payload.get("restore"))

        def apply():
            if restore:
                prt.lowered.pop(lid, None)
            else:
                prt.lowered[lid] = new
            self._limits_get(fr)
        self._need_confirm(fr, apply)

    def _port_ctrl(self, fr):
        p = fr.payload
        op = p.get("op")
        if p.get("caller") != "human":
            return self._err(fr, F.E_PERMISSION, "只接受人工")
        if op == "resume":                                # 放宽保护要人在现场：检查过后再按一下确认键
            if self._power_bad():
                return self._err(fr, F.E_SAFE_STOP, self._power_bad())

            def apply():
                if self._power_bad():
                    return self._err(fr, F.E_SAFE_STOP, self._power_bad())
                self.fold_t = None
                cut = "estop" in self.safe_stop           # 急停断过 12 V：逐口重新上电，上力前核对每只舵机（同固件 rearm_step）
                self.safe_stop.difference_update({"estop", "battery", "overcurrent"})
                if self.ina219_present and self.ibat_ma <= self.IBAT_THERM_CLEAR_MA:
                    self._ibat_therm_s = 0.0
                    self.power_derated = False
                if self.safe_stop:
                    return self._err(fr, F.E_SAFE_STOP, "仍有其他保护停止未解除，请重新握手")
                for prt in self.ports.values():
                    if not prt.module or (cut and not self._servos_answer(prt)):
                        continue
                    prt.module.output_enabled = True
                    prt.module.halt()
                    if cut and isinstance(prt.module, M.BaseSim):     # 断过 5 V：感知系统重新启动
                        prt.module.power_cycled()
                self._sys_event("resumed", -1)
                self._send(F.PORT_CTRL, {"op": op, "code": F.OK}, ref=fr.seq)
            return self._need_confirm(fr, apply, note="请在 10 s 内按背部确认键，确认恢复")
        if op == "confirm":                               # 上位机请现场的人按一下（发操作员令牌前等）
            return self._need_confirm(fr, lambda: self._send(F.PORT_CTRL, {"op": op, "code": F.OK}, ref=fr.seq),
                                      note=str(p.get("note") or "请在 10 s 内按背部确认键")[:40])
        if op == "bench":                                 # 检修模式：感知系统不参与，人看着，限速（架起来试轮子、传感器坏了要挪开）
            val = float(p.get("seconds", self.BENCH_S))
            base = self.module_at(3)
            if base is None:
                return self._err(fr, F.E_NO_MODULE)
            if not 0.0 <= val <= self.BENCH_S:
                return self._err(fr, F.E_LIMIT, f"0–{self.BENCH_S:.0f} s")

            def apply():
                if self.module_at(3) is not base:
                    return self._err(fr, F.E_NO_MODULE)
                base.bench_s = val
                self._send(F.PORT_CTRL, {"op": op, "code": F.OK, "seconds": val}, ref=fr.seq)
            if val == 0.0:                                # 收紧不用按键
                return apply()
            return self._need_confirm(fr, apply, note="请在 10 s 内按背部确认键，确认检修模式")
        if op == "set_host_timeout":
            val = float(p.get("seconds", 1.0))
            if not 0.2 <= val <= 5.0:
                return self._err(fr, F.E_LIMIT, "0.2–5 s")

            def apply():
                self.host_timeout = val
                self._send(F.PORT_CTRL, {"op": op, "code": F.OK, "seconds": val}, ref=fr.seq)
            return self._need_confirm(fr, apply)
        if op == "reset":
            pid = p.get("port")
            if pid not in self.ports or not self.ports[pid].record:
                return self._err(fr, F.E_NO_MODULE)
            self._abort_port(pid, F.OK, "reset")
            for c in (4, 5):
                if PARENT.get(c) == pid and self.ports[c].state != "empty":
                    self.detach(c, "上级口复位", keep_record=True)
            self._bring_up(self.ports[pid])
            self._send(F.PORT_CTRL, {"op": op, "code": F.OK, "state": self.ports[pid].state}, ref=fr.seq)
            return
        return self._err(fr, F.E_UNSUPPORTED, f"op {op}")

    # ------------------------------------------------------------ 100 Hz 主循环
    async def _loop(self):
        last = time.monotonic()
        while True:
            await asyncio.sleep(TICK)
            now = time.monotonic()
            dt = min(0.05, now - last)
            last = now
            self.tick(dt, now)

    def tick(self, dt, now=None):
        now = now or time.monotonic()
        # 链路监管（R-C25）
        if self.hello_done and now - self.last_rx > self.host_timeout and "host_timeout" not in self.safe_stop:
            self.safe_stop.add("host_timeout")
            for prt in self.ports.values():
                if prt.module:
                    self._abort_port(prt.id, F.E_TIMEOUT, "host_timeout")
                    prt.module.halt()
                    prt.module.output_enabled = False
            self.hello_done = False                       # 之后的事件先攒着，等新的 HELLO
            self._sys_event("host_timeout", -1, seconds=self.host_timeout)
            self._sys_event("safe_stop", -1, cause="host_timeout")
        self._watch_estop(dt)
        self._watch_battery(dt)
        self._watch_power_current(dt)
        if self.pending_confirm and self.pending_confirm[0][0] < now:   # 没人按：回 E_CONFIRM，不让上位机干等
            _, _, fr0 = self.pending_confirm.pop()
            self._err(fr0, F.E_CONFIRM, "10 s 内没有按确认键")
        for prt in self.ports.values():
            mod = prt.module
            if not mod:
                continue
            mod.step(dt)
            self._watch_servos(prt, dt)
            if prt.module is None:                        # 轮舵机失联，已经切了这个口的电
                continue
            run = mod.run
            if run and run.status is None and now > run.deadline_t:
                run.finish("aborted", F.E_TIMEOUT, reason="deadline")
                mod.halt()
            if run and run.status is not None and not getattr(run, "sent", False):
                self.flush(prt.id, run)
            self._monitor(prt)
            while mod.events:
                eid, data = mod.events.pop(0)
                spec = prt.manifest.events.get(eid, {})
                self._send(F.EVENT, {"port": prt.id, "event": eid, "source": "module", "severity": spec.get("severity", "info"),
                                     "data": data, "t_us": self.t_us()})
                if spec.get("core_reaction") in ("stop", "power_off"):
                    self._abort_port(prt.id, F.OK, eid)
                    mod.halt()
        for sid, s in list(self.subs.items()):
            if now >= s["next"]:
                s["next"] = now + s["period"]
                mod = self.module_at(s["port"])
                if mod is None:
                    continue
                vals = mod.props()
                self._send(F.TELEMETRY, {"sub_id": sid, "port": s["port"], "t_us": self.t_us(),
                                         "values": {k: vals.get(k) for k in s["props"]}})

    def _watch_battery(self, dt):
        """电压低要持续一段时间才算数（同固件 watch_battery）：停机会放掉所有力矩，不能因为瞬间跌压就触发。"""
        v = self.vbat
        live = v > 1.0                                    # ≤ 1 V：没接电池，或采样断线
        self._batt_seen = self._batt_seen or live
        if not self._batt_seen:
            return
        for k, low in (("warn", live and v < self.BATT_WARN), ("cut", v < self.BATT_CUT), ("floor", v < self.BATT_FLOOR)):
            self._low_s[k] = self._low_s[k] + dt if low else 0.0
        if self._low_s["warn"] >= 1.0 and not self._batt_warned:
            self._batt_warned = True
            self._sys_event("battery_low", -1, vbat=v)
        if v > self.BATT_WARN + 0.2:
            self._batt_warned = False
        floor = self._low_s["floor"] >= 0.2
        if (self._low_s["cut"] >= 1.0 or floor) and "battery" not in self.safe_stop:
            self.safe_stop.add("battery")
            self.fold_t = 0.0
            for prt in self.ports.values():
                if prt.module:
                    self._abort_port(prt.id, F.E_SAFE_STOP, "battery" if live else "battery_sensor")
                    held = prt.module.torque
                    prt.module.halt() if held else prt.module.relax()
                    if held and isinstance(prt.module, M.ArmSim) and not prt.module.teach_button:
                        prt.module.start_fold()
            self._sys_event("safe_stop", -1, cause="battery", vbat=v)
        if self.fold_t is None:
            return
        # 先把手臂慢慢垂到身侧，再断力：断了力手臂会自己掉下来。电压跌穿底线就不等了；读数 ≤ 1 V 是采样断线，照样先收臂
        self.fold_t += dt
        arms = [p.module for p in self.ports.values() if isinstance(p.module, M.ArmSim) and p.module.torque]
        if (floor and live) or self.fold_t >= self.FOLD_S or all(a.fold == "done" and not a.settle for a in arms):
            self.fold_t = None
            for prt in self.ports.values():
                if prt.module:
                    prt.module.relax()

    def _watch_power_current(self, dt):
        """RWC-H1A-POWER-001 母线电流两级保护（同固件 watch_power_current）：15 A/5 s 热降速，25 A 立即保护停。"""
        if not self.ina219_present:
            self._ibat_therm_s = 0.0
            self.power_derated = False
            return
        ima = int(self.ibat_ma)
        if ima >= self.IBAT_THERM_MA:
            self._ibat_therm_s += dt
            if not self.power_derated and self._ibat_therm_s >= self.IBAT_THERM_HOLD_S:
                self.power_derated = True
                self._sys_event("power_thermal_warn", -1, ibat_ma=ima, scale=self.IBAT_DERATE_SCALE)
        else:
            self._ibat_therm_s = 0.0
            if self.power_derated and ima <= self.IBAT_THERM_CLEAR_MA:
                self.power_derated = False
                self._sys_event("power_thermal_clear", -1, ibat_ma=ima)
        if ima >= self.IBAT_PEAK_MA and "overcurrent" not in self.safe_stop:
            self.safe_stop.add("overcurrent")
            for prt in self.ports.values():
                if prt.module:
                    self._abort_port(prt.id, F.E_OVERCURRENT, "bus_overcurrent")
                    prt.module.halt()
                    prt.module.output_enabled = False
            self._sys_event("overcurrent", -1, ibat_ma=ima)
            self._sys_event("safe_stop", -1, cause="overcurrent", ibat_ma=ima)

    def _watch_servos(self, prt, dt):
        """舵机在线监视（同固件 watch_servo）：失联时停下、报 servo_lost；恢复应答后按现在的位置接着保持，报 servo_back。"""
        mod = prt.module
        for s in mod.servos:
            reboot = mod.torque and not s.torque_on and not s.lost and not s.dead
            if s.dead == s.lost and not reboot:
                s.watch_s = 0.0
                continue
            s.watch_s += dt
            if reboot or (s.dead and s.watch_s >= self.LOST_S):
                s.lost, s.rebooted, s.watch_s = True, reboot, 0.0
                if mod.run and mod.run.status is None:
                    mod.run.finish("failed", F.E_BUS, detail=s.text)
                    self.flush(prt.id, mod.run)
                # 轮舵机断了通信，会按最后收到的速度一直转，发停也收不到：失联前后底盘还在走，就只能切掉这个口的电
                runaway = not reboot and isinstance(mod, M.BaseSim) and mod.still_s < self.LOST_S + 0.1
                mod.halt()
                mod.from_measured(mod.servos.index(s))    # 不应答的舵机停在原处；回来以后从实测位置接着走
                self._sys_event("servo_lost", prt.id, servo=s.id, joint=s.joint, cause="reboot" if reboot else "no_reply",
                                power_off=runaway)
                if runaway:
                    self._cut_port(prt, s.text)
                    return
                prt.detail = prt.detail or s.text
            elif not s.dead and s.watch_s >= self.BACK_S:
                self._servo_back(prt, s)

    def _servo_back(self, prt, s):
        s.lost, s.rebooted, s.watch_s = False, False, 0.0
        prt.detail = next((x.text for x in prt.module.servos if x.lost), "")
        if prt.module.torque:                             # 断着力（保护停止中）的不上力
            prt.module.hold()
        self._sys_event("servo_back", prt.id, servo=s.id, joint=s.joint)

    def _batt_bad(self):
        return 1.0 < self.vbat < self.BATT_CUT + 0.6 or (self._batt_seen and self.vbat <= 1.0)

    def _servos_answer(self, prt):
        """有舵机不应答：不知道手臂在哪，就不上力，只断这个口的电。都应答了：之前失联的算回来了。"""
        dead = next((s for s in prt.module.servos if s.dead), None)
        if dead:
            dead.rebooted = False
            self._sys_event("servo_lost", prt.id, servo=dead.id, joint=dead.joint, cause="no_reply", power_off=True)
            self._cut_port(prt, dead.text)
            return False
        for s in prt.module.servos:
            if s.lost:
                self._servo_back(prt, s)
        return True

    def _cut_port(self, prt, why):
        """切掉一个口的 5 V 和 12 V，口进故障状态；要 reset 或重新插拔才能恢复。"""
        for c in (4, 5):
            if PARENT.get(c) == prt.id and self.ports[c].state != "empty":
                self.detach(c, "上级口断电", keep_record=True)
        prt.module, prt.state, prt.detail = None, "fault", f"{why}，已断电"

    def _monitor(self, prt):
        """按清单监测带上限的属性（R-C24）：越限按 on_exceed.property 反应。"""
        vals = prt.module.props()
        temps = []
        for pid, spec in prt.manifest.props.items():
            lid = spec.get("limit")
            if not lid or pid not in vals or not isinstance(vals[pid], (int, float)) or isinstance(vals[pid], bool):
                continue
            lim = prt.manifest.limit_of(pid, prt.lowered)
            if not lim:
                continue
            lo, hi, on, lid = lim
            v = vals[pid]
            mg = float(prt.manifest.limits[lid].get("monitor_margin", 0.0)) + 1e-6   # 同固件 monitor：读回超过上限 + 余量才算越限
            over = (hi is not None and v > hi + mg) or (lo is not None and v < lo - mg)
            if pid.startswith("temp") and hi is not None:
                temps.append((v - hi, pid, v, hi))
                prt.hot = prt.hot or over
            flag = f"_over_{pid}"
            if over and not getattr(prt.module, flag, False):
                setattr(prt.module, flag, True)
                react = on.get("property", "stop")
                self._abort_port(prt.id, F.E_LIMIT, f"{pid} 越限")
                prt.module.halt()
                if react == "power_off":
                    prt.module.relax()
                ev = {"grip_force": "over_force", "tilt": "tilt_stop"}.get(pid) or ("overheat" if pid.startswith("temp") else "")
                if ev not in prt.manifest.events:
                    ev = "limit_exceeded"
                self._send(F.EVENT, {"port": prt.id, "event": ev, "source": "core", "severity": "critical",
                                     "data": {"property": pid, "value": v, "limit": hi if hi is not None else lo},
                                     "t_us": self.t_us()})
            elif not over:
                setattr(prt.module, flag, False)
        if temps:
            worst, *prt.hottest = max(temps)
            if worst <= -self.HOT_RELEASE:
                prt.hot = False


def main():
    ap = argparse.ArgumentParser(description="RWC-H1A 核心板模拟器")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=7300)
    ap.add_argument("--thing", action="append", default=[], metavar="X,Y,R", help="在 (X, Y) 放一根半径 R 的柱子（mm，机器人开机时在原点、朝 +y）")
    ap.add_argument("--unseen", action="append", default=[], metavar="X,Y,R", help="同上，但测距看不见（黑色、透明），只有防撞圈碰得到")
    ap.add_argument("--drop", action="append", default=[], metavar="NX,NY,C", help="NX·x + NY·y > C 的地方没有地面，例如 0,1,600 = 前方 600 mm 是台阶")
    a = ap.parse_args()

    async def run():
        core = SimCore()
        for spec, kind in [(v, W.SEEN | W.TOUCH) for v in a.thing] + [(v, W.TOUCH) for v in a.unseen]:
            core.world.things.append((*map(float, spec.split(",")), kind))
        core.world.voids += [tuple(map(float, v.split(","))) for v in a.drop]
        srv = await core.serve(a.host, a.port)
        print(f"核心板模拟器在 {a.host}:{a.port}，6 个口：" + "、".join(f"{PORT_NAME[k]}={v}" for k, v in DEFAULT_LAYOUT.items()))
        async with srv:
            await srv.serve_forever()
    asyncio.run(run())


if __name__ == "__main__":
    main()
