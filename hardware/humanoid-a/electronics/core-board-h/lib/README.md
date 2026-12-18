# RWC_Core_H 符号库与本地封装：来源与许可证

> **Summary.** `RWC_Core_H.kicad_sym` holds the 16 project-local schematic symbols actually used by the RWC-H1A Core Board H (`0 TBD-PINOUT`, KiCad `10.0.9` ERC `0 errors / 0 warnings`). Because four symbols (`74LVC1G74`, `MAX809S`, `+12V`, `SMF15A`) are copied or derived from symbols originating in the KiCad 10 symbol libraries (via `hardware/core-board/`), `RWC_Core_H.kicad_sym` is licensed under **CC BY-SA 4.0**. The original 2-EP footprint `RWC_Core_H.pretty/Texas_RGE0024_TPS25982_VQFN-24-2EP_4x4mm.kicad_mod` is written from scratch from TI `SLVSEI3D` and is licensed under **CERN-OHL-W-2.0**.

## 符号清单与核对状态（`0 TBD-PINOUT`）

| 符号 | `pin_verified` | 来源 / 原厂数据手册 | 封装 | 说明 |
|---|---|---|---|---|
| `74LVC1G74` | `verified-core-board-lib` | 复制自 `hardware/core-board/lib/RWC_Core.kicad_sym`（KiCad 10 `74xGxx:74AUC1G74`） | `Package_SO:VSSOP-8_2.3x2mm_P0.5mm` | 未改动图形与引脚 |
| `MAX809S` | `verified-core-board-lib` | 复制自 `hardware/core-board/lib/RWC_Core.kicad_sym`（KiCad 10 `Power_Supervisor:LM809`） | `Package_TO_SOT_SMD:SOT-23` | 未改动图形与引脚 |
| `+12V` | `verified-core-board-lib` | 改自 `hardware/core-board/core-board.kicad_sch` 内嵌 `power:+5V` | — | 全局电源符号 `+12V` |
| `SMF15A` | `verified-datasheet` | 改自内嵌 `Diode:SMF5V0A`；按 **Vishay Doc 85881** 核对 | `Diode_SMD:D_SOD-123F` | `1=K, 2=A`；`V_RWM=15 V, V_BR=16.7–18.5 V, V_C=24.4 V` |
| `SN74LVC1G126` | `verified-datasheet` | `tools/build_lib.py` 按 **TI `SCES224`** 逐脚生成 | `Package_TO_SOT_SMD:SOT-23-5` | `SN74LVC1G126DBVR`：`1=OE, 2=A, 3=GND, 4=Y, 5=VCC` |
| `TPS2557DRB` | `verified-datasheet` | `tools/build_lib.py` 按 **TI `SLVS931`** 逐脚生成 | `Package_SON:VSON-8-1EP_3x3mm_P0.65mm_EP1.65x2.4mm_ThermalVias` | `TPS2557DRBR`：完整 8 脚 + `9=PAD(GND)`；`R_ILIM = 82.5 kΩ` 1% |
| `TPS25982` | `verified-datasheet` | `tools/build_lib.py` 按 **TI `SLVSEI3D`** 逐脚生成 | `RWC_Core_H:Texas_RGE0024_TPS25982_VQFN-24-2EP_4x4mm` | `TPS259824LNRGER`：完整 24 脚 + **双隔离散热焊盘**（Pad 25=`IN`，Pad 26=`GND`）；固定 `16.9 V` OVLO，锁存断路，`13=PG` |
| `TS3USB221DRC` | `verified-datasheet` | `tools/build_lib.py` 按 **TI `SCDS220`** 逐脚生成 | `Package_SON:Texas_DRC0010J_ThermalVias` | `TS3USB221DRCR`：完整 10 脚 + `11=EPAD(GND)` |
| `USB2514B` | `verified-datasheet` | `tools/build_lib.py` 按 **Microchip `DS00001692C`** 逐脚生成（并与 KiCad 10 `USB2514B_Bi` 核对） | `Package_DFN_QFN:QFN-36-1EP_6x6mm_P0.5mm_EP3.7x3.7mm` | `USB2514B-AEZC`：完整 36 脚 + `37=VSS_EP(GND)` |
| `Crystal_24MHz_GND24` | `verified-datasheet` | `tools/build_lib.py` 按 **Abracon `ABM8`** 核对生成 | `Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm` | `ABM8-24.000MHZ-B2-T`：`1=X1, 3=X2, 2/4=GND`，`C_L=18 pF` |
| `Conn_01x02` | `generic-connector-draft` | `tools/build_lib.py` 自建通用符号 | `Connector_AMASS:AMASS_XT30U-M_1x02_P5.0mm_Vertical` | `XT30` 电源入口（`J1`/`J6`） |
| `Conn_01x03_MountingPin` | `generic-connector-draft` | 同上 | `Connector_JST:JST_GH_BM03B-GHS-TBT_1x03-1MP_P1.25mm_Vertical` | `GH1.25-3P` 含 `MP` 焊耳接地（`J3`/`J7`） |
| `Conn_01x04_MountingPin` | `generic-connector-draft` | 同上 | `Connector_JST:JST_GH_BM04B-GHS-TBT_1x04-1MP_P1.25mm_Vertical` | `GH1.25-4P` 含 `MP` 焊耳接地（`J2`/`J4`） |
| `Conn_01x06_MountingPin` | `generic-connector-draft` | 同上 | `Connector_JST:JST_GH_BM06B-GHS-TBT_1x06-1MP_P1.25mm_Vertical` | `GH1.25-6P` 含 `MP` 焊耳接地（`J8`） |
| `Conn_02x03` | `generic-connector-draft` | 同上 | `Connector_Molex:Molex_Mini-Fit_Jr_5566-06A2_2x03_P4.20mm_Vertical` | Mini-Fit Jr. 6P 端口电源（`J10A–J13A`；`PR-001` 第 3.1 节线序草案） |
| `Conn_01x10_MountingPin` | `generic-connector-draft` | 同上 | `Connector_JST:JST_GH_BM10B-GHS-TBT_1x10-1MP_P1.25mm_Vertical` | GH1.25-10P 端口信号含 `MP` 焊耳接地（`J10B–J13B`；线序草案） |

