"""AUTO-GENERATED RWC Industrial Node-1 Board Pin & Hardware Map.

DO NOT EDIT MANUALLY.
Regenerate from ``hardware/node-1/specs/pinmap_and_bom.json`` via:
    python3 hardware/node-1/firmware/sync_board_pins.py
"""

SPEC_SCHEMA = 'rwc.industrial_node_spec.v1'
SPEC_SHA256 = 'acb058c412d7c0c54dad5ded99082d10dfb8b95e16201fe20a4df63c82a52aba'
NODE_ID = 'RWC-NODE-1'
BOARD_REVISION = 'Rev A (Clean-Room Open Hardware Baseline)'
VERIFICATION_STATE = 'DESIGN_SPEC_AWAITING_REV_A_SILICON'
MCU_PART = 'ESP32-S31'
MCU_SIP_ORDERABLE = 'ESP32-S31NRV16'
DATASHEET_PIN_CONFIDENCE = 'PRELIMINARY_VERIFY_BEFORE_TAPE_OUT'

# --- Mechanical & PCB Dimensions ---
PCB_WIDTH_MM = 100.0
PCB_HEIGHT_MM = 76.0
PCB_THICKNESS_MM = 1.6
MOUNTING_HOLES = (('H1', 4.5, 4.5, 3.2), ('H2', 95.5, 4.5, 3.2), ('H3', 4.5, 71.5, 3.2), ('H4', 95.5, 71.5, 3.2))

# --- Edge Connector Coordinates: designator -> (edge, x_mm, y_mm, layer) ---
EDGE_CONNECTORS = {
    'J_BUS': ('north', 56.2, 76.0, 'Top'),
    'J_ETH': ('north', 75.0, 76.0, 'Top'),
    'J_IO': ('north', 37.4, 76.0, 'Top'),
    'J_PWR': ('north', 17.5, 76.0, 'Top'),
    'J_SIM': ('north', 37.4, 76.0, 'Bottom'),
    'J_SMA1': ('south', 14.0, 0.0, 'Edge'),
    'J_SMA2': ('south', 61.5, 0.0, 'Edge'),
    'J_SMA3': ('south', 74.0, 0.0, 'Edge'),
    'J_SMA4': ('south', 86.5, 0.0, 'Edge'),
    'J_TF': ('north', 56.2, 76.0, 'Bottom'),
    'J_USBA': ('north', 88.6, 76.0, 'Top'),
    'J_USBC': ('south', 27.5, 0.0, 'Top'),
    'LED_1': ('south', 47.0, 0.0, 'Top'),
    'LED_2': ('south', 50.0, 0.0, 'Top'),
    'LED_3': ('south', 53.0, 0.0, 'Top'),
    'LED_PWR': ('south', 44.0, 0.0, 'Top'),
    'SW_RELOAD': ('south', 37.5, 0.0, 'Top'),
}

# --- Power Rails: rail -> (voltage_v, max_current_a, bulk_capacitance_uf) ---
POWER_RAILS = {
    'VBAT_3V8': (3.8, 3.0, 670),
    'VBUS_5V0': (5.0, 2.5, 144),
    'VDD_3V3': (3.3, 1.5, 66),
}

# --- Reserved, Unbonded & Strapping GPIOs (DO NOT REPURPOSE IN USER CODE) ---
UNBONDED_GPIOS = (29, 41)
STRAPPING_GPIOS = (36, 37, 60, 61)
DEBUG_RESERVED_GPIOS = (33, 34)

