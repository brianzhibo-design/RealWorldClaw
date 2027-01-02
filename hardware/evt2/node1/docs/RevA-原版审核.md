# RWC Industrial Node-1 Rev A ｜ 独立设计复核

**结论 BLOCK（阻断按现版投板、按表采购及将其视作已验收硬件）。** 作为架构讨论、软件仿真和结构样稿，有可保留的成果。现有证据不支持“只剩布线”或“KiCad ERC 0 错 0 警”。这里的判断只针对本次快照，不替代项目方的方向决定。

**对象**　`e30b92e538e073e6b4fe85b1ff3400eaf5c3edba`，`hardware/node-1/` 共 50 个文件。下列项目内路径均相对于该目录。对照附件、固定提交的独立导出副本、厂商资料和公开工程。未写回仓库，未导出生产文件，未采购、未上电。审阅的是一块 MCU 工业主板，验收重点在器件、互连、供电与失效行为。

## 1　复核的结果与边界

| 项目 | 离线结果 | 能证明什么 |
|---|---|---|
| 项目自带 `eda/erc_check.py` | 0 错，0 警，解析 6 张图 | 通过了自定义一致性检查。脚本第 193–213 行从生成的 JSON 取 `IOx` 对规格，第 493–509 行只检查 NetTie 两个网络的名称。 |
| KiCad 10.0.9 原生 ERC | **49 错，600 警** | 36 个悬空标签、13 个电源脚未被驱动。警告有 591 项涉及库或链接，可能受本机配置影响。未测试 8/9 版。 |
| KiCad 原生 DRC，使用存档状态 | **16 错，281 警**，另有 357 个未连接项，569 个图板一致性问题 | 10 项间距、6 项阻焊桥错误。未布线自然会有未连接项，但焊盘重叠和网络缺失须单独解释。 |
| DRC 在内存重新铺铜 | 16 错，282 警，354 个未连接项，569 个图板一致性问题 | 重新铺铜没有消除上述 16 项错误。未写回 PCB。 |
| Node-1 自带测试与 CAD | CPython 13/13，4 个 STL 网格闭合，开孔 17/17 与规格相符 | 证明测试用例和名义几何匹配。不能证明实物装配公差、防水、真实总线或安全功能。 |
| 标价复算 | 55 行，数量合计 140，电子料单台 185.62 / 135.93 元 | 加总算术成立。含 DNP 位置和待核料号，尚缺子网实际器件，不能作为下单报价。 |

