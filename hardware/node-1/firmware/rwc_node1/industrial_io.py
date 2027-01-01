"""Industrial Field I/O Drivers for RWC Industrial Node-1.

Covers all three industrial field I/O subsystems:
  1. ``OptoDigitalInput`` (2x optocoupler-isolated DI, e.g. EL357N / LTV-357T):
     - Configurable ``active_low`` polarity (default True for NPN/pull-up optos)
     - Deterministic time-based software debounce with rising/falling edge counters
  2. ``ADS1115CurrentLoopAI`` (2x 4-20 mA AI via 16-bit I2C ADS1115 + 120 ohm 0.1% shunt):
     - Single-shot conversion with PGA +/-4.096 V (0.125 mV/LSB -> 1.042 uA/LSB on 120 ohm)
     - NAMUR NE43 industrial fault diagnostics:
         * ``OPEN_CIRCUIT`` (< 3.5 mA broken wire / unpowered transmitter)
         * ``UNDERRANGE_WARN`` (3.5 .. 3.8 mA)
         * ``OK`` (3.8 .. 20.2 mA)
         * ``OVERRANGE_WARN`` (20.2 .. 20.5 mA)
         * ``SATURATION_ALARM`` (> 20.5 mA short circuit / sensor rail fault)
         * ``ADC_FAULT`` (I2C error or conversion timeout)
  3. ``PhotoMOSDigitalOutput`` (2x PhotoMOS SSR DO, e.g. TLP172A / AQY212EH <= 100 mA @ 36V):
     - Safe-OFF default immediately on instantiation
     - Non-bypassable E-STOP latch forcing all DO outputs LOW instantaneously and blocking
       any re-energization until explicit ``reset_estop(confirm=True)`` (and physical E-STOP
       input clear if bound)
"""

import struct

from ._hal import MockPin, make_pin, sleep_ms, ticks_diff, ticks_ms

# ADS1115 register pointers & configuration constants
ADS1115_REG_CONVERSION = 0x00
ADS1115_REG_CONFIG = 0x01

# ADS1115 single-ended MUX bits [14:12]: AIN0=0b100, AIN1=0b101, AIN2=0b110, AIN3=0b111
ADS1115_MUX_SINGLE = (0x4000, 0x5000, 0x6000, 0x7000)

# PGA +/- 4.096 V (bits [11:9] = 0b001): 20 mA * 120 ohm = 2.400 V (ample headroom to 34.1 mA)
ADS1115_PGA_4096MV = 0x0200
ADS1115_FSR_4096_V = 4.096
ADS1115_MODE_SINGLE_SHOT = 0x0100
ADS1115_DR_128SPS = 0x0080
ADS1115_COMP_DISABLE = 0x0003
ADS1115_OS_START = 0x8000

# 4-20 mA industrial diagnostic thresholds (mA)
AI_OPEN_CIRCUIT_MA = 3.5
AI_UNDERRANGE_WARN_MA = 3.8
AI_OVERRANGE_WARN_MA = 20.2
AI_SATURATION_ALARM_MA = 20.5

# Diagnostic status codes
AI_STATUS_OK = "OK"
AI_STATUS_OPEN_CIRCUIT = "OPEN_CIRCUIT"
AI_STATUS_UNDERRANGE_WARN = "UNDERRANGE_WARN"
AI_STATUS_OVERRANGE_WARN = "OVERRANGE_WARN"
AI_STATUS_SATURATION_ALARM = "SATURATION_ALARM"
AI_STATUS_ADC_FAULT = "ADC_FAULT"

# PhotoMOS DO hardware electrical ratings (referenced in AI-KB redlines)
DO_MAX_CURRENT_MA = 100
DO_MAX_VOLTAGE_V = 36


class EstopLatchedError(RuntimeError):
    """Raised when code attempts to energize a DO channel while E-STOP is latched."""


