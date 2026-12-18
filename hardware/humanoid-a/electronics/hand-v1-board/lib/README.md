# RWC_Hand_V1 符号库：来源与许可证

> **Summary.** `RWC_Hand_V1.kicad_sym` holds the 12 project-local schematic symbols actually used by the RWC-H1A Hand V1 Board (`V1-draft-0.2`, `0 TBD-PINOUT`, KiCad `10.0.9` ERC `0 errors, 0 warnings`). Because two of them (`+12V`, `SMF15A`) are derived from KiCad 10 symbol libraries (via `hardware/core-board/`), `RWC_Hand_V1.kicad_sym` is licensed under **CC BY-SA 4.0** instead of CERN-OHL-W-2.0. The original DIP-6 footprint in `RWC_Hand_V1.pretty/` is licensed under **CERN-OHL-W-2.0**. Schematic only — NO PCB layout, NO Gerber, NO PnP.

## 符号清单与核对状态

| 符号 | `pin_verified` | 来源 | 核对依据与封装 |
|---|---|---|---|
| `+12V` | `verified-core-board-lib` | 改自 `hardware/core-board/` 内嵌 `power:+5V` | V1 控制板 12 V 电源轨符号 |
| `SMF15A` | `verified-datasheet` | 改自 `hardware/core-board/` 内嵌 `Diode:SMF5V0A` | Vishay Doc `85881`（`VRWM=15 V`, `VC=24.4 V`），`Diode_SMD:D_SOD-123F` |
| `DS28E07` | `verified-datasheet` | 只读复制自 `port-boards-ab/lib/RWC_Port_AB.kicad_sym` | Maxim/ADI Doc `19-5788`（`DS28E07P+` TSOC-6：`1=GND, 2=IO, 3–6=NC`），`Package_SO_J-Lead:TSOC-6_3.76x3.94mm_P1.27mm` |
| `STM32G030F6Px` | `verified-datasheet` | 本目录 `tools/build_lib.py` 自建（对照 ST `DS12991` 与 KiCad 10 `STM32G030F6Px`） | ST `DS12991` TSSOP-20（`20/1=I2C1_SCL/SDA` 主机 `0x40`，`16/17=PA11/PA12 AF6 I2C2_SCL/SDA` 私有 `INA219`，`7=PA0 ADC_VAC`，`8=PA1 ADC_NTC`，`9/10=PA2/PA3 PUMP/VALVE_EN`，`18/19=SWDIO/SWCLK-BOOT0`），`Package_SO:TSSOP-20_4.4x6.5mm_P0.65mm` |
| `XGZP6847A` | `verified-datasheet` | 本目录 `tools/build_lib.py` 自建（对照 CFSensor `XGZP6847A` 手册） | CFSensor `XGZP6847A`（`-100..0 kPa`, `3.3 V`, DIP-6：`1=NC, 2/4=VDD, 3/6=GND, 5=OUT`），原创封装 `RWC_Hand_V1:CFSensor_XGZP6847A_DIP-6_P2.54mm`（布板前按来料复核排距/气嘴） |
| `AO3400A` | `verified-datasheet` | 本目录 `tools/build_lib.py` 自建（对照 Alpha & Omega 手册与 KiCad 10 `AO3400A`） | Alpha & Omega `AO3400A`（`30 V / 5.7 A / ≤33 mΩ @ 2.5 V`，SOT-23：`1=G, 2=S, 3=D`），`Package_TO_SOT_SMD:SOT-23` |
| `SS34` | `verified-datasheet` | 本目录 `tools/build_lib.py` 自建（对照 Vishay `88751`） | Vishay Doc `88751`（`40 V / 3 A` 肖特基，SMA：`1=K, 2=A`），`Diode_SMD:D_SMA` |
| `Conn_01x02` / `01x02_MountingPin` / `01x04_MountingPin` / `02x03` / `01x08_MountingPin` | `generic-connector-draft` | 本目录 `tools/build_lib.py` 自建通用符号 | KiCad 10 标准封装：`JST_PH_B2B-PH-K`、`JST_GH_BM02B/BM04B/BM08B-GHS-TBT`（带 `MP` 接地）、`Molex_Mini-Fit_Jr_5566-06A2_2x03_P4.20mm_Vertical` |

其余标准符号（`Device:R/C/L`、`Diode:SMF5V0A/ESD5Zxx`、`Regulator_Switching:TLV62569DBV`、`Sensor_Energy:INA219AxDCN`、`Connector:TestPoint`、`Mechanical:MountingHole_Pad`、`power:+3V3/+5V/GND/PWR_FLAG`）由 `tools/build.py` 只读提取自 `hardware/core-board/*.kicad_sch` 的内嵌 `lib_symbols`。

## 许可证

- KiCad 符号库原作者为 KiCad Libraries 贡献者（<https://gitlab.com/kicad/libraries/kicad-symbols>），采用 **CC BY-SA 4.0**（<https://creativecommons.org/licenses/by-sa/4.0/legalcode>）并附带设计文件例外（<https://www.kicad.org/libraries/license/>）。原作者不对这些符号提供担保。
- 因此 `RWC_Hand_V1.kicad_sym` 整文件按 **CC BY-SA 4.0** 发布。
- 本目录中的 `.kicad_sch`（适用上述设计文件例外）、`RWC_Hand_V1.pretty/`、生成/校验脚本、导出文件与文档按 **CERN-OHL-W-2.0** 发布，见仓库根目录 [`LICENSING.md`](../../../../../LICENSING.md)。
