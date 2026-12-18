# RWC-H1A 夹爪板 P1（Hand P1 Board，原理图版 `P1-draft-0.2`）

> **SCHEMATIC ONLY — KiCad 10.0.9 ERC PASS (0 errors, 0 warnings), 0 TBD-PINOUT; KiCad 10+ required; NO PCB layout, NO Gerber, NO PnP; DO NOT manufacture or energize.**

RWC-H1A 的 P1 平行夹爪控制板原理图（整机 **×2**，左右腕通用）。本板从腕口 B 面接收 `12 V / 5 V / BUS / ID / I²C`（`W40`，50 mm；不使用腕口 USB），提供 `DS28E07P+` 识别、`5 V → 3.33 V` 降压、`S6` 夹爪舵机接口（`W41`），以及 `NAU7802SGI` 24 位称重 ADC（I²C `0x2A`）接 **2 kg** 平行梁称重传感器（`W42`）。

> **关键说明**：`J3`（`W42`）所接称重传感器**必须为 2 kg 量程**（约 `19.6 N`），不可降为 1 kg（夹爪硬指尖上限 `20 N` / 软指尖 `8 N`）。本板**不含外部 NTC 热敏电阻**，`grip_temp_max = 70 °C` 保护由固件读取 `S6` 舵机内部寄存器 `0x3F` 实现。

## 文件清单

- `hand-p1-board.kicad_pro` / `hand-p1-board.kicad_sch` / `sym-lib-table`：KiCad 10 单页 A2（`594 × 420 mm`）原理图（`version 20260306` / `generator_version 10.0`），已通过真实 `kicad-cli 10.0.9` ERC（`0 errors, 0 warnings`）。
- [`lib/RWC_Hand_P1.kicad_sym`](lib/RWC_Hand_P1.kicad_sym) 与 [`lib/README.md`](lib/README.md)：8 个工程本地符号（`0` 个 `TBD-PINOUT`），按 **CC BY-SA 4.0** 发布。
- `tools/{build_lib.py,build.py,draw_svg.py,verify_sch.py}`：纯 Python 标准库确定性生成与独立校验脚本（只读复用 `../core-board-h/tools/`）。
- `exports/{pinout.csv,netlist-draft.csv,bom-draft.csv,block-diagram.svg}`：导出引脚表（112 行）、网表（18 网）、草案 BOM（29 行：34 贴装 + 0 `DNP` = 34 件，未计入整机主 BOM）与方框图。
- [`设计说明.md`](设计说明.md)：接口映射、`NAU7802SGI` 真实 SOP-16 引脚与模拟前端、无外部 NTC 说明、BOM 缺口与器件核对清单。

## 重新生成与校验

```sh
python3 -B hardware/humanoid-a/electronics/hand-p1-board/tools/build.py
python3 -B hardware/humanoid-a/electronics/hand-p1-board/tools/verify_sch.py
python3 -B hardware/humanoid-a/electronics/verify_all.py --erc --erc-boards hand-p1-board
```

## 许可证

- 本目录 `.kicad_sch`、脚本、导出文件与文档按 **CERN-OHL-W-2.0** 发布。
- `lib/RWC_Hand_P1.kicad_sym` 含派生自 KiCad 符号库的符号，整文件按 **CC BY-SA 4.0** 发布；详见 [`lib/README.md`](lib/README.md) 与仓库根目录 [`LICENSING.md`](../../../../LICENSING.md)。
