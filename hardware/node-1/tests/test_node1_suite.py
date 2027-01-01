"""Comprehensive Automated CI Test Suite for RWC Industrial Node-1 Firmware & AI-KB.

Covers:
  1. Single-source-of-truth sync (`specs/pinmap_and_bom.json` <-> `rwc_node1/board_pins.py`)
  2. Dual-channel RS485 Modbus RTU master (CRC-16, FC01..FC16, DE/RE turnaround, retries, exceptions)
  3. CAN 2.0B / CAN-FD TWAI framing (ISO DLC, BRS, motor cmd/fb, E-STOP broadcast, bus-off recovery)
  4. Industrial I/O (opto DI debounce, ADS1115 4-20 mA + open-circuit/saturation faults, PhotoMOS DO E-STOP latch)
  5. Priority WAN failover FSM (`ETH -> Wi-Fi 6 -> ML307C LTE` + dual-SIM switch + backoff + failback)
  6. CR1220 battery-backed I2C RTC (`RX8025T` & `PCF8563T`) + `TPL5010` hardware watchdog & flash-mode hold
  7. Native `RWUP v1` edge telemetry snapshot, E-STOP receipt, fail-closed actuation gate,
     wire-compatible HMAC-SHA256 signing, and offline ring buffer resilience
  8. AI-KB packager (`pack_ai_kb.py`), Markdown link integrity, empirical-honesty status matrix audit,
     and cookbook Python AST + live mock execution checks
"""

from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import re
import struct
import sys
from pathlib import Path

import pytest

NODE1_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = NODE1_DIR.parent.parent
FIRMWARE_DIR = NODE1_DIR / "firmware"
AI_KB_DIR = NODE1_DIR / "ai-kb"
SPECS_PATH = NODE1_DIR / "specs" / "pinmap_and_bom.json"
RWUP_SCHEMA_PATH = REPO_ROOT / "schemas" / "rwc-edge-uns.v1.schema.json"

if str(FIRMWARE_DIR) not in sys.path:
    sys.path.insert(0, str(FIRMWARE_DIR))
if str(AI_KB_DIR) not in sys.path:
    sys.path.insert(0, str(AI_KB_DIR))

import pack_ai_kb  # noqa: E402
import rwc_node1  # noqa: E402
import sync_board_pins  # noqa: E402
from rwc_node1 import board_pins  # noqa: E402
from rwc_node1._hal import (  # noqa: E402
    MockI2C,
    MockPin,
    MockUART,
    advance_mock_clock_ms,
    set_mock_clock_ms,
)
from rwc_node1.canfd_twai import (  # noqa: E402
    CAN_ID_ESTOP_BROADCAST,
    CANBusOffError,
    CANError,
    CANFDTransceiver,
    CANFrame,
    MODE_LISTEN_ONLY,
    MOTOR_MODE_POSITION,
    MockTWAIBackend,
    STATE_BUS_OFF,
    STATE_RUNNING,
    decode_motor_cmd,
    decode_motor_feedback,
    encode_motor_cmd,
    encode_motor_feedback,
)
from rwc_node1.industrial_io import (  # noqa: E402
    ADS1115CurrentLoopAI,
    AI_STATUS_ADC_FAULT,
    AI_STATUS_OK,
    AI_STATUS_OPEN_CIRCUIT,
    AI_STATUS_OVERRANGE_WARN,
    AI_STATUS_SATURATION_ALARM,
    AI_STATUS_UNDERRANGE_WARN,
    EstopLatchedError,
    IndustrialIO,
    MockADS1115Device,
    OptoDigitalInput,
    PhotoMOSDigitalOutputBank,
)
from rwc_node1.net_failover import (  # noqa: E402
    LINK_ETH,
    LINK_LTE,
    LINK_WIFI,
    ML307CModem,
    NetFailoverManager,
    NetworkLinkAdapter,
    SIM_ESIM,
    SIM_NANO,
    parse_creg_registered,
    parse_csq_dbm,
)
from rwc_node1.rs485_modbus import (  # noqa: E402
    DualRS485Bus,
    ModbusCRCError,
    ModbusExceptionError,
    ModbusTimeoutError,
    RS485ModbusMaster,
    append_crc16,
    crc16_modbus,
    verify_crc16,
)
from rwc_node1.rtc_wdt import (  # noqa: E402
    BatteryBackedRTC,
    HardwareWatchdog,
    MockRTCDevice,
    RTC_CHIP_PCF8563T,
    RTC_CHIP_RX8025T,
    RTCWatchdog,
    datetime_to_epoch,
    epoch_to_datetime,
)
from rwc_node1.rwup_bridge import (  # noqa: E402
    POLICY_HUMAN_GATED,
    POLICY_READ_ONLY,
    PROVENANCE_SIM,
    RWUP_ACTUATION_SCHEMA,
    RWUP_UNS_SCHEMA,
    RWUPBridge,
    TelemetryRingBuffer,
    sign_rwup_request,
    verify_rwup_request,
)


@pytest.fixture(autouse=True)
def deterministic_clock():
    """Run every test on an instant deterministic monotonic clock."""
    set_mock_clock_ms(1000)
    yield
    set_mock_clock_ms(None)


# ---------------------------------------------------------------------------
# 1. Cross-File Single-Source-of-Truth Sync (specs <-> board_pins.py)
# ---------------------------------------------------------------------------


