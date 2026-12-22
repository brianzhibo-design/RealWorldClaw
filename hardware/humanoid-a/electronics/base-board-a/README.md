# RWC-H1A 底盘板 A（Base Board A，原理图版 `BA-draft-0.3`）

> **SCHEMATIC ONLY — KiCad 10.0.9 ERC PASS (0 errors, 0 warnings), 0 TBD-PINOUT; KiCad 10+ required; NO PCB layout, NO Gerber, NO PnP; DO NOT manufacture or energize.**

RWC-H1A 的底盘板 A 原理图（整机 **×1**），外形 `60 × 56 mm`（`A12` `4 × M3×6 GB/T 818` 固定于板仓 `A12i` 热熔铜螺母）。本板从腰口 B 面接收 `12 V / 5 V / USB / BUS / ID / I²C`（`W50`，350 mm），提供 `DS28E07P+` 识别、`5 V → 3.33 V` 降压、I²C 六轴 IMU `LSM6DSLTR`（`0x6A`，`WHO_AM_I=0x6A`）、4 路星形并联轮舵机接口（`S11–S14`），感知主板接口 `J5`（`W54`，`GH1.25-7P`，5 V 与 I²C，对端地址 `0x30`），以及可选 `DNP` `DN4` 腰口 USB 2.0 透传口。5 V 预算为 800 / 1100 mA（稳态 / 峰值，含感知主板）。

## 文件清单

- `base-board-a.kicad_pro` / `base-board-a.kicad_sch` / `sym-lib-table`：KiCad 10 单页 A2（`594 × 420 mm`）原理图（`version 20260306` / `generator_version 10.0`），已通过真实 `kicad-cli 10.0.9` ERC（`0 errors, 0 warnings`）。
- [`lib/RWC_Base_A.kicad_sym`](lib/RWC_Base_A.kicad_sym) 与 [`lib/README.md`](lib/README.md)：9 个工程本地符号（`0` 个 `TBD-PINOUT`），按 **CC BY-SA 4.0** 发布。
- `tools/{build_lib.py,build.py,draw_svg.py,verify_sch.py}`：纯 Python 标准库确定性生成与独立校验脚本（只读复用 `../core-board-h/tools/`）。
- `exports/{pinout.csv,netlist-draft.csv,bom-draft.csv,block-diagram.svg}`：导出引脚表（121 行）、网表（13 网）、草案 BOM（28 行：28 贴装 + 2 `DNP` = 30 件，未计入整机主 BOM）与方框图。
- [`设计说明.md`](设计说明.md)：接口映射、四轮星形并联总线澄清、`LSM6DSLTR` IMU 寄存器依据、供电预算与器件核对清单。

## 重新生成与校验

```sh
python3 -B hardware/humanoid-a/electronics/base-board-a/tools/build.py
python3 -B hardware/humanoid-a/electronics/base-board-a/tools/verify_sch.py
python3 -B hardware/humanoid-a/electronics/verify_all.py --erc --erc-boards base-board-a
```

## 许可证

- 本目录 `.kicad_sch`、脚本、导出文件与文档按 **CERN-OHL-W-2.0** 发布。
- `lib/RWC_Base_A.kicad_sym` 含派生自 KiCad 符号库的符号，整文件按 **CC BY-SA 4.0** 发布；详见 [`lib/README.md`](lib/README.md) 与仓库根目录 [`LICENSING.md`](../../../../LICENSING.md)。
