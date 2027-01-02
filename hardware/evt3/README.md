# EVT3 · Node-1, Nova and Prism

**Design-stage review · HOLD · unfabricated.** The [interactive board lab](https://realworldclaw.com/lab) runs locally in the browser. Its timelines are illustrations. [Reproduce the electrical, firmware and optical tests](sim/README.md) for quantitative results, assumptions and unresolved risks.

[中文体验](https://realworldclaw.com/lab?lang=zh) · [玻璃工坊与 Codex](device/Studio.md) · [首件烧录流程](device/烧录.md) · [实板检查](delivery/三板验收.csv) · [工坊检查](delivery/Studio专项验收.csv)

| 板型 | 设计与固件 | 本版差异 |
| --- | --- | --- |
| Node-1 · 172 × 132 mm · 六层 | [KiCad](node1/eda/Node1.kicad_pro) · [现场 I/O](node1/firmware/FIELD.md) · [通信](node1/firmware/UPLINK.md) | 三路 LMR51635Y，CH340B 15 脚断开，2EDG 端子、RTC 电池焊盘更新。工作线程心跳逾期 500 ms 时拒绝新脉冲，轮询尝试关断。 |
| Nova · Ø86 mm · 六层 | [KiCad](nova/eda/Nova.kicad_pro) · [固件](nova/firmware/main/) · [显示模拟](nova/output/Nova-states.mp4) | 可调 AP63200 与 ICS-43434。显示、音频和 Wi-Fi 分时初始化。敲击触发需显式启用。 |
| Prism · 54 × 54 mm · 四层 | [KiCad](prism/eda/Prism.kicad_pro) · [结构](prism/mechanical/) · [光学模拟](prism/output/Prism-glass-sim.mp4) | 可调 AP63200。调整 25.4 mm 玻璃块下的画面边距与中心，支持 OLED 与 LCD 两种托板。 |

## 使用边界

- 原始 [EVT2](../evt2/) 保留。EVT3 采用独立的图纸、固件和制造资料。两块显示板的 U102 使用可调型号，R108、R109、C115 是反馈网络，不能按旧板直连方式装配。Node-1 使用 3.3、2.2、3.3 μH 三个电感。USB-C 共用 GT-USB-7010ASV，库中保留经过几何对照的 GCT 封装名称。器件选型看实配 BOM。
- 每板的 `output/quote-HOLD` 包含 Gerber、钻孔、贴片 BOM、坐标、后焊、DNP、装配和引脚表。仅供核价和首件工程审查。厂商库存、价格、订单和配对材料不随源码发布。外接屏、棱镜、天线、电源和线束须独立核对。
- 固件运行版本为 Node-1 `1.2-evt3`、Nova 与 Prism `1.2-evt3-studio`。自行生成独立配对区。板间仅传递显示状态。网页的预演不访问硬件，不请求模型。桌面联动须在本机运行桥接程序，API 对话需另外配置。
- 初次上电前，要求板厂复核层叠、阻抗、元件极性、焊盘、插座和电池工艺。未完成电源瞬态、温升、真实射频、光学、音频、机械配合、带载 I/O 或认证试验。请保留两张实物表的“未测”状态直到有实测记录。

## Licensing

See [LICENSING.md](../../LICENSING.md). Adapted [KiCad library assets](https://www.kicad.org/libraries/license/) retain CC BY-SA 4.0 with the KiCad library exception. The [Node-1 footprints](node1/eda/Node1.pretty/) include the KiCad USB_A_Molex_67643_Horizontal, Phoenix MKDS 1,5/3 and BUS_PCI_Express_Mini_Full adaptations. The [Nova amplifier footprint](nova/eda/Nova.pretty/ADI_T1633_4_LP90_0031.kicad_mod) adapts the KiCad TQFN-16-1EP 3 × 3 mm footprint. Artwork files contain their own attribution fields.
