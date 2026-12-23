# RWC-H1A 感知板（Guard Board，原理图版 `G-draft-0.1`）

> **SCHEMATIC ONLY — KiCad 10.0.9 ERC PASS (0 errors, 0 warnings), 0 TBD-PINOUT; KiCad 10+ required; NO PCB layout, NO Gerber, NO PnP; reference firmware in [`software/humanoid-a/firmware/guard-board/`](../../../../software/humanoid-a/firmware/guard-board/) is host-tested only (untested on RP2040 silicon / physical sensors); DO NOT manufacture or energize.**

机器人靠它看路：前面有没有东西、脚下有没有地、有没有撞上。它把 20 只测距传感器和 4 段防撞圈的结果汇成 32 个字节，核心板 H 每 20 ms 来读一次。它是避障用的，**不是有认证的安全设备**，也不代替急停。

一个 KiCad 工程，三页，画了四种电路板和一种线束：

| 页 | 内容 | 整机数量 | 主要器件 |
|---|---|---:|---|
| 1 `guard-board.kicad_sch` | 感知主板 | 1 | `RP2040`、`W25Q32JV`、`TCA9548A`、两路传感器电源开关 |
| 2 `collar_half_ring.kicad_sch` | 领圈半环 | 2 | `TCA9548A` |
| 2 | 多区测距小板 | 12 | `VL53L5CX` |
| 3 `edge_satellite.kicad_sch` | 边沿小板（看脚下有没有地） | 8 | `VL53L4CD` |
| 3 | 防撞圈回路（没有电路板，只是线束） | 4 | 常闭微动开关（**型号未选**）、10 kΩ |

现状：原理图和自动校验做完了；电脑端参考固件已在 [`software/humanoid-a/firmware/guard-board/`](../../../../software/humanoid-a/firmware/guard-board/) 完成并通过 134 项主机单元及 `guard.cpp` 线协议对接检查，但**尚未移植到 Pico SDK / RP2040 真片，电路板未布线，没有任何实物实测**。

## 文件清单

- `guard-board.kicad_pro`、上表三个 `.kicad_sch`、`sym-lib-table`、`fp-lib-table`：KiCad 10 工程，137 个器件、107 条网络、529 个引脚。
- [`lib/RWC_Guard.kicad_sym`](lib/RWC_Guard.kicad_sym)、`lib/RWC_Guard.pretty/`、[`lib/README.md`](lib/README.md)：25 个符号、4 个自画封装，以及来源和许可证。
- `tools/{build_lib.py,build.py,draw_svg.py,verify_sch.py}`：生成和校验脚本，只用 Python 标准库（只读复用 `../core-board-h/tools/`）。
- `exports/{pinout.csv,netlist-draft.csv,bom-draft.csv,block-diagram.svg}`：引脚表、网表、草案物料表（82 行，每行带整机用量）、方框图。
- [`设计说明.md`](设计说明.md)：接口、供电计算、引脚核对结果、对主板程序的要求、没做完的事。

## 重新生成与校验

```sh
python3 -B hardware/humanoid-a/electronics/guard-board/tools/build.py
python3 -B hardware/humanoid-a/electronics/guard-board/tools/verify_sch.py
python3 -B hardware/humanoid-a/electronics/verify_all.py --erc --erc-boards guard-board
```

`verify_sch.py` 会逐脚核对 `W54`、`W55`、`W56` 两端，检查 5 V 插头和 3.3 V 插头针数不同（防插错），沿电路走一遍全部 20 路传感器，并计算防撞圈电平、电源开关的上升速度和 5 V 电流。

## 许可证

- 本目录 `.kicad_sch`、`lib/RWC_Guard.pretty/`、脚本、导出文件与文档按 **CERN-OHL-W-2.0** 发布。
- `lib/RWC_Guard.kicad_sym` 含改自 KiCad 符号库的符号，整文件按 **CC BY-SA 4.0** 发布；详见 [`lib/README.md`](lib/README.md) 与仓库根目录 [`LICENSING.md`](../../../../LICENSING.md)。
