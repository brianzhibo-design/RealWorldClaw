"""Dual-Channel RS485 Modbus RTU Master for RWC Industrial Node-1.

Features:
  - Standard Modbus RTU CRC-16 (0xA001 reflected polynomial, little-endian wire order)
  - Deterministic half-duplex DE/RE turnaround guard:
      * Flush stale RX bytes before transmit
      * Assert DE/RE HIGH with configurable pre-TX stabilization guard
      * Compute exact UART frame drain time ``len(frame) * 11 / baudrate`` + post-TX guard
        so the final stop bit never clips before releasing the bus
      * ALWAYS release DE/RE LOW inside ``finally:`` so a fault can never wedge the RS485 bus
  - Inter-frame silent interval (``t3.5``) enforcement
  - Supported function codes: FC01, FC02, FC03, FC04, FC05, FC06, FC16 (0x10)
  - Automatic timeout/retry with per-channel error & retry counters
"""

import struct

from ._hal import MockPin, make_pin, make_uart, sleep_ms, sleep_us, ticks_diff, ticks_ms

# Standard Modbus RTU function codes
FC_READ_COILS = 0x01
FC_READ_DISCRETE_INPUTS = 0x02
FC_READ_HOLDING_REGISTERS = 0x03
FC_READ_INPUT_REGISTERS = 0x04
FC_WRITE_SINGLE_COIL = 0x05
FC_WRITE_SINGLE_REGISTER = 0x06
FC_WRITE_MULTIPLE_REGISTERS = 0x10

MODBUS_EXCEPTION_NAMES = {
    0x01: "ILLEGAL_FUNCTION",
    0x02: "ILLEGAL_DATA_ADDRESS",
    0x03: "ILLEGAL_DATA_VALUE",
    0x04: "SERVER_DEVICE_FAILURE",
    0x05: "ACKNOWLEDGE",
    0x06: "SERVER_DEVICE_BUSY",
    0x0A: "GATEWAY_PATH_UNAVAILABLE",
    0x0B: "GATEWAY_TARGET_FAILED",
}


class ModbusError(Exception):
    """Base error for RS485 Modbus RTU transactions."""


class ModbusTimeoutError(ModbusError):
    """Raised when a Modbus slave does not respond before timeout."""


class ModbusCRCError(ModbusError):
    """Raised when a Modbus response fails CRC-16 validation."""


class ModbusExceptionError(ModbusError):
    """Raised when a slave returns a standard Modbus exception frame (fc | 0x80)."""

    def __init__(self, slave_id, function_code, exception_code):
        self.slave_id = int(slave_id)
        self.function_code = int(function_code)
        self.exception_code = int(exception_code)
        name = MODBUS_EXCEPTION_NAMES.get(self.exception_code, "UNKNOWN")
        super().__init__(
            "Modbus exception from slave %d on FC 0x%02X: 0x%02X (%s)"
            % (self.slave_id, self.function_code, self.exception_code, name)
        )


