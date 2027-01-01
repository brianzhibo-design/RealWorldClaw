#!/usr/bin/env python3
"""Generate or verify ``rwc_node1/board_pins.py`` from ``specs/pinmap_and_bom.json``.

Guarantees ZERO drift between the canonical hardware specification and MicroPython
firmware pin definitions.

Usage:
  python3 hardware/node-1/firmware/sync_board_pins.py
  python3 hardware/node-1/firmware/sync_board_pins.py --check
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

FIRMWARE_DIR = Path(__file__).resolve().parent
NODE1_DIR = FIRMWARE_DIR.parent
DEFAULT_SPEC_PATH = NODE1_DIR / "specs" / "pinmap_and_bom.json"
DEFAULT_OUT_PATH = FIRMWARE_DIR / "rwc_node1" / "board_pins.py"

_HEX_ADDR_RE = re.compile(r"^0x[0-9a-fA-F]+$")
_SHUNT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:R|ohm)\b", re.IGNORECASE)
_WDT_TIMEOUT_RE = re.compile(r"~?(\d+(?:\.\d+)?)\s*s\s*timeout", re.IGNORECASE)
_UART_ID_RE = re.compile(r"\bUART(\d+)\b")


def _parse_i2c_addr(raw: str, default: int) -> int:
    s = str(raw or "").strip()
    if _HEX_ADDR_RE.match(s):
        return int(s, 16)
    return default


def _extract_hardware_params(spec: dict) -> dict:
    """Validate spec invariants and extract structured firmware constants."""
    gpio_map = spec.get("gpio_map")
    if not isinstance(gpio_map, list) or not gpio_map:
        raise ValueError("pinmap_and_bom.json missing non-empty gpio_map")

    mcu_primary = spec.get("mcu", {}).get("primary", {})
    unbonded = tuple(sorted(int(g) for g in mcu_primary.get("unbonded_gpios", ())))

    seen_gpios: dict[int, str] = {}
    seen_signals: dict[str, int] = {}
    strapping: list[int] = []
    debug_reserved: list[int] = []
    ordered_pins: list[tuple[str, int, str, bool]] = []

    for entry in gpio_map:
        gpio = int(entry["gpio"])
        sig = str(entry["signal"]).strip()
        subsystem = str(entry.get("subsystem", ""))
        is_strap = bool(entry.get("strapping", False))
        if gpio in unbonded:
            raise ValueError(f"Unbonded GPIO {gpio} assigned to signal {sig}")
        if gpio in seen_gpios:
            raise ValueError(f"GPIO conflict on GPIO{gpio}: {seen_gpios[gpio]} vs {sig}")
        if sig in seen_signals:
            raise ValueError(f"Duplicate signal name {sig} on GPIO{seen_signals[sig]} and GPIO{gpio}")
        seen_gpios[gpio] = sig
        seen_signals[sig] = gpio
        if is_strap:
            strapping.append(gpio)
        if subsystem == "debug_reserved":
            debug_reserved.append(gpio)
        ordered_pins.append((sig, gpio, subsystem, is_strap))

    # Extract I2C device addresses & shunt resistance
    ads_addr = 0x48
    ai_shunt_ohm = 120.0
    rtc_addr = 0x32
    rtc_chip = "RX8025T"
    for dev in spec.get("i2c_devices", ()):
        name = str(dev.get("device", "")).upper()
        if "ADS1115" in name:
            ads_addr = _parse_i2c_addr(dev.get("address_7bit", ""), 0x48)
            ch_txt = str(dev.get("channels", ""))
            m = _SHUNT_RE.search(ch_txt)
            if m:
                ai_shunt_ohm = float(m.group(1))
        elif "RX8025" in name:
            rtc_chip = "RX8025T"
            rtc_addr = _parse_i2c_addr(dev.get("address_7bit", ""), 0x32)
        elif "PCF8563" in name:
            rtc_chip = "PCF8563T"
            rtc_addr = _parse_i2c_addr(dev.get("address_7bit", ""), 0x51)

    # Extract watchdog chip & timeout from BOM
    wdt_chip = "TPL5010DDCR"
    wdt_timeout_ms = 30000
    for item in spec.get("bom", ()):
        if str(item.get("category", "")).lower() == "watchdog":
            wdt_chip = str(item.get("mpn") or item.get("comment") or wdt_chip)
            m = _WDT_TIMEOUT_RE.search(str(item.get("notes", "")))
            if m:
                wdt_timeout_ms = int(round(float(m.group(1)) * 1000.0))
            break

    # Extract SIM_SEL polarity & UART peripheral IDs from gpio_map notes
    sim_nano_level = 0
    sim_esim_level = 1
    uart_ids: dict[str, int] = {}
    uart_signal_to_const = {
        "UART0_TXD": "UART_ID_CONSOLE",
        "RS485_1_TX": "UART_ID_RS485_1",
        "RS485_2_TX": "UART_ID_RS485_2",
        "RS232_TX": "UART_ID_RS232",
        "MPCIE_UART_TX": "UART_ID_MINIPCIE",
    }
    for entry in gpio_map:
        sig_name = str(entry.get("signal", ""))
        notes_str = str(entry.get("notes", ""))
        if sig_name == "SIM_SEL":
            if "HIGH=PHYSICAL NANO-SIM" in notes_str.upper():
                sim_nano_level = 1
                sim_esim_level = 0
        if sig_name in uart_signal_to_const:
            m_uart = _UART_ID_RE.search(notes_str)
            if m_uart:
                uart_ids[uart_signal_to_const[sig_name]] = int(m_uart.group(1))

    pcb = spec.get("pcb", {})
    mounting_holes = tuple(
        (str(h["id"]), float(h["x_mm"]), float(h["y_mm"]), float(h["drill_mm"]))
        for h in pcb.get("mounting_holes", ())
    )
    edge_connectors = {
        str(c["designator"]): (
            str(c["edge"]),
            float(c["x_mm"]),
            float(c["y_mm"]),
            str(c["layer"]),
        )
        for c in spec.get("edge_connectors", ())
    }
    power_rails = {
        str(r["rail"]): (
            float(r["voltage_v"]),
            float(r["max_current_a"]),
            int(r["bulk_capacitance_uf"]),
        )
        for r in spec.get("power_architecture", {}).get("rails", ())
    }

    return {
        "schema": str(spec.get("schema", "")),
        "node_id": str(spec.get("node_id", "RWC-NODE-1")),
        "revision": str(spec.get("revision", "")),
        "verification_state": str(spec.get("verification_state", "DESIGN_SPEC_AWAITING_REV_A_SILICON")),
        "mcu_part": str(mcu_primary.get("part_number", "ESP32-S31")),
        "mcu_sip": str(mcu_primary.get("recommended_sip_orderable", "ESP32-S31NRV16")),
        "pin_confidence": str(
            spec.get("datasheet_pin_confidence_summary", {}).get(
                "overall_pin_status", "PRELIMINARY_VERIFY_BEFORE_TAPE_OUT"
            )
        ),
        "pcb_width_mm": float(pcb.get("width_mm", 100.0)),
        "pcb_height_mm": float(pcb.get("height_mm", 76.0)),
        "pcb_thickness_mm": float(pcb.get("thickness_mm", 1.6)),
        "mounting_holes": mounting_holes,
        "edge_connectors": edge_connectors,
        "power_rails": power_rails,
        "unbonded_gpios": unbonded,
        "strapping_gpios": tuple(sorted(strapping)),
        "debug_reserved_gpios": tuple(sorted(debug_reserved)),
        "ordered_pins": ordered_pins,
        "seen_signals": seen_signals,
        "seen_gpios": seen_gpios,
        "ads_addr": ads_addr,
        "ai_shunt_ohm": ai_shunt_ohm,
        "rtc_chip": rtc_chip,
        "rtc_addr": rtc_addr,
        "wdt_chip": wdt_chip,
        "wdt_timeout_ms": wdt_timeout_ms,
        "sim_nano_level": sim_nano_level,
        "sim_esim_level": sim_esim_level,
        "uart_ids": uart_ids,
    }


def render_board_pins(spec: dict, spec_sha256: str) -> str:
    """Render MicroPython-compatible ``rwc_node1/board_pins.py`` source text."""
    p = _extract_hardware_params(spec)
    sig = p["seen_signals"]

    lines: list[str] = [
        '"""AUTO-GENERATED RWC Industrial Node-1 Board Pin & Hardware Map.',
        "",
        "DO NOT EDIT MANUALLY.",
        "Regenerate from ``hardware/node-1/specs/pinmap_and_bom.json`` via:",
        "    python3 hardware/node-1/firmware/sync_board_pins.py",
        '"""',
        "",
        f"SPEC_SCHEMA = {p['schema']!r}",
        f"SPEC_SHA256 = {spec_sha256!r}",
        f"NODE_ID = {p['node_id']!r}",
        f"BOARD_REVISION = {p['revision']!r}",
        f"VERIFICATION_STATE = {p['verification_state']!r}",
        f"MCU_PART = {p['mcu_part']!r}",
        f"MCU_SIP_ORDERABLE = {p['mcu_sip']!r}",
        f"DATASHEET_PIN_CONFIDENCE = {p['pin_confidence']!r}",
        "",
        "# --- Mechanical & PCB Dimensions ---",
        f"PCB_WIDTH_MM = {p['pcb_width_mm']!r}",
        f"PCB_HEIGHT_MM = {p['pcb_height_mm']!r}",
        f"PCB_THICKNESS_MM = {p['pcb_thickness_mm']!r}",
        f"MOUNTING_HOLES = {p['mounting_holes']!r}",
        "",
        "# --- Edge Connector Coordinates: designator -> (edge, x_mm, y_mm, layer) ---",
        "EDGE_CONNECTORS = {",
    ]
    for des in sorted(p["edge_connectors"].keys()):
        lines.append(f"    {des!r}: {p['edge_connectors'][des]!r},")
    lines.extend(
        [
            "}",
            "",
            "# --- Power Rails: rail -> (voltage_v, max_current_a, bulk_capacitance_uf) ---",
            "POWER_RAILS = {",
        ]
    )
    for rail in sorted(p["power_rails"].keys()):
        lines.append(f"    {rail!r}: {p['power_rails'][rail]!r},")
    lines.extend(
        [
            "}",
            "",
            "# --- Reserved, Unbonded & Strapping GPIOs (DO NOT REPURPOSE IN USER CODE) ---",
            f"UNBONDED_GPIOS = {p['unbonded_gpios']!r}",
            f"STRAPPING_GPIOS = {p['strapping_gpios']!r}",
            f"DEBUG_RESERVED_GPIOS = {p['debug_reserved_gpios']!r}",
            "",
            "# --- Canonical ESP32-S31 GPIO Assignments (100% synced with pinmap_and_bom.json) ---",
        ]
    )

    for signal_name, gpio_num, subsystem, is_strap in p["ordered_pins"]:
        tag = f"  # {subsystem}" + (" [STRAPPING]" if is_strap else "")
        lines.append(f"{signal_name} = {gpio_num}{tag}")

    # Clean semantic aliases matching cookbook & driver APIs
    alias_pairs = [
        ("DI_1", "DI1_IN"),
        ("DI_2", "DI2_IN"),
        ("DO_1", "DO1_OUT"),
        ("DO_2", "DO2_OUT"),
        ("I2C_SDA", "I2C0_SDA"),
        ("I2C_SCL", "I2C0_SCL"),
        ("MINIPCIE_UART_TX", "MPCIE_UART_TX"),
        ("MINIPCIE_UART_RX", "MPCIE_UART_RX"),
        ("WDT_KICK", "WDT_DONE"),
        ("RELOAD_BTN", "BTN_RELOAD_N"),
    ]
    lines.extend(["", "# --- Semantic Driver Aliases ---"])
    for alias, target in alias_pairs:
        if target in sig:
            lines.append(f"{alias} = {target}")

    lines.extend(
        [
            "",
            "# --- Peripheral I2C Addresses, Shunt, Watchdog & SIM Polarity ---",
            f"ADS1115_I2C_ADDR = 0x{p['ads_addr']:02X}",
            f"AI_SHUNT_OHM = {p['ai_shunt_ohm']!r}",
            "ADS1115_CH_AI1 = 0",
            "ADS1115_CH_AI2 = 1",
            "ADS1115_CH_VIN_DIV16 = 2",
            "ADS1115_CH_V3V8_DIV2 = 3",
            f"RTC_CHIP = {p['rtc_chip']!r}",
            f"RTC_I2C_ADDR = 0x{p['rtc_addr']:02X}",
            f"WDT_CHIP = {p['wdt_chip']!r}",
            f"WDT_TIMEOUT_MS = {p['wdt_timeout_ms']!r}",
            f"WDT_SAFE_KICK_MAX_MS = {p['wdt_timeout_ms'] // 2!r}",
            "WDT_DISABLE_JUMPER = 'JP_WDT_DIS'",
            f"SIM_SEL_NANO_LEVEL = {p['sim_nano_level']!r}",
            f"SIM_SEL_ESIM_LEVEL = {p['sim_esim_level']!r}",
            "",
            "# --- UART Peripheral IDs (ML307C LTE connects via CH334R USB Hub Port 2 CDC-ACM) ---",
        ]
    )
    for const_name in ("UART_ID_CONSOLE", "UART_ID_RS485_1", "UART_ID_RS485_2", "UART_ID_RS232", "UART_ID_MINIPCIE"):
        if const_name in p["uart_ids"]:
            lines.append(f"{const_name} = {p['uart_ids'][const_name]!r}")
    lines.extend(
        [
            "",
            "# --- Machine-Readable Lookup Tables ---",
            "GPIO_BY_SIGNAL = {",
        ]
    )
    for signal_name, gpio_num, _subsystem, _is_strap in p["ordered_pins"]:
        lines.append(f"    {signal_name!r}: {gpio_num},")
    lines.extend(
        [
            "}",
            "",
            "SIGNAL_BY_GPIO = {",
        ]
    )
    for gpio_num in sorted(p["seen_gpios"].keys()):
        lines.append(f"    {gpio_num}: {p['seen_gpios'][gpio_num]!r},")
    lines.extend(
        [
            "}",
            "",
            "",
            "def is_protected_gpio(gpio_num):",
            '    """Return True if GPIO is unbonded, strapping, or USB-JTAG debug reserved."""',
            "    g = int(gpio_num)",
            "    return g in UNBONDED_GPIOS or g in STRAPPING_GPIOS or g in DEBUG_RESERVED_GPIOS",
            "",
        ]
    )
    return "\n".join(lines)


