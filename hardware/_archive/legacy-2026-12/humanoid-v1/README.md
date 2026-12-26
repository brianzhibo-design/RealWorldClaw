# RWC-H1 人形第一版（设计稿）

> **Summary.** RWC-H1 is a first design of a wheeled humanoid built from RWC modules, with a magnetic spring-pin interface (the "H interface") between the torso and each module. It is a design draft only: no prototype has been built, there is no circuit board and no firmware in this directory, and every number is a design value that has not been measured. The first pair of interface parts has not been printed. This directory holds the build123d source, drawings (PDF), BOM, calculation report and a few renders; STEP/STL exports are published as a separate release asset (see `assets/MANIFEST.md`). Licensed under CERN-OHL-W-2.0 (see the root `LICENSING.md`).

最后更新：2026-12。

## 是什么

一台带轮底盘的人形机器人的第一版设计：头、躯干、双臂（各带一个夹爪）、四轮底盘，模块之间用 H 型接口（A 面口板上的弹簧顶针加磁铁、锁板；B 面是平面焊盘）连接。目录里有：

- `cad/`：build123d 参数化模型和出图、计算、物料清单脚本（见下文“怎么重新生成”）；`cad/dxf/` 是锁板的切割文件（304 不锈钢 2 mm）和说明。
- `drawings/`：工程图 PDF（总装、爆炸、接口、底盘、零件、内部结构、走线、装配顺序、结构图）。
- `bom/`：物料清单、逐件五金、线束表、打印计划；`calc/`：计算书；`design-notes.md` 和 `RWC-H1-SM-001_设计说明.pdf`：设计说明。
- `renders/`：4 张渲染图（由三维模型渲染，不是实物照片）。
- `assets/MANIFEST.md`：STEP / STL 的文件清单，文件本身是发布附件 `RWC-H1-cad-exports.zip`。
- 单臂台架在 `arm-bench/`，有自己的 README。

## 现在的状态

- 设计稿，未试制，没有实物样机；所有数值都是设计值，未实测。
- 这里没有电路板文件，也没有固件。
- H 型接口是实验性的：第一对接口还没有打印。A 侧接口板还没有布线；4 块小板没有画。
- 人形版的 4 个插头（肩、颈、腰、腕）有已知问题：走线腔在法兰一侧还封着 1 mm 的隔膜。相应 STL 在清单里标了“暂勿打印”。
- 物料清单 31 行，其中 17 行没有购买链接；价格有的读自商品页，有的是估计，没有下过单。
- 大电流针（Mill-Max 0853）的额定电流各处说法不一；厂家规格书没有看到，只读到厂家网页上的数值。下单前要核对。

## 怎么重新生成

依赖（作者使用的版本）：Python 3.12.12；build123d 0.14.0；numpy 2.5.5；matplotlib 3.11.2；shapely 2.2.0；ezdxf 1.4.5；trimesh 5.2.2；Pillow 13.0.0；fonttools 4.69.1。

```bash
cd cad
python h1.py              # 生成零件和装配：build/、stl/、step/（建模结果）
python export_asm_step.py # 整机装配 STEP
python draw_h1.py         # 工程图（还有 draw_assembly.py、draw_diagrams.py、draw_sections.py、draw_wiring.py）
python calc_h1.py         # 计算，输出 calc/calc-results.json（calc-report.md 里的文字是另外写的）
python bom_h1.py          # 物料清单（需要先跑 h1.py 生成 build/parts.json）
python make_pdf.py        # 把设计说明、计算书排成 PDF（需要 Google Chrome）
```

- 打印估计 `slice_h1.sh` 需要 PrusaSlicer（2.x）；渲染 `render_h1.py` 需要 Blender（用它自带的 Python，版本没有记录）。
- 出图脚本使用 macOS 自带的中文字体（宋体 Songti SC、Hiragino Sans GB），在别的系统上要自己换字体。
- 脚本之间有先后：多数出图和计算脚本读 `cad/build/` 里 `h1.py` 生成的结果。`cad/build/` 不随仓库发布。

## 还缺什么

- 试制和实测：接口的吸力、浮动压簧力、上限位、锁板啮合、整机重心和续航都只是计算值。
- 电路板：核心板 H 版、电源板、A 面口板、模块小板；固件。
- 把 4 个插头的走线腔打通，重新出 STL 和图。
- 大电流针额定电流的规格书核对；没有购买链接的 17 行物料。
- SVG 版工程图、其余渲染图和 `cad/build/` 里的检查结果没有随仓库发布，可用脚本重新生成。

## 已知问题

- 插头走线腔封着隔膜（见上）。
- 打印朝向只核对了接口件，其余零件按 STL 统计估计，没有逐件核对。
- 没有验证的项目逐条列在 `design-notes.md` 第 5 节。
- 说明文档里个别地方提到的文件（调研记录、检查结果）不在本仓库里，已在正文中注明“未随仓库发布”。

许可证：CERN-OHL-W-2.0，见仓库根目录 [`LICENSING.md`](../../LICENSING.md)。
