"""CR1220 Battery-Backed I2C RTC & Hardware Watchdog Feeder for RWC Node-1.

Supports:
  - ``RX8025T`` (I2C 0x32) and ``PCF8563T`` (I2C 0x51) BCD real-time clocks
  - CR1220 coin-cell voltage-low flag (VLF / VL) diagnostics
  - Pure-Python UTC calendar <-> Unix epoch conversion (MicroPython & CPython safe)
  - External hardware watchdog feeder (TPL5010 / CAT823 / MAX706) with kick-margin
    monitoring and explicit safe flash-mode hold (software & hardware jumper detection)
"""

from ._hal import MockPin, format_utc_iso, make_pin, sleep_us, ticks_diff, ticks_ms

RTC_CHIP_RX8025T = "RX8025T"
RTC_CHIP_PCF8563T = "PCF8563T"

RX8025T_ADDR = 0x32
PCF8563T_ADDR = 0x51


def _to_bcd(val):
    v = int(val)
    return ((v // 10) << 4) | (v % 10)


def _from_bcd(bcd):
    b = int(bcd)
    return ((b >> 4) * 10) + (b & 0x0F)


def _is_leap_year(year):
    return (year % 4 == 0 and year % 100 != 0) or (year % 400 == 0)


def _days_in_month(year, month):
    if month in (1, 3, 5, 7, 8, 10, 12):
        return 31
    if month in (4, 6, 9, 11):
        return 30
    return 29 if _is_leap_year(year) else 28


def datetime_to_epoch(year, month, day, hour, minute, second):
    """Convert UTC calendar tuple (2000..2099) into Unix epoch seconds (1970 base)."""
    y = int(year)
    m = int(month)
    d = int(day)
    if y < 1970 or y > 2099 or m < 1 or m > 12 or d < 1 or d > _days_in_month(y, m):
        raise ValueError("Invalid UTC date: %04d-%02d-%02d" % (y, m, d))
    days = 0
    for yr in range(1970, y):
        days += 366 if _is_leap_year(yr) else 365
    for mo in range(1, m):
        days += _days_in_month(y, mo)
    days += d - 1
    return (days * 86400) + (int(hour) * 3600) + (int(minute) * 60) + int(second)


def epoch_to_datetime(epoch_s):
    """Convert Unix epoch seconds into ``(year, month, day, weekday, hour, minute, second)``."""
    ts = int(epoch_s)
    if ts < 0:
        raise ValueError("epoch_s must be non-negative")
    days = ts // 86400
    rem = ts % 86400
    hour = rem // 3600
    rem %= 3600
    minute = rem // 60
    second = rem % 60
    # 1970-01-01 was Thursday (3 in Mon=0..Sun=6)
    weekday = (days + 3) % 7
    year = 1970
    while True:
        ydays = 366 if _is_leap_year(year) else 365
        if days >= ydays:
            days -= ydays
            year += 1
        else:
            break
    month = 1
    while True:
        mdays = _days_in_month(year, month)
        if days >= mdays:
            days -= mdays
            month += 1
        else:
            break
    day = days + 1
    return (year, month, day, weekday, hour, minute, second)


class MockRTCDevice:
    """In-memory register-level mock for RX8025T or PCF8563T I2C RTC chips."""

    def __init__(self, chip=RTC_CHIP_RX8025T, battery_low=False):
        self.chip = chip
        self.regs = bytearray(16)
        self.set_battery_low(battery_low)

    def set_battery_low(self, low):
        if self.chip == RTC_CHIP_RX8025T:
            if low:
                self.regs[0x0E] |= 0x02  # VLF bit
            else:
                self.regs[0x0E] &= ~0x02
        else:
            if low:
                self.regs[0x02] |= 0x80  # VL bit
            else:
                self.regs[0x02] &= ~0x80

    def readfrom_mem(self, memaddr, nbytes):
        start = int(memaddr)
        return bytes(self.regs[start : start + int(nbytes)])

    def writeto_mem(self, memaddr, buf):
        start = int(memaddr)
        for i, b in enumerate(buf):
            if start + i < len(self.regs):
                self.regs[start + i] = b


class BatteryBackedRTC:
    """I2C driver for Node-1 CR1220 battery-backed RTC (RX8025T or PCF8563T)."""

    def __init__(self, i2c, chip=RTC_CHIP_RX8025T, addr=None):
        self.i2c = i2c
        self.chip = str(chip).upper()
        if self.chip not in (RTC_CHIP_RX8025T, RTC_CHIP_PCF8563T):
            raise ValueError("Unsupported RTC chip: %s" % self.chip)
        if addr is None:
            self.addr = RX8025T_ADDR if self.chip == RTC_CHIP_RX8025T else PCF8563T_ADDR
        else:
            self.addr = int(addr)

    def battery_low(self):
        """Return True if CR1220 backup voltage dropped and RTC time may be invalid."""
        if self.chip == RTC_CHIP_RX8025T:
            flag = self.i2c.readfrom_mem(self.addr, 0x0E, 1)[0]
            return bool(flag & 0x02)
        sec_reg = self.i2c.readfrom_mem(self.addr, 0x02, 1)[0]
        return bool(sec_reg & 0x80)

    def clear_battery_low_flag(self):
        if self.chip == RTC_CHIP_RX8025T:
            flag = self.i2c.readfrom_mem(self.addr, 0x0E, 1)[0]
            self.i2c.writeto_mem(self.addr, 0x0E, bytes([flag & ~0x02]))
        else:
            sec_reg = self.i2c.readfrom_mem(self.addr, 0x02, 1)[0]
            self.i2c.writeto_mem(self.addr, 0x02, bytes([sec_reg & 0x7F]))

    def write_datetime(self, year, month, day, weekday, hour, minute, second):
        """Write UTC calendar tuple (year 2000..2099) into RTC BCD registers."""
        yr_off = int(year) - 2000
        if yr_off < 0 or yr_off > 99:
            raise ValueError("RTC year must be in 2000..2099, got %d" % int(year))
        if self.chip == RTC_CHIP_RX8025T:
            wk_mask = 1 << (int(weekday) % 7)
            payload = bytes(
                [
                    _to_bcd(second),
                    _to_bcd(minute),
                    _to_bcd(hour),
                    wk_mask,
                    _to_bcd(day),
                    _to_bcd(month),
                    _to_bcd(yr_off),
                ]
            )
            self.i2c.writeto_mem(self.addr, 0x00, payload)
            self.clear_battery_low_flag()
        else:
            payload = bytes(
                [
                    _to_bcd(second) & 0x7F,  # Clears VL bit
                    _to_bcd(minute) & 0x7F,
                    _to_bcd(hour) & 0x3F,
                    _to_bcd(day) & 0x3F,
                    int(weekday) & 0x07,
                    _to_bcd(month) & 0x1F,
                    _to_bcd(yr_off),
                ]
            )
            self.i2c.writeto_mem(self.addr, 0x02, payload)

    def read_datetime(self):
        """Read ``(year, month, day, weekday, hour, minute, second)`` from RTC."""
        if self.chip == RTC_CHIP_RX8025T:
            raw = self.i2c.readfrom_mem(self.addr, 0x00, 7)
            second = _from_bcd(raw[0] & 0x7F)
            minute = _from_bcd(raw[1] & 0x7F)
            hour = _from_bcd(raw[2] & 0x3F)
            wk_mask = raw[3] & 0x7F
            weekday = 0
            for i in range(7):
                if wk_mask & (1 << i):
                    weekday = i
                    break
            day = _from_bcd(raw[4] & 0x3F)
            month = _from_bcd(raw[5] & 0x1F)
            year = 2000 + _from_bcd(raw[6])
            return (year, month, day, weekday, hour, minute, second)

        raw = self.i2c.readfrom_mem(self.addr, 0x02, 7)
        second = _from_bcd(raw[0] & 0x7F)
        minute = _from_bcd(raw[1] & 0x7F)
        hour = _from_bcd(raw[2] & 0x3F)
        day = _from_bcd(raw[3] & 0x3F)
        weekday = raw[4] & 0x07
        month = _from_bcd(raw[5] & 0x1F)
        year = 2000 + _from_bcd(raw[6])
        return (year, month, day, weekday, hour, minute, second)

    def read_epoch(self):
        y, mo, d, _wk, h, mi, s = self.read_datetime()
        return datetime_to_epoch(y, mo, d, h, mi, s)

    def write_epoch(self, epoch_s):
        y, mo, d, wk, h, mi, s = epoch_to_datetime(epoch_s)
        self.write_datetime(y, mo, d, wk, h, mi, s)

    def read_iso(self):
        return format_utc_iso(self.read_epoch())


class HardwareWatchdog:
    """External hardware watchdog feeder (TPL5010 / CAT823 / MAX706) with flash-mode hold."""

    def __init__(
        self,
        kick_pin=None,
        kick_pin_id=None,
        flash_hold_pin=None,
        timeout_ms=1600,
        safe_margin_ratio=0.5,
        pulse_width_us=100,
        mock=False,
    ):
        if kick_pin is not None:
            self.kick_pin = kick_pin
        else:
            self.kick_pin = make_pin(kick_pin_id, MockPin.OUT, value=0, mock=mock)
        self.flash_hold_pin = flash_hold_pin
        self.timeout_ms = max(100, int(timeout_ms))
        self.safe_margin_ms = int(self.timeout_ms * float(safe_margin_ratio))
        self.pulse_width_us = max(10, int(pulse_width_us))

        self.kick_count = 0
        self.late_kick_warnings = 0
        self.last_kick_ms = ticks_ms()
        self._sw_flash_hold = False
        self._flash_hold_reason = None

    def is_flash_mode_active(self):
        """Return True if software flash-mode hold or hardware WDT-disable sense pin is active."""
        hw_hold = False
        if self.flash_hold_pin is not None:
            hw_hold = bool(self.flash_hold_pin.value())
        return bool(self._sw_flash_hold or hw_hold)

    def enter_flash_mode(self, reason="OTA_OR_SERIAL_FLASH"):
        """Hold watchdog kicking cleanly during firmware updates and expose status flag."""
        self._sw_flash_hold = True
        self._flash_hold_reason = str(reason)
        self.kick_pin.value(0)

    def exit_flash_mode(self):
        """Resume normal hardware watchdog feeding and immediately kick."""
        self._sw_flash_hold = False
        self._flash_hold_reason = None
        self.last_kick_ms = ticks_ms()
        return self.kick()

    def kick(self):
        """Emit deterministic DONE/WDI rising pulse. Returns False when held in flash mode."""
        if self.is_flash_mode_active():
            return False
        now = ticks_ms()
        elapsed = ticks_diff(now, self.last_kick_ms)
        if self.kick_count > 0 and elapsed > self.safe_margin_ms:
            self.late_kick_warnings += 1
        self.kick_pin.value(1)
        sleep_us(self.pulse_width_us)
        self.kick_pin.value(0)
        self.last_kick_ms = ticks_ms()
        self.kick_count += 1
        return True

    def status(self):
        flash_mode = self.is_flash_mode_active()
        elapsed = ticks_diff(ticks_ms(), self.last_kick_ms)
        return {
            "state": "BYPASSED_FLASH_MODE" if flash_mode else "ARMED",
            "flash_mode_active": flash_mode,
            "flash_hold_reason": self._flash_hold_reason,
            "timeout_ms": self.timeout_ms,
            "safe_margin_ms": self.safe_margin_ms,
            "ms_since_last_kick": elapsed,
            "kick_count": self.kick_count,
            "late_kick_warnings": self.late_kick_warnings,
        }


class RTCWatchdog:
    """Combined system reliability manager for Node-1 CR1220 RTC + Hardware WDT."""

    def __init__(self, rtc, wdt):
        self.rtc = rtc
        self.wdt = wdt

    def sync_from_ntp_epoch(self, ntp_epoch_s):
        """Write authoritative UTC epoch (e.g. from NTP) to CR1220 battery-backed RTC."""
        self.rtc.write_epoch(int(ntp_epoch_s))
        return self.rtc.read_iso()

    def kick(self):
        return self.wdt.kick()

    def status(self):
        bat_low = False
        rtc_iso = None
        rtc_ok = True
        try:
            bat_low = self.rtc.battery_low()
            rtc_iso = self.rtc.read_iso()
        except OSError:
            rtc_ok = False
        return {
            "rtc_ok": rtc_ok,
            "rtc_chip": self.rtc.chip,
            "rtc_iso": rtc_iso,
            "battery_low": bat_low,
            "wdt": self.wdt.status(),
        }
