# RWC Industrial Node-1 — MicroPython Cookbook (6 Verified Recipes)

> **Usage Note**: Every recipe below imports canonical pin assignments exclusively from
> `rwc_node1.board_pins` (auto-generated from [`../specs/pinmap_and_bom.json`](../specs/pinmap_and_bom.json))
> and runs on both MicroPython (Rev A hardware) and CPython (via built-in mock HAL).
> All 6 snippets are syntax-checked by `pytest hardware/node-1/tests/ -v`.

---

## Recipe 1: RS485 Modbus RTU Sensor Poll -> MQTT / JSON Payload

Polls a temperature/humidity Modbus slave (ID `1`, holding registers `0x0000..0x0001` scaled `x0.1`)
on RS485 Channel 1 with deterministic DE/RE turnaround and safe error handling.

```python
import json
from rwc_node1 import board_pins
from rwc_node1.rs485_modbus import ModbusError, RS485ModbusMaster


def poll_rs485_env_sensor(mock=False):
    modbus_ch1 = RS485ModbusMaster(
        channel_name="RS485_1",
        uart_id=board_pins.UART_ID_RS485_1,
        tx_pin=board_pins.RS485_1_TX,
        rx_pin=board_pins.RS485_1_RX,
        de_pin_id=board_pins.RS485_1_DE,
        baudrate=9600,
        timeout_ms=300,
        max_retries=2,
        mock=mock,
    )
    try:
        regs = modbus_ch1.read_holding_registers(slave_id=1, start_addr=0x0000, quantity=2)
        payload = {
            "channel": "rs485_1",
            "slave_id": 1,
            "temp_c": regs[0] / 10.0,
            "humidity_pct": regs[1] / 10.0,
            "stats": modbus_ch1.stats(),
        }
        return json.dumps(payload)
    except ModbusError as exc:
        return json.dumps({"channel": "rs485_1", "error": str(exc), "stats": modbus_ch1.stats()})
```

---

## Recipe 2: CAN-FD Motor / Actuator Command & Feedback Loop (with Bus-Off Recovery)

Sends a 12-byte CAN-FD (`BRS=True`) position command to actuator node `3` at 500 kbps nominal /
2 Mbps data rate, automatically recovering if the TWAI controller enters `BUS_OFF`.

```python
from rwc_node1 import board_pins
from rwc_node1.canfd_twai import (
    CANBusOffError,
    CANFDTransceiver,
    MOTOR_MODE_POSITION,
    decode_motor_feedback,
    encode_motor_cmd,
)


def command_actuator_canfd(target_rad=1.57, torque_limit_nm=4.0, backend=None, mock=False):
    can = CANFDTransceiver(
        tx_pin=board_pins.CAN_TX,
        rx_pin=board_pins.CAN_RX,
        stb_pin_id=board_pins.CAN_STB,
        nominal_bitrate=500000,
        data_bitrate=2000000,
        backend=backend,
        mock=mock,
    )
    can.start()

    cmd = encode_motor_cmd(
        node_id=3,
        mode=MOTOR_MODE_POSITION,
        target_pos_rad=target_rad,
        target_vel_rad_s=2.0,
        torque_limit_nm=torque_limit_nm,
        enable=True,
        use_fd=True,
    )
    try:
        can.send(cmd)
    except CANBusOffError:
        if can.recover_bus_off():
            can.send(cmd)
        else:
            return {"ok": False, "state": can.state}

    fb_frame = can.recv()
    if fb_frame is not None:
        return {"ok": True, "feedback": decode_motor_feedback(fb_frame)}
    return {"ok": True, "feedback": None, "status": can.status()}
```

---

## Recipe 3: 4-20 mA Pressure Alarm + PhotoMOS DO Safety Interlock (Fail-Closed)

Monitors a 4-20 mA pressure transmitter (`0..10 bar`) via `ADS1115` + 120 Ω 0.1% shunt.
Immediately latches E-STOP and cuts PhotoMOS DO1 if the loop wire breaks (`< 3.5 mA`),
saturates (`> 20.5 mA`), or pressure exceeds `8.5 bar`.