def test_sync_board_pins_zero_drift():
    ok, msg = sync_board_pins.sync_board_pins(check_only=True)
    assert ok, msg

    spec = json.loads(SPECS_PATH.read_text(encoding="utf-8"))
    raw_sha = hashlib.sha256(SPECS_PATH.read_bytes()).hexdigest()
    assert board_pins.SPEC_SHA256 == raw_sha
    assert board_pins.PCB_WIDTH_MM == 100.0
    assert board_pins.PCB_HEIGHT_MM == 76.0
    assert board_pins.PCB_THICKNESS_MM == 1.6
    assert len(board_pins.MOUNTING_HOLES) == 4
    assert board_pins.ADS1115_I2C_ADDR == 0x48
    assert board_pins.AI_SHUNT_OHM == 120.0
    assert board_pins.RTC_CHIP == "RX8025T"
    assert board_pins.RTC_I2C_ADDR == 0x32
    assert board_pins.WDT_TIMEOUT_MS == 30000
    assert board_pins.SIM_SEL_NANO_LEVEL == 0
    assert board_pins.SIM_SEL_ESIM_LEVEL == 1
    assert board_pins.UART_ID_CONSOLE == 0
    assert board_pins.UART_ID_RS485_1 == 1
    assert board_pins.UART_ID_RS485_2 == 2
    assert board_pins.UART_ID_RS232 == 3
    assert board_pins.UART_ID_MINIPCIE == 4

    # Verify VBAT_3V8 rail bulk capacitance >= 470 uF (spec has 670 uF)
    v38_v, v38_a, v38_uf = board_pins.POWER_RAILS["VBAT_3V8"]
    assert v38_v == 3.8
    assert v38_a >= 3.0
    assert v38_uf >= 470

    # Verify every single GPIO entry in pinmap_and_bom.json matches board_pins 100%
    seen = set()
    for entry in spec["gpio_map"]:
        sig = entry["signal"]
        gpio = int(entry["gpio"])
        assert gpio not in seen, f"Duplicate GPIO {gpio}"
        seen.add(gpio)
        assert getattr(board_pins, sig) == gpio
        assert board_pins.GPIO_BY_SIGNAL[sig] == gpio
        assert board_pins.SIGNAL_BY_GPIO[gpio] == sig
        assert gpio not in board_pins.UNBONDED_GPIOS

    assert len(seen) == len(spec["gpio_map"]) == 60
    for protected in (29, 41, 33, 34, 36, 37, 60, 61):
        assert board_pins.is_protected_gpio(protected)
    assert not board_pins.is_protected_gpio(board_pins.DO_1)
    assert rwc_node1.board_pins is board_pins


# ---------------------------------------------------------------------------
# 2. RS485 Modbus RTU Master (CRC-16, Framing, DE/RE Guard, Retries, Exceptions)
# ---------------------------------------------------------------------------


def test_modbus_crc16_known_vectors():
    # Standard Modbus RTU test frame: slave=1, FC03, addr=0x0000, qty=2 -> CRC=0x0BC4 (C4 0B)
    pdu = bytes([0x01, 0x03, 0x00, 0x00, 0x00, 0x02])
    assert crc16_modbus(pdu) == 0x0BC4
    framed = append_crc16(pdu)
    assert framed[-2:] == bytes([0xC4, 0x0B])
    assert verify_crc16(framed) is True
    # Flip 1 bit -> CRC check must fail
    corrupted = framed[:-1] + bytes([framed[-1] ^ 0x01])
    assert verify_crc16(corrupted) is False


