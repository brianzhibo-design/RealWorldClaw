# RWC-H1A 人形 A 版（设计稿）

> **Summary.** RWC-H1A is the second design of the RWC wheeled humanoid: a printable "bone" exoskeleton around the H1 module core, a new head with swappable faces (F0–F3), and swappable hands on a magnetic wrist port (P1 parallel gripper with hard/soft fingertips, V1 suction hand, T1 stylus). It is a design draft: nothing has been printed or built and every number is a calculated design value. This directory holds drawings (PDF), BOM, calculation report and renders. Print files (STL/DXF) and the generator scripts are a separate release asset (see `assets/MANIFEST.md`). Robot software (daemon, firmware, MCP server, agent skill, manuals) is in [`software/humanoid-a/`](../../software/humanoid-a/). Hardware is CERN-OHL-W-2.0 (see the root `LICENSING.md`).

最后更新：2026-12-14。

## 是什么

一台带轮底盘的人形机器人的 A 版设计。和 H1 用同一套模块核心（底盘、臂、接口），外面是可打印的骨架外壳；头部前壳可换（4 种面），腕口可换手（3 种）。

- `drawings/`：16 张工程图 PDF（总装、模块爆炸、模块连接、工程细节、躯干、头部、可换面部、手臂、三种手、指尖口、底盘、轮腿角、PC 裁切件展开）。
- `bom/`：物料清单（整机约 ¥9,588，按估价）、五金、线束、打印计划、选配件打印计划。
- `calc/`：计算书 RWC-H1A-JS-001（整机约 9.7 kg，倾覆、扭矩、轮子、螺钉等）。
- `renders/`：由三维模型渲染的效果图，不是实物照片。
- `assets/MANIFEST.md`：发布附件里的文件清单（打印用 STL、DXF、生成脚本）。

换面换手的说明见 `software/humanoid-a/docs/RWC-H1A-FH-001_可换面部与手部.md`。

## 现在的状态

- 设计稿，没有打印过任何零件，没有实物；所有数值都是计算值。
- 物料清单的价格多数是估计，没有下过单。
- 臂部舵机按计算书，肩、肘的持续扭矩约为额定值的 2 倍（短时峰值以内）；默认仍用 ST3215，可选 STS3250（两只约贵 ¥588）。

## 已知问题

1. **P1 硬指尖卡扣偏紧，待改**：插入约 30–36 N、拔出约 85–105 N，应变偏大。改好前不要按这一版打硬指（详见 FH-001 第 9 节）。
2. 软指尖拔出力没算，首件要实测 ≥ 10 N。
3. 效果图在零件最后几处小改之前渲染，细节可能和图纸有出入；以图纸为准。
4. 物料清单里提到的腕口插头本体图 RWC-H1-06-002 画的是 H1 旧版（走线腔封着 1 mm 隔膜）；A 版用的是打通后的插头，打印文件在附件里。
5. 生成脚本按作者本机的目录布局写，放进附件后没有在新布局下重跑过。

## 怎么重新生成

附件 `RWC-H1A-print-and-cad.zip` 里有 `cad/`（A 版脚本）和 `cad-base/`（H1 底座脚本）。依赖：Python 3.12、build123d、numpy、scipy、trimesh、shapely、matplotlib、ezdxf、Pillow；打印件减面用 Blender；切片估算用 PrusaSlicer。