```python
from rwc_node1 import board_pins
from rwc_node1._hal import MockPin, make_i2c, make_pin
from rwc_node1.industrial_io import (
    ADS1115CurrentLoopAI,
    IndustrialIO,
    OptoDigitalInput,
    PhotoMOSDigitalOutputBank,
)


def run_pressure_interlock_step(io, high_limit_bar=8.5):
    reading = io.read_ai(0, scale_min=0.0, scale_max=10.0)

    # Fail-closed on broken wire (<3.5 mA), saturation (>20.5 mA), or ADC fault
    if reading.fault:
        io.trigger_estop("AI1_LOOP_FAULT_" + reading.status)
        return {"safe_action": "ESTOP_LATCHED", "reading": reading.to_dict()}

    if reading.scaled_value >= high_limit_bar:
        io.set_do(0, False)  # Shut feed valve OFF
        return {"safe_action": "VALVE_CLOSED_HIGH_PRESSURE", "reading": reading.to_dict()}

    if not io.do.estop_latched:
        io.set_do(0, True)  # Safe nominal pressure -> permit feed valve ON (<= 100 mA @ 36V!)
    return {"safe_action": "NOMINAL", "reading": reading.to_dict()}


def build_default_io(i2c=None, mock=False):
    bus = i2c or make_i2c(0, scl=board_pins.I2C_SCL, sda=board_pins.I2C_SDA, mock=mock)
    di1 = OptoDigitalInput("DI1_ESTOP", pin_id=board_pins.DI_1, active_low=True, mock=mock)
    di2 = OptoDigitalInput("DI2_AUX", pin_id=board_pins.DI_2, active_low=True, mock=mock)
    ai = ADS1115CurrentLoopAI(
        bus,
        addr=board_pins.ADS1115_I2C_ADDR,
        shunt_ohm=board_pins.AI_SHUNT_OHM,
    )
    do_pins = [
        make_pin(board_pins.DO_1, MockPin.OUT, value=0, mock=mock),
        make_pin(board_pins.DO_2, MockPin.OUT, value=0, mock=mock),
    ]
    do_bank = PhotoMOSDigitalOutputBank(do_pins, estop_di=di1)
    return IndustrialIO([di1, di2], ai, do_bank)
```

---

## Recipe 4: Priority Network Auto-Failover (`ETH -> Wi-Fi 6 -> ML307C LTE Dual-SIM`)

Coordinates CH182H RJ45 Ethernet (priority 0), ESP32-S31 Wi-Fi 6 (priority 1), and ML307C-DL LTE
Cat.1 with automatic Nano-SIM <-> eSIM failover (priority 2), including hysteresis and exponential
backoff.

> **Hardware Transport Note**: `ML307C-DL` connects over **CH334R USB 2.0 Hub Port 2**
> (CDC-ACM AT/PPP stream provided by `rwc_usb_cdc_ppp`), NOT over `UART2` (`UART2` is owned
> by `RS485_2` on `GPIO42/43/44`). Pass the USB CDC-ACM stream as `lte_stream` on hardware;
> `MockUART` is instantiated only when `mock=True`.

```python
from rwc_node1 import board_pins
from rwc_node1._hal import MockUART
from rwc_node1.net_failover import (
    LINK_ETH,
    LINK_LTE,
    LINK_WIFI,
    ML307CModem,
    NetFailoverManager,
    NetworkLinkAdapter,
    SIM_NANO,
)


def create_failover_manager(eth_probe, wifi_probe, lte_probe, lte_stream=None, mock=False):
    if lte_stream is None:
        if not mock:
            raise ValueError(
                "Pass ML307C USB CDC-ACM AT stream (CH334R Hub Port 2) as lte_stream on hardware"
            )
        lte_stream = MockUART("USB_CDC_ML307C", 115200)
    modem = ML307CModem(
        uart=lte_stream,
        sim_sel_pin_id=board_pins.SIM_SEL,
        apn="internet",
        default_sim=SIM_NANO,
        sim_nano_level=board_pins.SIM_SEL_NANO_LEVEL,
        mock=mock,
    )

    eth = NetworkLinkAdapter(LINK_ETH, priority=0, connect_fn=lambda: True, probe_fn=eth_probe)
    wifi = NetworkLinkAdapter(LINK_WIFI, priority=1, connect_fn=lambda: True, probe_fn=wifi_probe)
    lte = NetworkLinkAdapter(LINK_LTE, priority=2, modem=modem, probe_fn=lte_probe)

    return NetFailoverManager(
        eth_link=eth,
        wifi_link=wifi,
        lte_link=lte,
        fail_threshold=3,
        recover_threshold=2,
        base_backoff_ms=5000,
        max_backoff_ms=120000,
    )
```

---

## Recipe 5: GNSS `ATGM332D` NMEA-0183 Parser over Mini-PCIe Organ UART

Parses `$GNGGA` / `$GPGGA` and `$GNRMC` / `$GPRMC` sentences from an `ATGM332D` BeiDou/GPS
Mini-PCIe daughterboard with mandatory `*XX` XOR checksum validation.