# --- Canonical ESP32-S31 GPIO Assignments (100% synced with pinmap_and_bom.json) ---
DI1_IN = 0  # industrial_io
DI2_IN = 1  # industrial_io
DO1_OUT = 2  # industrial_io
DO2_OUT = 3  # industrial_io
LTE_PWRKEY = 4  # cellular_4g
LTE_RST_N = 5  # cellular_4g
LTE_NET_STAT = 6  # cellular_4g
SIM_SEL = 7  # cellular_4g
USB_HOST_EN = 8  # usb_hub
ETH_RMII_REF_CLK = 9  # ethernet
ETH_RMII_TX_EN = 10  # ethernet
ETH_RMII_TXD0 = 11  # ethernet
ETH_RMII_TXD1 = 12  # ethernet
ETH_RMII_CRS_DV = 13  # ethernet
ETH_RMII_RXD0 = 14  # ethernet
ETH_RMII_RXD1 = 15  # ethernet
ETH_MDC = 16  # ethernet
ETH_MDIO = 17  # ethernet
ETH_PHY_RST_N = 18  # ethernet
ETH_PHY_INT_N = 19  # ethernet
SD_CLK = 20  # storage_sdmmc
SD_CMD = 21  # storage_sdmmc
SD_D0 = 22  # storage_sdmmc
SD_D1 = 23  # storage_sdmmc
SD_D2 = 24  # storage_sdmmc
SD_D3 = 25  # storage_sdmmc
SD_CD_N = 26  # storage_sdmmc
CAN_TX = 27  # can_fd
CAN_RX = 28  # can_fd
CAN_STB = 30  # can_fd
I2C0_SDA = 31  # i2c_bus
I2C0_SCL = 32  # i2c_bus
USB_JTAG_DM = 33  # debug_reserved
USB_JTAG_DP = 34  # debug_reserved
LED3_FAULT = 35  # local_ui
STRAP_VDD_SPI = 36  # strapping_reserved [STRAPPING]
STRAP_JTAG_SEL = 37  # strapping_reserved [STRAPPING]
RS485_1_TX = 38  # rs485_1
RS485_1_RX = 39  # rs485_1
RS485_1_DE = 40  # rs485_1
RS485_2_TX = 42  # rs485_2
RS485_2_RX = 43  # rs485_2
RS485_2_DE = 44  # rs485_2
RS232_TX = 45  # rs232
RS232_RX = 46  # rs232
MPCIE_UART_TX = 47  # minipcie
MPCIE_UART_RX = 48  # minipcie
SIM_DETECT_N = 49  # cellular_4g
MPCIE_PERST_N = 50  # minipcie
MPCIE_WAKE_N = 51  # minipcie
MPCIE_W_DISABLE_N = 52  # minipcie
RTC_INT_N = 53  # rtc_wdt
WDT_DONE = 54  # rtc_wdt
BTN_RELOAD_N = 55  # local_ui
LED1_NET = 56  # local_ui
LED2_CLOUD = 57  # local_ui
UART0_TXD = 58  # console_usb
UART0_RXD = 59  # console_usb
STRAP_BOOT0 = 60  # strapping_reserved [STRAPPING]
STRAP_BOOT1_FLASH = 61  # console_usb [STRAPPING]

# --- Semantic Driver Aliases ---
DI_1 = DI1_IN
DI_2 = DI2_IN
DO_1 = DO1_OUT
DO_2 = DO2_OUT
I2C_SDA = I2C0_SDA
I2C_SCL = I2C0_SCL
MINIPCIE_UART_TX = MPCIE_UART_TX
MINIPCIE_UART_RX = MPCIE_UART_RX
WDT_KICK = WDT_DONE
RELOAD_BTN = BTN_RELOAD_N

# --- Peripheral I2C Addresses, Shunt, Watchdog & SIM Polarity ---
ADS1115_I2C_ADDR = 0x48
AI_SHUNT_OHM = 120.0
ADS1115_CH_AI1 = 0
ADS1115_CH_AI2 = 1
ADS1115_CH_VIN_DIV16 = 2
ADS1115_CH_V3V8_DIV2 = 3
RTC_CHIP = 'RX8025T'
RTC_I2C_ADDR = 0x32
WDT_CHIP = 'TPL5010DDCR'
WDT_TIMEOUT_MS = 30000
WDT_SAFE_KICK_MAX_MS = 15000
WDT_DISABLE_JUMPER = 'JP_WDT_DIS'
SIM_SEL_NANO_LEVEL = 0
SIM_SEL_ESIM_LEVEL = 1

# --- UART Peripheral IDs (ML307C LTE connects via CH334R USB Hub Port 2 CDC-ACM) ---
UART_ID_CONSOLE = 0
UART_ID_RS485_1 = 1
UART_ID_RS485_2 = 2
UART_ID_RS232 = 3
UART_ID_MINIPCIE = 4

