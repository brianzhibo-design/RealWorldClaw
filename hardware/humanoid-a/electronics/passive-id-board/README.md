# RWC-H1A 无源识别小板（Passive ID Board，`T1` / `G1` 共用，原理图版 `PID-draft-0.2`）

> **UNFABRICATED PROTOTYPE — NOT YET BUILT**: 原理图已通过 KiCad `10.0.9` ERC（`0 errors, 0 warnings`, `0 TBD-PINOUT`）；本板同时作为 RWC-H1A **首个低风险 5 V 2 层确定性布线 PoC**（`passive-id-board.kicad_pcb`，全部 10 器件落位 + 9 网布通 + `kicad-cli 10.0.9 pcb drc --severity-all` = **`0 errors, 0 warnings, 0 unconnected`**），但**尚未生成 Gerber / 钻孔 / PnP 文件、未打样、未贴片、未上电实测**（其余 10/11 块 H1A 板仍保持零铜皮机械模板）。

RWC-H1A 选配 **T1 触控笔**（`tool-t1`，`0x1103`）与 **G1 通用腕座**（`tool-g1`，`0x1104`）共用的 `10 × 10 mm` 无源识别小板原理图（估重约 `0.4 g`，两款各按不同贴装变体生产并烧录各自 `DS28E07P+` 镜像）。默认基础贴装仅 3 件（`J1`、`U1`、`D1`）；`T1` 与 `G1` 专用选件默认均标 `DNP`。

> **供电与绝缘提示（`core.cpp` 实核）**：主控固件 `wrist_needs_12v()`（`core.cpp:77,985,1291,1417`）对 `class=6` 无源工具（`T1`/`G1`）及 `v12_max_ma == 0` 的腕口模块**保持腕口 `12 V` 断开（仅开启 `5 V`）**。作为硬件纵深防护，`T1`/`G1` 腕口插头内 B 面 `B2` 的 `12 V` 焊盘在组装时**仍建议保持悬空并可靠物理绝缘**，严禁接入本小板或金属件。

## 文件清单

- `passive-id-board.kicad_pro` / `passive-id-board.kicad_sch` / `sym-lib-table` / `fp-lib-table`：KiCad 10 单页 A3（`420 × 297 mm`）原理图（`version 20260306` / `generator_version 10.0`），已通过真实 `kicad-cli 10.0.9` ERC（`0 errors, 0 warnings`）。
- [`lib/RWC_Passive_ID.kicad_sym`](lib/RWC_Passive_ID.kicad_sym)、`lib/RWC_Passive_ID.pretty/` 与 [`lib/README.md`](lib/README.md)：4 个工程本地符号（`0` 个 `TBD-PINOUT`）与 1 个原创 6 焊盘边缘封装，**全部由本目录脚本原生生成，无 KiCad 符号库派生项**，按 **CERN-OHL-W-2.0** 发布。
- `tools/{build_lib.py,build.py,build_pcb_template.py,draw_svg.py,verify_sch.py}`：纯 Python 标准库确定性生成与独立校验脚本（只读复用 `../core-board-h/tools/`）。
- `passive-id-board.kicad_pcb` 与 `exports/{passive-id-board-pcb-outline.svg,passive-id-board-pcb-copper.svg}`：确定性生成的 `10.0 × 10.0 mm` 2 层布线 PoC（`F.Cu`：`J1/U1/D1/J2/R1/U2`；`B.Cu`：`J3/TP1/TP2/TP3`；`0.20 mm` 线宽、`0.60/0.30 mm` 过孔、`USB_GND` 与 `GND` 严格隔离；**UNFABRICATED PROTOTYPE，零 Gerber/PnP**）。
- `exports/{pinout.csv,netlist-draft.csv,bom-draft.csv,block-diagram.svg}`：导出引脚表（31 行）、网表（9 网）、草案 BOM（7 行：3 贴装 + 4 `DNP` = 7 件，未计入整机主 BOM）与方框图。
- [`设计说明.md`](设计说明.md)：`T1`/`G1` 变体贴装矩阵、腕口焊盘接线、`core.cpp` 腕口供电门控与绝缘提示、可选省略方案与器件核对清单。

## 重新生成与校验

```sh
python3 -B hardware/humanoid-a/electronics/passive-id-board/tools/build.py
python3 -B hardware/humanoid-a/electronics/passive-id-board/tools/build_pcb_template.py --check
python3 -B hardware/humanoid-a/electronics/passive-id-board/tools/verify_sch.py
python3 -B hardware/humanoid-a/electronics/pcb_placement_check.py --check --kicad
python3 -B hardware/humanoid-a/electronics/verify_all.py --erc --erc-boards passive-id-board
```

## 许可证

- 本目录全部文件（含 `.kicad_sch`、`lib/RWC_Passive_ID.kicad_sym`、`lib/RWC_Passive_ID.pretty/`、脚本、导出文件与文档）按 **CERN-OHL-W-2.0** 发布；详见 [`lib/README.md`](lib/README.md) 与仓库根目录 [`LICENSING.md`](../../../../LICENSING.md)。
