# RWC-H1A 臂板（Arm Board，草案 `A-draft-0.1`）

> **DRAFT — KiCad ERC NOT RUN; KiCad 10+ required; NO PCB layout, NO Gerber, NO PnP; DO NOT manufacture or energize.**

RWC-H1A 的臂板原理图最小草案（整机 **×2**，左右臂通用），用于装入肩球内腔（`30 × 56 mm`）。本板从肩口 B 面接收 `12 V / 5 V / USB / BUS / ID / I²C`（`W30`），向下扇出至 `S1–S5` 臂关节舵机（`W31`）、腕部 `OV2735` 摄像头（`W37`）、示教键（`W38`）以及带独立 `eFuse` 与硬件预断门控的腕口 A 面（`W36`）。

## 冻结机械基准（`F32`）

- **板形包络**：`30 × 56 mm`（装入肩球前半 `03-001` 内腔）。
- **冻结安装孔距**：**`48.0 mm`**（`2 × M2×5 PA` 盘头自攻螺钉，立柱 `Φ6` 带 45° 免支撑托筋，底孔 `Φ1.80 × 6.5 mm`；见 `bom/bom.md` 与 `bom/hardware.csv` `F32`）。
- **孔位坐标**：`H1` / `H2` 距板 **`−x` 边 `6.0 mm`**，距 **`±z` 边各 `4.0 mm`**（装配坐标系 `x = 118.0, z = 361.0 / 409.0`）；两孔在原理图中显式隔离（`NC`，不接任何网络）。后续 PCB 布线**须严格沿用该孔距**。

## 文件清单

- `arm-board.kicad_pro` / `arm-board.kicad_sch` / `sym-lib-table`：KiCad 10 单页 A2（`594 × 420 mm`）原理图（`version 20260306` / `generator_version 10.0`）。
- [`lib/RWC_Arm_H.kicad_sym`](lib/RWC_Arm_H.kicad_sym) 与 [`lib/README.md`](lib/README.md)：16 个工程本地符号（含 8 个 `TBD-PINOUT` / 9 实例），按 **CC BY-SA 4.0** 发布。
- `tools/{build_lib.py,build.py,draw_svg.py,verify_sch.py}`：纯 Python 标准库确定性生成与独立校验脚本（只读复用 `../core-board-h/tools/`）。
- `exports/{pinout.csv,netlist-draft.csv,bom-draft.csv,block-diagram.svg}`：导出引脚表（326 行）、网表（56 网）、草案 BOM（62 行：90 贴装 + 3 `DNP` = 93 件，未计入整机主 BOM）与方框图。
- [`设计说明.md`](设计说明.md)：接口映射、`TCA9534`（`0x20`）引脚、腕口硬件门控、供电余量与 `TBD-PINOUT` 清单。

## 重新生成与校验

```sh
python3 -B hardware/humanoid-a/electronics/arm-board/tools/build.py
python3 -B hardware/humanoid-a/electronics/arm-board/tools/verify_sch.py
```

## 许可证

- 本目录 `.kicad_sch`、脚本、导出文件与文档按 **CERN-OHL-W-2.0** 发布。
- `lib/RWC_Arm_H.kicad_sym` 含派生自 KiCad 符号库的符号，整文件按 **CC BY-SA 4.0** 发布；详见 [`lib/README.md`](lib/README.md) 与仓库根目录 [`LICENSING.md`](../../../../LICENSING.md)。
