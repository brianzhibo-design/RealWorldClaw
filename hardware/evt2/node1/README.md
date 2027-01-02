# RWC Industrial Node‑1 · Rev B 工程样机

**用于设计复核和询价，生产待确认。** 这是独立的 KiCad 10 硬件方案。与 [Rev A](../../node-1/README.md) 分开维护。资料中不含可出厂的主控固件、入网配置、新外壳或任何已通过实物验证的性能声明。

新加入 [三板工程与首件流程](../delivery/首件说明.md)、[现场固件](firmware/FIELD.md)及[网络驱动](firmware/UPLINK.md)。已完成三板工程固件的本地编译。配对镜像与询价包分开存放。

## 从哪里开始

- [两种板子的用途与 RWC 首发建议](docs/给RWC的选板建议.md) · [能否开箱使用及 45° 光学实验](docs/从打样到开箱可用.md)
- [本地光学小样](output/RWC-光学小样.html)可用浏览器离线打开。画面中的零件和测量结果为演示数据，未向外联网。已在桌面 Chrome 和 390 px 宽的浏览器视口验证交互，未在手机真机及实物反射片上验证。
- [整板预览](output/Node1-Preview.png) · [10 页原理图](output/pdf/Node1-Schematic.pdf) · [9 页 PCB 图](output/pdf/Node1-PCB.pdf)。预览图由 KiCad 绘制。缺少原厂三维模型的 U1、U300、J400、J1、J301、BT1、U8、D301 和 U303 仅在渲染副本中用简化外形表示，不可用该图开模。
- [KiCad 工程](eda/Node1.kicad_pro) · [原理图](eda/Node1.kicad_sch) · [布线板](eda/Node1.kicad_pcb)。保留整个 eda 目录结构。页面按功能分组，通过命名网络连接。丝印主要用于操作，位号和装配以 F.Fab、坐标和装配表为准。
- [下单参数与首件要求](docs/嘉立创询价与放行.md) · [物料逐项核对](docs/bom-check.md) · [询价目录](output/quote-HOLD/)。Gerber 工程审查压缩包位于该目录内，仅供核价及 DFM。先确认钢网、叠层、阻抗、物料方向和装配再决定投产。
- [主控与调试](docs/主控与调试.md) · [电源](docs/power.md) · [现场端子](docs/field.md) · [以太网](docs/ethernet.md) · [蜂窝与 USB](docs/cell.md)
- [原版审核，结论只适用于 Rev A](docs/RevA-原版审核.md) · [开源项目索引](docs/开源项目索引.md)

## 复核摘要

| 检查对象 | 已取得证据 |
|---|---|
| PCB | 172 × 132 mm，六层，327 个原理图位号，另有 4 个独立安装孔封装。2617 段铜线，601 个过孔 |
| KiCad 10.0.9 | [ERC](output/review/ERC.json) 与 [DRC](output/review/DRC.json) 报告在当前启用规则下均为零错误、零警告，未连接为零，图板一致性问题为零。默认未检查项见报告字段 ignored_checks |
| 制造数据 | [核对结果](output/review/manifest-check.txt)含 14 个 CAM 文件的检查、焊接位号集合与数量、线段中心线长度统计。未执行板厂 DFM 或现场贴装 |
| 物料 | 每板 271 贴片、11 后焊、45 个不装或无须独立装配的位号。101 个立创编号覆盖 280 件，另购 J101 与 BT1。料号匹配不保证可贴库存、价格或交期 |
| 供电 | [内层直流模型](output/review/plane-drop.txt)估计 3 A 时选取的内层供回路径压降约 40 mV。未含过孔、表层、电源动态或热态效应 |
| 仍需完成 | 厂方工程确认、制板与首件验证、固件和协议适配、仪表校准、断线保护、硬件安全及环境试验。未实测的功能均为设计目标 |

## 可复现方式

打开工程无需重生。以下命令供需要修改电路者在工作副本运行，会覆盖对应生成文件。开发环境为 macOS 的标准安装目录 KiCad 10.0.9，含官方符号/封装、kicad-cli、内置 pcbnew Python，加上 Python 3.12 的 shapely 2、numpy、scipy 与 clang++。其他平台需先改 tools 中的安装路径。独立读取设计无需 Python。

```sh
bash tools/check.sh sch solve route
bash tools/export.sh
bash tools/quote.sh
python3 tools/verify.py > output/review/manifest-check.txt
python3.12 tools/plane_drop.py > output/review/plane-drop.txt
python3 tools/preview.py
```

电路定义在 design/。tools/pack.py 汇总器件、网表和预布线，draw.py 生成带图纸索引的分层原理图。board.py 从 KiCad XML 回读网络和实例，结合 tasks.py 与 route.cpp 进行双外层走线及内层铺铜。层压厚度未冻结，重新布线后应复核电源平面脚本取样过孔、阻抗和整机噪声。验证记录仅对应本次文件。build/ 下的开发中间表均可重生。

本工程使用 [KiCad 官方库](https://www.kicad.org/libraries/license/)的封装。Node1.pretty 中 J101、J300 修剪板外丝印，J1 增加全长卡固定孔，生成方法见 tools/prepare_lib.py。U300 自建封装详见蜂窝核验附录。分发修改过的库时保留相关署名与库许可。库来源与修改范围见[许可说明](../README.md#library-attribution)。
