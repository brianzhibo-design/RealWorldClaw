# RWC_Core 符号库：来源与许可证

> **Summary.** `RWC_Core.kicad_sym` holds three schematic symbols used by the core board. Two of them are modified copies of symbols from the KiCad symbol libraries, so this one file is licensed under CC BY-SA 4.0 instead of the hardware license used for the rest of this directory.

| 符号 | 来源 | 改动 |
|---|---|---|
| `TPS2553DBV` | 本项目自己画的（`tools/customlib.py` 里的 `tps2553()`） | — |
| `74LVC1G74` | KiCad 10 符号库 `74xGxx` 里的 `74AUC1G74` | 改了符号名和 Value、Description、Footprint、Datasheet 四个字段，图形和引脚没有改 |
| `MAX809S` | KiCad 10 符号库 `Power_Supervisor` 里的 `LM809` | 同上 |

- KiCad 符号库的作者是 KiCad Libraries 的贡献者，库在 <https://gitlab.com/kicad/libraries/kicad-symbols>。
- 它的许可证是 CC BY-SA 4.0，附带一条针对设计文件的例外，说明见 <https://www.kicad.org/libraries/license/>；许可证全文见 <https://creativecommons.org/licenses/by-sa/4.0/legalcode>。原作者不对这些符号提供任何担保。
- 因为这个文件里有改过的库符号，`RWC_Core.kicad_sym` 整个文件按 CC BY-SA 4.0 发布。
- 原理图（`.kicad_sch`）和 `core-board.kicad_pcb` 里内嵌的符号与封装，属于使用库数据的设计文件，适用上面那条例外，和本目录其余文件一样按 CERN-OHL-W-2.0 发布。
- 这个文件由 `tools/customlib.py` 生成，生成时需要本机有 KiCad 10 的符号库。