其余标准符号由 `tools/build.py` 只读提取自 `hardware/core-board/*.kicad_sch` 的内嵌 `lib_symbols`。

## 项目本地封装（`RWC_Core_H.pretty/`）

- `Texas_RGE0024_TPS25982_VQFN-24-2EP_4x4mm.kicad_mod`：TI `SLVSEI3D` 规定 `TPS25982` `RGE0024` 封装底部有**两块电气隔离的散热焊盘**（Thermal Pad 1 = `IN` 对应焊盘 `25`，Thermal Pad 2 = `GND` 对应焊盘 `26`）。KiCad 10 标准库仅提供单散热焊盘 `Texas_RGE0024H_VQFN-24-1EP`，若直接套用会造成 `+12V` 与 `GND` 短路，故本工程按 `SLVSEI3D` 新建 2-EP 封装并在 `fp-lib-table` 中登记。PCB 布线前仍须对照 TI `SLVSEI3D` 机械图复核精确铜皮、阻焊桥与钢网开窗尺寸。

## 许可证

- KiCad 符号库原作者为 KiCad Libraries 贡献者（<https://gitlab.com/kicad/libraries/kicad-symbols>），采用 **CC BY-SA 4.0**（<https://creativecommons.org/licenses/by-sa/4.0/legalcode>）并附带设计文件例外（<https://www.kicad.org/libraries/license/>）。原作者不对这些符号提供担保。
- 因此 `RWC_Core_H.kicad_sym` 整文件按 **CC BY-SA 4.0** 发布，已在仓库根目录 [`LICENSING.md`](../../../../../LICENSING.md) 登记。
- 本目录中的 `.kicad_sch`（适用上述设计文件例外）、原创 `RWC_Core_H.pretty/*.kicad_mod`、生成/校验脚本、导出文件与文档按 **CERN-OHL-W-2.0** 发布。
