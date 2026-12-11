"""Part catalogue: symbol, footprint and ordering data (LCSC numbers checked 2026-12-09)."""
import os

from kicadlib import load_symbol

HERE = os.path.dirname(os.path.abspath(__file__))
CUSTOM_LIB = os.path.join(HERE, "..", "lib", "RWC_Core.kicad_sym")

# key: (lib, symbol, value, footprint, LCSC, MPN, manufacturer, description)
IC = {
    "ESP32": ("RF_Module", "ESP32-S3-WROOM-1", "ESP32-S3-WROOM-1-N16R8", "RF_Module:ESP32-S3-WROOM-1",
              "C2913202", "ESP32-S3-WROOM-1-N16R8", "Espressif", "Wi-Fi/BLE module, 16 MB flash, 8 MB octal PSRAM"),
    "TPS2553": ("RWC_Core", "TPS2553DBV", "TPS2553DBVR", "Package_TO_SOT_SMD:SOT-23-6",
                "C55266", "TPS2553DBVR", "Texas Instruments", "Power switch, R_ILIM current limit, active-high EN"),
    "INA219": ("Sensor_Energy", "INA219AxDCN", "INA219AIDCNR", "Package_TO_SOT_SMD:SOT-23-8",
               "C87469", "INA219AIDCNR", "Texas Instruments", "I2C current/voltage monitor"),
    "LVC1G97": ("74xGxx", "74LVC1G97", "SN74LVC1G97DCKR", "Package_TO_SOT_SMD:SOT-363_SC-70-6",
                "C30743", "SN74LVC1G97DCKR", "Texas Instruments", "Configurable gate, Schmitt inputs, 5.5 V tolerant"),
    "LVC1G74": ("RWC_Core", "74LVC1G74", "SN74LVC1G74DCUR", "Package_SO:VSSOP-8_2.3x2mm_P0.5mm",
                "C70285", "SN74LVC1G74DCUR", "Texas Instruments", "D flip-flop with preset/clear"),
    "LVC1G08": ("74xGxx", "74LVC1G08", "SN74LVC1G08DBVR", "Package_TO_SOT_SMD:SOT-23-5",
                "C7666", "SN74LVC1G08DBVR", "Texas Instruments", "2-input AND gate"),
    "CB3T": ("74xGxx", "74CB3T1G125", "SN74CB3T1G125DBVR", "Package_TO_SOT_SMD:SOT-23-5",
             "C134001", "SN74CB3T1G125DBVR", "Texas Instruments", "FET bus switch, 5 V tolerant, Ioff"),
    "LVC1G17": ("74xGxx", "74LVC1G17", "74LVC1G17W5-7", "Package_TO_SOT_SMD:SOT-23-5",
                "C151394", "74LVC1G17W5-7", "Diodes Inc", "Schmitt buffer, 5.5 V tolerant input"),
    "AHCT125": ("74xGxx", "74AHCT1G125", "SN74AHCT1G125DBVR", "Package_TO_SOT_SMD:SOT-23-5",
                "C7484", "SN74AHCT1G125DBVR", "Texas Instruments", "Buffer, TTL-level input, 5 V output"),
    "MAX809": ("RWC_Core", "MAX809S", "MAX809STRG", "Package_TO_SOT_SMD:SOT-23",
               "C9965", "MAX809STRG", "onsemi", "Supervisor 2.93 V, push-pull active-low, 140 ms"),
    "TCA9535": ("Interface_Expansion", "TCA9535PWR", "TCA9535PWR", "Package_SO:TSSOP-24_4.4x7.8mm_P0.65mm",
                "C130204", "TCA9535PWR", "Texas Instruments", "16-bit I2C I/O expander, no internal pull-ups"),
    "TCA9546": ("Interface_Expansion", "TCA9546APW", "TCA9546APWR", "Package_SO:TSSOP-16_4.4x5mm_P0.65mm",
                "C201653", "TCA9546APWR", "Texas Instruments", "4-channel I2C switch with reset, 5 V tolerant"),
    "TUSB320": ("Interface_USB", "TUSB320I", "TUSB320LAIRWBR", "Package_DFN_QFN:Texas_X2QFN-12_1.6x1.6mm_P0.4mm",
                "C132554", "TUSB320LAIRWBR", "Texas Instruments", "USB-C CC logic, UFP, I2C 0x47"),
    "TLV62569": ("Regulator_Switching", "TLV62569DBV", "TLV62569DBVR", "Package_TO_SOT_SMD:SOT-23-5",
                 "C141836", "TLV62569DBVR", "Texas Instruments", "2 A synchronous buck"),
    "USBLC6": ("Power_Protection", "USBLC6-2SC6", "USBLC6-2SC6", "Package_TO_SOT_SMD:SOT-23-6",
               "C7519", "USBLC6-2SC6", "STMicroelectronics", "USB data line ESD"),
    "2N7002": ("Transistor_FET", "2N7002", "2N7002", "Package_TO_SOT_SMD:SOT-23",
               "C8545", "2N7002", "JSCJ", "N-MOSFET 60 V"),
    "ESD5Z": ("Diode", "ESD5Zxx", "ESD5Z6.0T1G", "Diode_SMD:D_SOD-523",
              "C82323", "ESD5Z6.0T1G", "onsemi", "Unidirectional ESD, VRWM 6 V"),
    "TPD4E": ("Power_Protection", "TPD4E05U06DQA", "TPD4E05U06DQAR", "Package_SON:USON-10_2.5x1.0mm_P0.5mm",
              "C138714", "TPD4E05U06DQAR", "Texas Instruments", "4-ch unidirectional ESD, VRWM 5.5 V, 0.5 pF"),
    "SMF5": ("Diode", "SMF5V0A", "SMF5.0A", "Diode_SMD:D_SOD-123F",
             "C193402", "SMF5.0A", "MDD", "TVS 5 V unidirectional, 200 W"),
    "FUSE": ("Device", "Fuse", "4A", "Fuse:Fuse_1206_3216Metric",
             "C99540", "0437004.WR", "Littelfuse", "Fuse 4 A fast-acting 1206"),
    "L2U2": ("Device", "L", "2.2uH", "Inductor_SMD:L_Sunlord_SWPA4020S",
             "C83423", "SWPA4020S2R2MT", "Sunlord", "Power inductor 2.2 uH 4x4 mm"),
    "USBC": ("Connector", "USB_C_Receptacle_USB2.0_16P", "USB-C", "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12",
             "C165948", "TYPE-C-31-M-12", "HRO", "USB-C receptacle 16P, USB 2.0"),
    "GH8": ("Connector_Generic_MountingPin", "Conn_01x08_MountingPin", "GH 1.25 8P",
            "Connector_JST:JST_GH_SM08B-GHS-TB_1x08-1MP_P1.25mm_Horizontal",
            "C42376901", "SH-SM08B-GHS-TB(LF)(SN)", "SHOU HAN", "1.25 mm 8-pin wire-to-board, JST GH compatible"),
    "SW": ("Switch", "SW_Push", "TS-1187A", "Button_Switch_SMD:SW_Push_1P1T_XKB_TS-1187A",
           "C318884", "TS-1187A-B-A-B", "XKB", "Tactile switch 5.1x5.1 mm"),
    "LED": ("LED", "WS2812B-2020", "WS2812B-2020-V6", "LED_SMD:LED_WS2812B-2020_PLCC4_2.0x2.0mm",
            "C52917434", "WS2812B-2020-V6", "Worldsemi", "Addressable RGB LED 2020, WS2812B protocol"),
    "TP": ("Connector", "TestPoint", "TP", "TestPoint:TestPoint_Pad_D1.0mm", "", "none (bare PCB pad, not purchased)", "",
           "Test pad"),
    "HOLE": ("Mechanical", "MountingHole_Pad", "M2", "MountingHole:MountingHole_2.2mm_M2_Pad_Via", "",
             "none (plated hole, not purchased)", "",
             "Mounting hole, position TBD by product design"),
}