def sync_board_pins(
    spec_path: Path = DEFAULT_SPEC_PATH,
    out_path: Path = DEFAULT_OUT_PATH,
    check_only: bool = False,
) -> tuple[bool, str]:
    """Generate or verify ``board_pins.py`` against ``pinmap_and_bom.json``."""
    raw_bytes = Path(spec_path).read_bytes()
    spec_sha256 = hashlib.sha256(raw_bytes).hexdigest()
    spec = json.loads(raw_bytes.decode("utf-8"))
    rendered = render_board_pins(spec, spec_sha256)

    out_file = Path(out_path)
    if check_only:
        if not out_file.is_file():
            return False, f"Generated file missing: {out_file}"
        current = out_file.read_text(encoding="utf-8")
        if current != rendered:
            return False, f"Drift detected: {out_file} does not match {spec_path}"
        return True, f"OK: {out_file} is 100% synced with {spec_path} (sha256={spec_sha256[:12]})"

    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(rendered, encoding="utf-8")
    return True, f"Generated {out_file} ({len(spec['gpio_map'])} GPIOs, sha256={spec_sha256[:12]})"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sync Node-1 firmware board_pins.py from specs/pinmap_and_bom.json.")
    parser.add_argument("--spec", type=Path, default=DEFAULT_SPEC_PATH, help="Path to pinmap_and_bom.json")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT_PATH, help="Output path for board_pins.py")
    parser.add_argument("--check", action="store_true", help="Exit 0 iff board_pins.py matches spec; 1 on drift")
    args = parser.parse_args(argv)

    ok, msg = sync_board_pins(spec_path=args.spec, out_path=args.out, check_only=args.check)
    stream = sys.stdout if ok else sys.stderr
    print(msg, file=stream)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