class OptoDigitalInput:
    """Debounced opto-isolated digital input channel."""

    def __init__(self, name, pin=None, pin_id=None, active_low=True, debounce_ms=20, mock=False):
        self.name = str(name)
        self.active_low = bool(active_low)
        self.debounce_ms = max(0, int(debounce_ms))
        if pin is not None:
            self.pin = pin
        else:
            init_val = 1 if self.active_low else 0
            self.pin = make_pin(
                pin_id,
                MockPin.IN,
                pull=MockPin.PULL_UP if self.active_low else None,
                value=init_val,
                mock=mock,
            )
        raw_now = self._read_logical_raw()
        self._stable_state = raw_now
        self._pending_state = raw_now
        self._pending_since_ms = ticks_ms()
        self.rising_edges = 0
        self.falling_edges = 0

    def _read_logical_raw(self):
        v = 1 if self.pin.value() else 0
        return (v == 0) if self.active_low else (v == 1)

    def poll(self):
        """Sample input pin and update debounced logical state."""
        now = ticks_ms()
        raw = self._read_logical_raw()
        if raw != self._pending_state:
            self._pending_state = raw
            self._pending_since_ms = now
        elif raw != self._stable_state:
            if ticks_diff(now, self._pending_since_ms) >= self.debounce_ms:
                prev = self._stable_state
                self._stable_state = raw
                if (not prev) and raw:
                    self.rising_edges += 1
                elif prev and (not raw):
                    self.falling_edges += 1
        return self._stable_state

    @property
    def state(self):
        return self._stable_state

    def to_dict(self):
        return {
            "name": self.name,
            "active": self._stable_state,
            "rising_edges": self.rising_edges,
            "falling_edges": self.falling_edges,
        }


class MockADS1115Device:
    """In-memory ADS1115 I2C slave mock for deterministic 4-20 mA CI tests."""

    def __init__(self, shunt_ohm=120.0, fsr_v=ADS1115_FSR_4096_V):
        self.shunt_ohm = float(shunt_ohm)
        self.fsr_v = float(fsr_v)
        self._channel_ma = [4.0, 4.0, 4.0, 4.0]
        self._config_reg = 0x8583
        self._last_conv = 0
        self.inject_i2c_error = False

    def set_channel_ma(self, channel, current_ma):
        """Set simulated loop current (mA) on ADS1115 channel 0..3."""
        self._channel_ma[int(channel)] = float(current_ma)

    def set_channel_raw(self, channel, raw_counts):
        """Set simulated loop current indirectly from signed 16-bit ADC counts."""
        voltage_v = (float(raw_counts) * self.fsr_v) / 32768.0
        self._channel_ma[int(channel)] = (voltage_v / self.shunt_ohm) * 1000.0

    def writeto_mem(self, memaddr, buf):
        if self.inject_i2c_error:
            raise OSError("Simulated ADS1115 I2C bus error")
        if memaddr == ADS1115_REG_CONFIG and len(buf) >= 2:
            cfg = struct.unpack(">H", buf[:2])[0]
            mux_bits = (cfg >> 12) & 0x07
            ch = max(0, min(3, mux_bits - 4))
            voltage_v = (self._channel_ma[ch] / 1000.0) * self.shunt_ohm
            counts = int(round((voltage_v / self.fsr_v) * 32768.0))
            counts = max(-32768, min(32767, counts))
            self._last_conv = counts
            # Mark OS bit = 1 (conversion complete) immediately
            self._config_reg = cfg | ADS1115_OS_START

    def readfrom_mem(self, memaddr, nbytes):
        if self.inject_i2c_error:
            raise OSError("Simulated ADS1115 I2C bus error")
        if memaddr == ADS1115_REG_CONFIG:
            return struct.pack(">H", self._config_reg)[:nbytes]
        if memaddr == ADS1115_REG_CONVERSION:
            return struct.pack(">h", self._last_conv)[:nbytes]
        return b"\x00" * nbytes


class AIReading:
    """Structured reading from a 4-20 mA analog input channel."""

    def __init__(
        self,
        channel,
        raw_counts,
        voltage_v,
        current_ma,
        percent,
        scaled_value,
        status,
        fault,
    ):
        self.channel = int(channel)
        self.raw_counts = raw_counts
        self.voltage_v = voltage_v
        self.current_ma = current_ma
        self.percent = percent
        self.scaled_value = scaled_value
        self.status = status
        self.fault = bool(fault)

    def to_dict(self):
        return {
            "channel": self.channel,
            "raw_counts": self.raw_counts,
            "voltage_v": None if self.voltage_v is None else round(self.voltage_v, 5),
            "current_ma": None if self.current_ma is None else round(self.current_ma, 4),
            "percent": None if self.percent is None else round(self.percent, 2),
            "scaled_value": None if self.scaled_value is None else round(self.scaled_value, 4),
            "status": self.status,
            "fault": self.fault,
        }