# resistor value -> (LCSC, MPN, footprint, tolerance/power text)
RES = {
    "0": ("C17168", "0402WGF0000TCE", "0402"),
    "22": ("C25092", "0402WGF220JTCE", "0402"),
    "100": ("C25076", "0402WGF1000TCE", "0402"),
    "1.0k": ("C11702", "0402WGF1001TCE", "0402"),
    "2.2k": ("C25879", "0402WGF2201TCE", "0402"),
    "4.7k": ("C25900", "0402WGF4701TCE", "0402"),
    "10k": ("C25744", "0402WGF1002TCE", "0402"),
    "22k": ("C25768", "0402WGF2202TCE", "0402"),
    "30.1k": ("C29402", "0402WGF3012TCE", "0402"),
    "100k": ("C25741", "0402WGF1003TCE", "0402"),
    "909k": ("C25799", "0402WGF9093TCE", "0402"),
    "50m": ("C713441", "ERJ-L06KF50MV", "0805"),
    "10m": ("C601097", "HoLR1206-1W-10mR-1%-75ppm", "1206"),
}
RES_MFR = {"50m": "Panasonic", "10m": "Milliohm"}

# capacitor value -> (LCSC, MPN, size, rating)
CAP = {
    "10n": ("C15195", "CL05B103KB5NNNC", "0402", "50V X7R"),
    "100n": ("C1525", "CL05B104KO5NNNC", "0402", "16V X7R"),
    "470n": ("C47339", "CL05A474KP5NNNC", "0402", "10V X5R"),
    "1u": ("C52923", "CL05A105KA5NQNC", "0402", "25V X5R"),
    "4.7u": ("C19666", "CL10A475KO8NNNC", "0603", "16V X5R"),
    "10u": ("C19702", "CL10A106KP8NNNC", "0603", "10V X5R"),
    "22u": ("C45783", "CL21A226MAQNNNE", "0805", "25V X5R"),
}

