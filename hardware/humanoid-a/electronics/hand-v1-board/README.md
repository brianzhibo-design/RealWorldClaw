# RWC-H1A V1 吸盘手控制板（Hand V1 Board，原理图版 `V1-draft-0.2`）

> **SCHEMATIC ONLY — KiCad 10.0.9 ERC PASS (0 errors, 0 warnings), 0 TBD-PINOUT; KiCad 10+ required; NO PCB layout, NO Gerber, NO PnP; DO NOT manufacture or energize.**

RWC-H1A 选配 V1 吸盘手的控制板原理图（选配 **×1**，属 `flags=0x0E` 智能模块）。本板从腕口 B 面接收 `12 V / 5 V / ID / I²C`（不使用 USB 与 `BUS_SERVO`），提供 `DS28E07P+` 识别、`5 V → 3.33 V` 降压、`STM32G030F6P6` 智能模块 MCU（主机 I²C1 从机 `0x40`，含 500 ms 看门狗）、12 V 370 隔膜真空泵与 12 V **常开（常态通大气）**二位三通电磁阀低边 `AO3400A` MOSFET 驱动（`SS34` 续流）、仅测泵电流的高边 `INA219`（私有 I²C2 `0x45`）、`XGZP6847A` 表压真空传感器、泵体 NTC 温度采集与 SWD 调试口。

> **重要未闭合项**：本版已按真实数据手册冻结全板原理图器件（`0 TBD-PINOUT`）并通过真实 KiCad `10.0.9` ERC；最小主机测试参考固件位于 [`software/humanoid-a/firmware/hand-v1/`](../../../../software/humanoid-a/firmware/hand-v1/README.md)（194 项主机检查通过，**尚未交叉编译或上真实 `STM32G030F6P6` 芯片验证**），且尚未开展 PCB 布线、线束补录（`cables.csv`）与硬件实测。

## 文件清单

- `hand-v1-board.kicad_pro` / `hand-v1-board.kicad_sch` / `sym-lib-table` / `fp-lib-table`：KiCad 10 单页 A2（`594 × 420 mm`）原理图（`version 20260306` / `generator_version 10.0`），已通过真实 `kicad-cli 10.0.9` ERC（`0 errors, 0 warnings`）。
- [`lib/RWC_Hand_V1.kicad_sym`](lib/RWC_Hand_V1.kicad_sym)、`lib/RWC_Hand_V1.pretty/` 与 [`lib/README.md`](lib/README.md)：12 个工程本地符号（`0` 个 `TBD-PINOUT`，按 **CC BY-SA 4.0** 发布）及原创 `XGZP6847A` DIP-6 封装（**CERN-OHL-W-2.0**）。
- `tools/{build_lib.py,build.py,draw_svg.py,verify_sch.py}`：纯 Python 标准库确定性生成与独立校验脚本（只读复用 `../core-board-h/tools/`）。
- `exports/{pinout.csv,netlist-draft.csv,bom-draft.csv,block-diagram.svg}`：导出引脚表（154 行）、网表（23 网）、草案 BOM（41 行：47 贴装 + 0 `DNP` = 47 件，未计入整机主 BOM）与方框图。
- [`设计说明.md`](设计说明.md)：接口映射、断电泄压失效安全拓扑、`STM32G030F6P6` / `XGZP6847A` / `AO3400A` / `SS34` 核对摘要与已知缺口。

## 重新生成与校验

```sh
python3 -B hardware/humanoid-a/electronics/hand-v1-board/tools/build.py
python3 -B hardware/humanoid-a/electronics/hand-v1-board/tools/verify_sch.py
python3 -B hardware/humanoid-a/electronics/verify_all.py --erc --erc-boards hand-v1-board
```

## 许可证

- 本目录 `.kicad_sch`、`lib/RWC_Hand_V1.pretty/`、脚本、导出文件与文档按 **CERN-OHL-W-2.0** 发布。
- `lib/RWC_Hand_V1.kicad_sym` 含派生自 KiCad 符号库的符号，整文件按 **CC BY-SA 4.0** 发布；详见 [`lib/README.md`](lib/README.md) 与仓库根目录 [`LICENSING.md`](../../../../LICENSING.md)。