def classify_current_loop_ma(current_ma):
    """Classify 4-20 mA reading into (status, is_fault) using NAMUR NE43-aligned bands."""
    ma = float(current_ma)
    if ma < AI_OPEN_CIRCUIT_MA:
        return AI_STATUS_OPEN_CIRCUIT, True
    if ma < AI_UNDERRANGE_WARN_MA:
        return AI_STATUS_UNDERRANGE_WARN, False
    if ma <= AI_OVERRANGE_WARN_MA:
        return AI_STATUS_OK, False
    if ma <= AI_SATURATION_ALARM_MA:
        return AI_STATUS_OVERRANGE_WARN, False
    return AI_STATUS_SATURATION_ALARM, True


class ADS1115CurrentLoopAI:
    """ADS1115 16-bit I2C ADC reader calibrated for 4-20 mA shunt inputs."""

    def __init__(
        self,
        i2c,
        addr=0x48,
        shunt_ohm=120.0,
        conversion_timeout_ms=30,
    ):
        self.i2c = i2c
        self.addr = int(addr)
        self.shunt_ohm = float(shunt_ohm)
        if self.shunt_ohm <= 0.0:
            raise ValueError("shunt_ohm must be positive")
        self.conversion_timeout_ms = int(conversion_timeout_ms)

    def read_raw(self, adc_channel):
        """Trigger single-shot ADS1115 conversion on AIN0..AIN3 and return signed 16-bit count."""
        ch = int(adc_channel)
        if ch < 0 or ch > 3:
            raise ValueError("ADS1115 channel must be in 0..3, got %d" % ch)
        cfg = (
            ADS1115_OS_START
            | ADS1115_MUX_SINGLE[ch]
            | ADS1115_PGA_4096MV
            | ADS1115_MODE_SINGLE_SHOT
            | ADS1115_DR_128SPS
            | ADS1115_COMP_DISABLE
        )
        self.i2c.writeto_mem(self.addr, ADS1115_REG_CONFIG, struct.pack(">H", cfg))

        deadline = ticks_ms() + self.conversion_timeout_ms
        while True:
            status_bytes = self.i2c.readfrom_mem(self.addr, ADS1115_REG_CONFIG, 2)
            status_word = struct.unpack(">H", status_bytes)[0]
            if status_word & ADS1115_OS_START:
                break
            if ticks_diff(deadline, ticks_ms()) <= 0:
                raise OSError("ADS1115 conversion timeout on channel %d" % ch)
            sleep_ms(1)

        raw_bytes = self.i2c.readfrom_mem(self.addr, ADS1115_REG_CONVERSION, 2)
        return struct.unpack(">h", raw_bytes)[0]

    def read_channel(self, adc_channel, scale_min=0.0, scale_max=100.0):
        """Read 4-20 mA channel with open-circuit (<3.5 mA) and saturation (>20.5 mA) faults."""
        try:
            raw = self.read_raw(adc_channel)
        except OSError:
            return AIReading(
                channel=adc_channel,
                raw_counts=None,
                voltage_v=None,
                current_ma=None,
                percent=None,
                scaled_value=None,
                status=AI_STATUS_ADC_FAULT,
                fault=True,
            )

        voltage_v = (float(raw) * ADS1115_FSR_4096_V) / 32768.0
        current_ma = (voltage_v / self.shunt_ohm) * 1000.0
        status, fault = classify_current_loop_ma(current_ma)

        # Normalized 0..100% across nominal 4..20 mA span (clamped for engineering scaling)
        frac = (current_ma - 4.0) / 16.0
        clamped = 0.0 if frac < 0.0 else (1.0 if frac > 1.0 else frac)
        scaled = float(scale_min) + clamped * (float(scale_max) - float(scale_min))

        return AIReading(
            channel=adc_channel,
            raw_counts=raw,
            voltage_v=voltage_v,
            current_ma=current_ma,
            percent=frac * 100.0,
            scaled_value=scaled,
            status=status,
            fault=fault,
        )