FP_R = {"0402": "Resistor_SMD:R_0402_1005Metric", "0805": "Resistor_SMD:R_0805_2012Metric",
        "1206": "Resistor_SMD:R_1206_3216Metric"}
FP_C = {"0402": "Capacitor_SMD:C_0402_1005Metric", "0603": "Capacitor_SMD:C_0603_1608Metric",
        "0805": "Capacitor_SMD:C_0805_2012Metric"}

_syms = {}


def sym(lib, name):
    key = (lib, name)
    if key not in _syms:
        _syms[key] = load_symbol(lib, name, CUSTOM_LIB if lib == "RWC_Core" else None)
    return _syms[key]


def ic(key):
    lib, name, value, fp, lcsc, mpn, mfr, desc = IC[key]
    props = {"LCSC": lcsc, "MPN": mpn, "Manufacturer": mfr, "Description": desc}
    if not lcsc:
        props = {"Description": desc}
    return sym(lib, name), value, fp, props


def res(value, note=""):
    lcsc, mpn, size = RES[value]
    shown = {"50m": "50m 1%", "10m": "10m 1%"}.get(value, value)
    if note:
        shown = shown + " " + note
    desc = "Resistor %s %s" % (value.replace("m", " mOhm") if value in ("50m", "10m") else value + " Ohm", size)
    props = {"LCSC": lcsc, "MPN": mpn, "Manufacturer": RES_MFR.get(value, "UNI-ROYAL"), "Description": desc}
    return sym("Device", "R"), shown, FP_R[size], props


def cap(value):
    lcsc, mpn, size, rating = CAP[value]
    props = {"LCSC": lcsc, "MPN": mpn, "Manufacturer": "Samsung", "Description": "MLCC %s %s %s" % (value, rating, size)}
    return sym("Device", "C"), value, FP_C[size], props


def power(name):
    return sym("power", name)