def crc16_modbus(data):
    """Compute standard Modbus RTU CRC-16 (poly 0xA001, init 0xFFFF)."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            if crc & 0x0001:
                crc = (crc >> 1) ^ 0xA001
            else:
                crc >>= 1
    return crc & 0xFFFF


def append_crc16(pdu_with_addr):
    """Append 2-byte little-endian Modbus CRC-16 to an address+PDU frame."""
    raw = bytes(pdu_with_addr)
    crc = crc16_modbus(raw)
    return raw + struct.pack("<H", crc)


def verify_crc16(frame):
    """Return True iff ``frame`` is >= 4 bytes and has a valid Modbus CRC-16."""
    if not frame or len(frame) < 4:
        return False
    expected = crc16_modbus(frame[:-2])
    actual = struct.unpack("<H", frame[-2:])[0]
    return expected == actual


def calc_t35_ms(baudrate):
    """Calculate Modbus RTU 3.5-character silent interval in milliseconds."""
    if baudrate > 19200:
        return 2  # Spec floor is 1.75 ms; round up to deterministic 2 ms
    # 11 bits/char * 3.5 chars = 38.5 bit-times
    ms = int(((38.5 * 1000.0) / float(baudrate)) + 0.999)
    return max(ms, 2)


def calc_tx_drain_us(num_bytes, baudrate):
    """Estimate worst-case UART shift-register drain duration in microseconds."""
    # 11 bits/byte (1 start + 8 data + 1 parity/stop + 1 stop)
    return int((num_bytes * 11.0 * 1000000.0) / float(baudrate)) + 100


class RS485ModbusMaster:
    """Single RS485 channel Modbus RTU master with deterministic DE/RE turnaround."""

    def __init__(
        self,
        channel_name="RS485_1",
        uart=None,
        de_pin=None,
        uart_id=1,
        tx_pin=None,
        rx_pin=None,
        de_pin_id=None,
        baudrate=9600,
        timeout_ms=300,
        max_retries=2,
        pre_tx_guard_us=100,
        post_tx_guard_us=250,
        de_active_high=True,
        mock=False,
    ):
        self.channel_name = str(channel_name)
        self.baudrate = int(baudrate)
        self.timeout_ms = int(timeout_ms)
        self.max_retries = max(0, int(max_retries))
        self.pre_tx_guard_us = max(0, int(pre_tx_guard_us))
        self.post_tx_guard_us = max(0, int(post_tx_guard_us))
        self.de_active_high = bool(de_active_high)
        self.t35_ms = calc_t35_ms(self.baudrate)

        self.uart = (
            uart
            if uart is not None
            else make_uart(uart_id, self.baudrate, tx=tx_pin, rx=rx_pin, mock=mock)
        )
        if de_pin is not None:
            self.de_pin = de_pin
        elif de_pin_id is not None:
            init_val = 0 if self.de_active_high else 1
            self.de_pin = make_pin(de_pin_id, MockPin.OUT, value=init_val, mock=mock)
        else:
            init_val = 0 if self.de_active_high else 1
            self.de_pin = MockPin("DE_NONE", MockPin.OUT, value=init_val)

        # Guarantee safe RX idle state on initialization
        self._set_de(False)

        self._last_bus_activity_ms = None
        self.tx_frames = 0
        self.rx_frames = 0
        self.retries = 0
        self.timeouts = 0
        self.crc_errors = 0
        self.exceptions = 0

    def _set_de(self, transmit):
        level = 1 if (bool(transmit) == self.de_active_high) else 0
        self.de_pin.value(level)

    def _enforce_t35(self):
        if self._last_bus_activity_ms is None:
            return
        elapsed = ticks_diff(ticks_ms(), self._last_bus_activity_ms)
        if elapsed < self.t35_ms:
            sleep_ms(self.t35_ms - elapsed)

    def _flush_rx(self):
        while self.uart.any():
            chunk = self.uart.read()
            if not chunk:
                break

    def _transmit_frame(self, frame):
        self._enforce_t35()
        self._flush_rx()
        self._set_de(True)
        try:
            if self.pre_tx_guard_us:
                sleep_us(self.pre_tx_guard_us)
            self.uart.write(frame)
            if hasattr(self.uart, "flush"):
                self.uart.flush()
            drain_us = calc_tx_drain_us(len(frame), self.baudrate) + self.post_tx_guard_us
            sleep_us(drain_us)
            self.tx_frames += 1
        finally:
            # Hardware safety invariant: NEVER leave RS485 transceiver stuck in TX mode
            self._set_de(False)
            self._last_bus_activity_ms = ticks_ms()

    def _receive_frame(self, expected_len):
        deadline = ticks_ms() + self.timeout_ms
        buf = bytearray()
        while ticks_diff(deadline, ticks_ms()) > 0:
            if self.uart.any():
                chunk = self.uart.read(expected_len - len(buf) if expected_len else None)
                if chunk:
                    buf.extend(chunk)
                    # Check early for 5-byte Modbus exception frame
                    if len(buf) >= 5 and (buf[1] & 0x80):
                        if len(buf) >= 5:
                            self._last_bus_activity_ms = ticks_ms()
                            return bytes(buf[:5])
                    if expected_len and len(buf) >= expected_len:
                        self._last_bus_activity_ms = ticks_ms()
                        return bytes(buf[:expected_len])
            else:
                sleep_ms(1)
        if buf:
            self._last_bus_activity_ms = ticks_ms()
            return bytes(buf)
        return b""

    def transact(self, slave_id, function_code, pdu_payload, expected_resp_len):
        """Send one Modbus RTU request and return validated response payload bytes."""
        slave = int(slave_id)
        fc = int(function_code)
        if slave < 0 or slave > 247:
            raise ValueError("Modbus slave_id must be in 0..247, got %d" % slave)

        req_frame = append_crc16(bytes([slave, fc]) + bytes(pdu_payload))

        # Broadcast address 0 expects no slave response per Modbus RTU spec
        if slave == 0:
            self._transmit_frame(req_frame)
            return b""

        last_err = None
        for attempt in range(self.max_retries + 1):
            if attempt > 0:
                self.retries += 1
            self._transmit_frame(req_frame)
            resp = self._receive_frame(expected_resp_len)
            if not resp:
                self.timeouts += 1
                last_err = ModbusTimeoutError(
                    "%s: timeout waiting for slave %d FC 0x%02X"
                    % (self.channel_name, slave, fc)
                )
                continue
            if not verify_crc16(resp):
                self.crc_errors += 1
                last_err = ModbusCRCError(
                    "%s: CRC mismatch from slave %d (len=%d)"
                    % (self.channel_name, slave, len(resp))
                )
                continue
            if resp[0] != slave:
                last_err = ModbusError(
                    "%s: unexpected slave_id %d (expected %d)"
                    % (self.channel_name, resp[0], slave)
                )
                continue
            if resp[1] == (fc | 0x80):
                self.exceptions += 1
                # Do NOT retry deterministic protocol exception responses
                raise ModbusExceptionError(slave, fc, resp[2])
            if resp[1] != fc:
                last_err = ModbusError(
                    "%s: unexpected function code 0x%02X (expected 0x%02X)"
                    % (self.channel_name, resp[1], fc)
                )
                continue
            self.rx_frames += 1
            return resp[2:-2]

        raise last_err if last_err is not None else ModbusTimeoutError("Modbus transaction failed")

    # ------------------------------------------------------------------
    # Standard Modbus RTU Function Helpers
    # ------------------------------------------------------------------

    def read_coils(self, slave_id, start_addr, quantity):
        """FC01: Read ``quantity`` coils (1..2000), returning list of booleans."""
        return self._read_bits(FC_READ_COILS, slave_id, start_addr, quantity)

    def read_discrete_inputs(self, slave_id, start_addr, quantity):
        """FC02: Read ``quantity`` discrete inputs (1..2000), returning list of booleans."""
        return self._read_bits(FC_READ_DISCRETE_INPUTS, slave_id, start_addr, quantity)

    def _read_bits(self, fc, slave_id, start_addr, quantity):
        qty = int(quantity)
        if qty < 1 or qty > 2000:
            raise ValueError("Bit quantity must be in 1..2000")
        byte_count = (qty + 7) // 8
        payload = struct.pack(">HH", int(start_addr), qty)
        resp = self.transact(slave_id, fc, payload, expected_resp_len=5 + byte_count)
        if len(resp) < 1 + byte_count or resp[0] != byte_count:
            raise ModbusError("Invalid bit response byte count")
        bits = []
        for idx in range(qty):
            byte_val = resp[1 + (idx // 8)]
            bits.append(bool((byte_val >> (idx % 8)) & 0x01))
        return bits

    def read_holding_registers(self, slave_id, start_addr, quantity):
        """FC03: Read ``quantity`` 16-bit holding registers (1..125)."""
        return self._read_registers(FC_READ_HOLDING_REGISTERS, slave_id, start_addr, quantity)

    def read_input_registers(self, slave_id, start_addr, quantity):
        """FC04: Read ``quantity`` 16-bit input registers (1..125)."""
        return self._read_registers(FC_READ_INPUT_REGISTERS, slave_id, start_addr, quantity)

    def _read_registers(self, fc, slave_id, start_addr, quantity):
        qty = int(quantity)
        if qty < 1 or qty > 125:
            raise ValueError("Register quantity must be in 1..125")
        byte_count = qty * 2
        payload = struct.pack(">HH", int(start_addr), qty)
        resp = self.transact(slave_id, fc, payload, expected_resp_len=5 + byte_count)
        if len(resp) != 1 + byte_count or resp[0] != byte_count:
            raise ModbusError("Invalid register response length")
        return list(struct.unpack(">%dH" % qty, resp[1:]))

    def write_single_coil(self, slave_id, coil_addr, value):
        """FC05: Write a single coil (ON=0xFF00, OFF=0x0000)."""
        wire_val = 0xFF00 if value else 0x0000
        payload = struct.pack(">HH", int(coil_addr), wire_val)
        resp = self.transact(slave_id, FC_WRITE_SINGLE_COIL, payload, expected_resp_len=8)
        if resp != payload:
            raise ModbusError("FC05 echo mismatch")
        return True

    def write_single_register(self, slave_id, reg_addr, value):
        """FC06: Write a single 16-bit holding register."""
        payload = struct.pack(">HH", int(reg_addr), int(value) & 0xFFFF)
        resp = self.transact(slave_id, FC_WRITE_SINGLE_REGISTER, payload, expected_resp_len=8)
        if resp != payload:
            raise ModbusError("FC06 echo mismatch")
        return True

    def write_multiple_registers(self, slave_id, start_addr, values):
        """FC16 (0x10): Write 1..123 consecutive 16-bit holding registers."""
        vals = [int(v) & 0xFFFF for v in values]
        qty = len(vals)
        if qty < 1 or qty > 123:
            raise ValueError("FC16 register count must be in 1..123")
        header = struct.pack(">HHB", int(start_addr), qty, qty * 2)
        body = struct.pack(">%dH" % qty, *vals)
        resp = self.transact(
            slave_id, FC_WRITE_MULTIPLE_REGISTERS, header + body, expected_resp_len=8
        )
        expected_echo = struct.pack(">HH", int(start_addr), qty)
        if resp != expected_echo:
            raise ModbusError("FC16 echo mismatch")
        return True

    def stats(self):
        """Return channel diagnostics dictionary."""
        return {
            "channel": self.channel_name,
            "baudrate": self.baudrate,
            "t35_ms": self.t35_ms,
            "tx_frames": self.tx_frames,
            "rx_frames": self.rx_frames,
            "retries": self.retries,
            "timeouts": self.timeouts,
            "crc_errors": self.crc_errors,
            "exceptions": self.exceptions,
        }


class DualRS485Bus:
    """Convenience manager owning both Node-1 RS485 channels (RS485_1 & RS485_2)."""

    def __init__(self, ch1, ch2):
        self.ch1 = ch1
        self.ch2 = ch2

    def channel(self, index):
        if index == 1:
            return self.ch1
        if index == 2:
            return self.ch2
        raise ValueError("Node-1 has RS485 channels 1 and 2 only, got %r" % (index,))

    def stats(self):
        return {
            "rs485_1": self.ch1.stats(),
            "rs485_2": self.ch2.stats(),
        }
