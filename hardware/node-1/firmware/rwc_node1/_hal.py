"""MicroPython & CPython dual-runtime Hardware Abstraction Layer (HAL) shims.

Provides deterministic mock peripherals on CPython for CI testing while
binding directly to ``machine`` / ``time`` / ``hashlib`` on MicroPython targets.
Zero CPython-only stdlib dependencies (no ``typing``, ``dataclasses``, ``enum``).
"""

import hashlib
import sys
import time

IS_MICROPYTHON = getattr(getattr(sys, "implementation", None), "name", "") == "micropython"

try:
    import machine as _machine  # type: ignore[import-not-found]
except ImportError:
    _machine = None


# ---------------------------------------------------------------------------
# Deterministic Monotonic Clock (injectable for zero-sleep CI unit tests)
# ---------------------------------------------------------------------------

_clock_override_ms = None


def set_mock_clock_ms(value_ms):
    """Set deterministic monotonic clock in milliseconds (or None for real clock)."""
    global _clock_override_ms
    _clock_override_ms = None if value_ms is None else int(value_ms)


def advance_mock_clock_ms(delta_ms):
    """Advance the deterministic mock clock by ``delta_ms`` milliseconds."""
    global _clock_override_ms
    if _clock_override_ms is None:
        _clock_override_ms = 0
    _clock_override_ms += int(delta_ms)
    return _clock_override_ms


def ticks_ms():
    """Return monotonic timestamp in milliseconds."""
    if _clock_override_ms is not None:
        return _clock_override_ms
    if hasattr(time, "ticks_ms"):
        return time.ticks_ms()
    return int(time.monotonic() * 1000)


def ticks_diff(newer, older):
    """Return signed difference ``newer - older`` handling MicroPython wraparound."""
    if _clock_override_ms is None and hasattr(time, "ticks_diff"):
        return time.ticks_diff(newer, older)
    return int(newer) - int(older)


def sleep_ms(ms):
    """Sleep for ``ms`` milliseconds (advances mock clock instantly when mocked)."""
    ms_int = int(ms)
    if ms_int <= 0:
        return
    if _clock_override_ms is not None:
        advance_mock_clock_ms(ms_int)
        return
    if hasattr(time, "sleep_ms"):
        time.sleep_ms(ms_int)
    else:
        time.sleep(ms_int / 1000.0)


