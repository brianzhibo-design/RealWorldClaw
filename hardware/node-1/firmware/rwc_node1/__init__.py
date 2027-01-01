"""RWC Industrial Node-1 MicroPython & CPython Mock-HAL Firmware Package.

Exported modules:
  - ``board_pins``: Auto-generated single-source-of-truth GPIO & peripheral map
  - ``rs485_modbus``: Dual-channel RS485 Modbus RTU master with DE/RE turnaround guard
  - ``canfd_twai``: CAN 2.0B / CAN-FD frame codec, actuator framing, and bus-off recovery
  - ``industrial_io``: Opto DI debounce, ADS1115 4-20 mA AI + faults, PhotoMOS DO + E-STOP latch
  - ``net_failover``: ETH -> Wi-Fi 6 -> ML307C LTE dual-SIM priority link failover FSM
  - ``rtc_wdt``: CR1220 battery-backed I2C RTC + TPL5010 hardware watchdog feeder
  - ``rwup_bridge``: Native RWC RWUP v1 edge telemetry publisher, HMAC signing & command gate
"""

from . import board_pins
from .canfd_twai import (
    CANBusOffError,
    CANError,
    CANFDTransceiver,
    CANFrame,
    MockTWAIBackend,
    decode_motor_cmd,
    decode_motor_feedback,
    encode_estop_broadcast,
    encode_motor_cmd,
    encode_motor_feedback,
)
from .industrial_io import (
    ADS1115CurrentLoopAI,
    AIReading,
    EstopLatchedError,
    IndustrialIO,
    MockADS1115Device,
    OptoDigitalInput,
    PhotoMOSDigitalOutputBank,
    classify_current_loop_ma,
)
from .net_failover import (
    LINK_ETH,
    LINK_LTE,
    LINK_NONE,
    LINK_WIFI,
    ML307CModem,
    NetFailoverManager,
    NetworkLinkAdapter,
    SIM_ESIM,
    SIM_NANO,
    parse_creg_registered,
    parse_csq_dbm,
)
from .rs485_modbus import (
    DualRS485Bus,
    ModbusCRCError,
    ModbusError,
    ModbusExceptionError,
    ModbusTimeoutError,
    RS485ModbusMaster,
    append_crc16,
    crc16_modbus,
    verify_crc16,
)
from .rtc_wdt import (
    BatteryBackedRTC,
    HardwareWatchdog,
    MockRTCDevice,
    RTCWatchdog,
    datetime_to_epoch,
    epoch_to_datetime,
)
from .rwup_bridge import (
    POLICY_AUTHORIZED_ACTUATE,
    POLICY_HUMAN_GATED,
    POLICY_READ_ONLY,
    PROVENANCE_DRY_RUN,
    PROVENANCE_LIVE,
    PROVENANCE_SIM,
    RWUPBridge,
    RWUPCommandResult,
    TelemetryRingBuffer,
    sign_rwup_request,
    verify_rwup_request,
)

__version__ = "0.1.0-revA"

__all__ = [
    "__version__",
    "board_pins",
    "RS485ModbusMaster",
    "DualRS485Bus",
    "ModbusError",
    "ModbusTimeoutError",
    "ModbusCRCError",
    "ModbusExceptionError",
    "crc16_modbus",
    "append_crc16",
    "verify_crc16",
    "CANFrame",
    "CANFDTransceiver",
    "MockTWAIBackend",
    "CANError",
    "CANBusOffError",
    "encode_motor_cmd",
    "decode_motor_cmd",
    "encode_motor_feedback",
    "decode_motor_feedback",
    "encode_estop_broadcast",
    "OptoDigitalInput",
    "ADS1115CurrentLoopAI",
    "MockADS1115Device",
    "AIReading",
    "PhotoMOSDigitalOutputBank",
    "EstopLatchedError",
    "IndustrialIO",
    "classify_current_loop_ma",
    "LINK_ETH",
    "LINK_WIFI",
    "LINK_LTE",
    "LINK_NONE",
    "SIM_ESIM",
    "SIM_NANO",
    "ML307CModem",
    "NetworkLinkAdapter",
    "NetFailoverManager",
    "parse_csq_dbm",
    "parse_creg_registered",
    "BatteryBackedRTC",
    "MockRTCDevice",
    "HardwareWatchdog",
    "RTCWatchdog",
    "datetime_to_epoch",
    "epoch_to_datetime",
    "RWUPBridge",
    "RWUPCommandResult",
    "TelemetryRingBuffer",
    "sign_rwup_request",
    "verify_rwup_request",
    "POLICY_READ_ONLY",
    "POLICY_HUMAN_GATED",
    "POLICY_AUTHORIZED_ACTUATE",
    "PROVENANCE_LIVE",
    "PROVENANCE_DRY_RUN",
    "PROVENANCE_SIM",
]