def test_rs485_modbus_fc_roundtrip_and_de_turnaround():
    holding = {0: 245, 1: 612, 10: 0}
    coils = {0: False, 1: True, 2: False, 3: True}

    def slave_responder(req: bytes) -> bytes:
        assert verify_crc16(req)
        slave, fc = req[0], req[1]
        if slave != 1:
            return b""
        if fc == 0x01:  # Read coils
            start, qty = struct.unpack(">HH", req[2:6])
            byte_count = (qty + 7) // 8
            out = bytearray(byte_count)
            for i in range(qty):
                if coils.get(start + i, False):
                    out[i // 8] |= 1 << (i % 8)
            return append_crc16(bytes([slave, fc, byte_count]) + bytes(out))
        if fc in (0x03, 0x04):  # Read registers
            start, qty = struct.unpack(">HH", req[2:6])
            if start == 0x9999:
                return append_crc16(bytes([slave, fc | 0x80, 0x02]))
            vals = [holding.get(start + i, 0) for i in range(qty)]
            return append_crc16(bytes([slave, fc, qty * 2]) + struct.pack(f">{qty}H", *vals))
        if fc == 0x05:  # Write single coil
            addr, val = struct.unpack(">HH", req[2:6])
            coils[addr] = val == 0xFF00
            return req
        if fc == 0x06:  # Write single register
            addr, val = struct.unpack(">HH", req[2:6])
            holding[addr] = val
            return req
        if fc == 0x10:  # Write multiple registers
            start, qty, _bc = struct.unpack(">HHB", req[2:7])
            vals = struct.unpack(f">{qty}H", req[7 : 7 + qty * 2])
            for i, v in enumerate(vals):
                holding[start + i] = v
            return append_crc16(struct.pack(">BBHH", slave, fc, start, qty))
        return b""

    de_pin = MockPin(board_pins.RS485_1_DE, MockPin.OUT, value=0)
    uart1 = MockUART(1, baudrate=9600, tx=board_pins.RS485_1_TX, rx=board_pins.RS485_1_RX, responder=slave_responder)
    ch1 = RS485ModbusMaster("RS485_1", uart=uart1, de_pin=de_pin, baudrate=9600, timeout_ms=100, max_retries=2)
    ch2 = RS485ModbusMaster(
        "RS485_2",
        uart_id=2,
        tx_pin=board_pins.RS485_2_TX,
        rx_pin=board_pins.RS485_2_RX,
        de_pin_id=board_pins.RS485_2_DE,
        mock=True,
    )
    bus = DualRS485Bus(ch1, ch2)

    assert bus.channel(1).read_holding_registers(1, 0, 2) == [245, 612]
    assert bus.channel(1).read_coils(1, 0, 4) == [False, True, False, True]
    assert bus.channel(1).write_single_coil(1, 0, True) is True
    assert coils[0] is True
    assert bus.channel(1).write_single_register(1, 10, 1234) is True
    assert holding[10] == 1234
    assert bus.channel(1).write_multiple_registers(1, 20, [11, 22, 33]) is True
    assert [holding[20], holding[21], holding[22]] == [11, 22, 33]

    # Verify DE/RE transitioned HIGH during TX and ALWAYS ended LOW in RX idle
    levels = [lvl for _ts, lvl in de_pin.history]
    assert 1 in levels
    assert de_pin.value() == 0

    # Deterministic Modbus exception must NOT retry
    retries_before = ch1.retries
    with pytest.raises(ModbusExceptionError) as exc_info:
        ch1.read_holding_registers(1, 0x9999, 1)
    assert exc_info.value.exception_code == 0x02
    assert ch1.retries == retries_before
    assert ch1.exceptions == 1


def test_rs485_modbus_timeout_crc_retry_and_safe_de_release_on_fault():
    # Timeout retry test
    uart_silent = MockUART(1, baudrate=19200)
    de_pin = MockPin(board_pins.RS485_1_DE, MockPin.OUT, value=0)
    master = RS485ModbusMaster("RS485_1", uart=uart_silent, de_pin=de_pin, baudrate=19200, timeout_ms=20, max_retries=2)
    with pytest.raises(ModbusTimeoutError):
        master.read_input_registers(2, 0, 1)
    assert master.retries == 2
    assert master.timeouts == 3
    assert de_pin.value() == 0

    # Corrupted CRC retry test
    uart_bad = MockUART(1, baudrate=19200, responder=lambda _r: b"\x02\x04\x02\x00\x01\xff\xff")
    master_bad = RS485ModbusMaster("RS485_1", uart=uart_bad, de_pin=de_pin, baudrate=19200, timeout_ms=20, max_retries=1)
    with pytest.raises(ModbusCRCError):
        master_bad.read_input_registers(2, 0, 1)
    assert master_bad.crc_errors == 2
    assert master_bad.retries == 1

    # Exception during uart.write MUST still release DE pin back to LOW
    class ExplodingUART(MockUART):
        def write(self, data):
            raise OSError("UART TX fault")

    master_boom = RS485ModbusMaster("RS485_1", uart=ExplodingUART(1), de_pin=de_pin, max_retries=0)
    with pytest.raises(OSError):
        master_boom.read_holding_registers(1, 0, 1)
    assert de_pin.value() == 0


# ---------------------------------------------------------------------------
# 3. CAN 2.0B / CAN-FD TWAI Framing & Bus-Off Recovery
# ---------------------------------------------------------------------------


def test_canfd_framing_motor_codecs_and_bus_off_recovery():
    # Classic 11-bit & 29-bit frames + wire encode/decode
    f_std = CANFrame(0x123, b"\x01\x02\x03\x04")
    f_std_rt = CANFrame.decode(f_std.encode())
    assert f_std_rt.arb_id == 0x123 and f_std_rt.data == b"\x01\x02\x03\x04" and not f_std_rt.is_fd

    f_ext = CANFrame(0x18DAF110, b"\xAA\xBB", is_extended=True)
    f_ext_rt = CANFrame.decode(f_ext.encode())
    assert f_ext_rt.is_extended and f_ext_rt.arb_id == 0x18DAF110

    # CAN-FD auto-padding to valid ISO 11898-1 DLC length (10 bytes -> 12 bytes, DLC=9)
    f_fd = CANFrame(0x301, bytes(range(10)), is_fd=True, brs=True)
    assert f_fd.dlc == 9
    assert len(f_fd.data) == 12
    assert f_fd.data[10:] == b"\x00\x00"
    f_fd_rt = CANFrame.decode(f_fd.encode())
    assert f_fd_rt.is_fd and f_fd_rt.brs and f_fd_rt.data == f_fd.data

    # Invalid CAN-FD RTR rejected
    with pytest.raises(ValueError):
        CANFrame(0x100, b"", is_fd=True, rtr=True)

    # Motor command & feedback round-trip (CAN-FD and classic CAN 2.0B)
    for use_fd in (True, False):
        cmd_f = encode_motor_cmd(
            node_id=5,
            mode=MOTOR_MODE_POSITION,
            target_pos_rad=3.14,
            target_vel_rad_s=-1.25,
            torque_limit_nm=6.5,
            enable=True,
            use_fd=use_fd,
        )
        decoded_cmd = decode_motor_cmd(cmd_f)
        assert decoded_cmd["node_id"] == 5
        assert decoded_cmd["enable"] is True
        assert decoded_cmd["target_pos_rad"] == pytest.approx(3.14, abs=0.01)
        assert decoded_cmd["target_vel_rad_s"] == pytest.approx(-1.25, abs=0.02)
        assert decoded_cmd["torque_limit_nm"] == pytest.approx(6.5, abs=0.02)

        fb_f = encode_motor_feedback(5, pos_rad=3.12, vel_rad_s=-0.4, torque_nm=2.1, temp_c=42, fault_bits=0x04, use_fd=use_fd)
        decoded_fb = decode_motor_feedback(fb_f)
        assert decoded_fb["node_id"] == 5
        assert decoded_fb["pos_rad"] == pytest.approx(3.12, abs=0.01)
        assert decoded_fb["temp_c"] == 42.0
        assert decoded_fb["fault_bits"] == 0x04

    # Controller start/stop STB polarity, BUS_OFF handling, cooldown & E-STOP broadcast
    stb = MockPin(board_pins.CAN_STB, MockPin.OUT, value=1)
    backend = MockTWAIBackend(loopback=True)
    can = CANFDTransceiver(
        tx_pin=board_pins.CAN_TX,
        rx_pin=board_pins.CAN_RX,
        stb_pin=stb,
        recovery_cooldown_ms=500,
        backend=backend,
    )
    can.start()
    assert stb.value() == 0
    assert can.state == STATE_RUNNING

    backend.simulate_bus_off()
    assert can.state == STATE_BUS_OFF
    with pytest.raises(CANBusOffError):
        can.send(f_fd)

    assert can.recover_bus_off() is True
    assert can.state == STATE_RUNNING
    assert can.bus_off_recoveries == 1

    # Immediate second bus-off respects cooldown until 500 ms elapse
    backend.simulate_bus_off()
    assert can.recover_bus_off() is False
    advance_mock_clock_ms(500)
    assert can.recover_bus_off() is True

    # E-STOP broadcast forces immediate recovery even inside cooldown
    backend.simulate_bus_off()
    estop_f = can.send_estop_broadcast(source_node_id=1, reason_code=7)
    assert estop_f.arb_id == CAN_ID_ESTOP_BROADCAST
    assert can.recv().arb_id == CAN_ID_ESTOP_BROADCAST

    # LISTEN_ONLY forbids TX
    can_ro = CANFDTransceiver(mode=MODE_LISTEN_ONLY, backend=MockTWAIBackend())
    can_ro.start()
    with pytest.raises(CANError):
        can_ro.send(f_std)


# ---------------------------------------------------------------------------
# 4. Industrial I/O (DI Debounce, 4-20 mA ADS1115 Faults, PhotoMOS DO E-STOP)
# ---------------------------------------------------------------------------


def test_industrial_io_di_debounce_ai_faults_and_do_estop_latch():
    # DI1 active-low optocoupler debounce test (20 ms window)
    di1_pin = MockPin(board_pins.DI_1, MockPin.IN, value=1)  # idle HIGH -> inactive
    di1 = OptoDigitalInput("DI1_ESTOP", pin=di1_pin, active_low=True, debounce_ms=20)
    assert di1.poll() is False

    # Short 10 ms bounce glitch -> must be ignored
    di1_pin.set_external(0)
    assert di1.poll() is False
    advance_mock_clock_ms(10)
    assert di1.poll() is False
    di1_pin.set_external(1)
    advance_mock_clock_ms(5)
    assert di1.poll() is False
    assert di1.rising_edges == 0

    # Sustained 25 ms active-low assertion -> commits rising edge
    di1_pin.set_external(0)
    assert di1.poll() is False
    advance_mock_clock_ms(25)
    assert di1.poll() is True
    assert di1.rising_edges == 1

    # Return to inactive after debounce
    di1_pin.set_external(1)
    di1.poll()
    advance_mock_clock_ms(25)
    assert di1.poll() is False
    assert di1.falling_edges == 1

    # ADS1115 4-20 mA exact conversion & NAMUR NE43 fault thresholds
    i2c = MockI2C(0, scl=board_pins.I2C_SCL, sda=board_pins.I2C_SDA)
    ads_dev = MockADS1115Device(shunt_ohm=board_pins.AI_SHUNT_OHM)
    i2c.register_device(board_pins.ADS1115_I2C_ADDR, ads_dev)
    ai = ADS1115CurrentLoopAI(i2c, addr=board_pins.ADS1115_I2C_ADDR, shunt_ohm=board_pins.AI_SHUNT_OHM)

    ads_dev.set_channel_ma(0, 4.0)
    r4 = ai.read_channel(0, scale_min=0.0, scale_max=10.0)
    assert r4.status == AI_STATUS_OK and not r4.fault
    assert r4.voltage_v == pytest.approx(0.48, abs=1e-3)
    assert r4.scaled_value == pytest.approx(0.0, abs=0.02)

    ads_dev.set_channel_ma(0, 12.0)
    r12 = ai.read_channel(0, scale_min=0.0, scale_max=10.0)
    assert r12.status == AI_STATUS_OK and not r12.fault
    assert r12.percent == pytest.approx(50.0, abs=0.1)
    assert r12.scaled_value == pytest.approx(5.0, abs=0.02)

    ads_dev.set_channel_ma(0, 20.0)
    r20 = ai.read_channel(0, scale_min=0.0, scale_max=10.0)
    assert r20.status == AI_STATUS_OK and not r20.fault
    assert r20.scaled_value == pytest.approx(10.0, abs=0.02)

    # Open-circuit (< 3.5 mA) broken-wire fault
    ads_dev.set_channel_ma(0, 0.0)
    r_open = ai.read_channel(0)
    assert r_open.status == AI_STATUS_OPEN_CIRCUIT and r_open.fault is True

    ads_dev.set_channel_ma(0, 3.4)
    assert ai.read_channel(0).status == AI_STATUS_OPEN_CIRCUIT

    # Underrange / overrange warnings
    ads_dev.set_channel_ma(0, 3.6)
    r_u = ai.read_channel(0)
    assert r_u.status == AI_STATUS_UNDERRANGE_WARN and r_u.fault is False

    ads_dev.set_channel_ma(0, 20.3)
    r_o = ai.read_channel(0)
    assert r_o.status == AI_STATUS_OVERRANGE_WARN and r_o.fault is False

    # Saturation (> 20.5 mA) alarm
    ads_dev.set_channel_ma(0, 21.5)
    r_sat = ai.read_channel(0)
    assert r_sat.status == AI_STATUS_SATURATION_ALARM and r_sat.fault is True

    # I2C error -> ADC_FAULT
    ads_dev.inject_i2c_error = True
    r_err = ai.read_channel(0)
    assert r_err.status == AI_STATUS_ADC_FAULT and r_err.fault is True
    ads_dev.inject_i2c_error = False

    # PhotoMOS DO safe-off boot default & non-bypassable E-STOP latch
    do1_pin = MockPin(board_pins.DO_1, MockPin.OUT, value=1)  # intentionally pass dirty 1!
    do2_pin = MockPin(board_pins.DO_2, MockPin.OUT, value=1)
    do_bank = PhotoMOSDigitalOutputBank([do1_pin, do2_pin], estop_di=di1)
    assert do1_pin.value() == 0 and do2_pin.value() == 0  # forced OFF on init!

    io = IndustrialIO([di1], ai, do_bank)
    io.set_do(0, True)
    io.set_do(1, True)
    assert do1_pin.value() == 1 and do2_pin.value() == 1

    # Software E-STOP immediately cuts ALL outputs & blocks re-energization
    io.trigger_estop("OVERPRESSURE_ALARM")
    assert do1_pin.value() == 0 and do2_pin.value() == 0
    assert io.do.estop_latched is True
    with pytest.raises(EstopLatchedError):
        io.set_do(0, True)

    # Reset fails without confirm=True
    assert io.reset_estop(confirm=False) is False
    assert io.do.estop_latched is True

    # If hardware E-STOP DI is asserted, reset MUST fail even with confirm=True!
    di1_pin.set_external(0)
    di1.poll()
    advance_mock_clock_ms(25)
    assert io.reset_estop(confirm=True) is False
    assert io.do.estop_latched is True

    # Clear hardware E-STOP DI -> reset succeeds, outputs remain safely OFF
    di1_pin.set_external(1)
    di1.poll()
    advance_mock_clock_ms(25)
    assert io.reset_estop(confirm=True) is True
    assert io.do.estop_latched is False
    assert do1_pin.value() == 0 and do2_pin.value() == 0


# ---------------------------------------------------------------------------
# 5. Priority Network Failover FSM (ETH -> Wi-Fi 6 -> ML307C LTE Dual-SIM)
# ---------------------------------------------------------------------------


def test_network_failover_eth_wifi_lte_and_dual_sim():
    assert parse_csq_dbm("+CSQ: 22,0\r\nOK\r\n") == -69
    assert parse_csq_dbm("+CSQ: 99,99\r\nOK\r\n") is None
    assert parse_creg_registered("+CEREG: 0,1\r\nOK\r\n") is True
    assert parse_creg_registered("+CREG: 0,5\r\nOK\r\n") is True
    assert parse_creg_registered("+CEREG: 0,2\r\nOK\r\n") is False

    sim_pin = MockPin(board_pins.SIM_SEL, MockPin.OUT, value=board_pins.SIM_SEL_NANO_LEVEL)

    # Simulated ML307C modem: Nano-SIM (level=0) has NO SIM / fails CPIN, eSIM (level=1) registers!
    def modem_responder(cmd_bytes: bytes) -> bytes:
        cmd = cmd_bytes.decode("ascii", "ignore").strip()
        on_esim = sim_pin.value() == board_pins.SIM_SEL_ESIM_LEVEL
        if cmd in ("AT", "ATE0", "AT+CFUN=0", "AT+CFUN=1", "ATH") or cmd.startswith("AT+CGDCONT"):
            return b"OK\r\n"
        if cmd == "AT+CPIN?":
            return b"+CPIN: READY\r\nOK\r\n" if on_esim else b"+CME ERROR: 10\r\n"
        if cmd in ("AT+CEREG?", "AT+CREG?"):
            return b"+CEREG: 0,1\r\nOK\r\n" if on_esim else b"+CEREG: 0,2\r\nOK\r\n"
        if cmd == "AT+CSQ":
            return b"+CSQ: 24,0\r\nOK\r\n"
        if cmd == "ATD*99#":
            return b"CONNECT 150000000\r\n"
        return b"ERROR\r\n"

    modem_uart = MockUART("USB_CDC_ML307C", 115200, responder=modem_responder)
    modem = ML307CModem(
        uart=modem_uart,
        sim_sel_pin=sim_pin,
        default_sim=SIM_NANO,
        sim_nano_level=board_pins.SIM_SEL_NANO_LEVEL,
    )
    assert modem.active_sim == SIM_NANO
    assert sim_pin.value() == 0

    health = {"eth": True, "wifi": True, "lte": True}
    eth = NetworkLinkAdapter(LINK_ETH, priority=0, connect_fn=lambda: health["eth"], probe_fn=lambda: health["eth"])
    wifi = NetworkLinkAdapter(LINK_WIFI, priority=1, connect_fn=lambda: health["wifi"], probe_fn=lambda: health["wifi"])
    lte = NetworkLinkAdapter(LINK_LTE, priority=2, modem=modem, probe_fn=lambda: health["lte"] and modem.ppp_active)

    mgr = NetFailoverManager(
        eth_link=eth,
        wifi_link=wifi,
        lte_link=lte,
        fail_threshold=3,
        recover_threshold=2,
        base_backoff_ms=5000,
    )

    # Initial bringup picks highest priority ETH
    assert mgr.step() == LINK_ETH
    # Single probe failure does NOT flap (hysteresis = 3)
    health["eth"] = False
    assert mgr.step() == LINK_ETH
    assert mgr.step() == LINK_ETH
    # 3rd consecutive ETH failure fails over to WIFI
    assert mgr.step() == LINK_WIFI
    assert mgr.failover_count == 1

    # 3 consecutive WIFI failures fail over to LTE, auto-switching Nano-SIM -> eSIM!
    health["wifi"] = False
    assert mgr.step() == LINK_WIFI
    assert mgr.step() == LINK_WIFI
    assert mgr.step() == LINK_LTE
    assert mgr.failover_count == 2
    assert modem.active_sim == SIM_ESIM
    assert sim_pin.value() == board_pins.SIM_SEL_ESIM_LEVEL
    assert modem.sim_switch_count == 1
    assert modem.last_rssi_dbm == -65

    # ETH comes back while still in backoff -> must stay on LTE until backoff expires
    health["eth"] = True
    assert mgr.step() == LINK_LTE

    # Advance past 5000 ms backoff: needs recover_threshold=2 healthy probes before failback
    advance_mock_clock_ms(6000)
    assert mgr.step() == LINK_LTE   # 1st healthy probe on ETH
    assert mgr.step() == LINK_ETH   # 2nd healthy probe -> failback!
    assert mgr.failback_count == 1


# ---------------------------------------------------------------------------
# 6. CR1220 RTC & Hardware Watchdog (Flash-Mode Hold + Margin Warning)
# ---------------------------------------------------------------------------


def test_rtc_bcd_both_chips_and_hardware_watchdog():
    # Calendar <-> epoch round-trip including leap day
    for tup in ((2024, 2, 29, 23, 59, 58), (2026, 7, 4, 12, 30, 45), (2027, 1, 2, 0, 15, 0)):
        ep = datetime_to_epoch(*tup)
        y, mo, d, _wk, h, mi, s = epoch_to_datetime(ep)
        assert (y, mo, d, h, mi, s) == tup

    for chip, addr in ((RTC_CHIP_RX8025T, 0x32), (RTC_CHIP_PCF8563T, 0x51)):
        i2c = MockI2C(0)
        dev = MockRTCDevice(chip=chip, battery_low=True)
        i2c.register_device(addr, dev)
        rtc = BatteryBackedRTC(i2c, chip=chip, addr=addr)
        assert rtc.battery_low() is True
        target_ep = datetime_to_epoch(2027, 1, 2, 8, 30, 15)
        rtc.write_epoch(target_ep)
        assert rtc.battery_low() is False
        assert rtc.read_epoch() == target_ep
        assert rtc.read_iso() == "2027-01-02T08:30:15Z"

    # Hardware Watchdog kick pulse, margin check, and flash-mode hold
    kick_pin = MockPin(board_pins.WDT_KICK, MockPin.OUT, value=0)
    hold_pin = MockPin("JP_WDT_DIS", MockPin.IN, value=0)
    wdt = HardwareWatchdog(
        kick_pin=kick_pin,
        flash_hold_pin=hold_pin,
        timeout_ms=board_pins.WDT_TIMEOUT_MS,  # 30000 ms -> safe margin 15000 ms
    )
    assert wdt.kick() is True
    advance_mock_clock_ms(10000)
    assert wdt.kick() is True
    assert wdt.late_kick_warnings == 0

    # Exceeding 50% margin (20s > 15s) records late kick warning
    advance_mock_clock_ms(20000)
    assert wdt.kick() is True
    assert wdt.late_kick_warnings == 1

    # Software flash-mode hold pauses kicking cleanly & surfaces status flag
    wdt.enter_flash_mode("OTA_UPDATE")
    assert wdt.kick() is False
    assert wdt.status()["state"] == "BYPASSED_FLASH_MODE"
    assert wdt.exit_flash_mode() is True
    assert wdt.status()["state"] == "ARMED"

    # Hardware jumper hold pin also puts WDT into BYPASSED_FLASH_MODE
    hold_pin.set_external(1)
    assert wdt.is_flash_mode_active() is True
    assert wdt.kick() is False

    # Combined RTCWatchdog NTP sync
    i2c_sys = MockI2C(0)
    i2c_sys.register_device(board_pins.RTC_I2C_ADDR, MockRTCDevice(chip=board_pins.RTC_CHIP))
    rtc_wdt = RTCWatchdog(BatteryBackedRTC(i2c_sys, chip=board_pins.RTC_CHIP, addr=board_pins.RTC_I2C_ADDR), wdt)
    iso = rtc_wdt.sync_from_ntp_epoch(datetime_to_epoch(2027, 1, 2, 12, 0, 0))
    assert iso == "2027-01-02T12:00:00Z"
    assert rtc_wdt.status()["rtc_ok"] is True


# ---------------------------------------------------------------------------
# 7. Native RWUP v1 Bridge, Schema Contract, HMAC Cross-Check & Ring Buffer
# ---------------------------------------------------------------------------


def _assert_matches_rwup_snapshot_schema(snapshot: dict) -> None:
    """Validate an EdgeSnapshot dict directly against schemas/rwc-edge-uns.v1.schema.json rules."""
    schema_doc = json.loads(RWUP_SCHEMA_PATH.read_text(encoding="utf-8"))
    edge_def = schema_doc["$defs"]["EdgeSnapshot"]
    topic_rec_def = schema_doc["$defs"]["TopicRecord"]
    estop_def = schema_doc["$defs"]["EstopTopicPayload"]
    utc_re = re.compile(schema_doc["$defs"]["UtcTimestamp"]["pattern"])
    uns_re = re.compile(schema_doc["$defs"]["UnsTopic"]["pattern"])
    provs = set(schema_doc["$defs"]["ProvenanceEnum"]["enum"])

    assert set(snapshot.keys()) == set(edge_def["required"])
    assert snapshot["schema"] == RWUP_UNS_SCHEMA
    assert utc_re.match(snapshot["generated_at"])
    assert snapshot["topic_count"] == len(snapshot["topics"])
    assert 5.0 <= snapshot["telemetry_ttl_s"] <= 86400.0

    for topic, rec in snapshot["topics"].items():
        assert uns_re.match(topic), f"Topic failed UNS regex: {topic}"
        assert set(rec.keys()) == set(topic_rec_def["required"])
        assert utc_re.match(rec["updated_at"])
        assert rec["provenance"] in provs
        if topic.endswith("/telemetry"):
            for k in ("model", "state", "physical_printer_connected"):
                assert k in rec["payload"]
        elif topic.endswith("/status"):
            for k in ("online", "collector", "provenance"):
                assert k in rec["payload"]
        elif topic.endswith("/estop"):
            assert set(rec["payload"].keys()) == set(estop_def["required"])
            assert rec["payload"]["state"] in estop_def["properties"]["state"]["enum"]


def test_rwup_v1_snapshot_command_gate_estop_hmac_and_ring_buffer():
    i2c = MockI2C(0)
    ads_dev = MockADS1115Device(shunt_ohm=board_pins.AI_SHUNT_OHM)
    ads_dev.set_channel_ma(0, 12.0)
    ads_dev.set_channel_ma(1, 8.0)
    i2c.register_device(board_pins.ADS1115_I2C_ADDR, ads_dev)

    di1 = OptoDigitalInput("DI1", pin=MockPin(board_pins.DI_1, MockPin.IN, value=1), active_low=True)
    do1 = MockPin(board_pins.DO_1, MockPin.OUT, value=0)
    do2 = MockPin(board_pins.DO_2, MockPin.OUT, value=0)
    io = IndustrialIO([di1], ADS1115CurrentLoopAI(i2c), PhotoMOSDigitalOutputBank([do1, do2], estop_di=di1))
    can = CANFDTransceiver(backend=MockTWAIBackend(loopback=True))
    can.start()

    secret = "test-rwc-node1-hmac-secret-32bytes"
    approval_token_hash = hashlib.sha256(b"human-shift-lead-ok").hexdigest()
    executed_cmds: list[str] = []

    bridge = RWUPBridge(
        site="plant-north",
        cell="line-01",
        device_id="node1",
        io=io,
        can_bus=can,
        provenance=PROVENANCE_SIM,
        actuation_policy=POLICY_READ_ONLY,  # default safe mode
        hmac_secret=secret,
        approved_token_sha256_set={approval_token_hash},
        ring_capacity=3,
        command_handler=lambda env: executed_cmds.append(env["command"]) or {"dispatched": env["command"]},
    )

    now_ep = datetime_to_epoch(2027, 1, 2, 10, 0, 0)
    snap = bridge.build_edge_snapshot(now_epoch_s=now_ep)
    _assert_matches_rwup_snapshot_schema(snap)

    # Cross-verify RWUP v1 HMAC signature compatibility directly against software/edge-daemon/rwc_edge.py!
    body = json.dumps(snap).encode("utf-8")
    hdrs = sign_rwup_request(secret, "POST", "/v1/ingest", body=body, timestamp=now_ep)
    ok_local, code_local, _ = verify_rwup_request(secret, "POST", "/v1/ingest", hdrs, body=body, now_epoch_s=now_ep)
    assert ok_local and code_local == "OK"

    # Cross-check against real rwc_edge.verify_hmac_signature if present in repo
    rwc_edge_path = REPO_ROOT / "software" / "edge-daemon" / "rwc_edge.py"
    if rwc_edge_path.is_file():
        spec_mod = importlib.util.spec_from_file_location("rwc_edge_ref", rwc_edge_path)
        mod = importlib.util.module_from_spec(spec_mod)
        spec_mod.loader.exec_module(mod)
        ok_ref, ref_code, _ = mod.verify_hmac_signature(
            secret,
            method="POST",
            path="/v1/ingest",
            timestamp_hdr=hdrs["X-RWC-Timestamp"],
            signature_hdr=hdrs["X-RWC-Signature"],
            body=body,
            now_ts=float(now_ep),
        )
        assert ok_ref and ref_code == "OK"

    # Replay window rejection (> 300 s stale)
    ok_old, code_old, _ = verify_rwup_request(
        secret, "POST", "/v1/ingest", hdrs, body=body, now_epoch_s=now_ep + 350
    )
    assert not ok_old and code_old == "HMAC_TIMESTAMP_EXPIRED"

    # Build actuation envelope helper
    def signed_env(cmd: str, **overrides):
        env = {
            "schema": RWUP_ACTUATION_SCHEMA,
            "topic": bridge.topic("actuation"),
            "actuation_policy": POLICY_HUMAN_GATED,
            "command": cmd,
            "require_human_approval": True,
            "human_approval_token_sha256": approval_token_hash,
            "telemetry_verified": True,
            "telemetry_age_s": 2.0,
            "telemetry_ttl_s": 300.0,
            "estop_active": False,
            "requested_at": "2027-01-02T10:00:00Z",
        }
        env.update(overrides)
        raw = json.dumps(env).encode("utf-8")
        sig = sign_rwup_request(secret, "POST", "/v1/actuation", body=raw, timestamp=now_ep)
        return env, raw, sig

    # In read_only mode: actuation REJECTED, inspect_only ALLOWED
    env_start, raw_start, sig_start = signed_env("start_job")
    res_ro = bridge.evaluate_command(env_start, headers=sig_start, raw_body=raw_start, now_epoch_s=now_ep)
    assert not res_ro.ok and res_ro.code == "POLICY_READ_ONLY"

    env_insp, raw_insp, sig_insp = signed_env("inspect_only", actuation_policy=POLICY_READ_ONLY)
    res_insp = bridge.evaluate_command(env_insp, headers=sig_insp, raw_body=raw_insp, now_epoch_s=now_ep)
    assert res_insp.ok and res_insp.code == "INSPECT_OK"

    # Switch to human_gated: stale telemetry or bad approval token rejected; valid approved command allowed
    bridge.actuation_policy = POLICY_HUMAN_GATED
    env_stale, raw_stale, sig_stale = signed_env("start_job", telemetry_age_s=400.0)
    assert bridge.evaluate_command(env_stale, headers=sig_stale, raw_body=raw_stale, now_epoch_s=now_ep).code == "TELEMETRY_STALE"

    env_badtok, raw_badtok, sig_badtok = signed_env("start_job", human_approval_token_sha256="0" * 64)
    assert bridge.evaluate_command(env_badtok, headers=sig_badtok, raw_body=raw_badtok, now_epoch_s=now_ep).code == "HUMAN_APPROVAL_TOKEN_UNRECOGNIZED"

    res_ok = bridge.evaluate_command(env_start, headers=sig_start, raw_body=raw_start, now_epoch_s=now_ep)
    assert res_ok.ok and res_ok.code == "AUTHORIZED_EXECUTED"
    assert executed_cmds == ["start_job"]

    # Energize DO1, then send remote emergency_stop -> MUST cut DO1, broadcast CAN E-STOP, emit valid EstopReceipt!
    io.set_do(0, True)
    assert do1.value() == 1
    env_estop, raw_estop, sig_estop = signed_env("emergency_stop", telemetry_verified=False, telemetry_age_s=9999.0)
    res_estop = bridge.evaluate_command(env_estop, headers=sig_estop, raw_body=raw_estop, now_epoch_s=now_ep)
    assert res_estop.ok and res_estop.code == "ESTOP_CONFIRMED"
    assert do1.value() == 0 and do2.value() == 0
    assert res_estop.receipt["estop_latched"] is True
    assert res_estop.receipt["partial_failure"] is False
    assert res_estop.receipt["receipts"][0]["state"] == "confirmed"
    assert can.recv().arb_id == CAN_ID_ESTOP_BROADCAST

    # After E-STOP latched, normal actuation is blocked again
    assert bridge.evaluate_command(env_start, headers=sig_start, raw_body=raw_start, now_epoch_s=now_ep).code == "ESTOP_ACTIVE"

    # Offline TelemetryRingBuffer overflow + lossless FIFO drain on reconnect
    delivered: list[str] = []
    for seq in range(5):
        out = bridge.publish_snapshot(transport_fn=None, now_epoch_s=now_ep + seq)
        assert out["buffered"] is True and not out["delivered"]
    assert len(bridge.ring_buffer) == 3  # capacity=3
    assert bridge.ring_buffer.dropped_count == 2  # oldest 2 dropped

    # Reconnect: publish_snapshot flushes oldest 3 buffered items BEFORE new item in exact FIFO order
    out_live = bridge.publish_snapshot(
        transport_fn=lambda pkt: delivered.append(pkt["snapshot"]["generated_at"]) or True,
        now_epoch_s=now_ep + 5,
    )
    assert out_live["delivered"] is True
    assert out_live["flushed_prior"] == 3
    assert len(bridge.ring_buffer) == 0
    assert delivered == [
        "2027-01-02T10:00:02Z",
        "2027-01-02T10:00:03Z",
        "2027-01-02T10:00:04Z",
        "2027-01-02T10:00:05Z",
    ]

    # Standalone ring buffer partial failure stops cleanly without dropping head item
    rb = TelemetryRingBuffer(capacity=4)
    rb.push("a")
    rb.push("b")
    sent_items = []
    flushed = rb.flush(lambda x: (sent_items.append(x) or True) if x == "a" else False)
    assert flushed == 1 and sent_items == ["a"] and rb.peek_all() == ["b"]


# ---------------------------------------------------------------------------
# 8. AI-KB Packager, Link Integrity, Empirical Verification & Cookbook Tests
# ---------------------------------------------------------------------------


def test_ai_kb_packager_reproducible_and_verified(tmp_path: Path):
    z1 = tmp_path / "bundle1.zip"
    z2 = tmp_path / "bundle2.zip"
    r1 = pack_ai_kb.build_ai_kb_zip(output_path=z1)
    r2 = pack_ai_kb.build_ai_kb_zip(output_path=z2)
    assert r1["ok"] and r2["ok"]
    assert r1["archive_sha256"] == r2["archive_sha256"]
    ok, errors = pack_ai_kb.verify_ai_kb_zip(z1)
    assert ok, errors


def test_ai_kb_markdown_links_and_empirical_honesty():
    link_re = re.compile(r"\[[^\]]+\]\(([^)#]+)")
    for md_file in sorted(AI_KB_DIR.glob("*.md")):
        text = md_file.read_text(encoding="utf-8")
        for target in link_re.findall(text):
            if target.startswith(("http://", "https://", "mailto:")):
                continue
            resolved = (md_file.parent / target).resolve()
            assert resolved.exists(), f"Broken Markdown link in {md_file.name}: {target} -> {resolved}"

    # Strict RWC M0 Principle #2 audit on 02_CAPABILITY_AND_VERIFICATION_MATRIX.md
    matrix_text = (AI_KB_DIR / "02_CAPABILITY_AND_VERIFICATION_MATRIX.md").read_text(encoding="utf-8")
    allowed_statuses = {"`SIMULATED_UNIT_TESTED`", "`DESIGN_SPEC_AWAITING_REV_A_SILICON`"}
    checked_rows = 0
    for line in matrix_text.splitlines():
        if not line.startswith("|") or "---" in line:
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if any(s in cells for s in allowed_statuses):
            checked_rows += 1
            # For every DESIGN_SPEC_AWAITING_REV_A_SILICON row, measured column MUST be TBD
            if "`DESIGN_SPEC_AWAITING_REV_A_SILICON`" in cells:
                idx = cells.index("`DESIGN_SPEC_AWAITING_REV_A_SILICON`")
                if idx + 1 < len(cells):
                    assert "TBD" in cells[idx + 1], f"Unexpected non-TBD bench value on unbenched row: {line}"
    assert checked_rows >= 20


def test_cookbook_python_syntax_and_gnss_nmea_execution():
    cb_text = (AI_KB_DIR / "04_MICROPYTHON_COOKBOOK.md").read_text(encoding="utf-8")
    blocks = re.findall(r"```python\n(.*?)```", cb_text, flags=re.DOTALL)
    assert len(blocks) == 6, f"Expected 6 cookbook recipes, found {len(blocks)}"

    for idx, src in enumerate(blocks, start=1):
        ast.parse(src, filename=f"cookbook_recipe_{idx}.py")

    # Execute Recipe 5 (ATGM332D GNSS NMEA-0183 parser) against real NMEA test sentences
    ns5: dict = {}
    exec(compile(blocks[4], "cookbook_recipe_5.py", "exec"), ns5)
    gga = "$GNGGA,092725.00,4717.11399,N,00833.91590,E,1,08,1.01,499.6,M,48.0,M,,*44"
    # Compute exact checksum for test sentence
    body = gga[1 : gga.index("*")]
    cs = 0
    for ch in body:
        cs ^= ord(ch)
    valid_gga = f"${body}*{cs:02X}"
    parsed = ns5["parse_atgm332d_sentence"](valid_gga)
    assert parsed is not None and parsed["valid"] is True
    assert parsed["satellites"] == 8
    assert parsed["lat_deg"] == pytest.approx(47.285233, abs=1e-4)
    assert parsed["lon_deg"] == pytest.approx(8.565265, abs=1e-4)
    assert parsed["alt_m"] == pytest.approx(499.6, abs=0.1)
    # Corrupted checksum must return None
    assert ns5["parse_atgm332d_sentence"](f"${body}*FF") is None
    gnss_uart = ns5["open_minipcie_gnss_uart"](mock=True)
    assert gnss_uart.uart_id == 4
    assert gnss_uart.tx == board_pins.MINIPCIE_UART_TX
    assert gnss_uart.rx == board_pins.MINIPCIE_UART_RX

    # Execute Recipe 4 (failover manager must require USB CDC-ACM stream on hardware, never UART2)
    ns4: dict = {}
    exec(compile(blocks[3], "cookbook_recipe_4.py", "exec"), ns4)
    with pytest.raises(ValueError):
        ns4["create_failover_manager"](lambda: True, lambda: True, lambda: True, lte_stream=None, mock=False)
    mgr_mock = ns4["create_failover_manager"](lambda: True, lambda: True, lambda: True, mock=True)
    assert mgr_mock.step() == LINK_ETH

    # Execute Recipe 3 (4-20 mA pressure alarm + PhotoMOS DO interlock) under mock HAL
    ns3: dict = {}
    exec(compile(blocks[2], "cookbook_recipe_3.py", "exec"), ns3)
    i2c = MockI2C(0)
    ads_dev = MockADS1115Device(shunt_ohm=board_pins.AI_SHUNT_OHM)
    i2c.register_device(board_pins.ADS1115_I2C_ADDR, ads_dev)
    io_obj = ns3["build_default_io"](i2c=i2c, mock=True)
    ads_dev.set_channel_ma(0, 12.0)  # 5.0 bar nominal
    assert ns3["run_pressure_interlock_step"](io_obj)["safe_action"] == "NOMINAL"
    assert io_obj.do.get_states()[0] is True
    ads_dev.set_channel_ma(0, 1.0)  # Broken sensor wire -> fail-closed E-STOP!
    assert ns3["run_pressure_interlock_step"](io_obj)["safe_action"] == "ESTOP_LATCHED"
    assert io_obj.do.get_states()[0] is False
    assert io_obj.do.estop_latched is True


def test_no_local_home_paths_in_owned_deliverables():
    forbidden_prefix = "/Us" + "ers/"
    for folder in (FIRMWARE_DIR, AI_KB_DIR, NODE1_DIR / "tests"):
        for path in folder.rglob("*"):
            if not path.is_file() or path.suffix in (".zip", ".pyc"):
                continue
            if "__pycache__" in path.parts:
                continue
            content = path.read_text(encoding="utf-8", errors="ignore")
            assert forbidden_prefix not in content, f"Found local home path in {path}"