569 项一致性提示包含 199 项网络冲突、199 项封装匹配、143 项字段差异、22 项缺封装、6 项额外封装。它们有共同原因，不能当作 569 个独立电气故障。另见 [KiCad CLI 说明](https://docs.kicad.org/10.0/en/cli/cli.html)。

## 2　Blocker ｜ 即使布完线也不会自动解决

### B1　输入电压与两处器件额定值冲突

- **电源输入。** `specs/pinmap_and_bom.json:1588–1592` 规定 9–36 V。`eda/generate_node1_eda.py:318–328` 及 KiCad 导出的网表均显示 C1、C2 跨接在降压前的 VIN_PROT 与 GND。`eda/bom_jlcpcb.csv:38` 的 [C45783](https://www.lcsc.com/product-detail/C45783.html) 是 [三星 25 V MLCC](https://product.samsungsem.com/mlcc/CL21A226MAQNNN.do)。36 V 是额定值的 1.44 倍，正常输入上限已超额，无须发生浪涌。**现版不能按 36 V 规格通电。**
- **两路 DI。** `eda/LAYOUT_AND_EMC_CONSTRAINTS.md:124` 指定 2.2 kΩ、0.25 W，`eda/generate_node1_eda.py:1461–1482` 给出串联光耦拓扑。以 [EL357N 数据手册第 3 页](https://www.everlighteurope.com/custom/files/datasheets/DPC-0000014.pdf#page=3) 的 1.2 V 典型值作估算，持续输入时 P≈(Vin−1.2)²/2200。24 V 时约 0.236 W，36 V 时约 **0.550 W**，为指定功率的 2.20 倍。即使用 1.4 V 估算，36 V 时仍约 0.544 W。该电阻子网尚未落为实物封装，问题已存在于规格层。
- **复核所需证据。** 具体器件的持续电压、输入暂态、温升降额与最坏工况应力表，及经修订电路的独立网表。现有电压与功率矛盾解决前，不以实板冒险验证。

### B2　U1 只有符号层连接，物理焊盘没有网络

`eda/generate_node1_eda.py:502–566,2222–2234` 用 `VDD1`、`EP`、`IO8` 等作为符号脚号，绑定封装时按焊盘编号原样查表，未匹配时用空网络。`eda/rwc_node1.kicad_pcb:1465–1552` 的 U1 使用数字 1–81。

**独立交叉结果**　KiCad 导出 U1 有 77 个联网的符号脚号，PCB 有 81 个焊盘，两套编号交集为 0，**81 个焊盘全部无网**，包括电源和裸露焊盘。这个问题不能用未走线解释。焊盘可以在布线前就有网络，无网焊盘甚至不会生成正常的待连飞线。

`eda/footprints_lib.py:420–421`、`eda/bom_jlcpcb.csv:2` 选用 10 × 10 mm QFN80。[乐鑫 ESP32-S31 数据手册，预发布 v0.6，第 16–17、105 页](https://documentation.espressif.com/esp32-s31_datasheet_en.pdf#page=16) 列出 ESP32-S31NRV16 为 **8 × 8 mm QFN80**。预发布资料仍有变化可能，现有证据不能支持 10 mm 封装。核验应以具体订货型号、对应版本图纸以及逐脚对照结果为准。

### B3　RMII 七个信号与专用功能表全部不一致

对照 `specs/pinmap_and_bom.json:862–990` 和 [Espressif 硬件指南的 Ethernet MAC 表](https://docs.espressif.com/projects/esp-hardware-design-guidelines/en/latest/esp32s31/schematic-checklist.html#ethernet-mac)。下表记录差异，不是一套已经验证可替换的引脚方案。

| RMII 信号 | Node-1 GPIO | 乐鑫专用 GPIO | 该专用位置当前被分给 |
|---|---:|---:|---|
| TXD0 | 11 | 8 | USB_HOST_EN |
| TXD1 | 12 | 9 | REF_CLK |
| TX_EN | 10 | 12 | TXD1 |
| REF_CLK 输入 | 9 | 13 | CRS_DV |
| CRS_DV | 13 | 15 | RXD1 |
| RXD1 | 15 | 18 | PHY 复位 |
| RXD0 | 14 | 19 | PHY 中断 |

乐鑫还说明使用专用 EMAC 路由时 GPIO13–19 整组保留，14、16、17 不能当普通 GPIO 用。当前还在 16、17 分配 MDC、MDIO。虽然管理信号可选 GPIO，仍需检查具体模式下的可用引脚。未见该版本用其他合法路由实现原分配的证据。“60 项不重名”不能推出可同时工作。

### B4　U6 和 U23 物理管脚定义错误

| 器件 | 工程内容 | 独立依据与后果 |
|---|---|---|
| U6 CH334R | `eda/generate_node1_eda.py:948–981` 将上行 D+/D− 接 1/2，11 接 3.3 V，13 接地，14 未分网。PCB 见 `eda/rwc_node1.kicad_pcb:1887–1909`。 | [WCH CH334/335 数据手册，表 1-3 的 4R 列](https://cdn-learn.adafruit.com/assets/assets/000/131/435/original/CH334DS1.PDF#page=4) 给出上行 D+/D− 为 11/10，1/2 为下行 4 口 DM/DP，13 为 VDD33，14 为 GND。涉及数据与供电，影响 4G、USB-A 及扩展口。 |
| U23 TPL5010 | `eda/generate_node1_eda.py:1789–1824` 把 5 接复位、6 标为不连接，标称 33 kΩ 对应约 30 s。 | [TI 数据手册第 4 页](https://www.ti.com/lit/ds/symlink/tpl5010.pdf#page=4) 为 5 WAKE、6 RSTn。[第 13 页表 3](https://www.ti.com/lit/ds/symlink/tpl5010.pdf#page=13) 的 30 s 对应约 16.78 kΩ。真实复位输出悬空，`ai-kb/03_HARD_LIMITS_AND_PITFALLS.md:83–84` 的超时依据也不成立。 |

### B5　两处“已补铜桥”仍是分离的焊盘，且有器件重叠

- `eda/rwc_node1.kicad_pcb:279–294`、`eda/generate_node1_eda.py:2198–2220` 中 NT_PE 和 NT_SGND 的两焊盘中心间距 0.90 mm，各宽 0.60 mm，边缘间隙 **0.30 mm**。封装只画了非铜层外框，未见跨接铜。NT_PE 的 0.30 mm 实际间距也由原生 DRC 报出。网络名字出现与已经导通是两件事。
- `eda/rwc_node1.kicad_pcb:1776–1791,1922–1985` 的 U8 焊盘 29 与 U24 焊盘 4 实际间距 **0 mm**，原生 DRC 另有多对重叠。即使 U24 默认不装，焊盘仍在。不能拿外壳开孔对齐结果替代铜层检查。
- 22 个缺失封装包括三路反馈网络、两路 Buck 辅助网络、DI 限流、看门狗定时及跳线、射频匹配等。项目在 `eda/LAYOUT_AND_EMC_CONSTRAINTS.md:119–127` 已披露部分占位性质。它们会改变电路、布局和成本。

### B6　采购表至少三条指向错误器件

`docs/ARCHITECTURE_AND_SPEC.md:236` 的“全部料号核实”无法成立。下表为公开目录抽查，未下单，未核全表库存。

| BOM 位置 | 表列器件 | 目录返回 |
|---|---|---|
| `eda/bom_jlcpcb.csv:10` U9 | FSA2567 双 SIM 开关 | [C1851](https://www.lcsc.com/product-detail/C1851.html) 为 FH 1206B152K500NT 陶瓷电容 |
| `eda/bom_jlcpcb.csv:12` U12 | SY8089AAAC 降压器 | [C4134827](https://www.lcsc.com/product-detail/C4134827.html) 为 Panasonic ERJ-P06F2371V 电阻 |
| `eda/bom_jlcpcb.csv:22` Q1 | AOD409，TO-252 | [C211425](https://www.lcsc.com/product-detail/C211425.html) 为 Diodes ZVP4525GTA |
| `eda/bom_jlcpcb.csv:6` U5 | CH182H | [C41427683](https://www.lcsc.com/product-detail/C41427683.html) 为 CH182H2。单列为后缀差异，兼容性未判定。 |

亦有能对应的样本，如 [U17 C37593](https://www.lcsc.com/product-detail/C37593.html) 和 [U6 C4154405](https://www.lcsc.com/product-detail/C4154405.html)。自有表格相互一致不能代替对外部目录的核验。裸算成本见 `specs/pinmap_and_bom.json:2875–2890`。

## 3　Major ｜ 规格边界和失效行为

**M1　4G 电源追踪。** `docs/ARCHITECTURE_AND_SPEC.md:190,200` 将 3.8 V/3 A 轨的同时峰值写为 2.8 A，目标跌落小于 120 mV。`eda/LAYOUT_AND_EMC_CONSTRAINTS.md:89–96` 要求电容靠近 U8。对 `eda/rwc_node1.kicad_pcb:422–428,509,653,662,671,1928–1930` 计算同层 VBAT 焊盘中心到最近 U8 电源焊盘的直线距离，C21 高频旁路约 **73.02 mm**，C3 约 15.65 mm，三个大电容约 15.57–21.80 mm。这是当前布局的几何量，未计算实际回路阻抗。

自检把 470 + 100 + 100 + 22 + 0.1 加成 692.1 µF，算术成立。假设瞬时电流缺口为 2 A，忽略 ESR、ESL 和直流偏压降容，容许跌落 120 mV 时，Δt=C·ΔV/ΔI≈**41.5 µs**。这是限定条件下的示例，不能直接推断 4G 一定掉电或一定稳定。还缺稳压器动态响应、实际负载波形和 U8 供电脚测量。

**M2　隔离和输出能力。** `README.md:5` 将两路 AI 也列入隔离 I/O。`eda/generate_node1_eda.py:1528–1550,1637–1655` 则指定采样分流回 SGND，SGND 单点接主 GND。即使桥接完全按意图做成，AI 仍共参考地。120 Ω 采样得到 0.48–2.40 V 的标称换算合理，不能推导电气隔离或整机精度。RS485、CAN 收发器亦用主板地，见同文件第 1341–1356、1423–1433 行。共地设计是否可接受取决于现场接口要求。

`eda/generate_node1_eda.py:1495–1507` 指定 3.3 V GPIO 经 1 kΩ 驱动 TLP172A。用典型正向压降 1.15 V 作量级估算，电流约 2.15 mA。[东芝数据手册第 3–4 页](https://toshiba.semicon-storage.com/info/TLP172A_datasheet_en_20250822.pdf?did=16993&prodName=TLP172A#page=3) 列出的推荐输入电流下限为 5 mA，400 mA 测试条件下触发电流上限为 3 mA。实际负载若为 100 mA，不能直接套用 400 mA 条件断言一定不动作，但当前设计未证明全温可靠导通。

**M3　通信能报告假成功。** 两个反例均在 CPython 隔离环境完成，无实际报文发出。

| 条件 | 本次复现 | 证据 |
|---|---|---|
| 调用 `CANFDTransceiver(mock=False)`，不注入后端，启动后向内存驱动提交 12 字节 FD 帧 | 默认对象是 `MockTWAIBackend`，`send=True`，计数为 1 | `firmware/rwc_node1/canfd_twai.py:372–401,423–432` |
| 模拟 SIM 就绪、已注册，拨号只返回 `OK`，没有 CONNECT、PPP 协商、IP 或业务探测，未注入探测函数 | `ppp_active=True`、`probe=True`、`online=True` | `firmware/rwc_node1/net_failover.py:169–190,238–245,399–417` |

项目的 `firmware/FIRMWARE_BUILD_GUIDE.md:5,15–17,49–55` 已注明目标端驱动尚待接入。上述现象说明默认成功条件过宽。接收方可见帧、取得 IP、服务端应答和故障恢复，应有各自独立的证据。

**M4　急停的使用边界。** `firmware/rwc_node1/industrial_io.py:331–357,418` 以程序轮询 DI、锁存状态并关断输出。现有材料能支持软件联锁演示，未见足以证明 MCU 停摆、输出失效时仍能独立移除危险能量的证据。**不能把该软件路径作为危险机械的唯一急停措施。** 相关设计原则可对照 [ISO 13850](https://www.iso.org/standard/13850)，本文没有进行认证或合规判定。

## 4　开源先例如何改变判断

| 公开项目 | 可借鉴的具体证据 | 对 Node-1 的意义 |
|---|---|---|
| [Olimex ESP32-EVB](https://github.com/OLIMEX/ESP32-EVB) | 同一实体板集成以太网、CAN、存储、继电器，按模组与温度范围区分版本，公开硬件设计。 | 多接口网关有可行先例。不同芯片和温度版本各自绑定工程资料，不能从 ESP32 的案例推出 S31 的脚位兼容。 |
| [ESP32indEVB](https://github.com/gmarocco/ESP32indEVB) | 99 × 94 mm 四层板，公开电源和总线页，明确 ADuM3201 信号隔离、隔离 DC/DC、终端电阻及测试点。 | 可沿信号与供电两条路径检查隔离。Node-1 的 DI、DO、AI、CAN、485 要各自说明边界。板面积对照不能单独证明放得下或放不下。 |
| [Espressif esp_modem PPPoS](https://github.com/espressif/esp-protocols/blob/master/components/esp_modem/examples/pppos_client/main/pppos_client_main.c) | 实现 USB 断开处理及 PPP 获得、丢失 IP 的事件，示例还有 MQTT 收发。 | 可区分 AT 注册、数据链路、获得地址、业务可达。该例不能证明 ML307C-DL 驱动已适配。 |
| [OpenTitan UART 验证](https://opentitan.org/book/hw/ip/uart/dv/index.html) | 独立检查预期结果与实际输出。 | 对板卡最有价值的迁移是用厂商脚号表、KiCad 原生网表和实物焊盘作独立对照。生成器和自检一起读取同一 JSON 会共同继承错误。 |

**关于 Variant B。** `docs/ARCHITECTURE_AND_SPEC.md:74–86` 描述了 S3 模组加 [W5500](https://docs.wiznet.io/Product/Chip/Ethernet/W5500) 与 [MCP2518FD](https://www.microchip.com/en-us/product/mcp2518fd) 的替代思路。两个外部控制器均需 SPI。50 个文件中未见对应的另一套实体封装、总线资源表、独立板图或目标驱动验证记录。其可行性应独立评估，不能作为本版可直接替换下单的依据。换主控也不会消除 C1/C2、DI、U6、U23 的问题。

## 5　什么证据可以改变本次结论

1. **工程文件。** 具体料号逐脚对表，U1 电源、地、裸露焊盘、时钟、Flash 和复用信号均有物理对应。原生网表与 PCB 按位号、物理脚号、网络逐项相符，NC 和 DNP 有明确解释。提供同版原生 ERC、DRC 和图板一致性报告。
2. **电路与采购。** 持续电压、功耗和热降额复算成立。占位子网有实际器件与封装，采购编码、制造商型号、封装和装配状态相符。重新计算完整成本。
3. **样机证据。** 在硬件风险消除后，再区分上电、电源瞬态、总线对端、网络故障恢复、看门狗超时、断电输出状态、装配及 EMC 的实测结果。通过前两项不会自动证明第三项。

**诚实度与安全核查。** `README.md:3` 与 `ai-kb/02_CAPABILITY_AND_VERIFICATION_MATRIX.md:87–95` 仍标待实测。本次未发现把实测栏填成虚构通过值或宣称整机已通过安全认证的证据。需纠正的是附件中的“KiCad ERC 0 错 0 警”、已补铜桥、全料号已核实等表述。对 46 个非 STL 文件做有限模式检查，未见个人主目录绝对路径或私钥块，命中的一项为 `tests/test_node1_suite.py:729` 的测试用常量。该检查不构成全库保密审计。未复验附件提及的另 17 项协议测试、ruff、KiCad 8/9 GUI、目标固件编译、实物及环境试验。

## 附录　复现

在本报告所在的独立临时目录中，`eda/` 等为指定提交的原样导出，`copy/` 保留测试所需的相对目录与依赖。重新运行会覆盖临时目录中的同名报告，不会写回 RWC 仓库。脚本仅适用于此快照的一行一焊盘格式。

```sh
export PYTHONDONTWRITEBYTECODE=1
K=/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli
"$K" version
"$K" sch erc --severity-all --format json -o erc.json eda/rwc_node1.kicad_sch
"$K" sch export netlist --format kicadxml -o hw.xml eda/rwc_node1.kicad_sch
"$K" pcb drc --schematic-parity --severity-all --format json -o drc.json eda/rwc_node1.kicad_pcb
"$K" pcb drc --refill-zones --schematic-parity --severity-all --format json -o drc_refill.json eda/rwc_node1.kicad_pcb
python3 -B eda/erc_check.py > custom.json
python3 -B cad/verify_cad.py > cad.log
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 pytest -q -p no:cacheprovider copy/hardware/node-1/tests/test_node1_suite.py
python3 -B check_snapshot.py
```

旧版独立审核附件未随本次 Rev B 交付，以下保留原始文件名供追溯。

离线复核脚本 `check_snapshot.py` · 精简结果 `offline.txt` · 原生 ERC `erc.json` · 原生 DRC `drc.json` · 内存重铺铜 DRC `drc_refill.json` · 项目自检 `custom.json` · CAD 日志 `cad.log` · 单测结果 `pytests-full.log`
