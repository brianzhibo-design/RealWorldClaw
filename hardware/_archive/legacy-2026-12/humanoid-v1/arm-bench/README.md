# RWC-B1 单臂台架（设计稿）

> **Summary.** RWC-B1 is a design draft for a single-arm bench used to try out the magnetic spring-pin interface and a data-collection workflow. The current plan is to use an off-the-shelf SO-101 Pro leader/follower pair (not yet purchased); the design of a printed arm was paused and its files are kept for reference. Everything here is a design value that has not been measured: there is no physical prototype, nothing has been ordered, and there is no circuit board or firmware. The SO-101 bill of materials totals about 5,187 CNY (estimate, not ordered). SO-101 arm files are not in this repository; they come from the upstream project TheRobotStudio/SO-ARM100, whose license is shown on GitHub as Apache-2.0 (checked 2026-12; follow the upstream repository when using its files). Control software lives in `platform/rig/`. Licensed under CERN-OHL-W-2.0 (see the root `LICENSING.md`).

最后更新：2026-12。本目录建立在人形版 [`../README.md`](../README.md) 之上，需要一起看。

## 是什么

一台用来验证接口和采集流程的单臂台架。现在的计划：台架用现成的 SO-101 Pro 主从臂（还没有买）；自造打印臂的设计已暂停，文件留作参考。目录里的东西分两部分：

- **SO-101 方案（现行计划）**：`so101/` 里的布置与电控、两件转接件的说明；物料清单 `bom/bom-so101.md`（`.csv`，由 `bom/bom_so101.py` 生成）。
- **自造打印臂方案（已暂停）**：`cad/`（build123d 零件、装配与干涉检查、打印计划、五金明细、出图脚本）、`drawings/`（36 张工程图 PDF）、`docs/`（设计说明、五金明细、打印计划）、物料清单 `bom/bom-bench.md`（`.csv`，由 `bom/bom_bench.py` 生成）。肩口和腕口的接口模型与人形版共用。
- `assets/MANIFEST.md`：自造臂 STEP / STL 的清单，文件是发布附件 `RWC-B1-cad-exports.zip`。

## 两套物料清单

| 文件 | 对应方案 | 合计 |
|---|---|---|
| `bom/bom-so101.md` | SO-101 主从臂（现行计划） | 约 5,187 元（估算，未下单，不含运费和关税，不含接口件） |
| `bom/bom-bench.md` | 自造打印臂（已暂停） | 约 8,402 元（估算，未下单） |

## 现在的状态

- 设计值，未实测，没有实物样机；零件没有下单。台架没有打印、没有装配、没有通电。
- 这里没有电路板文件，也没有固件；核心板、接口板都没有原理图和布线。
- 接口是实验性的：第一对肩口还没有打印，吸力、锁板啮合和反力都只是计算。
- 自造臂清单 60 行，其中 41 行没有购买链接；价格有的读自商品页，有的是估计。
- SO-101 臂本体的文件不在本仓库里，要到上游仓库 TheRobotStudio/SO-ARM100 取；上游仓库在 GitHub 上标注的许可证是 Apache-2.0（2026-12 查看）；使用其文件时以该仓库为准。转接件按网上公布的舵机外形画，要按实物改。
- 控制与录制软件在 `platform/rig/`。

## 怎么重新生成（自造臂方案）

依赖和版本见人形版 README。台架脚本会读取人形版的 `cad/`（`h1.py` 等），所以本目录要放在 `hardware/humanoid-v1/arm-bench/` 下，和人形版一起使用。

```bash
cd cad
python b1.py build        # 建零件 -> build/、stl/、step/
python asm_check.py       # 装配与接口干涉检查
python print_plan.py      # 打印计划 -> docs/
python draw_b1.py         # 工程图
cd ../bom
python bom_bench.py       # 自造臂物料清单
python bom_so101.py       # SO-101 物料清单（读取 bom_bench.py）
```

`cad/build/` 不随仓库发布。出图脚本使用 macOS 自带中文字体。

## 还缺什么

- SO-101 到货后的实物核对和转接件修改。
- 打印、装配和实测；第一对接口的拉力试验。
- 电路板与固件。
- 自造臂清单里没有购买链接的 41 行物料。
- 装配检查结果等 `cad/build/` 里的文件未随仓库发布，可用脚本重新生成。

许可证：CERN-OHL-W-2.0，见仓库根目录 [`LICENSING.md`](../../../LICENSING.md)。