class PhotoMOSDigitalOutputBank:
    """Safe-off PhotoMOS DO driver bank with non-bypassable E-STOP latch."""

    def __init__(self, pins, active_high=True, estop_di=None):
        self.active_high = bool(active_high)
        self.estop_di = estop_di
        self._pins = list(pins)
        self._states = [False] * len(self._pins)
        self._estop_latched = False
        self._estop_reason = None
        self._estop_timestamp_ms = None
        # Hardware safety invariant: force ALL DO outputs OFF at boot/init
        self._force_all_off()

    def _write_hw(self, idx, on):
        level = 1 if (bool(on) == self.active_high) else 0
        self._pins[idx].value(level)
        self._states[idx] = bool(on)

    def _force_all_off(self):
        for idx in range(len(self._pins)):
            self._write_hw(idx, False)

    @property
    def estop_latched(self):
        return self._estop_latched

    @property
    def estop_reason(self):
        return self._estop_reason

    def check_hardware_estop(self):
        """Poll bound physical E-STOP digital input (if any) and latch immediately if active."""
        if self.estop_di is not None and self.estop_di.poll():
            if not self._estop_latched:
                self.trigger_estop("HARDWARE_ESTOP_DI_TRIGGERED")
            else:
                self._force_all_off()
            return True
        return self._estop_latched

    def trigger_estop(self, reason="SOFTWARE_ESTOP"):
        """Immediately force all PhotoMOS DO channels OFF and latch E-STOP."""
        self._force_all_off()
        self._estop_latched = True
        self._estop_reason = str(reason or "ESTOP")[:160]
        self._estop_timestamp_ms = ticks_ms()
        return True

    def reset_estop(self, confirm=False):
        """Clear E-STOP latch fail-closed (requires explicit ``confirm=True`` & clear HW DI)."""
        if confirm is not True:
            return False
        if self.estop_di is not None and self.estop_di.poll():
            # Physical E-STOP button/loop is still asserted: refuse reset!
            self._force_all_off()
            return False
        self._estop_latched = False
        self._estop_reason = None
        # Outputs remain safely OFF after reset until explicitly commanded
        self._force_all_off()
        return True

    def set_output(self, channel_index, enabled):
        """Drive PhotoMOS DO channel (0-indexed). Blocks energizing if E-STOP is latched."""
        idx = int(channel_index)
        if idx < 0 or idx >= len(self._pins):
            raise IndexError("DO channel index out of range: %d" % idx)
        self.check_hardware_estop()
        want_on = bool(enabled)
        if want_on and self._estop_latched:
            self._force_all_off()
            raise EstopLatchedError(
                "Refused DO%d ON: E-STOP latched (%s)" % (idx + 1, self._estop_reason)
            )
        self._write_hw(idx, want_on)
        return self._states[idx]

    def get_states(self):
        return list(self._states)

    def to_dict(self):
        return {
            "channels": [{"channel": i + 1, "on": s} for i, s in enumerate(self._states)],
            "estop_latched": self._estop_latched,
            "estop_reason": self._estop_reason,
            "max_current_ma": DO_MAX_CURRENT_MA,
            "max_voltage_v": DO_MAX_VOLTAGE_V,
        }


class IndustrialIO:
    """Unified Node-1 Industrial I/O facade (2x DI, 2x 4-20 mA AI, 2x PhotoMOS DO)."""

    def __init__(self, di_list, ai_reader, do_bank, ai_channels=(0, 1)):
        self.di = list(di_list)
        self.ai = ai_reader
        self.do = do_bank
        self.ai_channels = tuple(ai_channels)

    def read_di(self, index):
        return self.di[int(index)].poll()

    def read_ai(self, index, scale_min=0.0, scale_max=100.0):
        adc_ch = self.ai_channels[int(index)]
        return self.ai.read_channel(adc_ch, scale_min=scale_min, scale_max=scale_max)

    def set_do(self, index, enabled):
        return self.do.set_output(index, enabled)

    def trigger_estop(self, reason="ESTOP"):
        return self.do.trigger_estop(reason)

    def reset_estop(self, confirm=False):
        return self.do.reset_estop(confirm=confirm)

    def snapshot(self):
        """Poll all DI/AI channels and return a clean JSON-serializable telemetry dict."""
        self.do.check_hardware_estop()
        di_data = []
        for d in self.di:
            d.poll()
            di_data.append(d.to_dict())
        ai_data = [self.ai.read_channel(ch).to_dict() for ch in self.ai_channels]
        return {
            "di": di_data,
            "ai": ai_data,
            "do": self.do.to_dict(),
        }