```python
from rwc_node1 import board_pins
from rwc_node1._hal import make_uart


def verify_nmea_checksum(sentence):
    """Validate NMEA-0183 ``$...*XX`` XOR checksum."""
    line = sentence.strip()
    if not line.startswith("$") or "*" not in line:
        return False
    body, checksum_hex = line[1:].split("*", 1)
    if len(checksum_hex) < 2:
        return False
    calc = 0
    for ch in body:
        calc ^= ord(ch)
    try:
        expected = int(checksum_hex[:2], 16)
    except ValueError:
        return False
    return calc == expected


def _nmea_dm_to_deg(raw_dm, hemi):
    if not raw_dm or "." not in raw_dm:
        return None
    dot = raw_dm.find(".")
    deg_len = dot - 2
    if deg_len < 1:
        return None
    deg = float(raw_dm[:deg_len])
    minutes = float(raw_dm[deg_len:])
    val = deg + (minutes / 60.0)
    if hemi in ("S", "W"):
        val = -val
    return val


def parse_atgm332d_sentence(sentence):
    """Parse validated ``$GNGGA`` or ``$GNRMC`` sentence into a clean fix dict."""
    if not verify_nmea_checksum(sentence):
        return None
    body = sentence.strip()[1:].split("*", 1)[0]
    parts = body.split(",")
    talker_msg = parts[0]

    if talker_msg.endswith("GGA") and len(parts) >= 10:
        fix_q = int(parts[6] or "0")
        sats = int(parts[7] or "0")
        return {
            "sentence": talker_msg,
            "valid": fix_q > 0,
            "fix_quality": fix_q,
            "satellites": sats,
            "utc_hhmmss": parts[1],
            "lat_deg": _nmea_dm_to_deg(parts[2], parts[3]),
            "lon_deg": _nmea_dm_to_deg(parts[4], parts[5]),
            "alt_m": float(parts[9]) if parts[9] else None,
        }

    if talker_msg.endswith("RMC") and len(parts) >= 10:
        valid = parts[2] == "A"
        return {
            "sentence": talker_msg,
            "valid": valid,
            "utc_hhmmss": parts[1],
            "lat_deg": _nmea_dm_to_deg(parts[3], parts[4]),
            "lon_deg": _nmea_dm_to_deg(parts[5], parts[6]),
            "speed_knots": float(parts[7]) if parts[7] else 0.0,
            "date_ddmmyy": parts[9],
        }
    return None


def open_minipcie_gnss_uart(mock=False):
    return make_uart(
        board_pins.UART_ID_MINIPCIE,  # UART4 (GPIO47 TX / GPIO48 RX); UART3 is RS232
        9600,
        tx=board_pins.MINIPCIE_UART_TX,
        rx=board_pins.MINIPCIE_UART_RX,
        mock=mock,
    )
```

---

## Recipe 6: Complete RWC `RWUP v1` Physical Edge Node Main Loop

Combines Hardware Watchdog kicking, CR1220 RTC timestamping, Industrial I/O polling,
Network Failover stepping, HMAC-SHA256 signed `rwc.uns.v1` publishing with offline ring-buffer
resilience, and fail-closed E-STOP command gating.

```python
from rwc_node1 import board_pins
from rwc_node1.rtc_wdt import BatteryBackedRTC, HardwareWatchdog, RTCWatchdog
from rwc_node1.rwup_bridge import POLICY_READ_ONLY, PROVENANCE_LIVE, RWUPBridge


def run_rwup_edge_tick(bridge, net_mgr, rtc_wdt, transport_fn, incoming_cmd=None, incoming_hdrs=None):
    # 1. Always feed external hardware watchdog first (keep well under 50% of timeout!)
    rtc_wdt.kick()

    # 2. Advance priority WAN failover FSM (ETH -> Wi-Fi 6 -> LTE dual-SIM)
    net_mgr.step()

    # 3. Handle incoming RWUP v1 command envelope (read_only default; E-STOP always wins)
    cmd_result = None
    if incoming_cmd is not None:
        cmd_result = bridge.evaluate_command(
            incoming_cmd,
            headers=incoming_hdrs,
            now_epoch_s=rtc_wdt.rtc.read_epoch(),
        )

    # 4. Publish HMAC-signed rwc.uns.v1 EdgeSnapshot (auto-buffers in ring buffer if offline)
    pub_result = bridge.publish_snapshot(
        transport_fn=transport_fn if net_mgr.status()["online"] else None,
        now_epoch_s=rtc_wdt.rtc.read_epoch(),
    )
    return {"publish": pub_result, "command": None if cmd_result is None else cmd_result.to_dict()}


def create_node1_rwup_bridge(io, can_bus, net_mgr, i2c, hmac_secret, mock=False):
    rtc = BatteryBackedRTC(i2c, chip=board_pins.RTC_CHIP, addr=board_pins.RTC_I2C_ADDR)
    wdt = HardwareWatchdog(
        kick_pin_id=board_pins.WDT_KICK,
        timeout_ms=board_pins.WDT_TIMEOUT_MS,
        mock=mock,
    )
    rtc_wdt = RTCWatchdog(rtc, wdt)
    bridge = RWUPBridge(
        site="factory-a",
        cell="cell-01",
        device_id="node1",
        io=io,
        can_bus=can_bus,
        net_manager=net_mgr,
        rtc_wdt=rtc_wdt,
        provenance=PROVENANCE_LIVE,
        actuation_policy=POLICY_READ_ONLY,  # Safe default: never actuate until explicitly armed
        hmac_secret=hmac_secret,
        ring_capacity=64,
    )
    return bridge, rtc_wdt
```
