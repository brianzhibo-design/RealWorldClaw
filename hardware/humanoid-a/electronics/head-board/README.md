# RWC-H1A 头部板（Head Board，草案 `HD-draft-0.1`）

> **DRAFT — KiCad ERC NOT RUN; KiCad 10+ required; NO PCB layout, NO Gerber, NO PnP; DO NOT manufacture or energize.**

RWC-H1A 的头部板原理图最小草案（整机 **×1**），外形 `50 × 40 mm`（`F30` `4 × M2.5×6 PA` 固定于头内框背面 4 根立柱）。本板从颈口 B 面接收 `12 V / 5 V / USB / BUS / ID / I²C`（`W20`），提供 `DS28E07` 识别、`5 V → 3.33 V` 降压、`USB2514B` 四口 USB 集线器以及颈部舵机总线扇出。

> **重要架构说明**：对照 `bom/bom.md`、`bom/cables.csv`、`PR-001` 第 2.1 节与 `firmware/head-display/`，面部屏（微雪 `ESP32-S3-Touch-LCD-2.8`）与声卡（微雪 `USB TO AUDIO`）均为**外购成品 USB 模块**，**本 PCB 上不含自研 MCU、ST7789 显示驱动或音频编解码 IC**。此外，颈部舵机为 **`S7`（偏航，ID 7）与 `S8`（俯仰，ID 8）**（`S6` 为 P1 夹爪舵机）。

## 文件清单

- `head-board.kicad_pro` / `head-board.kicad_sch` / `sym-lib-table`：KiCad 10 单页 A2（`594 × 420 mm`）原理图（`version 20260306` / `generator_version 10.0`）。
- [`lib/RWC_Head_H.kicad_sym`](lib/RWC_Head_H.kicad_sym) 与 [`lib/README.md`](lib/README.md)：10 个工程本地符号（含 4 个 `TBD-PINOUT` / 4 实例），按 **CC BY-SA 4.0** 发布。
- `tools/{build_lib.py,build.py,draw_svg.py,verify_sch.py}`：纯 Python 标准库确定性生成与独立校验脚本（只读复用 `../core-board-h/tools/`）。
- `exports/{pinout.csv,netlist-draft.csv,bom-draft.csv,block-diagram.svg}`：导出引脚表（173 行）、网表（37 网）、草案 BOM（38 行：43 贴装 + 5 `DNP` = 48 件，未计入整机主 BOM）与方框图。
- [`设计说明.md`](设计说明.md)：接口映射、外置面部屏/声卡说明、遗留线束与 BOM 缺口、以及 `TBD-PINOUT` 清单。

## 重新生成与校验

```sh
python3 -B hardware/humanoid-a/electronics/head-board/tools/build.py
python3 -B hardware/humanoid-a/electronics/head-board/tools/verify_sch.py
```

## 许可证

- 本目录 `.kicad_sch`、脚本、导出文件与文档按 **CERN-OHL-W-2.0** 发布。
- `lib/RWC_Head_H.kicad_sym` 含派生自 KiCad 符号库的符号，整文件按 **CC BY-SA 4.0** 发布；详见 [`lib/README.md`](lib/README.md) 与仓库根目录 [`LICENSING.md`](../../../../LICENSING.md)。