# --- Machine-Readable Lookup Tables ---
GPIO_BY_SIGNAL = {
    'DI1_IN': 0,
    'DI2_IN': 1,
    'DO1_OUT': 2,
    'DO2_OUT': 3,
    'LTE_PWRKEY': 4,
    'LTE_RST_N': 5,
    'LTE_NET_STAT': 6,
    'SIM_SEL': 7,
    'USB_HOST_EN': 8,
    'ETH_RMII_REF_CLK': 9,
    'ETH_RMII_TX_EN': 10,
    'ETH_RMII_TXD0': 11,
    'ETH_RMII_TXD1': 12,
    'ETH_RMII_CRS_DV': 13,
    'ETH_RMII_RXD0': 14,
    'ETH_RMII_RXD1': 15,
    'ETH_MDC': 16,
    'ETH_MDIO': 17,
    'ETH_PHY_RST_N': 18,
    'ETH_PHY_INT_N': 19,
    'SD_CLK': 20,
    'SD_CMD': 21,
    'SD_D0': 22,
    'SD_D1': 23,
    'SD_D2': 24,
    'SD_D3': 25,
    'SD_CD_N': 26,
    'CAN_TX': 27,
    'CAN_RX': 28,
    'CAN_STB': 30,
    'I2C0_SDA': 31,
    'I2C0_SCL': 32,
    'USB_JTAG_DM': 33,
    'USB_JTAG_DP': 34,
    'LED3_FAULT': 35,
    'STRAP_VDD_SPI': 36,
    'STRAP_JTAG_SEL': 37,
    'RS485_1_TX': 38,
    'RS485_1_RX': 39,
    'RS485_1_DE': 40,
    'RS485_2_TX': 42,
    'RS485_2_RX': 43,
    'RS485_2_DE': 44,
    'RS232_TX': 45,
    'RS232_RX': 46,
    'MPCIE_UART_TX': 47,
    'MPCIE_UART_RX': 48,
    'SIM_DETECT_N': 49,
    'MPCIE_PERST_N': 50,
    'MPCIE_WAKE_N': 51,
    'MPCIE_W_DISABLE_N': 52,
    'RTC_INT_N': 53,
    'WDT_DONE': 54,
    'BTN_RELOAD_N': 55,
    'LED1_NET': 56,
    'LED2_CLOUD': 57,
    'UART0_TXD': 58,
    'UART0_RXD': 59,
    'STRAP_BOOT0': 60,
    'STRAP_BOOT1_FLASH': 61,
}

SIGNAL_BY_GPIO = {
    0: 'DI1_IN',
    1: 'DI2_IN',
    2: 'DO1_OUT',
    3: 'DO2_OUT',
    4: 'LTE_PWRKEY',
    5: 'LTE_RST_N',
    6: 'LTE_NET_STAT',
    7: 'SIM_SEL',
    8: 'USB_HOST_EN',
    9: 'ETH_RMII_REF_CLK',
    10: 'ETH_RMII_TX_EN',
    11: 'ETH_RMII_TXD0',
    12: 'ETH_RMII_TXD1',
    13: 'ETH_RMII_CRS_DV',
    14: 'ETH_RMII_RXD0',
    15: 'ETH_RMII_RXD1',
    16: 'ETH_MDC',
    17: 'ETH_MDIO',
    18: 'ETH_PHY_RST_N',
    19: 'ETH_PHY_INT_N',
    20: 'SD_CLK',
    21: 'SD_CMD',
    22: 'SD_D0',
    23: 'SD_D1',
    24: 'SD_D2',
    25: 'SD_D3',
    26: 'SD_CD_N',
    27: 'CAN_TX',
    28: 'CAN_RX',
    30: 'CAN_STB',
    31: 'I2C0_SDA',
    32: 'I2C0_SCL',
    33: 'USB_JTAG_DM',
    34: 'USB_JTAG_DP',
    35: 'LED3_FAULT',
    36: 'STRAP_VDD_SPI',
    37: 'STRAP_JTAG_SEL',
    38: 'RS485_1_TX',
    39: 'RS485_1_RX',
    40: 'RS485_1_DE',
    42: 'RS485_2_TX',
    43: 'RS485_2_RX',
    44: 'RS485_2_DE',
    45: 'RS232_TX',
    46: 'RS232_RX',
    47: 'MPCIE_UART_TX',
    48: 'MPCIE_UART_RX',
    49: 'SIM_DETECT_N',
    50: 'MPCIE_PERST_N',
    51: 'MPCIE_WAKE_N',
    52: 'MPCIE_W_DISABLE_N',
    53: 'RTC_INT_N',
    54: 'WDT_DONE',
    55: 'BTN_RELOAD_N',
    56: 'LED1_NET',
    57: 'LED2_CLOUD',
    58: 'UART0_TXD',
    59: 'UART0_RXD',
    60: 'STRAP_BOOT0',
    61: 'STRAP_BOOT1_FLASH',
}


def is_protected_gpio(gpio_num):
    """Return True if GPIO is unbonded, strapping, or USB-JTAG debug reserved."""
    g = int(gpio_num)
    return g in UNBONDED_GPIOS or g in STRAPPING_GPIOS or g in DEBUG_RESERVED_GPIOS
