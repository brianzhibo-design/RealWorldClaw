# RWC-H1A V1 吸盘手控制板（Hand V1 Board，草案 `V1-draft-0.1`）

> **DRAFT — KiCad ERC NOT RUN; KiCad 10+ required; NO PCB layout, NO Gerber, NO PnP; DO NOT manufacture or energize.**

RWC-H1A 选配 V1 吸盘手的控制板原理图最小草案（选配 **×1**，属 `flags=0x0E` 智能模块）。本板从腕口 B 面接收 `12 V / 5 V / ID / I²C`（不使用 USB 与 `BUS_SERVO`），提供 `DS28E07` 识别、`5 V → 3.33 V` 降压、I²C 从机智能模块 MCU（`0x40`，含 500 ms 看门狗）、12 V 370 隔膜真空泵与 12 V **常开（常态通大气）**二位三通电磁阀低边 MOSFET 驱动、仅测泵电流的高边 `INA219`（私有 I²C `0x45`）、表压真空传感器接口、泵体 NTC 温度采集与 SWD 调试口。

> **重要未定项**：MCU、真空传感器、低边 MOSFET 与续流二极管具体型号在 `bom/bom.md` 中**尚未冻结**；**V1 智能模块 MCU 固件尚未入库**。

## 文件清单

- `hand-v1-board.kicad_pro` / `hand-v1-board.kicad_sch` / `sym-lib-table`：KiCad 10 单页 A2（`594 × 420 mm`）原理图（`version 20260306` / `generator_version 10.0`）。
- [`lib/RWC_Hand_V1.kicad_sym`](lib/RWC_Hand_V1.kicad_sym) 与 [`lib/README.md`](lib/README.md)：11 个工程本地符号（含 6 个 `TBD-PINOUT` / 8 实例），按 **CC BY-SA 4.0** 发布。
- `tools/{build_lib.py,build.py,draw_svg.py,verify_sch.py}`：纯 Python 标准库确定性生成与独立校验脚本（只读复用 `../core-board-h/tools/`）。
- `exports/{pinout.csv,netlist-draft.csv,bom-draft.csv,block-diagram.svg}`：导出引脚表（134 行）、网表（23 网）、草案 BOM（38 行：45 贴装 + 0 `DNP` = 45 件，未计入整机主 BOM）与方框图。
- [`设计说明.md`](设计说明.md)：接口映射、断电泄压失效安全拓扑、`INA219` 泵电流采样、线束/BOM 缺口与 `TBD-PINOUT` 清单。

## 重新生成与校验

```sh
python3 -B hardware/humanoid-a/electronics/hand-v1-board/tools/build.py
python3 -B hardware/humanoid-a/electronics/hand-v1-board/tools/verify_sch.py
```

## 许可证

- 本目录 `.kicad_sch`、脚本、导出文件与文档按 **CERN-OHL-W-2.0** 发布。
- `lib/RWC_Hand_V1.kicad_sym` 含派生自 KiCad 符号库的符号，整文件按 **CC BY-SA 4.0** 发布；详见 [`lib/README.md`](lib/README.md) 与仓库根目录 [`LICENSING.md`](../../../../LICENSING.md)。
