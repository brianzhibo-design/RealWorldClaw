# RWC 核心板 A 版（草案）

> **Summary.** Draft A of the RWC core board: a KiCad 10 schematic (5 sheets), ERC report, BOM and an unrouted placement preview. The board is not routed, has no Gerber files, and has never been fabricated or tested. A clean ERC only means the electrical rule check found no errors; it says nothing about whether the board works. Licensed under CERN-OHL-W-2.0, except `lib/RWC_Core.kicad_sym`, which is CC BY-SA 4.0 (see `lib/README.md` and the root `LICENSING.md`).

最后更新：2026-12。

## 是什么

RealWorldClaw 核心板 A 版：主控 ESP32-S3，3 个口（P1–P3），每口有限流、电流检测、识别后上电的硬件锁存和 I²C/AUX 开关。设计依据和每条规格对应的位号见 [`设计说明.md`](设计说明.md)；规格本身见 `docs/specs/rwc-module-standard-v2-draft.zh.md`。

## 现在的状态

- A 版草案；只做到原理图。
- 板子没有布线：`core-board.kicad_pcb` 只是未布线的摆放预览，用来估尺寸，不是布局。
- 没有 Gerber 文件。
- 没有打样，没有实测；设计说明里标“待实测”“待核对”的项都还没有核对。
- ERC：`exports/core-board_erc.rpt` 里 0 个错误、0 个警告。这只说明电气规则检查通过，不说明电路能工作；报告里还列了 4 项被忽略的检查。
- BOM：`exports/core-board_bom_jlc.csv` 共 44 行、169 个位号。数字以 `exports/` 里的文件为准。

## 怎么打开

用 KiCad 10 打开 `core-board.kicad_pro`。原理图共 5 页：`core-board.kicad_sch`（第 1 页）→ `latch_reset.kicad_sch`（第 2 页）→ `port_channel.kicad_sch`（第 3–5 页，P1–P3 各一份）；项目符号库在 `lib/RWC_Core.kicad_sym`（来源见 `lib/README.md`）。原理图 PDF 暂不随仓库发布：用 KiCad 打开工程查看，或运行 `python3 tools/export.py` 生成（输出在 `exports/`）。

## 怎么重新生成

原理图和导出文件由 `tools/` 里的 Python 脚本生成，不要手改 `.kicad_sch`：

```bash
python3 tools/build.py     # 生成原理图
python3 tools/export.py    # 导出 PDF、ERC、BOM，并按 tools/verify_nets.py 逐脚核对网表
```

依赖：KiCad 10（`kicad-cli`；可用环境变量 `KICAD_CLI` 指定）、KiCad 自带的符号库（环境变量 `KICAD10_SYMBOL_DIR` 指定目录）、Python 3（只用标准库）。预览图用 KiCad 自带的 Python 运行 `tools/place_preview.py`。脚本里 KiCad 的默认路径是从磁盘映像直接运行时的位置；KiCad 装在别处时，请用环境变量 `KICAD_CLI`、`KICAD10_SYMBOL_DIR` 指定。

## 还缺什么

- 布线、Gerber、板形、口的位置和安装孔。
- 打样和实测。
- `设计说明.md` 的“待定事项”里的几个选择（3 口还是 4 口、8 针还是 10 针、层数等）。
- 零件封装和库存要在下单前再核对一次。

## 已知问题

- 连接器 C42376901 是 1.25 mm 间距、与 JST GH 同规格的替代件，使用原厂封装，封装待核对。

许可证：CERN-OHL-W-2.0，见仓库根目录 [`LICENSING.md`](../../LICENSING.md)。例外：`lib/RWC_Core.kicad_sym` 按 CC BY-SA 4.0，见 [`lib/README.md`](lib/README.md)。