def sleep_us(us):
    """Sleep for ``us`` microseconds (no-op or sub-ms advance when mocked)."""
    us_int = int(us)
    if us_int <= 0:
        return
    if _clock_override_ms is not None:
        if us_int >= 1000:
            advance_mock_clock_ms(us_int // 1000)
        return
    if hasattr(time, "sleep_us"):
        time.sleep_us(us_int)
    else:
        time.sleep(us_int / 1000000.0)


# ---------------------------------------------------------------------------
# UTC Timestamp Formatter (MicroPython & CPython compatible)
# ---------------------------------------------------------------------------

# MicroPython ports on ESP32 use 2000-01-01 as epoch 0; Unix uses 1970-01-01.
_UNIX_2000_OFFSET_S = 946684800


def _detect_epoch_offset():
    try:
        yr = time.gmtime(0)[0]
        if yr == 2000:
            return _UNIX_2000_OFFSET_S
    except Exception:
        pass
    return 0


_EPOCH_OFFSET_S = _detect_epoch_offset()


def unix_time_s():
    """Return current Unix epoch seconds (1970-01-01 base) on both runtimes."""
    return int(time.time()) + _EPOCH_OFFSET_S


def format_utc_iso(unix_epoch_s=None):
    """Format Unix epoch seconds as RWUP v1 ``YYYY-MM-DDTHH:MM:SSZ``."""
    ts = unix_time_s() if unix_epoch_s is None else int(unix_epoch_s)
    local_ts = ts - _EPOCH_OFFSET_S
    if local_ts < 0:
        local_ts = 0
    tm = time.gmtime(local_ts)
    return "%04d-%02d-%02dT%02d:%02d:%02dZ" % (
        tm[0],
        tm[1],
        tm[2],
        tm[3],
        tm[4],
        tm[5],
    )


# ---------------------------------------------------------------------------
# Pure-Python RFC 2104 HMAC-SHA256 & Constant-Time Compare (MicroPython-safe)
# ---------------------------------------------------------------------------

_SHA256_BLOCK_SIZE = 64


def sha256_bytes(data):
    """Return 32-byte raw SHA-256 digest of ``data``."""
    if isinstance(data, str):
        data = data.encode("utf-8")
    h = hashlib.sha256()
    h.update(data)
    return h.digest()


def sha256_hex(data):
    """Return lowercase 64-char hex SHA-256 digest of ``data``."""
    raw = sha256_bytes(data)
    return "".join("%02x" % b for b in raw)


def hmac_sha256_hex(key, msg):
    """Compute RFC 2104 HMAC-SHA256 lowercase 64-char hex digest (zero hmac dependency)."""
    if isinstance(key, str):
        key = key.encode("utf-8")
    if isinstance(msg, str):
        msg = msg.encode("utf-8")
    if len(key) > _SHA256_BLOCK_SIZE:
        key = sha256_bytes(key)
    if len(key) < _SHA256_BLOCK_SIZE:
        key = key + (b"\x00" * (_SHA256_BLOCK_SIZE - len(key)))
    o_key_pad = bytes(b ^ 0x5C for b in key)
    i_key_pad = bytes(b ^ 0x36 for b in key)
    inner = sha256_bytes(i_key_pad + msg)
    outer = sha256_bytes(o_key_pad + inner)
    return "".join("%02x" % b for b in outer)


def const_time_eq(a, b):
    """Constant-time byte/string equality comparison."""
    if isinstance(a, str):
        a = a.encode("utf-8")
    if isinstance(b, str):
        b = b.encode("utf-8")
    if len(a) != len(b):
        return False
    diff = 0
    for x, y in zip(a, b):
        diff |= x ^ y
    return diff == 0


# ---------------------------------------------------------------------------
# Mock Hardware Primitives (for CPython CI & offline hardware simulation)
# ---------------------------------------------------------------------------


class MockPin:
    """Deterministic GPIO pin mock recording all transitions for verification."""

    IN = 0
    OUT = 1
    PULL_UP = 2
    PULL_DOWN = 3

    def __init__(self, pin_id, mode=IN, pull=None, value=0):
        self.pin_id = pin_id
        self.mode = mode
        self.pull = pull
        self._value = 1 if value else 0
        self.history = [(ticks_ms(), self._value)]

    def value(self, val=None):
        if val is None:
            return self._value
        new_val = 1 if val else 0
        self._value = new_val
        self.history.append((ticks_ms(), new_val))
        return self._value

    def on(self):
        self.value(1)

    def off(self):
        self.value(0)

    def set_external(self, val):
        """Simulate an external signal driving an input pin."""
        self._value = 1 if val else 0
        self.history.append((ticks_ms(), self._value))


class MockUART:
    """Deterministic UART mock supporting scripted responder callbacks or RX queues."""

    def __init__(self, uart_id, baudrate=115200, tx=None, rx=None, responder=None):
        self.uart_id = uart_id
        self.baudrate = baudrate
        self.tx = tx
        self.rx = rx
        self.responder = responder
        self.tx_log = []
        self._rx_buf = bytearray()

    def feed_rx(self, data):
        """Inject incoming bytes into the UART receive buffer."""
        self._rx_buf.extend(data)

    def any(self):
        return len(self._rx_buf)

    def read(self, nbytes=None):
        if not self._rx_buf:
            return None
        if nbytes is None or nbytes >= len(self._rx_buf):
            out = bytes(self._rx_buf)
            self._rx_buf = bytearray()
            return out
        out = bytes(self._rx_buf[:nbytes])
        del self._rx_buf[:nbytes]
        return out

    def readline(self):
        if not self._rx_buf:
            return None
        idx = self._rx_buf.find(b"\n")
        if idx < 0:
            out = bytes(self._rx_buf)
            self._rx_buf = bytearray()
            return out
        out = bytes(self._rx_buf[: idx + 1])
        del self._rx_buf[: idx + 1]
        return out

    def write(self, data):
        raw = bytes(data)
        self.tx_log.append((ticks_ms(), raw))
        if self.responder is not None:
            reply = self.responder(raw)
            if reply:
                self._rx_buf.extend(reply)
        return len(raw)

    def flush(self):
        return None


class MockI2C:
    """Deterministic I2C bus mock routing transactions to registered device handlers."""

    def __init__(self, bus_id=0, scl=None, sda=None, freq=400000):
        self.bus_id = bus_id
        self.scl = scl
        self.sda = sda
        self.freq = freq
        self._devices = {}

    def register_device(self, addr, handler):
        """Register a device object implementing ``readfrom_mem`` and ``writeto_mem``."""
        self._devices[int(addr)] = handler

    def scan(self):
        return sorted(self._devices.keys())

    def _get_dev(self, addr):
        dev = self._devices.get(int(addr))
        if dev is None:
            raise OSError("I2C NACK: no device at 0x%02X" % int(addr))
        return dev

    def readfrom_mem(self, addr, memaddr, nbytes):
        return bytes(self._get_dev(addr).readfrom_mem(memaddr, nbytes))

    def writeto_mem(self, addr, memaddr, buf):
        self._get_dev(addr).writeto_mem(memaddr, bytes(buf))


def make_pin(pin_id, mode, pull=None, value=0, mock=False):
    """Instantiate a real ``machine.Pin`` on MicroPython or ``MockPin`` on CPython."""
    if not mock and _machine is not None and hasattr(_machine, "Pin"):
        hw_mode = _machine.Pin.OUT if mode == MockPin.OUT else _machine.Pin.IN
        hw_pull = None
        if pull == MockPin.PULL_UP:
            hw_pull = _machine.Pin.PULL_UP
        elif pull == MockPin.PULL_DOWN:
            hw_pull = _machine.Pin.PULL_DOWN
        if hw_mode == _machine.Pin.OUT:
            return _machine.Pin(pin_id, hw_mode, value=value)
        if hw_pull is not None:
            return _machine.Pin(pin_id, hw_mode, hw_pull)
        return _machine.Pin(pin_id, hw_mode)
    return MockPin(pin_id, mode=mode, pull=pull, value=value)


def make_uart(uart_id, baudrate, tx=None, rx=None, mock=False, responder=None):
    """Instantiate a real ``machine.UART`` on MicroPython or ``MockUART`` on CPython."""
    if not mock and _machine is not None and hasattr(_machine, "UART"):
        kwargs = {"baudrate": baudrate}
        if tx is not None:
            kwargs["tx"] = tx
        if rx is not None:
            kwargs["rx"] = rx
        return _machine.UART(uart_id, **kwargs)
    return MockUART(uart_id, baudrate=baudrate, tx=tx, rx=rx, responder=responder)


def make_i2c(bus_id, scl=None, sda=None, freq=400000, mock=False):
    """Instantiate a real ``machine.I2C`` on MicroPython or ``MockI2C`` on CPython."""
    if not mock and _machine is not None and hasattr(_machine, "I2C"):
        return _machine.I2C(
            bus_id,
            scl=_machine.Pin(scl),
            sda=_machine.Pin(sda),
            freq=freq,
        )
    return MockI2C(bus_id=bus_id, scl=scl, sda=sda, freq=freq)
